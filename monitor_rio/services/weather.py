"""Serviços meteorológicos do Rio: Open-Meteo (atual + previsão 6h), Radar RainViewer animado e Alerta Rio."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any

from monitor_rio.config import FUSO_BR
from monitor_rio.data.rio_locations import BAIRROS_CLIMA, WMO_INFO
from monitor_rio.http_client import TTLCache, get_http_session

logger = logging.getLogger("monitor_rio.weather")
_CACHE = TTLCache(max_size=16)


def consultar_clima_bairros(force: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Consulta temperatura, sensação térmica, chuva, vento e probabilidade nas próximas horas."""

    def _fetch() -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.perf_counter()
        lats = ",".join(str(b[1]) for b in BAIRROS_CLIMA)
        lons = ",".join(str(b[2]) for b in BAIRROS_CLIMA)
        try:
            r = get_http_session().get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lats,
                    "longitude": lons,
                    "current": (
                        "temperature_2m,apparent_temperature,relative_humidity_2m,"
                        "precipitation,wind_speed_10m,weather_code"
                    ),
                    "hourly": "precipitation_probability",
                    "forecast_days": 1,
                    "timezone": "America/Sao_Paulo",
                },
                timeout=10,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code != 200:
                return [], {
                    "servico": "Clima/Chuva Rio",
                    "nivel": "aviso",
                    "status": f"HTTP {r.status_code}",
                    "ms": ms,
                    "itens": 0,
                }

            dados = r.json()
            if isinstance(dados, dict):
                dados = [dados]

            hora_atual_str = datetime.now(FUSO_BR).strftime("%Y-%m-%dT%H:00")
            pontos = []
            for (nome, lat, lon), item in zip(BAIRROS_CLIMA, dados):
                cur = item.get("current", {})
                cod = int(cur.get("weather_code", 0))
                emoji, desc = WMO_INFO.get(cod, ("⛅", "Tempo variável"))
                chuva = round(float(cur.get("precipitation", 0)), 1)
                if chuva > 0 and emoji in ("☀️", "🌤️", "⛅", "☁️"):
                    emoji = "🌧️"

                # Calcula maior chance de chuva nas próximas 3 horas
                prob_prox_3h = 0
                hourly = item.get("hourly") or {}
                times = hourly.get("time") or []
                probs = hourly.get("precipitation_probability") or []
                if times and probs:
                    start_i = 0
                    for idx_t, t_str in enumerate(times):
                        if t_str >= hora_atual_str:
                            start_i = idx_t
                            break
                    janela = [int(p or 0) for p in probs[start_i : start_i + 4]]
                    if janela:
                        prob_prox_3h = max(janela)

                pontos.append(
                    {
                        "bairro": nome,
                        "lat": lat,
                        "lon": lon,
                        "emoji": emoji,
                        "temp": round(float(cur.get("temperature_2m", 0)), 1),
                        "sensacao": round(
                            float(cur.get("apparent_temperature", cur.get("temperature_2m", 0))), 1
                        ),
                        "umidade": int(cur.get("relative_humidity_2m", 0)),
                        "chuva": chuva,
                        "prob_chuva_3h": prob_prox_3h,
                        "vento": round(float(cur.get("wind_speed_10m", 0)), 1),
                        "condicao": desc,
                    }
                )
            return pontos, {
                "servico": "Clima/Chuva Rio",
                "nivel": "ok",
                "status": "Online",
                "ms": ms,
                "itens": len(pontos),
            }
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            logger.warning("Erro Open-Meteo: %s", exc)
            return [], {
                "servico": "Clima/Chuva Rio",
                "nivel": "erro",
                "status": type(exc).__name__,
                "ms": ms,
                "itens": 0,
            }

    return _CACHE.get_or_compute(
        key="clima_bairros",
        ttl_seconds=120.0,
        producer=_fetch,
        force=force,
        should_cache=lambda res: res[1]["nivel"] == "ok",
    )


def consultar_radar_nuvens(force: bool = False) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Obtém o último quadro + lista completa de quadros recentes para animação do radar."""

    def _fetch() -> tuple[dict[str, Any] | None, dict[str, Any]]:
        t0 = time.perf_counter()
        try:
            r = get_http_session().get(
                "https://api.rainviewer.com/public/weather-maps.json", timeout=8
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code != 200:
                return None, {
                    "servico": "Radar de Nuvens",
                    "nivel": "aviso",
                    "status": f"HTTP {r.status_code}",
                    "ms": ms,
                    "itens": 0,
                }
            data = r.json()
            host = data.get("host", "https://tilecache.rainviewer.com")
            radar_obj = data.get("radar") or {}
            passados = radar_obj.get("past") or []
            nowcast = radar_obj.get("nowcast") or []
            if not passados:
                return None, {
                    "servico": "Radar de Nuvens",
                    "nivel": "aviso",
                    "status": "Sem quadros",
                    "ms": ms,
                    "itens": 0,
                }

            quadros = []
            for item in passados[-10:]:
                quadros.append(
                    {
                        "url": f"{host}{item['path']}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
                        "hora": datetime.fromtimestamp(item["time"], tz=FUSO_BR).strftime("%H:%M"),
                        "tipo": "passado",
                    }
                )
            for item in nowcast[:3]:
                quadros.append(
                    {
                        "url": f"{host}{item['path']}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
                        "hora": datetime.fromtimestamp(item["time"], tz=FUSO_BR).strftime("%H:%M"),
                        "tipo": "previsao",
                    }
                )

            ultimo = quadros[-1]
            return {
                "url": ultimo["url"],
                "hora": ultimo["hora"],
                "frames": quadros,
            }, {
                "servico": "Radar de Nuvens",
                "nivel": "ok",
                "status": f"Quadro {ultimo['hora']} ({len(quadros)} frames)",
                "ms": ms,
                "itens": "Ativo",
            }
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            return None, {
                "servico": "Radar de Nuvens",
                "nivel": "erro",
                "status": type(exc).__name__,
                "ms": ms,
                "itens": 0,
            }

    return _CACHE.get_or_compute(
        key="radar_nuvens",
        ttl_seconds=180.0,
        producer=_fetch,
        force=force,
        should_cache=lambda res: res[1]["nivel"] == "ok",
    )


def _classificar_chuva_15m(mm15: float) -> tuple[str, str]:
    """Classificação oficial de intensidade de chuva do Alerta Rio (mm/15min)."""
    if mm15 <= 0:
        return "Sem chuva", "#22c55e"
    if mm15 < 1.25:
        return "Chuva fraca", "#38bdf8"
    if mm15 < 6.25:
        return "Chuva moderada", "#f59e0b"
    if mm15 < 12.5:
        return "Chuva forte", "#ef4444"
    return "Chuva muito forte", "#a855f7"


def consultar_alerta_rio_chuvas(force: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Consulta os 33 pluviômetros oficiais da Prefeitura do Rio (Alerta Rio)."""

    def _fetch() -> tuple[list[dict[str, Any]], dict[str, Any]]:
        t0 = time.perf_counter()
        try:
            r = get_http_session().get(
                "https://websempre.rio.rj.gov.br/json/chuvas",
                timeout=8,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code != 200:
                return [], {
                    "servico": "Alerta Rio (Pluviômetros)",
                    "nivel": "aviso",
                    "status": f"HTTP {r.status_code}",
                    "ms": ms,
                    "itens": 0,
                }

            objs = r.json().get("objects") or []
            estacoes: list[dict[str, Any]] = []
            com_chuva = 0
            for obj in objs:
                loc = obj.get("location") or []
                if len(loc) < 2:
                    continue
                try:
                    lat, lon = float(loc[0]), float(loc[1])
                except (TypeError, ValueError):
                    continue
                d = obj.get("data") or {}
                m15 = round(float(d.get("m15") or 0.0), 1)
                h01 = round(float(d.get("h01") or 0.0), 1)
                h04 = round(float(d.get("h04") or 0.0), 1)
                h24 = round(float(d.get("h24") or 0.0), 1)
                mes = round(float(d.get("mes") or 0.0), 1)
                if m15 > 0 or h01 > 0:
                    com_chuva += 1
                nivel_txt, cor = _classificar_chuva_15m(m15)
                read_raw = str(obj.get("read_at") or "")
                hora_leitura = read_raw[11:16] if len(read_raw) >= 16 else ""
                estacoes.append(
                    {
                        "nome": str(obj.get("name") or "Estação Alerta Rio").strip(),
                        "lat": round(lat, 6),
                        "lon": round(lon, 6),
                        "m15": m15,
                        "h01": h01,
                        "h04": h04,
                        "h24": h24,
                        "mes": mes,
                        "nivel_txt": nivel_txt,
                        "cor": cor,
                        "hora": hora_leitura,
                    }
                )

            estacoes.sort(key=lambda e: (-e["m15"], -e["h01"], -e["h24"], e["nome"]))
            status_txt = f"{com_chuva} c/ chuva" if com_chuva > 0 else "Sem chuva"
            return estacoes, {
                "servico": "Alerta Rio (Pluviômetros)",
                "nivel": "ok",
                "status": status_txt,
                "ms": ms,
                "itens": len(estacoes),
            }
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            return [], {
                "servico": "Alerta Rio (Pluviômetros)",
                "nivel": "aviso",
                "status": type(exc).__name__,
                "ms": ms,
                "itens": 0,
            }

    return _CACHE.get_or_compute(
        key="alerta_rio",
        ttl_seconds=90.0,
        producer=_fetch,
        force=force,
        should_cache=lambda res: res[1]["nivel"] == "ok",
    )
