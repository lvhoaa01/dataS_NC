from pathlib import Path
import sys


BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import load_settings  # noqa: E402
from app.database import Database  # noqa: E402
from app.seed import seed_database  # noqa: E402
from app.services.camera import CameraStorageService  # noqa: E402


def main() -> None:
    settings = load_settings()
    database = Database(settings.database_url)
    database.create_all()
    result = seed_database(
        database.session_factory, CameraStorageService(settings.storage_root)
    )
    print(f"Đã sẵn sàng: {result['sensor_readings']} bản ghi cảm biến, "
          f"{result['camera_snapshots']} ảnh camera.")


if __name__ == "__main__":
    main()

