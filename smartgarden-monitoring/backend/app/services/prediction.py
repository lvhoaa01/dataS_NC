from __future__ import annotations

from datetime import datetime, timezone
from math import pi, sin
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import SensorReading
from ..schemas import EnvironmentValues, PredictionOut


FIELDS = (
    "air_temperature",
    "air_humidity",
    "soil_temperature",
    "soil_moisture",
    "light_lux",
)


class PredictionProvider(Protocol):
    name: str

    def predict(self, history: list[SensorReading]) -> PredictionOut: ...


class TrendPredictionProvider:
    """Replaceable local provider with the same API shape as a GRU provider."""

    name = "trend-v1"

    @staticmethod
    def _trend(history: list[SensorReading], field: str) -> float:
        recent = history[-3:]
        previous = history[-6:-3]
        if len(previous) < 3:
            return 0.0
        return (
            sum(float(getattr(row, field)) for row in recent) / len(recent)
            - sum(float(getattr(row, field)) for row in previous) / len(previous)
        ) / 3.0

    def _horizon(self, history: list[SensorReading], hours: int) -> EnvironmentValues:
        latest = history[-1]
        # SQLite stores the UTC seed timestamp without its offset. Nha Trang
        # local solar time is UTC+7; a future GRU provider replaces this rule.
        future_hour = (latest.timestamp.hour + 7 + hours) % 24
        daylight = max(0.0, sin(pi * (future_hour - 6) / 12.0))
        values = {
            field: float(getattr(latest, field)) + self._trend(history, field) * hours
            for field in FIELDS
        }
        values["air_temperature"] = min(45.0, max(10.0, values["air_temperature"]))
        values["air_humidity"] = min(100.0, max(20.0, values["air_humidity"]))
        values["soil_temperature"] = min(
            40.0, max(10.0, values["soil_temperature"])
        )
        values["soil_moisture"] = min(0.6, max(0.05, values["soil_moisture"]))
        trend_light = max(0.0, values["light_lux"])
        values["light_lux"] = (
            0.65 * trend_light + 0.35 * 58_000.0 * daylight
            if daylight > 0
            else 0.0
        )
        return EnvironmentValues(**values)

    def predict(self, history: list[SensorReading]) -> PredictionOut:
        if len(history) < 24:
            raise ValueError("Cần tối thiểu 24 giờ dữ liệu để tạo dự báo")
        return PredictionOut(
            generated_at=datetime.now(timezone.utc),
            provider=self.name,
            history_hours=24,
            horizon_1h=self._horizon(history, 1),
            horizon_3h=self._horizon(history, 3),
        )


class PredictionService:
    def __init__(self, provider: PredictionProvider | None = None) -> None:
        self.provider = provider or TrendPredictionProvider()

    def latest(self, session: Session) -> PredictionOut:
        history = list(
            reversed(
                list(
                    session.scalars(
                        select(SensorReading)
                        .order_by(SensorReading.timestamp.desc())
                        .limit(24)
                    )
                )
            )
        )
        return self.provider.predict(history)
