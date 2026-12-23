from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.response import Response

from accounts.permissions import CanManageDocuments, HasWareTrackRole
from catalog.api import CounterpartySerializer, ProductBriefSerializer
from catalog.models import Counterparty
from warehouse.api import StorageCellLocationSerializer, WarehouseBriefSerializer
from warehouse.models import Warehouse

from .models import StockBalance, StockDocument, StockDocumentLine, StockMovement
from .services import post_document as post_stock_document
from .services import unpost_document as unpost_stock_document

DocumentType = StockDocument.DocumentType


def _int_query_param(params, name):
    raw = params.get(name)
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise serializers.ValidationError({name: "Ожидается целое число."})


class StockDocumentBriefSerializer(serializers.ModelSerializer):
    doc_type_display = serializers.CharField(source="get_doc_type_display", read_only=True)

    class Meta:
        model = StockDocument
        fields = ("id", "number", "doc_type", "doc_type_display", "status", "document_date")


class StockDocumentLineReadSerializer(serializers.ModelSerializer):
    product = ProductBriefSerializer(read_only=True)
    from_cell = StorageCellLocationSerializer(read_only=True)
    to_cell = StorageCellLocationSerializer(read_only=True)
    cell = StorageCellLocationSerializer(read_only=True)
    discrepancy = serializers.SerializerMethodField()

    class Meta:
        model = StockDocumentLine
        fields = (
            "id",
            "product",
            "quantity",
            "from_cell",
            "to_cell",
            "cell",
            "expected_quantity",
            "discrepancy",
        )

    def get_discrepancy(self, obj):
        value = obj.discrepancy
        return None if value is None else format(value, "f")


class StockDocumentReadSerializer(serializers.ModelSerializer):
    doc_type_display = serializers.CharField(source="get_doc_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    warehouse = WarehouseBriefSerializer(read_only=True)
    destination_warehouse = WarehouseBriefSerializer(read_only=True)
    counterparty = CounterpartySerializer(read_only=True)
    lines = StockDocumentLineReadSerializer(many=True, read_only=True)

    class Meta:
        model = StockDocument
        fields = (
            "id",
            "number",
            "doc_type",
            "doc_type_display",
            "status",
            "status_display",
            "document_date",
            "warehouse",
            "destination_warehouse",
            "counterparty",
            "note",
            "created_at",
            "updated_at",
            "posted_at",
            "lines",
        )
        read_only_fields = fields


class StockDocumentLineWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockDocumentLine
        fields = ("product", "quantity", "from_cell", "to_cell", "cell")


class StockDocumentWriteSerializer(serializers.ModelSerializer):
    lines = StockDocumentLineWriteSerializer(many=True)

    class Meta:
        model = StockDocument
        fields = (
            "id",
            "doc_type",
            "document_date",
            "warehouse",
            "destination_warehouse",
            "counterparty",
            "note",
            "lines",
        )
        read_only_fields = ("id",)

    def validate(self, attrs):
        doc_type = attrs["doc_type"]
        warehouse = attrs["warehouse"]
        destination = attrs.get("destination_warehouse")
        counterparty = attrs.get("counterparty")
        lines = attrs.get("lines") or []
        errors = {}

        if doc_type == DocumentType.TRANSFER:
            if destination is None:
                errors["destination_warehouse"] = (
                    "Для перемещения укажите склад-получатель."
                )
        elif destination is not None:
            errors["destination_warehouse"] = (
                "Склад-получатель указывается только для перемещения."
            )

        if doc_type in (DocumentType.TRANSFER, DocumentType.INVENTORY) and counterparty:
            errors["counterparty"] = (
                "Контрагент указывается только для прихода или расхода."
            )
        if (
            doc_type == DocumentType.RECEIPT
            and counterparty
            and counterparty.kind == Counterparty.Kind.CUSTOMER
        ):
            errors["counterparty"] = "Для прихода нужен поставщик."
        if (
            doc_type == DocumentType.ISSUE
            and counterparty
            and counterparty.kind == Counterparty.Kind.SUPPLIER
        ):
            errors["counterparty"] = "Для расхода нужен получатель."

        if not lines:
            errors["lines"] = "Добавьте хотя бы одну строку."

        seen_inventory = set()
        for index, line in enumerate(lines, start=1):
            product = line.get("product")
            quantity = line.get("quantity")
            from_cell = line.get("from_cell")
            to_cell = line.get("to_cell")
            cell = line.get("cell")
            prefix = f"Строка {index}: "

            if doc_type == DocumentType.INVENTORY:
                if cell is None or from_cell is not None or to_cell is not None:
                    errors.setdefault("lines", []).append(
                        prefix + "укажите только ячейку (cell)."
                    )
                elif cell.zone.warehouse_id != warehouse.pk:
                    errors.setdefault("lines", []).append(
                        prefix + "ячейка не относится к складу документа."
                    )
                if quantity is not None and quantity < 0:
                    errors.setdefault("lines", []).append(
                        prefix + "фактическое количество не может быть отрицательным."
                    )
                if cell is not None and product is not None:
                    key = (product.pk, cell.pk)
                    if key in seen_inventory:
                        errors.setdefault("lines", []).append(
                            prefix + "товар в этой ячейке уже указан."
                        )
                    seen_inventory.add(key)
                continue

            if quantity is not None and quantity <= 0:
                errors.setdefault("lines", []).append(
                    prefix + "количество должно быть больше нуля."
                )
            if cell is not None:
                errors.setdefault("lines", []).append(
                    prefix + "поле cell используется только для инвентаризации."
                )

            if doc_type == DocumentType.RECEIPT:
                if to_cell is None or from_cell is not None:
                    errors.setdefault("lines", []).append(
                        prefix + "укажите только ячейку-получатель (to_cell)."
                    )
                elif to_cell.zone.warehouse_id != warehouse.pk:
                    errors.setdefault("lines", []).append(
                        prefix + "ячейка-получатель не относится к складу документа."
                    )
            elif doc_type == DocumentType.ISSUE:
                if from_cell is None or to_cell is not None:
                    errors.setdefault("lines", []).append(
                        prefix + "укажите только ячейку-источник (from_cell)."
                    )
                elif from_cell.zone.warehouse_id != warehouse.pk:
                    errors.setdefault("lines", []).append(
                        prefix + "ячейка-источник не относится к складу документа."
                    )
            elif doc_type == DocumentType.TRANSFER:
                if from_cell is None or to_cell is None:
                    errors.setdefault("lines", []).append(
                        prefix + "нужны обе ячейки: from_cell и to_cell."
                    )
                    continue
                if from_cell.pk == to_cell.pk:
                    errors.setdefault("lines", []).append(
                        prefix + "ячейки-источник и получатель должны различаться."
                    )
                if from_cell.zone.warehouse_id != warehouse.pk:
                    errors.setdefault("lines", []).append(
                        prefix + "ячейка-источник не относится к складу-источнику."
                    )
                if destination is None:
                    continue
                if to_cell.zone.warehouse_id != destination.pk:
                    errors.setdefault("lines", []).append(
                        prefix + "ячейка-получатель не относится к складу-получателю."
                    )

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        lines_data = validated_data.pop("lines")
        document = StockDocument.objects.create(**validated_data)
        StockDocumentLine.objects.bulk_create(
            [StockDocumentLine(document=document, **line) for line in lines_data]
        )
        return document


class StockDocumentViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = (HasWareTrackRole,)

    def get_permissions(self):
        if self.action in ("create", "destroy", "post_document", "unpost_document"):
            return [CanManageDocuments()]
        return [permission() for permission in self.permission_classes]

    def get_queryset(self):
        queryset = StockDocument.objects.select_related(
            "warehouse",
            "destination_warehouse",
            "counterparty",
        ).prefetch_related(
            "lines__product__unit",
            "lines__from_cell__zone__warehouse",
            "lines__to_cell__zone__warehouse",
            "lines__cell__zone__warehouse",
        )
        doc_type = self.request.query_params.get("doc_type")
        status_value = self.request.query_params.get("status")
        if doc_type:
            queryset = queryset.filter(doc_type=doc_type)
        if status_value:
            queryset = queryset.filter(status=status_value)
        return queryset

    def get_serializer_class(self):
        if self.action in ("list", "retrieve"):
            return StockDocumentReadSerializer
        return StockDocumentWriteSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = serializer.save()
        document = self.get_queryset().get(pk=document.pk)
        output = StockDocumentReadSerializer(
            document, context=self.get_serializer_context()
        )
        headers = self.get_success_headers(output.data)
        return Response(output.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_destroy(self, instance):
        with transaction.atomic():
            document = (
                StockDocument.objects.select_for_update().filter(pk=instance.pk).first()
            )
            if document is None:
                return
            if document.status == StockDocument.Status.POSTED:
                raise DRFValidationError(
                    "Нельзя удалить проведённый документ. Сначала отмените проведение."
                )
            document.delete()

    def _serialize(self, document):
        document = self.get_queryset().get(pk=document.pk)
        return StockDocumentReadSerializer(
            document, context=self.get_serializer_context()
        ).data

    @action(detail=True, methods=["post"], url_path="post")
    def post_document(self, request, pk=None):
        document = self.get_object()
        try:
            document = post_stock_document(document)
        except DjangoValidationError as exc:
            raise DRFValidationError({"detail": " ".join(exc.messages)})
        return Response(self._serialize(document))

    @action(detail=True, methods=["post"], url_path="unpost")
    def unpost_document(self, request, pk=None):
        document = self.get_object()
        try:
            document = unpost_stock_document(document)
        except DjangoValidationError as exc:
            raise DRFValidationError({"detail": " ".join(exc.messages)})
        return Response(self._serialize(document))


class StockBalanceSerializer(serializers.ModelSerializer):
    product = ProductBriefSerializer(read_only=True)
    cell = StorageCellLocationSerializer(read_only=True)

    class Meta:
        model = StockBalance
        fields = ("id", "product", "cell", "quantity", "updated_at")


class StockBalanceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockBalanceSerializer
    permission_classes = (HasWareTrackRole,)

    def get_queryset(self):
        queryset = StockBalance.objects.select_related(
            "product__unit",
            "cell__zone__warehouse",
        )
        params = self.request.query_params
        warehouse_id = _int_query_param(params, "warehouse")
        zone_id = _int_query_param(params, "zone")
        cell_id = _int_query_param(params, "cell")
        product_id = _int_query_param(params, "product")
        if warehouse_id is not None:
            queryset = queryset.filter(cell__zone__warehouse_id=warehouse_id)
        if zone_id is not None:
            queryset = queryset.filter(cell__zone_id=zone_id)
        if cell_id is not None:
            queryset = queryset.filter(cell_id=cell_id)
        if product_id is not None:
            queryset = queryset.filter(product_id=product_id)
        if params.get("in_stock", "").lower() in ("1", "true", "yes"):
            queryset = queryset.filter(quantity__gt=0)
        return queryset


class StockMovementSerializer(serializers.ModelSerializer):
    document = StockDocumentBriefSerializer(read_only=True)
    product = ProductBriefSerializer(read_only=True)
    cell = StorageCellLocationSerializer(read_only=True)

    class Meta:
        model = StockMovement
        fields = (
            "id",
            "document",
            "line",
            "product",
            "cell",
            "quantity_delta",
            "created_at",
        )
        read_only_fields = fields


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockMovementSerializer
    permission_classes = (HasWareTrackRole,)

    def get_queryset(self):
        queryset = StockMovement.objects.select_related(
            "document",
            "product__unit",
            "cell__zone__warehouse",
        )
        params = self.request.query_params
        warehouse_id = _int_query_param(params, "warehouse")
        zone_id = _int_query_param(params, "zone")
        cell_id = _int_query_param(params, "cell")
        product_id = _int_query_param(params, "product")
        document_id = _int_query_param(params, "document")
        if warehouse_id is not None:
            queryset = queryset.filter(cell__zone__warehouse_id=warehouse_id)
        if zone_id is not None:
            queryset = queryset.filter(cell__zone_id=zone_id)
        if cell_id is not None:
            queryset = queryset.filter(cell_id=cell_id)
        if product_id is not None:
            queryset = queryset.filter(product_id=product_id)
        if document_id is not None:
            queryset = queryset.filter(document_id=document_id)
        return queryset
