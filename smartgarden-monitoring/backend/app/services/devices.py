from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DeviceCommand, DeviceState, SystemSetting


MANUAL_MODE_KEY = "manual_control_enabled"


class DeviceCommandService:
    """Persists commands behind a replaceable transport boundary."""

    @staticmethod
    def manual_mode_enabled(session: Session) -> bool:
        setting = session.get(SystemSetting, MANUAL_MODE_KEY)
        return setting is not None and setting.value == "true"

    def set_manual_mode(
        self, session: Session, *, enabled: bool, confirmed: bool
    ) -> datetime:
        if not confirmed:
            raise PermissionError("Cần xác nhận thay đổi chế độ điều khiển")
        now = datetime.now(timezone.utc)
        setting = session.get(SystemSetting, MANUAL_MODE_KEY)
        if setting is None:
            setting = SystemSetting(key=MANUAL_MODE_KEY, value="false")
            session.add(setting)
        setting.value = "true" if enabled else "false"
        setting.updated_at = now
        if not enabled:
            for device in session.scalars(select(DeviceState)):
                device.is_on = False
                device.updated_at = now
        session.commit()
        return now

    def command(
        self, session: Session, *, device_id: str, command: str
    ) -> tuple[DeviceCommand, DeviceState]:
        if not self.manual_mode_enabled(session):
            raise PermissionError("Chế độ điều khiển thủ công đang tắt")
        device = session.scalar(
            select(DeviceState).where(DeviceState.device_id == device_id)
        )
        if device is None:
            raise LookupError("Không tìm thấy thiết bị")
        now = datetime.now(timezone.utc)
        device.is_on = command == "ON"
        device.updated_at = now
        record = DeviceCommand(
            device_id=device_id,
            command=command,
            requested_at=now,
            status="ACCEPTED",
        )
        session.add(record)
        session.commit()
        session.refresh(record)
        session.refresh(device)
        return record, device

