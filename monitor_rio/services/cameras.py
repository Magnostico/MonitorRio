"""Serviço de câmeras públicas do COR / Prefeitura do Rio de Janeiro.

Combina a base completa atualizada (public/cameras.json, ~7.200+ câmeras) com
registros exclusivos da base legada (camera_api_json.json) e enriquece cada câmera
com o status verificado (public/status.json), garantindo que câmeras presentes no
app COR.Rio apareçam no painel com link oficial direto (`apiId` de 6 dígitos).
"""

from __future__ import annotations

import json
import threading
import time
import unicodedata
from typing import Any

import requests

from monitor_rio.config import CACHE_DIR, HTTP_HEADERS, RIO_BBOX
from monitor_rio.data.rio_locations import dist_metros

URL_CAMERAS_ATUAL = "https://raw.githubusercontent.com/rbravo/riocameras/master/public/cameras.json"
URL_CAMERAS_LEGADO = "https://raw.githubusercontent.com/rbravo/riocameras/master/camera_api_json.json"
URL_CAMERAS_STATUS = "https://raw.githubusercontent.com/rbravo/riocameras/master/public/status.json"
COR_CAMERA_URL_TEMPLATE = "https://appcor.cor-rio.work/camera/{api_id}/?app=1"

DISK_CACHE_FILE = CACHE_DIR / "cameras_cache.json"
CACHE_TTL_SECONDS = 6 * 3600  # 6 horas em memória antes de revalidar

_LOCK = threading.Lock()
_CACHE_CAMERAS: list[dict[str, Any]] | None = None
_CACHE_META: dict[str, Any] = {}
_CACHE_LOADED_AT: float = 0.0


def _normalizar_texto(texto: str) -> str:
    return (
        unicodedata.normalize("NFD", texto or "")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
        .strip()
    )


def _pad_api_id(raw_id: Any) -> str:
    digits = "".join(ch for ch in str(raw_id or "") if ch.isdigit())
    if not digits:
        return ""
    return digits.zfill(6)


def _parse_coord(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _dentro_rio(lat: float, lon: float) -> bool:
    return (
        RIO_BBOX["min_lat"] <= lat <= RIO_BBOX["max_lat"]
        and RIO_BBOX["min_lon"] <= lon <= RIO_BBOX["max_lon"]
    )


def _classificar_tipo(nome: str) -> str:
    upper = (nome or "").upper()
    if "FIXA" in upper:
        return "fixa"
    if "VERÃO" in upper or "VERAO" in upper:
        return "verao"
    if "MÓVEL" in upper or "MOVEL" in upper or "PTZ" in upper or "DOME" in upper:
        return "movel"
    return "comum"


def _carregar_status_online() -> tuple[set[str], set[str], str]:
    try:
        resp = requests.get(URL_CAMERAS_STATUS, headers=HTTP_HEADERS, timeout=10)
        if resp.status_code != 200:
            return set(), set(), ""
        data = resp.json()
        online = {_pad_api_id(x) for x in (data.get("online") or []) if _pad_api_id(x)}
        offline = {_pad_api_id(x) for x in (data.get("offline") or []) if _pad_api_id(x)}
        generated_at = str(data.get("generatedAt") or "")
        return online, offline, generated_at
    except Exception:
        return set(), set(), ""


def _carregar_cache_disco() -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    if not DISK_CACHE_FILE.exists():
        return None
    try:
        payload = json.loads(DISK_CACHE_FILE.read_text(encoding="utf-8"))
        cams = payload.get("cameras")
        if isinstance(cams, list) and cams:
            return cams, payload.get("meta") or {}
    except Exception:
        return None
    return None


def _salvar_cache_disco(cameras: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        DISK_CACHE_FILE.write_text(
            json.dumps({"meta": meta, "cameras": cameras}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass


def _buscar_remoto() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Busca e mescla base atual (~7.2k) + base legada (+~90) + status online."""
    online_ids, offline_ids, status_at = _carregar_status_online()
    cameras_por_id: dict[str, dict[str, Any]] = {}
    fontes: list[str] = []

    # 1. Fonte principal atualizada (public/cameras.json)
    try:
        r_atual = requests.get(URL_CAMERAS_ATUAL, headers=HTTP_HEADERS, timeout=15)
        if r_atual.status_code == 200:
            raw_atual = r_atual.json()
            lista_atual = (
                raw_atual.get("cameras", [])
                if isinstance(raw_atual, dict)
                else (raw_atual if isinstance(raw_atual, list) else [])
            )
            for c in lista_atual:
                lat = _parse_coord(c.get("lat"))
                lon = _parse_coord(c.get("lon"))
                api_id = _pad_api_id(c.get("apiId") or c.get("id"))
                if lat is None or lon is None or not api_id or not _dentro_rio(lat, lon):
                    continue
                nome = str(c.get("nome") or f"Câmera COR #{api_id}").strip()
                status = (
                    "online"
                    if api_id in online_ids
                    else ("offline" if api_id in offline_ids else "desconhecido")
                )
                cameras_por_id[api_id] = {
                    "id": api_id,
                    "camera_id": str(c.get("cameraId") or ""),
                    "nome": nome,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "tipo": _classificar_tipo(nome),
                    "status": status,
                    "url": COR_CAMERA_URL_TEMPLATE.format(api_id=api_id),
                    "fonte": "cor_atual",
                }
            if cameras_por_id:
                fontes.append("public/cameras.json")
    except Exception:
        pass

    # 2. Complemento legado (camera_api_json.json) — preserva câmeras antigas ausentes na lista nova
    try:
        r_leg = requests.get(URL_CAMERAS_LEGADO, headers=HTTP_HEADERS, timeout=12)
        if r_leg.status_code == 200:
            raw_leg = r_leg.json()
            lista_leg = (
                raw_leg.get("cameras", [])
                if isinstance(raw_leg, dict)
                else (raw_leg if isinstance(raw_leg, list) else [])
            )
            adicionadas_legado = 0
            for c in lista_leg:
                api_id = _pad_api_id(c.get("id") or c.get("apiId"))
                if not api_id or api_id in cameras_por_id:
                    continue
                lat = _parse_coord(c.get("lat"))
                lon = _parse_coord(c.get("lon"))
                if lat is None or lon is None or not _dentro_rio(lat, lon):
                    continue
                nome = str(c.get("nome") or f"Câmera COR #{api_id}").strip()
                status = (
                    "online"
                    if api_id in online_ids
                    else ("offline" if api_id in offline_ids else "desconhecido")
                )
                cameras_por_id[api_id] = {
                    "id": api_id,
                    "camera_id": "",
                    "nome": nome,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "tipo": _classificar_tipo(nome),
                    "status": status,
                    "url": COR_CAMERA_URL_TEMPLATE.format(api_id=api_id),
                    "fonte": "cor_legado",
                }
                adicionadas_legado += 1
            if adicionadas_legado > 0:
                fontes.append(f"legado (+{adicionadas_legado})")
    except Exception:
        pass

    cameras = sorted(cameras_por_id.values(), key=lambda x: x["id"])
    online_count = sum(1 for c in cameras if c["status"] == "online")
    meta = {
        "total": len(cameras),
        "online_verificadas": online_count,
        "status_verificado_em": status_at,
        "fontes": fontes,
    }
    return cameras, meta


def carregar_cameras_rio(force_refresh: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Carrega todas as câmeras do COR com cache em memória e fallback em disco."""
    global _CACHE_CAMERAS, _CACHE_META, _CACHE_LOADED_AT

    now = time.time()
    if (
        not force_refresh
        and _CACHE_CAMERAS is not None
        and (now - _CACHE_LOADED_AT) < CACHE_TTL_SECONDS
    ):
        online_n = _CACHE_META.get("online_verificadas", 0)
        return _CACHE_CAMERAS, {
            "servico": "Câmeras COR",
            "nivel": "ok",
            "status": f"Em cache ({online_n} verificadas online)" if online_n else "Em cache",
            "ms": 0,
            "itens": len(_CACHE_CAMERAS),
        }

    with _LOCK:
        # Double-checked locking
        if (
            not force_refresh
            and _CACHE_CAMERAS is not None
            and (time.time() - _CACHE_LOADED_AT) < CACHE_TTL_SECONDS
        ):
            online_n = _CACHE_META.get("online_verificadas", 0)
            return _CACHE_CAMERAS, {
                "servico": "Câmeras COR",
                "nivel": "ok",
                "status": f"Em cache ({online_n} verificadas online)" if online_n else "Em cache",
                "ms": 0,
                "itens": len(_CACHE_CAMERAS),
            }

        t0 = time.perf_counter()
        cameras, meta = _buscar_remoto()
        ms = int((time.perf_counter() - t0) * 1000)

        if cameras:
            _CACHE_CAMERAS = cameras
            _CACHE_META = meta
            _CACHE_LOADED_AT = time.time()
            _salvar_cache_disco(cameras, meta)
            online_n = meta.get("online_verificadas", 0)
            return cameras, {
                "servico": "Câmeras COR",
                "nivel": "ok",
                "status": f"Base completa ({online_n} online)" if online_n else "Online",
                "ms": ms,
                "itens": len(cameras),
            }

        # Fallback: cache em disco
        disco = _carregar_cache_disco()
        if disco is not None:
            cams_disk, meta_disk = disco
            _CACHE_CAMERAS = cams_disk
            _CACHE_META = meta_disk
            _CACHE_LOADED_AT = time.time()
            return cams_disk, {
                "servico": "Câmeras COR",
                "nivel": "aviso",
                "status": "Cache local",
                "ms": ms,
                "itens": len(cams_disk),
            }

        return [], {
            "servico": "Câmeras COR",
            "nivel": "erro",
            "status": "Indisponível",
            "ms": ms,
            "itens": 0,
        }


def get_cameras_cache() -> list[dict[str, Any]]:
    if _CACHE_CAMERAS is None:
        cams, _ = carregar_cameras_rio()
        return cams
    return _CACHE_CAMERAS


def get_cameras_meta() -> dict[str, Any]:
    if _CACHE_CAMERAS is None:
        carregar_cameras_rio()
    return dict(_CACHE_META)


def camera_mais_proxima(
    lat: float, lon: float, max_metros: float = 600.0
) -> dict[str, Any] | None:
    """Encontra a câmera COR mais próxima de um ponto (priorizando distância)."""
    cams = get_cameras_cache()
    prox = None
    menor = max_metros
    for c in cams:
        # Filtro rápido por caixa (~0.008 deg ~ 850m) antes do haversine
        if abs(c["lat"] - lat) > 0.009 or abs(c["lon"] - lon) > 0.009:
            continue
        d = dist_metros(lat, lon, c["lat"], c["lon"])
        if d < menor:
            menor = d
            prox = {
                "id": c["id"],
                "nome": c["nome"],
                "status": c.get("status", "desconhecido"),
                "url": c["url"],
                "lat": c["lat"],
                "lon": c["lon"],
                "dist_m": round(d),
            }
    return prox


def buscar_cameras(
    termo: str = "",
    status: str = "todas",
    limit: int = 80,
) -> list[dict[str, Any]]:
    """Pesquisa câmeras por nome, rua, bairro ou código (apiId / cameraId)."""
    cams = get_cameras_cache()
    q = _normalizar_texto(termo)
    q_digits = "".join(ch for ch in termo if ch.isdigit())

    resultados: list[dict[str, Any]] = []
    for c in cams:
        if status == "online" and c.get("status") != "online":
            continue
        if q:
            nome_norm = _normalizar_texto(c["nome"])
            id_match = bool(q_digits) and (
                q_digits in c["id"] or (c.get("camera_id") and q_digits in c["camera_id"])
            )
            if q not in nome_norm and not id_match:
                continue
        resultados.append(c)

    # Prioriza verificadas online primeiro, depois ordem de ID
    resultados.sort(key=lambda c: (0 if c.get("status") == "online" else 1, c["id"]))
    return resultados[: max(1, min(limit, 300))]


def cameras_no_trajeto(
    coords: list[list[float]],
    max_metros: float = 180.0,
    max_itens: int = 12,
) -> list[dict[str, Any]]:
    """Seleciona câmeras do COR bem distribuídas ao longo de uma rota."""
    if not coords:
        return []
    cams = get_cameras_cache()
    if not cams:
        return []

    # Bounding box da rota com margem de ~300m
    lats = [p[0] for p in coords]
    lons = [p[1] for p in coords]
    min_lat, max_lat = min(lats) - 0.003, max(lats) + 0.003
    min_lon, max_lon = min(lons) - 0.003, max(lons) + 0.003

    candidatas_bbox = [
        c for c in cams if min_lat <= c["lat"] <= max_lat and min_lon <= c["lon"] <= max_lon
    ]
    if not candidatas_bbox:
        return []

    # Amostra pontos da rota a cada ~250m para performance O(N) rápida
    amostra: list[tuple[int, float, float]] = [(0, coords[0][0], coords[0][1])]
    ultimo = coords[0]
    for idx, pt in enumerate(coords[1:], start=1):
        if dist_metros(ultimo[0], ultimo[1], pt[0], pt[1]) >= 220.0 or idx == len(coords) - 1:
            amostra.append((idx, pt[0], pt[1]))
            ultimo = pt

    encontradas: list[tuple[int, int, float, dict[str, Any]]] = []
    for c in candidatas_bbox:
        melhor_d = max_metros
        melhor_idx = -1
        for idx, plat, plon in amostra:
            if abs(c["lat"] - plat) > 0.003 or abs(c["lon"] - plon) > 0.003:
                continue
            d = dist_metros(c["lat"], c["lon"], plat, plon)
            if d < melhor_d:
                melhor_d = d
                melhor_idx = idx
        if melhor_idx >= 0:
            prio_online = 0 if c.get("status") == "online" else 1
            encontradas.append((melhor_idx, prio_online, melhor_d, c))

    # Ordena ao longo do trajeto e evita câmeras coladas (< 600m entre si)
    encontradas.sort(key=lambda item: (item[0], item[1], item[2]))
    selecionadas: list[dict[str, Any]] = []
    for _, _, d_rota, cam in encontradas:
        muito_perto = any(
            dist_metros(cam["lat"], cam["lon"], s["lat"], s["lon"]) < 550.0
            for s in selecionadas
        )
        if muito_perto:
            continue
        selecionadas.append(
            {
                "id": cam["id"],
                "nome": cam["nome"],
                "lat": cam["lat"],
                "lon": cam["lon"],
                "status": cam.get("status", "desconhecido"),
                "url": cam["url"],
                "dist_rota_m": round(d_rota),
            }
        )
        if len(selecionadas) >= max_itens:
            break

    return selecionadas
