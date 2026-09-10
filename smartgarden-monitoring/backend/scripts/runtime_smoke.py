from __future__ import annotations

import json

import httpx


API = "http://127.0.0.1:8000"
WEB = "http://127.0.0.1:3000"


def checked(client: httpx.Client, method: str, path: str, **kwargs):
    response = client.request(method, f"{API}{path}", **kwargs)
    response.raise_for_status()
    return response.json()


def main() -> None:
    with httpx.Client(timeout=15.0) as client:
        health = checked(client, "GET", "/api/health")
        latest = checked(client, "GET", "/api/sensors/latest")
        history = checked(client, "GET", "/api/sensors/history?hours=24")
        camera_before = checked(client, "GET", "/api/camera/history")
        captured = checked(client, "POST", "/api/camera/capture")
        camera_after = checked(client, "GET", "/api/camera/history")
        prediction = checked(client, "GET", "/api/predictions/latest")
        devices = checked(client, "GET", "/api/devices")
        checked(
            client,
            "POST",
            "/api/devices/manual-mode",
            json={"enabled": True, "confirmed": True},
        )
        command = checked(
            client,
            "POST",
            "/api/devices/ventilation-fan/command",
            json={"command": "ON"},
        )
        checked(
            client,
            "POST",
            "/api/devices/manual-mode",
            json={"enabled": False, "confirmed": True},
        )
        web = client.get(WEB)
        web.raise_for_status()

    result = {
        "status": "PASS",
        "health": health["status"],
        "sensor_id": latest["id"],
        "history_24h_count": history["count"],
        "camera_count_before": camera_before["count"],
        "camera_count_after": camera_after["count"],
        "capture_type": captured["capture_type"],
        "prediction_horizons": [
            key for key in ("horizon_1h", "horizon_3h") if key in prediction
        ],
        "device_count": len(devices["devices"]),
        "command_status": command["status"],
        "manual_mode_restored_to_off": True,
        "frontend_status": web.status_code,
    }
    if result["history_24h_count"] != 24:
        raise RuntimeError("24-hour sensor history count is not 24")
    if result["camera_count_after"] != result["camera_count_before"] + 1:
        raise RuntimeError("Camera capture did not create exactly one record")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
