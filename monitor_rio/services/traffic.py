"""Serviços de trânsito em tempo real: incidentes TomTom, fluxo de vias e vigília COR."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any

import requests

from monitor_rio.config import FUSO_BR, HTTP_HEADERS, RIO_BBOX, RIO_TOMTOM_BBOX
from monitor_rio.data.rio_locations import (
    CATEGORIAS_TOMTOM,
    NORMALIZACAO_PTBR,
    dist_metros,
)
from monitor_rio.services.cameras import camera_mais_proxima
from monitor_rio.services.geocoding import geocodificar_reverso

_LOCK = threading.Lock()
_CACHE_INCIDENTES: list[dict[str, Any]] = []


def _normalizar_desc_ptbr(texto: str) -> str:
    limpo = (texto or "").strip()
    if limpo in NORMALIZACAO_PTBR:
        return NORMALIZACAO_PTBR[limpo]
    for pt_pt, pt_br in NORMALIZACAO_PTBR.items():
        if pt_pt.lower() in limpo.lower():
            limpo = limpo.replace(pt_pt, pt_br)
    return limpo


def get_incidentes_cache() -> list[dict[str, Any]]:
    with _LOCK:
        return list(_CACHE_INCIDENTES)


def consultar_incidentes_tomtom(api_key: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Consulta obras, acidentes, interdições e congestionamentos via TomTom v5.

    Nota: A API TomTom Incident Details v5 rejeita `pt-BR` com HTTP 400; usamos
    `pt-PT` (aceito oficialmente) e normalizamos termos para Português do Brasil.
    """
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

    t0 = time.perf_counter()
    try:
        r = requests.get(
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
    except Exception as e:
        ms = int((time.perf_counter() - t0) * 1000)
        return [], {
            "servico": "Obras/Acidentes (TomTom)",
            "nivel": "erro",
            "status": type(e).__name__,
            "ms": ms,
            "itens": 0,
        }


def consultar_cor_vigilia() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Consulta ocorrências abertas na API Dados Rio (vigília passiva)."""
    t0 = time.perf_counter()
    try:
        r = requests.get(
            "https://api.dados.rio/v2/adm_cor_comando/ocorrencias/",
            headers=HTTP_HEADERS,
            timeout=5,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            return [], {
                "servico": "COR Dados Rio (vigília)",
                "nivel": "aviso",
                "status": f"HTTP {r.status_code}",
                "ms": ms,
                "itens": 0,
            }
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
    except Exception as e:
        ms = int((time.perf_counter() - t0) * 1000)
        return [], {
            "servico": "COR Dados Rio (vigília)",
            "nivel": "aviso",
            "status": type(e).__name__,
            "ms": ms,
            "itens": 0,
        }


def inspecionar_ponto_via(
    lat: float, lon: float, zoom_mapa: int, api_key: str
) -> dict[str, Any]:
    """Inspeciona velocidade, atraso, incidente próximo e câmera mais próxima em um ponto."""
    via, bairro = geocodificar_reverso(lat, lon)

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

    prox_cam = camera_mais_proxima(lat, lon, max_metros=600.0)

    resultado: dict[str, Any] = {
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "via": via,
        "bairro": bairro,
        "tem_fluxo": False,
        "hora": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
        "trecho_coords": [],
        "incidente_proximo": prox_inc,
        "camera_proxima": prox_cam,
        "waze_nav_url": f"https://www.waze.com/ul?ll={lat:.6f},{lon:.6f}&navigate=yes",
    }

    chave = (api_key or "").strip()
    if chave:
        zoom_tt = min(max(int(zoom_mapa or 14), 10), 18)
        try:
            r = requests.get(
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

                razao = (vel_atual / vel_livre) if vel_livre > 0 else 1.0
                if fechada:
                    nivel_txt, cor = "Via interditada", "#7f1d1d"
                elif razao <= 0.30 or vel_atual <= 12:
                    nivel_txt, cor = "Trânsito parado / muito intenso", "#b91c1c"
                elif razao <= 0.55:
                    nivel_txt, cor = "Trânsito intenso", "#ef4444"
                elif razao <= 0.80:
                    nivel_txt, cor = "Trânsito moderado", "#f59e0b"
                else:
                    nivel_txt, cor = "Trânsito livre", "#16a34a"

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
        except Exception as e:
            resultado["erro_fluxo"] = type(e).__name__

    return resultado
