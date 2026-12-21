"""Бизнес-логика проведения складских документов и изменения остатков."""

from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from catalog.models import Counterparty, Product
from warehouse.models import StorageCell

from .models import StockBalance, StockDocument, StockDocumentLine, StockMovement

ZERO = Decimal("0")
MAX_BALANCE = Decimal("99999999999.999")
DocumentType = StockDocument.DocumentType


def _has_cell_mismatch(document, lines):
    """Проверить, что ячейки строк относятся к нужным складам документа."""
    for line in lines:
        if line.quantity is None:
            raise ValidationError("В строке документа не указано количество.")

        if document.doc_type == DocumentType.INVENTORY:
            if line.cell_id is None or line.from_cell_id or line.to_cell_id:
                raise ValidationError(
                    "В строке инвентаризации должна быть указана только ячейка (cell)."
                )
            if line.cell.zone.warehouse_id != document.warehouse_id:
                raise ValidationError(
                    f"Ячейка {line.cell.code} не относится к складу документа."
                )
            if line.quantity < ZERO:
                raise ValidationError("Фактическое количество не может быть отрицательным.")
        else:
            if line.quantity <= ZERO:
                raise ValidationError("Количество в строке должно быть больше нуля.")
            if line.cell_id is not None:
                raise ValidationError(
                    "Поле cell используется только в документах инвентаризации."
                )

        if document.doc_type == DocumentType.RECEIPT:
            if line.to_cell_id is None or line.from_cell_id is not None:
                raise ValidationError(
                    "Для прихода в строке должна быть указана только ячейка-получатель (to_cell)."
                )
            if line.to_cell.zone.warehouse_id != document.warehouse_id:
                raise ValidationError(
                    f"Ячейка {line.to_cell.code} не относится к складу документа."
                )

        elif document.doc_type == DocumentType.ISSUE:
            if line.from_cell_id is None or line.to_cell_id is not None:
                raise ValidationError(
                    "Для расхода в строке должна быть указана только ячейка-источник (from_cell)."
                )
            if line.from_cell.zone.warehouse_id != document.warehouse_id:
                raise ValidationError(
                    f"Ячейка {line.from_cell.code} не относится к складу документа."
                )

        elif document.doc_type == DocumentType.TRANSFER:
            if line.from_cell_id is None or line.to_cell_id is None:
                raise ValidationError(
                    "Для перемещения нужны обе ячейки: from_cell и to_cell."
                )
            if line.from_cell_id == line.to_cell_id:
                raise ValidationError("Ячейка-источник и ячейка-получатель должны различаться.")
            if line.from_cell.zone.warehouse_id != document.warehouse_id:
                raise ValidationError(
                    f"Ячейка {line.from_cell.code} не относится к складу-источнику."
                )
            if not document.destination_warehouse_id:
                raise ValidationError("Для перемещения не указан склад-получатель.")
            if line.to_cell.zone.warehouse_id != document.destination_warehouse_id:
                raise ValidationError(
                    f"Ячейка {line.to_cell.code} не относится к складу-получателю."
                )


def _validate_document(document, lines):
    if document.status != StockDocument.Status.DRAFT:
        raise ValidationError("Провести или изменить можно только черновик документа.")
    if not lines:
        raise ValidationError("Документ должен содержать хотя бы одну строку.")

    if document.doc_type == DocumentType.TRANSFER:
        if not document.destination_warehouse_id:
            raise ValidationError("Для перемещения не указан склад-получатель.")
    elif document.destination_warehouse_id:
        raise ValidationError(
            "Склад-получатель указывается только для документа перемещения."
        )

    if document.doc_type in (DocumentType.TRANSFER, DocumentType.INVENTORY):
        if document.counterparty_id:
            raise ValidationError(
                "Контрагент указывается только для прихода или расхода."
            )
    if document.doc_type == DocumentType.RECEIPT:
        if document.counterparty and document.counterparty.kind == Counterparty.Kind.CUSTOMER:
            raise ValidationError("Для прихода нужен поставщик.")
    if document.doc_type == DocumentType.ISSUE:
        if document.counterparty and document.counterparty.kind == Counterparty.Kind.SUPPLIER:
            raise ValidationError("Для расхода нужен получатель.")

    _has_cell_mismatch(document, lines)

    if document.doc_type == DocumentType.INVENTORY:
        seen = set()
        for line in lines:
            key = (line.product_id, line.cell_id)
            if key in seen:
                raise ValidationError(
                    "В инвентаризации товар в одной ячейке должен встречаться один раз."
                )
            seen.add(key)


def _load_locked_balances(keys):
    """Заблокировать существующие остатки для набора пар (product_id, cell_id)."""
    if not keys:
        return {}
    product_ids = {product_id for product_id, _ in keys}
    cell_ids = {cell_id for _, cell_id in keys}
    balances = (
        StockBalance.objects.select_for_update()
        .filter(product_id__in=product_ids, cell_id__in=cell_ids)
        .order_by("cell_id", "product_id")
    )
    return {
        (balance.product_id, balance.cell_id): balance
        for balance in balances
        if (balance.product_id, balance.cell_id) in keys
    }


def _lock_cells(cell_ids):
    """Сериализовать изменения остатков: блокировать строки ячеек в стабильном порядке."""
    if not cell_ids:
        return
    list(
        StorageCell.objects.select_for_update()
        .filter(pk__in=cell_ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )


def _insufficient_error(product_id, cell_id, available, required):
    product = Product.objects.filter(pk=product_id).only("name", "sku").first()
    cell = (
        StorageCell.objects.select_related("zone__warehouse")
        .only("code", "zone__code", "zone__warehouse__code")
        .get(pk=cell_id)
    )
    product_label = f"«{product.name}» ({product.sku})" if product else f"#{product_id}"
    return ValidationError(
        f"Недостаточно товара {product_label} в ячейке "
        f"{cell.zone.warehouse.code} / {cell.code}: доступно {available}, "
        f"требуется {required}."
    )


def _apply_balance_deltas(balances, deltas):
    """Применить изменения к уже заблокированным остаткам."""
    for (product_id, cell_id), delta in sorted(deltas.items()):
        if delta == ZERO:
            continue
        balance = balances.get((product_id, cell_id))
        current = balance.quantity if balance is not None else ZERO
        new_quantity = current + delta
        if new_quantity < ZERO:
            raise _insufficient_error(product_id, cell_id, current, -delta)
        if new_quantity > MAX_BALANCE:
            raise ValidationError(
                "Слишком большое количество: остаток в ячейке превысит допустимый предел."
            )
        if balance is None:
            balance = StockBalance(product_id=product_id, cell_id=cell_id, quantity=new_quantity)
            balance.save()
            balances[(product_id, cell_id)] = balance
        else:
            balance.quantity = new_quantity
            balance.save(update_fields=["quantity", "updated_at"])


@transaction.atomic
def post_document(document):
    """Провести черновик: изменить остатки и записать движения товаров."""
    try:
        document = StockDocument.objects.select_for_update().get(pk=document.pk)
    except StockDocument.DoesNotExist:
        raise ValidationError("Документ не найден.")
    lines = list(
        document.lines.select_related(
            "product",
            "from_cell__zone__warehouse",
            "to_cell__zone__warehouse",
            "cell__zone__warehouse",
        ).order_by("id")
    )
    _validate_document(document, lines)

    needed_keys = set()
    for line in lines:
        if document.doc_type == DocumentType.RECEIPT:
            needed_keys.add((line.product_id, line.to_cell_id))
        elif document.doc_type == DocumentType.ISSUE:
            needed_keys.add((line.product_id, line.from_cell_id))
        elif document.doc_type == DocumentType.TRANSFER:
            needed_keys.add((line.product_id, line.from_cell_id))
            needed_keys.add((line.product_id, line.to_cell_id))
        else:
            needed_keys.add((line.product_id, line.cell_id))

    _lock_cells({cell_id for _, cell_id in needed_keys})
    balances = _load_locked_balances(needed_keys)
    deltas = defaultdict(lambda: ZERO)
    movements = []
    inventory_lines = []

    for line in lines:
        if document.doc_type == DocumentType.RECEIPT:
            deltas[(line.product_id, line.to_cell_id)] += line.quantity
            movements.append(
                StockMovement(
                    document=document,
                    line=line,
                    product_id=line.product_id,
                    cell_id=line.to_cell_id,
                    quantity_delta=line.quantity,
                )
            )
        elif document.doc_type == DocumentType.ISSUE:
            deltas[(line.product_id, line.from_cell_id)] -= line.quantity
            movements.append(
                StockMovement(
                    document=document,
                    line=line,
                    product_id=line.product_id,
                    cell_id=line.from_cell_id,
                    quantity_delta=-line.quantity,
                )
            )
        elif document.doc_type == DocumentType.TRANSFER:
            deltas[(line.product_id, line.from_cell_id)] -= line.quantity
            deltas[(line.product_id, line.to_cell_id)] += line.quantity
            movements.append(
                StockMovement(
                    document=document,
                    line=line,
                    product_id=line.product_id,
                    cell_id=line.from_cell_id,
                    quantity_delta=-line.quantity,
                )
            )
            movements.append(
                StockMovement(
                    document=document,
                    line=line,
                    product_id=line.product_id,
                    cell_id=line.to_cell_id,
                    quantity_delta=line.quantity,
                )
            )
        else:
            key = (line.product_id, line.cell_id)
            balance = balances.get(key)
            expected = balance.quantity if balance is not None else ZERO
            line.expected_quantity = expected
            inventory_lines.append(line)
            delta = line.quantity - expected
            if delta != ZERO:
                deltas[key] += delta
                movements.append(
                    StockMovement(
                        document=document,
                        line=line,
                        product_id=line.product_id,
                        cell_id=line.cell_id,
                        quantity_delta=delta,
                    )
                )

    _apply_balance_deltas(balances, deltas)

    if inventory_lines:
        StockDocumentLine.objects.bulk_update(inventory_lines, ["expected_quantity"])
    if movements:
        StockMovement.objects.bulk_create(movements)

    document.status = StockDocument.Status.POSTED
    document.posted_at = timezone.now()
    document.save(update_fields=["status", "posted_at", "updated_at"])
    return document


@transaction.atomic
def unpost_document(document):
    """Отменить проведение: вернуть остатки к состоянию до документа."""
    try:
        document = StockDocument.objects.select_for_update().get(pk=document.pk)
    except StockDocument.DoesNotExist:
        raise ValidationError("Документ не найден.")
    if document.status != StockDocument.Status.POSTED:
        raise ValidationError("Отменить проведение можно только у проведённого документа.")

    movements = list(document.movements.order_by("id"))
    latest_movement_by_key = {}
    for movement in movements:
        key = (movement.product_id, movement.cell_id)
        latest_movement_by_key[key] = max(
            latest_movement_by_key.get(key, movement.id),
            movement.id,
        )
    reverse_deltas = defaultdict(lambda: ZERO)
    for movement in movements:
        reverse_deltas[(movement.product_id, movement.cell_id)] -= movement.quantity_delta

    needed_keys = {key for key, delta in reverse_deltas.items() if delta != ZERO}
    _lock_cells({cell_id for _, cell_id in needed_keys})
    later_movements = Q()
    for (product_id, cell_id), movement_id in latest_movement_by_key.items():
        later_movements |= Q(
            product_id=product_id,
            cell_id=cell_id,
            id__gt=movement_id,
        )
    if latest_movement_by_key and StockMovement.objects.filter(later_movements).exists():
        raise ValidationError(
            "Нельзя отменить проведение: по затронутым товарам уже есть более поздние движения."
        )
    balances = _load_locked_balances(needed_keys)
    for (product_id, cell_id), delta in sorted(reverse_deltas.items()):
        if delta == ZERO:
            continue
        balance = balances.get((product_id, cell_id))
        current = balance.quantity if balance is not None else ZERO
        if current + delta < ZERO:
            raise _insufficient_error(product_id, cell_id, current, -delta)

    _apply_balance_deltas(balances, reverse_deltas)
    document.movements.all().delete()

    document.status = StockDocument.Status.DRAFT
    document.posted_at = None
    document.save(update_fields=["status", "posted_at", "updated_at"])
    if document.doc_type == DocumentType.INVENTORY:
        document.lines.update(expected_quantity=None)
    return document
