from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .config import Settings, load_settings
from .database import Database
from .models import CameraSnapshot, DeviceState, SensorReading, SystemNode
from .repositories.monitoring import (
    camera_history,
    latest_camera,
    latest_sensor,
    sensor_history,
)
from .schemas import (
    CameraHistoryOut,
    CameraSnapshotOut,
    DeviceCommandIn,
    DeviceCommandOut,
    DeviceListOut,
    HealthOut,
    ManualModeIn,
    ManualModeOut,
    PredictionOut,
    SensorHistoryOut,
    SensorReadingCreate,
    SensorReadingOut,
    SystemStatusOut,
)
from .seed import seed_database
from .services.camera import CameraStorageService
from .services.devices import DeviceCommandService
from .services.prediction import PredictionService


async def _camera_scheduler(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    while True:
        try:
            with app.state.database.session_factory() as session:
                latest = session.scalar(
                    select(CameraSnapshot)
                    .where(CameraSnapshot.capture_type == "AUTO")
                    .order_by(CameraSnapshot.captured_at.desc())
                    .limit(1)
                )
                now = datetime.now(timezone.utc)
                captured_at = latest.captured_at if latest else None
                if captured_at is not None and captured_at.tzinfo is None:
                    captured_at = captured_at.replace(tzinfo=timezone.utc)
                if captured_at is None or (
                    now - captured_at
                ).total_seconds() >= settings.camera_auto_capture_seconds:
                    app.state.camera.capture(session, capture_type="AUTO")
        except Exception as error:  # pragma: no cover - server log boundary
            print(f"Camera scheduler warning: {error}", flush=True)
        await asyncio.sleep(min(60, settings.camera_auto_capture_seconds))


def create_app(
    *,
    database_url: str | None = None,
    storage_root: Path | None = None,
    enable_scheduler: bool | None = None,
    auto_seed: bool | None = None,
) -> FastAPI:
    settings = load_settings(
        database_url=database_url,
        storage_root=storage_root,
        camera_scheduler_enabled=enable_scheduler,
        auto_seed=auto_seed,
    )
    database = Database(settings.database_url)
    camera = CameraStorageService(settings.storage_root)
    prediction = PredictionService()
    devices = DeviceCommandService()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        database.create_all()
        if settings.auto_seed:
            seed_database(database.session_factory, camera)
        scheduler_task = None
        if settings.camera_scheduler_enabled:
            scheduler_task = asyncio.create_task(_camera_scheduler(application))
        yield
        if scheduler_task is not None:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass

    application = FastAPI(
        title="SmartGarden Monitoring API",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.database = database
    application.state.camera = camera
    application.state.prediction = prediction
    application.state.devices = devices
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.mount(
        "/media/camera",
        StaticFiles(directory=settings.storage_root),
        name="camera-media",
    )

    def get_session() -> Session:
        yield from database.session_dependency()

    @application.get("/api/health", response_model=HealthOut)
    def health(session: Session = Depends(get_session)) -> HealthOut:
        session.execute(text("SELECT 1"))
        return HealthOut(
            status="ok",
            application="SmartGarden Monitoring",
            database="connected",
            timestamp=datetime.now(timezone.utc),
        )

    @application.get("/api/sensors/latest", response_model=SensorReadingOut)
    def sensors_latest(session: Session = Depends(get_session)) -> SensorReading:
        reading = latest_sensor(session)
        if reading is None:
            raise HTTPException(status_code=404, detail="Chưa có dữ liệu cảm biến")
        return reading

    @application.get("/api/sensors/history", response_model=SensorHistoryOut)
    def sensors_history(
        hours: int = Query(default=24, ge=1, le=168),
        session: Session = Depends(get_session),
    ) -> SensorHistoryOut:
        latest = latest_sensor(session)
        if latest is None:
            return SensorHistoryOut(hours=hours, count=0, readings=[])
        rows = sensor_history(session, since=latest.timestamp - timedelta(hours=hours - 1))
        return SensorHistoryOut(hours=hours, count=len(rows), readings=rows)

    @application.post(
        "/api/sensors", response_model=SensorReadingOut, status_code=201
    )
    def sensors_create(
        payload: SensorReadingCreate, session: Session = Depends(get_session)
    ) -> SensorReading:
        values = payload.model_dump(exclude={"timestamp"})
        reading = SensorReading(
            timestamp=payload.timestamp or datetime.now(timezone.utc), **values
        )
        session.add(reading)
        session.commit()
        session.refresh(reading)
        return reading

    @application.get("/api/camera/latest", response_model=CameraSnapshotOut)
    def camera_latest(session: Session = Depends(get_session)) -> CameraSnapshotOut:
        snapshot = latest_camera(session)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Chưa có ảnh camera")
        return camera.to_schema(snapshot)

    @application.get("/api/camera/history", response_model=CameraHistoryOut)
    def camera_list(
        captured_date: date | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
        session: Session = Depends(get_session),
    ) -> CameraHistoryOut:
        rows = camera_history(session, day=captured_date, limit=limit)
        return CameraHistoryOut(
            date_filter=captured_date,
            count=len(rows),
            snapshots=[camera.to_schema(row) for row in rows],
        )

    @application.post(
        "/api/camera/capture", response_model=CameraSnapshotOut, status_code=201
    )
    def camera_capture(session: Session = Depends(get_session)) -> CameraSnapshotOut:
        try:
            return camera.to_schema(camera.capture(session, capture_type="MANUAL"))
        except FileNotFoundError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.post(
        "/api/camera/upload", response_model=CameraSnapshotOut, status_code=201
    )
    async def camera_upload(
        image: UploadFile = File(...),
        camera_id: str = Form(default="camera-greenhouse-01"),
        session: Session = Depends(get_session),
    ) -> CameraSnapshotOut:
        try:
            snapshot = await camera.upload(session, image, camera_id=camera_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return camera.to_schema(snapshot)

    @application.get("/api/predictions/latest", response_model=PredictionOut)
    def predictions_latest(session: Session = Depends(get_session)) -> PredictionOut:
        try:
            return prediction.latest(session)
        except ValueError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/devices", response_model=DeviceListOut)
    def device_list(session: Session = Depends(get_session)) -> DeviceListOut:
        rows = list(session.scalars(select(DeviceState).order_by(DeviceState.id)))
        return DeviceListOut(
            manual_control_enabled=devices.manual_mode_enabled(session), devices=rows
        )

    @application.post("/api/devices/manual-mode", response_model=ManualModeOut)
    def device_manual_mode(
        payload: ManualModeIn, session: Session = Depends(get_session)
    ) -> ManualModeOut:
        try:
            updated_at = devices.set_manual_mode(
                session, enabled=payload.enabled, confirmed=payload.confirmed
            )
        except PermissionError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return ManualModeOut(
            manual_control_enabled=payload.enabled, updated_at=updated_at
        )

    @application.post(
        "/api/devices/{device_id}/command", response_model=DeviceCommandOut
    )
    def device_command(
        device_id: str,
        payload: DeviceCommandIn,
        session: Session = Depends(get_session),
    ) -> DeviceCommandOut:
        try:
            command, device = devices.command(
                session, device_id=device_id, command=payload.command
            )
        except PermissionError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return DeviceCommandOut(
            id=command.id,
            device_id=command.device_id,
            command=command.command,
            status=command.status,
            requested_at=command.requested_at,
            device=device,
        )

    @application.get("/api/system/status", response_model=SystemStatusOut)
    def system_status(session: Session = Depends(get_session)) -> SystemStatusOut:
        rows = list(session.scalars(select(SystemNode).order_by(SystemNode.id)))
        statuses = {row.status for row in rows}
        status = "ACTIVE" if statuses == {"ACTIVE"} else "DEGRADED" if rows else "WAITING"
        return SystemStatusOut(
            status=status,
            updated_at=datetime.now(timezone.utc),
            nodes=rows,
        )

    return application


app = create_app()

