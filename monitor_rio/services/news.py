"""Serviço de notícias em tempo real do G1 Rio de Janeiro via RSS com cache TTL."""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from monitor_rio.config import FUSO_BR
from monitor_rio.http_client import TTLCache, get_http_session

_CACHE = TTLCache(max_size=4)


def consultar_noticias_rio(
    limit: int = 12, force: bool = False
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    def _fetch() -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.perf_counter()
        try:
            r = get_http_session().get(
                "https://g1.globo.com/rss/g1/rj/rio-de-janeiro/",
                timeout=10,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code != 200:
                return [], {
                    "servico": "Notícias G1 Rio",
                    "nivel": "aviso",
                    "status": f"HTTP {r.status_code}",
                    "ms": ms,
                    "itens": 0,
                }

            root = ET.fromstring(r.content)
            hoje_br = datetime.now(FUSO_BR).date()
            noticias: list[dict[str, Any]] = []
            for item in root.findall(".//item")[:limit]:
                titulo = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub_raw = (item.findtext("pubDate") or "").strip()
                if not titulo or not link:
                    continue
                data_ptbr = "Agora"
                try:
                    dt = parsedate_to_datetime(pub_raw)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    dt_br = dt.astimezone(FUSO_BR)
                    data_ptbr = (
                        dt_br.strftime("Hoje às %H:%M")
                        if dt_br.date() == hoje_br
                        else dt_br.strftime("%d/%m às %H:%M")
                    )
                except Exception:
                    pass
                noticias.append({"titulo": titulo, "link": link, "data": data_ptbr})

            return noticias, {
                "servico": "Notícias G1 Rio",
                "nivel": "ok",
                "status": "Online",
                "ms": ms,
                "itens": len(noticias),
            }
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            return [], {
                "servico": "Notícias G1 Rio",
                "nivel": "erro",
                "status": type(exc).__name__,
                "ms": ms,
                "itens": 0,
            }

    return _CACHE.get_or_compute(
        key=f"g1:{limit}",
        ttl_seconds=120.0,
        producer=_fetch,
        force=force,
        should_cache=lambda res: res[1]["nivel"] == "ok",
    )
