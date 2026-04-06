"""Redis-backed session management for WhatsApp conversations."""

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field

import redis

from src.config import settings

SESSION_TTL = 1800  # 30 minutes
SESSION_PREFIX = "session:"

_redis_client = None


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


def _phone_key(phone: str) -> str:
    """Hash phone number for Redis key (privacy)."""
    h = hashlib.sha256(phone.encode()).hexdigest()[:16]
    return f"{SESSION_PREFIX}{h}"


@dataclass
class Session:
    phone: str
    state: str = "IDLE"
    uf: str | None = None
    city: str | None = None
    last_entity_type: str | None = None
    last_entity_name: str | None = None
    last_entity_id: int | None = None
    last_action: str | None = None
    last_params: dict | None = None
    result_offset: int = 0
    result_total: int = 0
    updated_at: float = field(default_factory=time.time)

    @property
    def is_new_user(self) -> bool:
        return self.uf is None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, data: str) -> "Session":
        return cls(**json.loads(data))


def get_or_create(r: redis.Redis, phone: str) -> Session:
    """Load session from Redis or create a new one."""
    key = _phone_key(phone)
    data = r.get(key)
    if data:
        session = Session.from_json(data)
        session.phone = phone
        return session
    return Session(phone=phone)


def save(r: redis.Redis, session: Session) -> None:
    """Persist session to Redis with TTL."""
    session.updated_at = time.time()
    key = _phone_key(session.phone)
    r.setex(key, SESSION_TTL, session.to_json())
