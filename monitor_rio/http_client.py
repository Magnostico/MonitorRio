"""Infraestrutura HTTP resiliente: connection pooling, retries, cache TTL e circuit breaker."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, TypeVar

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from monitor_rio.config import HTTP_HEADERS

logger = logging.getLogger("monitor_rio.http")
T = TypeVar("T")


def _build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HTTP_HEADERS)
    retry = Retry(
        total=2,
        connect=1,
        read=0,
        status=1,
        backoff_factor=0.3,
        status_forcelist=(502, 503, 504),
        allowed_methods=frozenset({"GET", "HEAD"}),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(
        pool_connections=16,
        pool_maxsize=32,
        max_retries=retry,
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


_SESSION_LOCK = threading.Lock()
_SHARED_SESSION: requests.Session | None = None


def get_http_session() -> requests.Session:
    """Retorna uma sessão HTTP compartilhada com connection pooling."""
    global _SHARED_SESSION
    if _SHARED_SESSION is None:
        with _SESSION_LOCK:
            if _SHARED_SESSION is None:
                _SHARED_SESSION = _build_session()
    return _SHARED_SESSION


def close_http_session() -> None:
    """Fecha o pool de conexões no encerramento da aplicação."""
    global _SHARED_SESSION
    with _SESSION_LOCK:
        if _SHARED_SESSION is not None:
            try:
                _SHARED_SESSION.close()
            finally:
                _SHARED_SESSION = None


class TTLCache:
    """Cache em memória thread-safe com TTL por chave e limite máximo de entradas."""

    def __init__(self, max_size: int = 256) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, tuple[float, Any]] = {}
        self._max_size = max_size

    def get(self, key: str) -> tuple[bool, Any]:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return False, None
            expires_at, value = entry
            if now >= expires_at:
                self._store.pop(key, None)
                return False, None
            return True, value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        expires_at = time.monotonic() + max(0.0, ttl_seconds)
        with self._lock:
            if len(self._store) >= self._max_size and key not in self._store:
                # Remove o item que expira primeiro
                oldest_key = min(self._store.items(), key=lambda kv: kv[1][0])[0]
                self._store.pop(oldest_key, None)
            self._store[key] = (expires_at, value)

    def invalidate(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._store.clear()
            else:
                self._store.pop(key, None)

    def get_or_compute(
        self,
        key: str,
        ttl_seconds: float,
        producer: Callable[[], T],
        force: bool = False,
        should_cache: Callable[[T], bool] | None = None,
    ) -> T:
        if not force:
            hit, value = self.get(key)
            if hit:
                return value
        value = producer()
        if should_cache is None or should_cache(value):
            self.set(key, value, ttl_seconds)
        return value


class CircuitBreaker:
    """Evita martelar endpoints externos instáveis que falham repetidamente."""

    def __init__(
        self,
        name: str,
        failure_threshold: int = 2,
        cooldown_seconds: float = 600.0,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._failures = 0
        self._open_until = 0.0
        self._last_error = ""

    def is_open(self) -> tuple[bool, int, str]:
        now = time.monotonic()
        with self._lock:
            if now < self._open_until:
                remaining = max(1, int(self._open_until - now))
                return True, remaining, self._last_error
            return False, 0, self._last_error

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0
            self._last_error = ""

    def record_failure(self, reason: str) -> None:
        with self._lock:
            self._failures += 1
            self._last_error = reason
            if self._failures >= self.failure_threshold:
                self._open_until = time.monotonic() + self.cooldown_seconds
                logger.warning(
                    "Circuit breaker '%s' aberto por %ss (%s)",
                    self.name,
                    int(self.cooldown_seconds),
                    reason,
                )

    def reset(self) -> None:
        self.record_success()
