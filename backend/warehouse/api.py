from rest_framework import serializers, viewsets

from accounts.permissions import HasWareTrackRole

from .models import StorageCell, StorageZone, Warehouse


class WarehouseBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Warehouse
        fields = ("id", "code", "name")


class StorageZoneBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = StorageZone
        fields = ("id", "code", "name")


class StorageCellSerializer(serializers.ModelSerializer):
    class Meta:
        model = StorageCell
        fields = ("id", "code")


class StorageZoneSerializer(serializers.ModelSerializer):
    cells = StorageCellSerializer(many=True, read_only=True)

    class Meta:
        model = StorageZone
        fields = ("id", "code", "name", "cells")


class WarehouseSerializer(serializers.ModelSerializer):
    zones = StorageZoneSerializer(many=True, read_only=True)

    class Meta:
        model = Warehouse
        fields = ("id", "code", "name", "zones")


class StorageCellLocationSerializer(serializers.ModelSerializer):
    zone = StorageZoneBriefSerializer(read_only=True)
    warehouse = WarehouseBriefSerializer(source="zone.warehouse", read_only=True)

    class Meta:
        model = StorageCell
        fields = ("id", "code", "zone", "warehouse")


class WarehouseViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Warehouse.objects.prefetch_related("zones__cells")
    serializer_class = WarehouseSerializer
    permission_classes = (HasWareTrackRole,)
