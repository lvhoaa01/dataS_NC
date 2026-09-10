from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CameraSnapshot, SensorReading


def latest_sensor(session: Session) -> SensorReading | None:
    return session.scalar(
        select(SensorReading).order_by(SensorReading.timestamp.desc()).limit(1)
    )


def sensor_history(session: Session, *, since: datetime) -> list[SensorReading]:
    return list(
        session.scalars(
            select(SensorReading)
            .where(SensorReading.timestamp >= since)
            .order_by(SensorReading.timestamp.asc())
        )
    )


def latest_camera(session: Session) -> CameraSnapshot | None:
    return session.scalar(
        select(CameraSnapshot).order_by(CameraSnapshot.captured_at.desc()).limit(1)
    )


def camera_history(
    session: Session, *, day: date | None = None, limit: int = 200
) -> list[CameraSnapshot]:
    statement = select(CameraSnapshot)
    if day is not None:
        start = datetime.combine(day, time.min)
        statement = statement.where(
            CameraSnapshot.captured_at >= start,
            CameraSnapshot.captured_at < start + timedelta(days=1),
        )
    return list(
        session.scalars(
            statement.order_by(CameraSnapshot.captured_at.desc()).limit(limit)
        )
    )

