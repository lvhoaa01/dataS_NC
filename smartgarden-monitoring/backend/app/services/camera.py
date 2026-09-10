from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil
import uuid

from fastapi import UploadFile
from sqlalchemy.orm import Session

from ..models import CameraSnapshot
from ..schemas import CameraSnapshotOut


ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class CameraStorageService:
    def __init__(self, storage_root: Path) -> None:
        self.storage_root = storage_root
        self.source_root = storage_root / "source"
        self.snapshot_root = storage_root / "snapshots"
        self.source_image = self.source_root / "default-greenhouse.png"
        self.source_root.mkdir(parents=True, exist_ok=True)
        self.snapshot_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def to_schema(self, snapshot: CameraSnapshot) -> CameraSnapshotOut:
        image_path = snapshot.filepath.replace("\\", "/")
        return CameraSnapshotOut(
            id=snapshot.id,
            filename=snapshot.filename,
            filepath=snapshot.filepath,
            image_url=f"/media/camera/{image_path}",
            captured_at=snapshot.captured_at,
            capture_type=snapshot.capture_type,
            camera_id=snapshot.camera_id,
        )

    def capture(
        self,
        session: Session,
        *,
        capture_type: str = "MANUAL",
        camera_id: str = "camera-greenhouse-01",
        captured_at: datetime | None = None,
    ) -> CameraSnapshot:
        if not self.source_image.is_file():
            raise FileNotFoundError(
                "Camera source image is missing; see backend/storage/camera/source/README.md"
            )
        when = captured_at or self._now()
        filename = (
            f"{camera_id}_{when.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.png"
        )
        destination = self.snapshot_root / filename
        shutil.copy2(self.source_image, destination)
        snapshot = CameraSnapshot(
            filename=filename,
            filepath=f"snapshots/{filename}",
            captured_at=when,
            capture_type=capture_type,
            camera_id=camera_id,
        )
        session.add(snapshot)
        session.commit()
        session.refresh(snapshot)
        return snapshot

    async def upload(
        self,
        session: Session,
        upload: UploadFile,
        *,
        camera_id: str,
    ) -> CameraSnapshot:
        suffix = Path(upload.filename or "").suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise ValueError("Chỉ chấp nhận ảnh JPG, PNG hoặc WebP")
        content = await upload.read(MAX_UPLOAD_BYTES + 1)
        if not content or len(content) > MAX_UPLOAD_BYTES:
            raise ValueError("Ảnh rỗng hoặc vượt quá giới hạn 10 MB")
        when = self._now()
        filename = (
            f"{camera_id}_{when.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}{suffix}"
        )
        destination = self.snapshot_root / filename
        destination.write_bytes(content)
        snapshot = CameraSnapshot(
            filename=filename,
            filepath=f"snapshots/{filename}",
            captured_at=when,
            capture_type="UPLOAD",
            camera_id=camera_id,
        )
        session.add(snapshot)
        session.commit()
        session.refresh(snapshot)
        return snapshot
