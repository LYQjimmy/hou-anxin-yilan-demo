"""Explicit role authorization; cookie sessions never expose tokens in the bundle."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets

from .config import DomainError, utc_now

COOKIE = "houanxin_local_session"


@dataclass(frozen=True)
class Principal:
    role: str
    actor: str


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Authorization:
    def __init__(self, store, credentials=None):
        self.store = store
        self.external_credentials = credentials is not None
        if credentials is not None:
            self.credentials = dict(credentials)
            self.failed = []
            # Rotate/revoke existing cookies whenever a role secret is changed.
            with store.transaction() as db:
                for role, token in self.credentials.items():
                    db.execute("DELETE FROM auth_sessions WHERE role=? AND actor<>?", (role, self.cookie_actor(role)))
            return
        path = store.directory / "credentials.json"
        if not path.exists():
            with path.open("x", encoding="utf-8") as file:
                json.dump({"hospital": secrets.token_urlsafe(32), "simulation": secrets.token_urlsafe(32)}, file, indent=2)
        self.credentials = json.loads(path.read_text(encoding="utf-8"))
        if set(self.credentials) != {"hospital", "simulation"} or any(len(value) < 24 for value in self.credentials.values()):
            raise RuntimeError("Invalid local credentials file")
        self.failed = []

    @staticmethod
    def actor(role, token):
        # Stable ownership is intentionally retained across role-secret rotation.
        return f"local-{role}"

    def cookie_actor(self, role):
        actor = self.actor(role, self.credentials[role])
        return actor + ":" + digest(self.credentials[role])[:24] if self.external_credentials else actor

    def principal_for_token(self, token):
        for role, expected in self.credentials.items():
            if hmac.compare_digest(digest(token), digest(expected)):
                return Principal(role, self.actor(role, expected))
        raise DomainError("UNAUTHORIZED", "管理授權無效或已過期", 401)

    def login(self, role, token):
        now = datetime.now(timezone.utc)
        self.failed = [t for t in self.failed if (now - t).total_seconds() < 60]
        if len(self.failed) >= 15:
            raise DomainError("LOGIN_RATE_LIMIT", "嘗試次數過多，請稍後再試", 429)
        try:
            principal = self.principal_for_token(token)
            if principal.role != role:
                raise DomainError("UNAUTHORIZED", "管理授權無效或角色不符", 401)
        except DomainError:
            self.failed.append(now)
            raise
        cookie = secrets.token_urlsafe(32)
        with self.store.transaction() as db:
            db.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (utc_now(),))
            db.execute("INSERT INTO auth_sessions VALUES(?,?,?,?)",
                       (digest(cookie), principal.role, self.cookie_actor(principal.role), (now + timedelta(hours=8)).isoformat()))
        return cookie, principal

    def authenticate(self, request, capability):
        authorization = request.headers.get("authorization")
        if authorization is not None:
            if not authorization.startswith("Bearer "):
                raise DomainError("UNAUTHORIZED", "授權格式無效", 401)
            principal = self.principal_for_token(authorization[7:])
        else:
            cookie = request.cookies.get(COOKIE)
            row = self.store.db.execute("SELECT * FROM auth_sessions WHERE token_hash=? AND expires_at>?",
                                        (digest(cookie or ""), utc_now())).fetchone()
            if row is None:
                raise DomainError("UNAUTHORIZED", "請先以本機管理權杖登入", 401)
            if row["role"] not in self.credentials or row["actor"] != self.cookie_actor(row["role"]):
                raise DomainError("UNAUTHORIZED", "管理授權已輪替，請重新登入", 401)
            # Cookie writes also require an explicitly trusted Origin (checked by middleware).
            if request.method not in {"GET", "HEAD"} and not request.headers.get("origin"):
                raise DomainError("ORIGIN_REQUIRED", "管理操作需要可信任的本機來源", 403)
            principal = Principal(row["role"], self.actor(row["role"], self.credentials[row["role"]]))
        if capability == "simulation" and principal.role != "simulation":
            raise DomainError("FORBIDDEN", "此帳號沒有模擬控制權限", 403)
        return principal

    def logout(self, cookie):
        with self.store.transaction() as db:
            db.execute("DELETE FROM auth_sessions WHERE token_hash=?", (digest(cookie or ""),))
