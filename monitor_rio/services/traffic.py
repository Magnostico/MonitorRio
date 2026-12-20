"""Serviços de trânsito em tempo real: incidentes TomTom, corredores expressos, fluxo e COR."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from monitor_rio.config import FUSO_BR, RIO_BBOX, RIO_TOMTOM_BBOX
from monitor_rio.data.rio_locations import (
    CATEGORIAS_TOMTOM,
    CORREDORES_EXPRESSOS,
    NORMALIZACAO_PTBR,
    dist_metros,
)
from monitor_rio.http_client import CircuitBreaker, TTLCache, get_http_session
from monitor_rio.services.geocoding import geocodificar_reverso

logger = logging.getLogger("monitor_rio.traffic")

_LOCK = threading.Lock()
_CACHE_INCIDENTES: list[dict[str, Any]] = []
_TTL_CACHE = TTLCache(max_size=32)
_COR_BREAKER = CircuitBreaker(name="cor_dados_rio", failure_threshold=1, cooldown_seconds=600.0)

INCIDENTS_TTL_SECONDS = 30.0
CORRIDORS_TTL_SECONDS = 60.0
COR_TTL_SECONDS = 60.0


def _normalizar_desc_ptbr(texto: str) -> str:
    limpo = (texto or "").strip()
    if limpo in NORMALIZACAO_PTBR:
        return NORMALIZACAO_PTBR[limpo]
    for pt_pt, pt_br in NORMALIZACAO_PTBR.items():
        if pt_pt.lower() in limpo.lower():
            limpo = limpo.replace(pt_pt, pt_br)
    return limpo


def _classificar_fluxo(
    vel_atual: int, vel_livre: int, fechada: bool = False
) -> tuple[str, str, int]:
    """Retorna (nivel_txt, cor_hex, fluidez_pct 0..100)."""
    if fechada:
        return "Via interditada", "#7f1d1d", 0
    razao = (vel_atual / vel_livre) if vel_livre > 0 else 1.0
    fluidez = max(0, min(100, int(round(razao * 100))))
    if razao <= 0.30 or vel_atual <= 12:
        return "Parado / muito intenso", "#dc2626", fluidez
    if razao <= 0.55:
        return "Trânsito intenso", "#ef4444", fluidez
    if razao <= 0.80:
        return "Trânsito moderado", "#f59e0b", fluidez
    return "Trânsito livre", "#16a34a", fluidez


def get_incidentes_cache() -> list[dict[str, Any]]:
    with _LOCK:
        return list(_CACHE_INCIDENTES)


def invalidar_cache_transito() -> None:
    _TTL_CACHE.invalidate()


def consultar_incidentes_tomtom(
    api_key: str, force: bool = False
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Consulta obras, acidentes, interdições e congestionamentos via TomTom v5."""
    global _CACHE_INCIDENTES
    chave = (api_key or "").strip()
    if not chave:
        with _LOCK:
            _CACHE_INCIDENTES = []
        return [], {
            "servico": "Obras/Acidentes (TomTom)",
            "nivel": "off",
            "status": "Sem chave",
            "ms": 0,
            "itens": 0,
        }

    def _fetch() -> tuple[list[dict[str, Any]], dict[str, Any]]:
        global _CACHE_INCIDENTES
        t0 = time.perf_counter()
        try:
            r = get_http_session().get(
                "https://api.tomtom.com/traffic/services/5/incidentDetails",
                params={
                    "key": chave,
                    "bbox": RIO_TOMTOM_BBOX,
                    "language": "pt-PT",
                    "timeValidityFilter": "present",
                    "fields": (
                        "{incidents{type,geometry{type,coordinates},"
                        "properties{iconCategory,magnitudeOfDelay,events{description},"
                        "from,to,length,delay}}}"
                    ),
                },
                timeout=12,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code != 200:
                return [], {
                    "servico": "Obras/Acidentes (TomTom)",
                    "nivel": "aviso",
                    "status": f"HTTP {r.status_code}",
                    "ms": ms,
                    "itens": 0,
                }

            incidentes: list[dict[str, Any]] = []
            for inc in r.json().get("incidents", []):
                geom = inc.get("geometry") or {}
                gtype = geom.get("type")
                coords = geom.get("coordinates") or []
                props = inc.get("properties") or {}
                cat_id = int(props.get("iconCategory") or 0)
                nome_cat, emoji, cor = CATEGORIAS_TOMTOM.get(
                    cat_id, ("Ocorrência na via", "⚠️", "#f59e0b")
                )

                eventos = [
                    _normalizar_desc_ptbr(e.get("description", ""))
                    for e in (props.get("events") or [])
                    if e.get("description")
                ]
                desc = " • ".join(dict.fromkeys(eventos)) or nome_cat

                linha_latlon: list[list[float]] = []
                if gtype == "Point" and len(coords) >= 2:
                    lat, lon = float(coords[1]), float(coords[0])
                elif gtype == "LineString" and len(coords) >= 2:
                    linha_latlon = [
                        [float(c[1]), float(c[0])] for c in coords if len(c) >= 2
                    ]
                    meio = linha_latlon[len(linha_latlon) // 2]
                    lat, lon = meio[0], meio[1]
                else:
                    continue

                atraso_s = props.get("delay")
                atraso_min = (
                    round(atraso_s / 60)
                    if isinstance(atraso_s, (int, float)) and atraso_s > 0
                    else 0
                )
                ext_m = int(props.get("length") or 0)
                origem = (props.get("from") or "").strip()
                destino = (props.get("to") or "").strip()
                trecho = (
                    f"{origem} → {destino}"
                    if (origem and destino)
                    else (origem or destino or "Via no Rio de Janeiro")
                )

                incidentes.append(
                    {
                        "cat_id": cat_id,
                        "tipo": nome_cat,
                        "emoji": emoji,
                        "cor": cor,
                        "desc": desc,
                        "trecho": trecho,
                        "atraso_min": atraso_min,
                        "ext_m": ext_m,
                        "magnitude": int(props.get("magnitudeOfDelay") or 0),
                        "lat": round(lat, 6),
                        "lon": round(lon, 6),
                        "linha": linha_latlon,
                    }
                )

            prioridade = {1: 0, 8: 1, 11: 2, 7: 3, 9: 4, 14: 5, 3: 6, 6: 7}
            incidentes.sort(key=lambda x: (prioridade.get(x["cat_id"], 8), -x["atraso_min"]))
            incidentes = incidentes[:200]

            with _LOCK:
                _CACHE_INCIDENTES = incidentes

            return incidentes, {
                "servico": "Obras/Acidentes (TomTom)",
                "nivel": "ok",
                "status": "Online",
                "ms": ms,
                "itens": len(incidentes),
            }
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            logger.warning("Erro TomTom incidents: %s", exc)
            return [], {
                "servico": "Obras/Acidentes (TomTom)",
                "nivel": "erro",
                "status": type(exc).__name__,
                "ms": ms,
                "itens": 0,
            }

    return _TTL_CACHE.get_or_compute(
        key=f"incidents:{chave[:8]}",
        ttl_seconds=INCIDENTS_TTL_SECONDS,
        producer=_fetch,
        force=force,
        should_cache=lambda res: res[1]["nivel"] == "ok",
    )


def _consultar_um_corredor(corredor: dict[str, Any], api_key: str) -> dict[str, Any]:
    lat = corredor["lat"]
    lon = corredor["lon"]
    base = {
        "id": corredor["id"],
        "nome": corredor["nome"],
        "trecho": corredor["trecho"],
        "regiao": corredor["regiao"],
        "lat": lat,
        "lon": lon,
        "disponivel": False,
        "vel_atual": None,
        "vel_livre": None,
        "fluidez_pct": None,
        "atraso_min": 0,
        "nivel_txt": "Sem leitura",
        "cor": "#64748b",
        "fechada": False,
    }
    try:
        r = get_http_session().get(
            "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/14/json",
            params={"key": api_key, "point": f"{lat},{lon}", "unit": "KMPH"},
            timeout=6,
        )
        if r.status_code != 200:
            return base
        f = r.json().get("flowSegmentData") or {}
        vel_atual = int(round(f.get("currentSpeed", 0)))
        vel_livre = int(round(f.get("freeFlowSpeed", 0)))
        t_atual_s = int(f.get("currentTravelTime", 0))
        t_livre_s = int(f.get("freeFlowTravelTime", 0))
        fechada = bool(f.get("roadClosure", False))
        atraso_min = round(max(0, t_atual_s - t_livre_s) / 60)
        nivel_txt, cor, fluidez = _classificar_fluxo(vel_atual, vel_livre, fechada)
        base.update(
            {
                "disponivel": True,
                "vel_atual": vel_atual,
                "vel_livre": vel_livre,
                "fluidez_pct": fluidez,
                "atraso_min": atraso_min,
                "nivel_txt": nivel_txt,
                "cor": cor,
                "fechada": fechada,
            }
        )
    except Exception:
        pass
    return base


def consultar_corredores_expressos(
    api_key: str, force: bool = False
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Monitora em paralelo os 8 principais corredores expressos do Rio de Janeiro."""
    chave = (api_key or "").strip()
    if not chave:
        return {"corredores": [], "indice_fluidez": None, "mais_lento": None}, {
            "servico": "Vias Expressas (8)",
            "nivel": "off",
            "status": "Sem chave",
            "ms": 0,
            "itens": 0,
        }

    def _fetch() -> tuple[dict[str, Any], dict[str, Any]]:
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=len(CORREDORES_EXPRESSOS)) as pool:
            resultados = list(
                pool.map(lambda c: _consultar_um_corredor(c, chave), CORREDORES_EXPRESSOS)
            )
        ms = int((time.perf_counter() - t0) * 1000)

        ativos = [c for c in resultados if c["disponivel"]]
        if not ativos:
            return {"corredores": resultados, "indice_fluidez": None, "mais_lento": None}, {
                "servico": "Vias Expressas",
                "nivel": "aviso",
                "status": "Sem leitura",
                "ms": ms,
                "itens": 0,
            }

        indice = int(round(sum(c["fluidez_pct"] for c in ativos) / len(ativos)))
        ordenados = sorted(resultados, key=lambda c: (c["fluidez_pct"] if c["disponivel"] else 999))
        mais_lento = ativos and min(ativos, key=lambda c: c["fluidez_pct"])

        return {
            "corredores": ordenados,
            "indice_fluidez": indice,
            "mais_lento": mais_lento,
            "atualizado_em": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
        }, {
            "servico": "Vias Expressas",
            "nivel": "ok",
            "status": f"Fluidez {indice}%",
            "ms": ms,
            "itens": f"{len(ativos)}/{len(CORREDORES_EXPRESSOS)}",
        }

    return _TTL_CACHE.get_or_compute(
        key=f"corridors:{chave[:8]}",
        ttl_seconds=CORRIDORS_TTL_SECONDS,
        producer=_fetch,
        force=force,
        should_cache=lambda res: res[1]["nivel"] == "ok",
    )


def consultar_cor_vigilia(force: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Consulta ocorrências na API Dados Rio com circuit breaker anti-degradação."""
    if force:
        _COR_BREAKER.reset()

    is_open, remaining_s, last_err = _COR_BREAKER.is_open()
    if is_open:
        mins = max(1, round(remaining_s / 60))
        return [], {
            "servico": "COR Dados Rio (vigília)",
            "nivel": "off",
            "status": f"Em pausa ({last_err} • retesta em {mins}m)",
            "ms": 0,
            "itens": 0,
        }

    def _fetch() -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.perf_counter()
        try:
            r = get_http_session().get(
                "https://api.dados.rio/v2/adm_cor_comando/ocorrencias/",
                timeout=4,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code != 200:
                _COR_BREAKER.record_failure(f"HTTP {r.status_code}")
                return [], {
                    "servico": "COR Dados Rio (vigília)",
                    "nivel": "aviso",
                    "status": f"HTTP {r.status_code}",
                    "ms": ms,
                    "itens": 0,
                }
            _COR_BREAKER.record_success()
            raw = r.json()
            lista = raw if isinstance(raw, list) else raw.get("eventos", raw.get("results", []))
            ocorrencias = []
            for item in lista:
                if not isinstance(item, dict):
                    continue
                try:
                    lat = float(item.get("latitude") or item.get("lat"))
                    lon = float(item.get("longitude") or item.get("lon"))
                except (TypeError, ValueError):
                    continue
                if (
                    RIO_BBOX["min_lat"] <= lat <= RIO_BBOX["max_lat"]
                    and RIO_BBOX["min_lon"] <= lon <= RIO_BBOX["max_lon"]
                ):
                    ocorrencias.append(
                        {
                            "titulo": str(
                                item.get("titulo") or item.get("tipo") or "Ocorrência COR"
                            )[:120],
                            "bairro": str(item.get("bairro") or item.get("descricao") or ""),
                            "lat": lat,
                            "lon": lon,
                        }
                    )
            return ocorrencias, {
                "servico": "COR Dados Rio (vigília)",
                "nivel": "ok",
                "status": "Online",
                "ms": ms,
                "itens": len(ocorrencias),
            }
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            err_name = type(exc).__name__
            _COR_BREAKER.record_failure(err_name)
            return [], {
                "servico": "COR Dados Rio (vigília)",
                "nivel": "aviso",
                "status": err_name,
                "ms": ms,
                "itens": 0,
            }

    return _TTL_CACHE.get_or_compute(
        key="cor_vigilia",
        ttl_seconds=COR_TTL_SECONDS,
        producer=_fetch,
        force=force,
        should_cache=lambda res: res[1]["nivel"] == "ok",
    )


def inspecionar_ponto_via(
    lat: float, lon: float, zoom_mapa: int, api_key: str
) -> dict[str, Any]:
    """Inspeciona velocidade, atraso, incidente próximo e Street View em um ponto."""
    via, bairro = geocodificar_reverso(lat, lon, api_key=api_key)

    prox_inc = None
    menor_d = 450.0
    for inc in get_incidentes_cache():
        d = dist_metros(lat, lon, inc["lat"], inc["lon"])
        if d < menor_d:
            menor_d = d
            prox_inc = {
                "emoji": inc["emoji"],
                "tipo": inc["tipo"],
                "desc": inc["desc"],
                "dist_m": round(d),
            }

    resultado: dict[str, Any] = {
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "via": via,
        "bairro": bairro,
        "tem_fluxo": False,
        "hora": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
        "trecho_coords": [],
        "incidente_proximo": prox_inc,
        "waze_nav_url": f"https://www.waze.com/ul?ll={lat:.6f},{lon:.6f}&navigate=yes",
        "street_view_url": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat:.6f},{lon:.6f}",
    }

    chave = (api_key or "").strip()
    if chave:
        zoom_tt = min(max(int(zoom_mapa or 14), 10), 18)
        try:
            r = get_http_session().get(
                f"https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/{zoom_tt}/json",
                params={"key": chave, "point": f"{lat},{lon}", "unit": "KMPH"},
                timeout=8,
            )
            if r.status_code == 200:
                f = r.json().get("flowSegmentData") or {}
                vel_atual = int(round(f.get("currentSpeed", 0)))
                vel_livre = int(round(f.get("freeFlowSpeed", 0)))
                t_atual_s = int(f.get("currentTravelTime", 0))
                t_livre_s = int(f.get("freeFlowTravelTime", 0))
                fechada = bool(f.get("roadClosure", False))
                atraso_s = max(0, t_atual_s - t_livre_s)
                nivel_txt, cor, fluidez = _classificar_fluxo(vel_atual, vel_livre, fechada)

                coords_raw = (f.get("coordinates") or {}).get("coordinate") or []
                trecho_coords = [
                    [c["latitude"], c["longitude"]]
                    for c in coords_raw
                    if "latitude" in c
                ]

                resultado.update(
                    {
                        "tem_fluxo": True,
                        "nivel_txt": nivel_txt,
                        "cor": cor,
                        "fluidez_pct": fluidez,
                        "vel_atual": vel_atual,
                        "vel_livre": vel_livre,
                        "tempo_min": max(1, round(t_atual_s / 60)),
                        "atraso_min": round(atraso_s / 60),
                        "fechada": fechada,
                        "trecho_coords": trecho_coords,
                    }
                )
            else:
                resultado["erro_fluxo"] = f"TomTom retornou HTTP {r.status_code}"
        except Exception as exc:
            resultado["erro_fluxo"] = type(exc).__name__

    return resultado
