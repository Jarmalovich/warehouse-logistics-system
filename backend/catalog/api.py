from rest_framework import serializers, viewsets
from rest_framework.permissions import AllowAny

from .models import Barcode, Counterparty, Product, Unit


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ("id", "code", "name")


class BarcodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Barcode
        fields = ("id", "code")


class ProductSerializer(serializers.ModelSerializer):
    unit = UnitSerializer(read_only=True)
    barcodes = BarcodeSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = ("id", "name", "sku", "unit", "description", "barcodes")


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
    permission_classes = (AllowAny,)


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Product.objects.select_related("unit").prefetch_related("barcodes")
    serializer_class = ProductSerializer
    permission_classes = (AllowAny,)


class CounterpartyViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Counterparty.objects.all()
    serializer_class = CounterpartySerializer
    permission_classes = (AllowAny,)
