from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

AI_ROOT = Path(__file__).resolve().parents[2]


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class Settings:
    data_dir: Path = AI_ROOT / "data" / "phase3"
    model_dir: Path = AI_ROOT / "models" / "phase2-study-20261107"
    origins: tuple[str, ...] = ("http://127.0.0.1:4300", "http://127.0.0.1:3000", "http://127.0.0.1:4173")
    tick_seconds: float = 2.0
    stale_seconds: float = 15.0
    seed_defaults: bool = True
    background_clock: bool = True
    environment: str = "local"
    database_url: str | None = field(default=None, repr=False)
    database_schema: str = "houanxin_staging"
    public_origin: str | None = None
    static_dir: Path | None = None
    credentials: dict[str, str] | None = field(default=None, repr=False)
    model_names: tuple[str, ...] = ("lightgbm", "random_forest")
    model_threads: int | None = None
    management_enabled: bool | None = None
    max_sessions: int = 100
    max_running: int = 100
    max_predictions: int = 1000000

    def __post_init__(self):
        if self.management_enabled is None:
            object.__setattr__(self, "management_enabled", self.environment == "local")
        if self.environment not in {"local", "staging"}:
            raise ValueError("Only local and synthetic staging environments are supported")
        if self.environment == "staging":
            from urllib.parse import urlsplit, parse_qs
            origin = urlsplit(self.public_origin or "")
            if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
                    or origin.path or origin.query or origin.fragment or origin.port not in {None, 443}):
                raise ValueError("Staging requires an exact HTTPS origin without path or credentials")
            if self.origins != (self.public_origin,):
                raise ValueError("Staging must use one same-origin frontend")
            url = urlsplit(self.database_url or "")
            if url.scheme not in {"postgres", "postgresql"} or not url.hostname or "-pooler" in url.hostname:
                raise ValueError("Staging requires a direct PostgreSQL connection")
            if parse_qs(url.query).get("sslmode") != ["verify-full"]:
                raise ValueError("Staging PostgreSQL requires sslmode=verify-full")
            if not self.credentials or set(self.credentials) != {"hospital", "simulation"}:
                raise ValueError("Both staging role credentials are required")
            if any(len(v) < 48 for v in self.credentials.values()) or len(set(self.credentials.values())) != 2:
                raise ValueError("Use distinct randomly generated role secrets of at least 48 characters")
            if self.static_dir is None or not (self.static_dir / "index.html").is_file():
                raise ValueError("Staging frontend build is missing")
            if self.database_schema != "houanxin_staging":
                raise ValueError("Staging may only use the dedicated houanxin_staging schema")
        if not self.model_names or set(self.model_names) - {"lightgbm", "random_forest"}:
            raise ValueError("Unsupported model selection")


class DomainError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
