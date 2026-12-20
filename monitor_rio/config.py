"""Carregamento centralizado de configurações e persistência segura do .env."""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

FUSO_BR = timezone(timedelta(hours=-3))
USER_AGENT = "MonitorTransitoRio/9.1 (Painel Urbano Local)"
HTTP_HEADERS = {"User-Agent": USER_AGENT}

# Bounding box geográfico da cidade do Rio de Janeiro
RIO_BBOX = {
    "min_lat": -23.25,
    "max_lat": -22.65,
    "min_lon": -43.90,
    "max_lon": -42.95,
}
RIO_TOMTOM_BBOX = "-43.80,-23.09,-43.09,-22.74"
RIO_NOMINATIM_VIEWBOX = "-43.80,-22.74,-43.09,-23.09"

_ENV_LOCK = threading.Lock()


def setup_logging(level: str | None = None) -> None:
    log_level_name = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    log_level = getattr(logging, log_level_name, logging.INFO)
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=log_level,
            format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%H:%M:%S",
        )
    # Evita que urllib3 registre URLs com query strings (ex.: ?key=...) em avisos de retry
    logging.getLogger("urllib3.connectionpool").setLevel(logging.ERROR)


def _load_dotenv_file(path: Path) -> None:
    """Carrega .env sem exigir python-dotenv instalado."""
    if not path.exists():
        return
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


_load_dotenv_file(ENV_FILE)


def _parse_int(value: str | None, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value) if value is not None else default
    except ValueError:
        parsed = default
    return max(minimum, min(maximum, parsed))


@dataclass
class Settings:
    tomtom_api_key: str
    refresh_interval_seconds: int
    host: str
    port: int

    def public_dict(self) -> dict:
        return {
            "refresh_interval_seconds": self.refresh_interval_seconds,
            "has_tomtom_key": bool(self.tomtom_api_key),
            "tomtom_key_masked": (
                f"{self.tomtom_api_key[:4]}…{self.tomtom_api_key[-4:]}"
                if len(self.tomtom_api_key) >= 10
                else ("Configurada" if self.tomtom_api_key else "")
            ),
        }


def load_settings() -> Settings:
    return Settings(
        tomtom_api_key=os.getenv("TOMTOM_API_KEY", "").strip(),
        refresh_interval_seconds=_parse_int(
            os.getenv("REFRESH_INTERVAL_SECONDS"), default=45, minimum=20, maximum=120
        ),
        host=os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=_parse_int(os.getenv("PORT"), default=8000, minimum=1024, maximum=65535),
    )


def persist_settings_to_env(cfg: Settings, path: Path = ENV_FILE) -> None:
    """Atualiza .env de forma segura preservando comentários e variáveis extras."""
    updates = {
        "TOMTOM_API_KEY": cfg.tomtom_api_key,
        "REFRESH_INTERVAL_SECONDS": str(cfg.refresh_interval_seconds),
        "HOST": cfg.host,
        "PORT": str(cfg.port),
    }

    with _ENV_LOCK:
        existing_lines: list[str] = []
        if path.exists():
            existing_lines = path.read_text(encoding="utf-8").splitlines()

        seen: set[str] = set()
        new_lines: list[str] = []
        for raw_line in existing_lines:
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                new_lines.append(raw_line)
                continue
            key, _, _ = stripped.partition("=")
            key = key.strip()
            if key in updates:
                new_lines.append(f"{key}={updates[key]}")
                seen.add(key)
            else:
                new_lines.append(raw_line)

        for key, val in updates.items():
            if key not in seen:
                new_lines.append(f"{key}={val}")

        tmp_path = path.with_suffix(".env.tmp")
        tmp_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        tmp_path.replace(path)


settings = load_settings()
