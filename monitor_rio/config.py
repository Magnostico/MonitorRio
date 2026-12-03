"""Carregamento centralizado de configurações a partir de variáveis de ambiente (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "data_cache"
ENV_FILE = BASE_DIR / ".env"

FUSO_BR = timezone(timedelta(hours=-3))
USER_AGENT = "MonitorTransitoRio/8.0 (Painel Urbano Local)"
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


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "sim", "on"}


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
    show_cameras_on_start: bool
    host: str
    port: int

    def public_dict(self) -> dict:
        return {
            "refresh_interval_seconds": self.refresh_interval_seconds,
            "show_cameras_on_start": self.show_cameras_on_start,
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
        show_cameras_on_start=_parse_bool(os.getenv("SHOW_CAMERAS_ON_START"), default=True),
        host=os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=_parse_int(os.getenv("PORT"), default=8000, minimum=1024, maximum=65535),
    )


settings = load_settings()
