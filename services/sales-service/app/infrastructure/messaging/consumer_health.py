import time
from pathlib import Path


class ConsumerHealthProbe:
    def __init__(self, path: str, *, max_age_seconds: float) -> None:
        self.path = Path(path)
        self.max_age_seconds = max_age_seconds

    def mark_ready(self) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(str(time.time()), encoding="utf-8")
        temporary.replace(self.path)

    def mark_not_ready(self) -> None:
        self.path.unlink(missing_ok=True)
        self.path.with_suffix(self.path.suffix + ".tmp").unlink(missing_ok=True)

    def is_ready(self) -> bool:
        try:
            heartbeat = float(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError, OSError):
            return False
        age = time.time() - heartbeat
        return -5.0 <= age <= self.max_age_seconds
