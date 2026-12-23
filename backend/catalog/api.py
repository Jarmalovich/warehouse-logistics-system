from rest_framework import serializers, viewsets

from accounts.permissions import HasWareTrackRole

from .models import Barcode, Counterparty, Product, ProductAttribute, Unit


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ("id", "code", "name")


class BarcodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Barcode
        fields = ("id", "code")


class ProductAttributeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductAttribute
        fields = ("id", "name", "value")


class ProductSerializer(serializers.ModelSerializer):
    unit = UnitSerializer(read_only=True)
    barcodes = BarcodeSerializer(many=True, read_only=True)
    attributes = ProductAttributeSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = (
            "id",
            "name",
            "sku",
            "unit",
            "description",
            "barcodes",
            "attributes",
        )


class ProductBriefSerializer(serializers.ModelSerializer):
    unit = UnitSerializer(read_only=True)

    class Meta:
        model = Product
        fields = ("id", "name", "sku", "unit")


class CounterpartySerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = Counterparty
        fields = ("id", "code", "name", "kind", "kind_display")


class UnitViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Unit.objects.all()
    serializer_class = UnitSerializer
    permission_classes = (HasWareTrackRole,)


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Product.objects.select_related("unit").prefetch_related(
        "barcodes", "attributes"
    )
    serializer_class = ProductSerializer
    permission_classes = (HasWareTrackRole,)


class CounterpartyViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Counterparty.objects.all()
    serializer_class = CounterpartySerializer
    permission_classes = (HasWareTrackRole,)
