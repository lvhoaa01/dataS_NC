from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import cos, pi, sin

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .models import CameraSnapshot, DeviceState, SensorReading, SystemNode, SystemSetting
from .services.camera import CameraStorageService
from .services.devices import MANUAL_MODE_KEY


def _sensor_values(timestamp: datetime, offset: int) -> dict[str, float]:
    local_hour = (timestamp.hour + 7) % 24
    daily = cos(2 * pi * (local_hour - 14) / 24)
    slower = cos(2 * pi * (local_hour - 16) / 24)
    daylight = max(0.0, sin(pi * (local_hour - 6) / 12))
    multi_day = sin(2 * pi * offset / (24 * 4))
    hours_since_irrigation = (local_hour - 5) % 24
    return {
        "air_temperature": round(27.2 + 4.2 * daily + 0.45 * multi_day, 3),
        "air_humidity": round(77.0 - 10.8 * daily - 1.4 * multi_day, 3),
        "soil_temperature": round(26.0 + 1.8 * slower + 0.18 * multi_day, 3),
        "soil_moisture": round(
            0.318 - 0.00165 * hours_since_irrigation + 0.003 * multi_day, 5
        ),
        "light_lux": round(60_000 * daylight * (0.92 + 0.06 * multi_day), 1),
    }


def seed_database(
    session_factory: sessionmaker[Session], camera: CameraStorageService
) -> dict[str, int]:
    with session_factory() as session:
        sensor_count = int(session.scalar(select(func.count(SensorReading.id))) or 0)
        if sensor_count == 0:
            end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            start = end - timedelta(hours=167)
            for offset in range(168):
                timestamp = start + timedelta(hours=offset)
                session.add(
                    SensorReading(
                        timestamp=timestamp,
                        source="edge-node-01",
                        **_sensor_values(timestamp, offset),
                    )
                )

        if int(session.scalar(select(func.count(DeviceState.id))) or 0) == 0:
            session.add_all(
                [
                    DeviceState(device_id="water-pump", name="Bơm nước"),
                    DeviceState(device_id="ventilation-fan", name="Quạt thông gió"),
                    DeviceState(device_id="grow-light", name="Đèn trồng cây"),
                ]
            )

        now = datetime.now(timezone.utc)
        if int(session.scalar(select(func.count(SystemNode.id))) or 0) == 0:
            session.add_all(
                [
                    SystemNode(
                        node_id="camera",
                        name="Camera",
                        status="ACTIVE",
                        last_active_at=now,
                        last_data_at=now,
                    ),
                    SystemNode(
                        node_id="edge-node",
                        name="Edge Node",
                        status="ACTIVE",
                        last_active_at=now,
                        last_data_at=now,
                    ),
                    SystemNode(
                        node_id="sensors",
                        name="Cảm biến",
                        status="ACTIVE",
                        last_active_at=now,
                        last_data_at=now,
                    ),
                    SystemNode(
                        node_id="server",
                        name="Máy chủ",
                        status="ACTIVE",
                        last_active_at=now,
                        last_data_at=now,
                    ),
                ]
            )

        if session.get(SystemSetting, MANUAL_MODE_KEY) is None:
            session.add(SystemSetting(key=MANUAL_MODE_KEY, value="false"))
        session.commit()

        snapshot_count = int(
            session.scalar(select(func.count()).select_from(CameraSnapshot)) or 0
        )
        if snapshot_count == 0 and camera.source_image.is_file():
            for index in range(12):
                camera.capture(
                    session,
                    capture_type="AUTO" if index else "MANUAL",
                    captured_at=now - timedelta(hours=(11 - index) * 3),
                )

        return {
            "sensor_readings": 168 if sensor_count == 0 else sensor_count,
            "camera_snapshots": 12 if snapshot_count == 0 else snapshot_count,
        }
