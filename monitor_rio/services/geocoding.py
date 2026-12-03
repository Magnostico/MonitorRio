"""Serviço de geocodificação (bairros locais + Nominatim OpenStreetMap no Rio)."""

from __future__ import annotations

import unicodedata
from typing import Any

import requests

from monitor_rio.config import HTTP_HEADERS, RIO_NOMINATIM_VIEWBOX
from monitor_rio.data.rio_locations import INDICE_BAIRROS


def _normalizar(txt: str) -> str:
    return (
        unicodedata.normalize("NFD", txt or "")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
        .strip()
    )


def buscar_locais_rio(termo: str, limit: int = 6) -> list[dict[str, Any]]:
    """Busca rápida nos bairros/pontos conhecidos do Rio + fallback via Nominatim."""
    q = (termo or "").strip()
    if not q:
        return []

    q_norm = _normalizar(q)
    resultados: list[dict[str, Any]] = []

    # 1. Correspondências exatas / prefixos / parciais no índice local
    exatos = []
    parciais = []
    for nome, lat, lon in INDICE_BAIRROS:
        n_norm = _normalizar(nome)
        if n_norm == q_norm or n_norm.startswith(q_norm):
            exatos.append({"nome": nome, "detalhe": "Rio de Janeiro, RJ", "lat": lat, "lon": lon, "origem": "local"})
        elif q_norm in n_norm:
            parciais.append({"nome": nome, "detalhe": "Rio de Janeiro, RJ", "lat": lat, "lon": lon, "origem": "local"})

    resultados.extend(exatos + parciais)
    if len(resultados) >= limit:
        return resultados[:limit]

    # 2. Fallback remoto via Nominatim para ruas, avenidas, shoppings e endereços
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": f"{q}, Rio de Janeiro, RJ, Brasil",
                "format": "jsonv2",
                "limit": max(1, limit - len(resultados)),
                "accept-language": "pt-BR",
                "viewbox": RIO_NOMINATIM_VIEWBOX,
                "bounded": 1,
            },
            headers=HTTP_HEADERS,
            timeout=8,
        )
        if r.status_code == 200:
            for item in r.json():
                partes = [p.strip() for p in (item.get("display_name") or q).split(",")]
                nome = partes[0] if partes else q
                detalhe = ", ".join(partes[1:3]) if len(partes) > 1 else "Rio de Janeiro, RJ"
                resultados.append(
                    {
                        "nome": nome,
                        "detalhe": detalhe,
                        "lat": round(float(item["lat"]), 6),
                        "lon": round(float(item["lon"]), 6),
                        "origem": "nominatim",
                    }
                )
    except Exception:
        pass

    return resultados[:limit]


def geocodificar_reverso(lat: float, lon: float) -> tuple[str, str]:
    """Retorna (nome_da_via, bairro) para uma coordenada no Rio."""
    via = "Via não identificada"
    bairro = "Rio de Janeiro"
    try:
        geo = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "jsonv2", "accept-language": "pt-BR"},
            headers=HTTP_HEADERS,
            timeout=6,
        )
        if geo.status_code == 200:
            addr = geo.json().get("address") or {}
            via = (
                addr.get("road")
                or addr.get("pedestrian")
                or addr.get("highway")
                or addr.get("suburb")
                or via
            )
            bairro = (
                addr.get("suburb")
                or addr.get("neighbourhood")
                or addr.get("city_district")
                or bairro
            )
    except Exception:
        pass
    return via, bairro
