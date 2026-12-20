from rest_framework import serializers, viewsets
from rest_framework.permissions import AllowAny

from .models import Barcode, Product, Unit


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


class UnitViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Unit.objects.all()
    serializer_class = UnitSerializer
    permission_classes = (AllowAny,)


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Product.objects.select_related("unit").prefetch_related("barcodes")
    serializer_class = ProductSerializer
    permission_classes = (AllowAny,)
