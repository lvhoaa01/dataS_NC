from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    storage_root: Path
    camera_auto_capture_seconds: int
    camera_scheduler_enabled: bool
    auto_seed: bool
    cors_origins: tuple[str, ...]


def load_settings(
    *,
    database_url: str | None = None,
    storage_root: Path | None = None,
    camera_scheduler_enabled: bool | None = None,
    auto_seed: bool | None = None,
) -> Settings:
    origins = tuple(
        item.strip()
        for item in os.getenv(
            "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if item.strip()
    )
    return Settings(
        database_url=database_url
        or os.getenv("DATABASE_URL", f"sqlite:///{BACKEND_ROOT / 'smartgarden.db'}"),
        storage_root=(storage_root or BACKEND_ROOT / "storage" / "camera").resolve(),
        camera_auto_capture_seconds=int(
            os.getenv("CAMERA_AUTO_CAPTURE_SECONDS", "900")
        ),
        camera_scheduler_enabled=(
            camera_scheduler_enabled
            if camera_scheduler_enabled is not None
            else _as_bool(os.getenv("CAMERA_SCHEDULER_ENABLED"), True)
        ),
        auto_seed=(
            auto_seed
            if auto_seed is not None
            else _as_bool(os.getenv("AUTO_SEED"), True)
        ),
        cors_origins=origins,
    )
