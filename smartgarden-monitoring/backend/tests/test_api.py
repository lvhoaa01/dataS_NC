from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest

from app.config import load_settings
from app.main import create_app


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SOURCE_IMAGE = PROJECT_ROOT / "backend" / "storage" / "camera" / "source" / "default-greenhouse.png"


@pytest.fixture()
def client(tmp_path: Path):
    storage = tmp_path / "camera"
    (storage / "source").mkdir(parents=True)
    shutil.copy2(SOURCE_IMAGE, storage / "source" / "default-greenhouse.png")
    app = create_app(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_root=storage,
        enable_scheduler=False,
        auto_seed=True,
    )
    with TestClient(app) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_sensor_latest_history_and_ingestion(client: TestClient) -> None:
    latest = client.get("/api/sensors/latest")
    assert latest.status_code == 200
    assert set(latest.json()) >= {
        "air_temperature", "air_humidity", "soil_temperature", "soil_moisture", "light_lux"
    }
    history = client.get("/api/sensors/history", params={"hours": 24})
    assert history.status_code == 200
    assert history.json()["count"] == 24
    created = client.post(
        "/api/sensors",
        json={
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "air_temperature": 28.4,
            "air_humidity": 76.2,
            "soil_temperature": 26.1,
            "soil_moisture": 0.284,
            "light_lux": 18_520,
            "source": "edge-node-test",
        },
    )
    assert created.status_code == 201
    assert created.json()["source"] == "edge-node-test"


def test_camera_latest_history_capture_and_upload(client: TestClient) -> None:
    before = client.get("/api/camera/history").json()["count"]
    latest = client.get("/api/camera/latest")
    assert latest.status_code == 200
    assert latest.json()["image_url"].startswith("/media/camera/")
    captured = client.post("/api/camera/capture")
    assert captured.status_code == 201
    assert captured.json()["capture_type"] == "MANUAL"
    uploaded = client.post(
        "/api/camera/upload",
        files={"image": ("raspberry-pi.png", SOURCE_IMAGE.read_bytes(), "image/png")},
        data={"camera_id": "camera-pi-test"},
    )
    assert uploaded.status_code == 201
    assert uploaded.json()["capture_type"] == "UPLOAD"
    assert client.get("/api/camera/history").json()["count"] == before + 2
    assert client.get(uploaded.json()["image_url"]).status_code == 200
    captured_date = uploaded.json()["captured_at"][:10]
    filtered = client.get(
        "/api/camera/history", params={"captured_date": captured_date}
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] >= 1


def test_prediction_has_both_frozen_product_horizons(client: TestClient) -> None:
    response = client.get("/api/predictions/latest")
    assert response.status_code == 200
    payload = response.json()
    assert payload["history_hours"] == 24
    assert set(payload) >= {"horizon_1h", "horizon_3h"}
    assert set(payload["horizon_1h"]) == {
        "air_temperature", "air_humidity", "soil_temperature", "soil_moisture", "light_lux"
    }


def test_device_state_manual_mode_and_command(client: TestClient) -> None:
    devices = client.get("/api/devices").json()
    assert devices["manual_control_enabled"] is False
    assert len(devices["devices"]) == 3
    blocked = client.post("/api/devices/water-pump/command", json={"command": "ON"})
    assert blocked.status_code == 409
    unconfirmed = client.post(
        "/api/devices/manual-mode", json={"enabled": True, "confirmed": False}
    )
    assert unconfirmed.status_code == 409
    enabled = client.post(
        "/api/devices/manual-mode", json={"enabled": True, "confirmed": True}
    )
    assert enabled.status_code == 200
    command = client.post(
        "/api/devices/water-pump/command", json={"command": "ON"}
    )
    assert command.status_code == 200
    assert command.json()["device"]["is_on"] is True
    disabled = client.post(
        "/api/devices/manual-mode", json={"enabled": False, "confirmed": True}
    )
    assert disabled.status_code == 200
    assert all(not item["is_on"] for item in client.get("/api/devices").json()["devices"])


def test_system_status(client: TestClient) -> None:
    response = client.get("/api/system/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ACTIVE"
    assert {node["node_id"] for node in payload["nodes"]} == {
        "camera", "edge-node", "sensors", "server"
    }


def test_invalid_sensor_values_are_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/sensors",
        json={
            "air_temperature": 28.0,
            "air_humidity": 130.0,
            "soil_temperature": 25.0,
            "soil_moisture": 0.3,
            "light_lux": 10_000,
        },
    )
    assert response.status_code == 422


def test_timestamp_contract_and_default_camera_interval(client: TestClient) -> None:
    latest = client.get("/api/sensors/latest").json()
    assert latest["timestamp"].endswith("Z")
    assert client.app.state.settings.camera_auto_capture_seconds == 900
    assert load_settings(
        database_url="sqlite://", camera_scheduler_enabled=False
    ).camera_auto_capture_seconds == 900
