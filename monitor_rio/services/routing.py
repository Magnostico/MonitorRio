"""Serviço de cálculo de rotas com trânsito ao vivo e integração completa Waze.

Calcula até 3 rotas alternativas usando TomTom Routing API v1 (com tráfego em tempo
real, atrasos por trecho e instruções curva a curva em PT-BR) com fallback automático
para OSRM, cruza a rota com incidentes ativos e câmeras COR ao longo do trajeto, e
gera links oficiais Waze (Live Map Directions, Deep Link de navegação no app e
iframe focado no trajeto).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

import requests

from monitor_rio.config import FUSO_BR, HTTP_HEADERS
from monitor_rio.data.rio_locations import dist_metros
from monitor_rio.services.cameras import cameras_no_trajeto
from monitor_rio.services.traffic import get_incidentes_cache


def _estimar_zoom_rota(o_lat: float, o_lon: float, d_lat: float, d_lon: float) -> int:
    dist_km = dist_metros(o_lat, o_lon, d_lat, d_lon) / 1000.0
    if dist_km <= 2:
        return 15
    if dist_km <= 6:
        return 14
    if dist_km <= 14:
        return 13
    if dist_km <= 30:
        return 12
    return 11


def gerar_links_navegacao(
    o_lat: float,
    o_lon: float,
    d_lat: float,
    d_lon: float,
    avoid_tolls: bool = False,
) -> dict[str, str]:
    """Gera URLs oficiais do Waze (Directions, App Deep Link, Live Map) e Google Maps."""
    from_ll = quote(f"ll.{o_lat:.6f},{o_lon:.6f}", safe=".")
    to_ll = quote(f"ll.{d_lat:.6f},{d_lon:.6f}", safe=".")
    mid_lat = (o_lat + d_lat) / 2.0
    mid_lon = (o_lon + d_lon) / 2.0
    zoom_mid = _estimar_zoom_rota(o_lat, o_lon, d_lat, d_lon)

    waze_app = f"https://www.waze.com/ul?ll={d_lat:.6f},{d_lon:.6f}&navigate=yes"
    if avoid_tolls:
        waze_app += "&avoid_tolls=true"

    return {
        "waze_directions_url": (
            f"https://www.waze.com/pt-BR/live-map/directions"
            f"?from={from_ll}&to={to_ll}&navigate=yes"
        ),
        "waze_app_url": waze_app,
        "waze_embed_mid_url": (
            f"https://embed.waze.com/pt-BR/iframe"
            f"?zoom={zoom_mid}&lat={mid_lat:.5f}&lon={mid_lon:.5f}&pin=1&ct=livemap"
        ),
        "waze_embed_origin_url": (
            f"https://embed.waze.com/pt-BR/iframe"
            f"?zoom=15&lat={o_lat:.5f}&lon={o_lon:.5f}&pin=1&ct=livemap"
        ),
        "waze_embed_dest_url": (
            f"https://embed.waze.com/pt-BR/iframe"
            f"?zoom=15&lat={d_lat:.5f}&lon={d_lon:.5f}&pin=1&ct=livemap"
        ),
        "google_maps_url": (
            f"https://www.google.com/maps/dir/?api=1"
            f"&origin={o_lat:.6f},{o_lon:.6f}&destination={d_lat:.6f},{d_lon:.6f}"
            f"&travelmode=driving"
            + ("&avoid=tolls" if avoid_tolls else "")
        ),
    }


def _incidentes_no_trajeto(
    coords: list[list[float]], max_metros: float = 240.0
) -> list[dict[str, Any]]:
    if not coords:
        return []
    incidentes = get_incidentes_cache()
    if not incidentes:
        return []

    # Amostra pontos a cada ~250m
    amostra = [coords[0]]
    ultimo = coords[0]
    for pt in coords[1:]:
        if dist_metros(ultimo[0], ultimo[1], pt[0], pt[1]) >= 250.0:
            amostra.append(pt)
            ultimo = pt
    amostra.append(coords[-1])

    encontrados = []
    for inc in incidentes:
        for plat, plon in amostra:
            if abs(inc["lat"] - plat) > 0.004 or abs(inc["lon"] - plon) > 0.004:
                continue
            d = dist_metros(inc["lat"], inc["lon"], plat, plon)
            if d <= max_metros:
                encontrados.append(
                    {
                        "tipo": inc["tipo"],
                        "emoji": inc["emoji"],
                        "cor": inc["cor"],
                        "trecho": inc["trecho"],
                        "desc": inc["desc"],
                        "atraso_min": inc["atraso_min"],
                        "lat": inc["lat"],
                        "lon": inc["lon"],
                        "dist_rota_m": round(d),
                    }
                )
                break
    return encontrados[:15]


def _extrair_trechos_transito(
    route_raw: dict[str, Any], coords: list[list[float]]
) -> list[dict[str, Any]]:
    """Extrai segmentos com lentidão/congestionamento reportados pelo TomTom."""
    trechos = []
    for sec in route_raw.get("sections") or []:
        if sec.get("sectionType") != "TRAFFIC":
            continue
        start = int(sec.get("startPointIndex") or 0)
        end = int(sec.get("endPointIndex") or 0)
        if end <= start or end >= len(coords):
            continue
        mag = int(sec.get("magnitudeOfDelay") or 0)
        cor = "#f59e0b" if mag <= 1 else ("#ef4444" if mag == 2 else "#991b1b")
        trechos.append(
            {
                "cor": cor,
                "atraso_min": max(1, round(int(sec.get("delayInSeconds") or 0) / 60)),
                "coords": coords[start : end + 1],
            }
        )
    return trechos


def _rota_tomtom(
    o_lat: float,
    o_lon: float,
    d_lat: float,
    d_lon: float,
    api_key: str,
    avoid_tolls: bool,
    route_type: str,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "key": api_key,
        "traffic": "true",
        "travelMode": "car",
        "routeType": route_type if route_type in {"fastest", "shortest", "eco"} else "fastest",
        "maxAlternatives": 2,
        "language": "pt-BR",
        "instructionsType": "text",
        "sectionType": "traffic",
        "departAt": "now",
    }
    if avoid_tolls:
        params["avoid"] = "tollRoads"

    url = f"https://api.tomtom.com/routing/1/calculateRoute/{o_lat},{o_lon}:{d_lat},{d_lon}/json"
    r = requests.get(url, params=params, timeout=14)
    if r.status_code != 200:
        raise RuntimeError(f"TomTom Routing HTTP {r.status_code}")

    agora = datetime.now(FUSO_BR)
    rotas: list[dict[str, Any]] = []
    for idx, rt in enumerate(r.json().get("routes") or []):
        summary = rt.get("summary") or {}
        legs = rt.get("legs") or []
        coords: list[list[float]] = []
        for leg in legs:
            for pt in leg.get("points") or []:
                coords.append([round(float(pt["latitude"]), 6), round(float(pt["longitude"]), 6)])

        dist_m = int(summary.get("lengthInMeters") or 0)
        tempo_s = int(summary.get("travelTimeInSeconds") or 0)
        atraso_s = int(summary.get("trafficDelayInSeconds") or 0)
        chegada = (agora + timedelta(seconds=tempo_s)).strftime("%H:%M")

        instrucoes = []
        for inst in (rt.get("guidance") or {}).get("instructions") or []:
            msg = (inst.get("message") or "").strip()
            if not msg:
                continue
            pt = inst.get("point") or {}
            instrucoes.append(
                {
                    "texto": msg,
                    "rua": (inst.get("street") or "").strip(),
                    "dist_acum_m": int(inst.get("routeOffsetInMeters") or 0),
                    "lat": pt.get("latitude"),
                    "lon": pt.get("longitude"),
                }
            )

        rotas.append(
            {
                "indice": idx,
                "rotulo": "Rota recomendada" if idx == 0 else f"Alternativa {idx}",
                "fonte": "TomTom Trânsito Ao Vivo",
                "distancia_km": round(dist_m / 1000.0, 1),
                "tempo_min": max(1, math.ceil(tempo_s / 60.0)),
                "atraso_min": round(atraso_s / 60.0),
                "chegada_estimada": chegada,
                "coords": coords,
                "trechos_transito": _extrair_trechos_transito(rt, coords),
                "instrucoes": instrucoes[:60],
                "incidentes_rota": _incidentes_no_trajeto(coords),
                "cameras_rota": cameras_no_trajeto(coords, max_metros=180.0, max_itens=12),
            }
        )
    return rotas


def _rota_osrm_fallback(
    o_lat: float, o_lon: float, d_lat: float, d_lon: float
) -> list[dict[str, Any]]:
    url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{o_lon},{o_lat};{d_lon},{d_lat}"
    )
    r = requests.get(
        url,
        params={"overview": "full", "geometries": "geojson", "alternatives": "true"},
        headers=HTTP_HEADERS,
        timeout=12,
    )
    if r.status_code != 200:
        raise RuntimeError(f"OSRM HTTP {r.status_code}")

    agora = datetime.now(FUSO_BR)
    rotas: list[dict[str, Any]] = []
    for idx, rt in enumerate((r.json().get("routes") or [])[:3]):
        geom = (rt.get("geometry") or {}).get("coordinates") or []
        coords = [[round(float(c[1]), 6), round(float(c[0]), 6)] for c in geom if len(c) >= 2]
        dist_m = float(rt.get("distance") or 0.0)
        tempo_s = float(rt.get("duration") or 0.0)
        chegada = (agora + timedelta(seconds=tempo_s)).strftime("%H:%M")

        rotas.append(
            {
                "indice": idx,
                "rotulo": "Rota principal (OSRM)" if idx == 0 else f"Alternativa {idx} (OSRM)",
                "fonte": "OSRM (sem tráfego em tempo real)",
                "distancia_km": round(dist_m / 1000.0, 1),
                "tempo_min": max(1, math.ceil(tempo_s / 60.0)),
                "atraso_min": 0,
                "chegada_estimada": chegada,
                "coords": coords,
                "trechos_transito": [],
                "instrucoes": [],
                "incidentes_rota": _incidentes_no_trajeto(coords),
                "cameras_rota": cameras_no_trajeto(coords, max_metros=180.0, max_itens=12),
            }
        )
    return rotas


def calcular_rota(
    o_lat: float,
    o_lon: float,
    d_lat: float,
    d_lon: float,
    api_key: str,
    avoid_tolls: bool = False,
    route_type: str = "fastest",
) -> dict[str, Any]:
    """Calcula rotas com trânsito em tempo real e links completos do Waze."""
    links = gerar_links_navegacao(o_lat, o_lon, d_lat, d_lon, avoid_tolls=avoid_tolls)
    rotas: list[dict[str, Any]] = []
    aviso = ""

    chave = (api_key or "").strip()
    if chave:
        try:
            rotas = _rota_tomtom(o_lat, o_lon, d_lat, d_lon, chave, avoid_tolls, route_type)
        except Exception as e:
            aviso = f"TomTom indisponível ({e}); usando OSRM."

    if not rotas:
        try:
            rotas = _rota_osrm_fallback(o_lat, o_lon, d_lat, d_lon)
        except Exception as e:
            return {
                "ok": False,
                "erro": f"Não foi possível traçar a rota ({e}). Você ainda pode abrir direto no Waze.",
                "links": links,
                "rotas": [],
            }

    return {
        "ok": True,
        "aviso": aviso,
        "origem": {"lat": round(o_lat, 6), "lon": round(o_lon, 6)},
        "destino": {"lat": round(d_lat, 6), "lon": round(d_lon, 6)},
        "links": links,
        "rotas": rotas,
        "calculado_em": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
    }
