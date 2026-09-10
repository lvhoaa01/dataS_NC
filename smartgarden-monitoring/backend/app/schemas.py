from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class ApiModel(BaseModel):
    @field_serializer("*", check_fields=False, when_used="json")
    def serialize_datetime(self, value):
        if isinstance(value, datetime):
            normalized = (
                value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
            )
            return normalized.isoformat().replace("+00:00", "Z")
        return value


class SensorReadingCreate(ApiModel):
    timestamp: datetime | None = None
    air_temperature: float = Field(ge=-20, le=70)
    air_humidity: float = Field(ge=0, le=100)
    soil_temperature: float = Field(ge=-10, le=60)
    soil_moisture: float = Field(ge=0, le=1)
    light_lux: float = Field(ge=0, le=200_000)
    source: str = Field(default="edge-node-01", min_length=1, max_length=64)


class SensorReadingOut(ApiModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: datetime
    air_temperature: float
    air_humidity: float
    soil_temperature: float
    soil_moisture: float
    light_lux: float
    source: str


class SensorHistoryOut(ApiModel):
    hours: int
    count: int
    readings: list[SensorReadingOut]


class CameraSnapshotOut(ApiModel):
    id: int
    filename: str
    filepath: str
    image_url: str
    captured_at: datetime
    capture_type: Literal["AUTO", "MANUAL", "UPLOAD"]
    camera_id: str


class CameraHistoryOut(ApiModel):
    date_filter: date | None
    count: int
    snapshots: list[CameraSnapshotOut]


class EnvironmentValues(ApiModel):
    air_temperature: float
    air_humidity: float
    soil_temperature: float
    soil_moisture: float
    light_lux: float


class PredictionOut(ApiModel):
    generated_at: datetime
    provider: str
    history_hours: int
    horizon_1h: EnvironmentValues
    horizon_3h: EnvironmentValues


class DeviceOut(ApiModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    name: str
    is_on: bool
    updated_at: datetime


class DeviceListOut(ApiModel):
    manual_control_enabled: bool
    devices: list[DeviceOut]


class DeviceCommandIn(ApiModel):
    command: Literal["ON", "OFF"]


class DeviceCommandOut(ApiModel):
    id: int
    device_id: str
    command: Literal["ON", "OFF"]
    status: str
    requested_at: datetime
    device: DeviceOut


class ManualModeIn(ApiModel):
    enabled: bool
    confirmed: bool


class ManualModeOut(ApiModel):
    manual_control_enabled: bool
    updated_at: datetime


class SystemNodeOut(ApiModel):
    model_config = ConfigDict(from_attributes=True)

    node_id: str
    name: str
    status: Literal["ACTIVE", "DISCONNECTED", "WAITING"]
    last_active_at: datetime | None
    last_data_at: datetime | None


class SystemStatusOut(ApiModel):
    status: Literal["ACTIVE", "DEGRADED", "WAITING"]
    updated_at: datetime
    nodes: list[SystemNodeOut]


class HealthOut(ApiModel):
    status: Literal["ok"]
    application: str
    database: str
    timestamp: datetime
