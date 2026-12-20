"""Aplicação FastAPI e endpoints REST do Monitor Trânsito Rio."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from monitor_rio import __version__
from monitor_rio.config import FUSO_BR, persist_settings_to_env, settings, setup_logging
from monitor_rio.data.rio_locations import INDICE_BAIRROS
from monitor_rio.http_client import close_http_session, get_http_session
from monitor_rio.services.geocoding import buscar_locais_rio
from monitor_rio.services.news import consultar_noticias_rio
from monitor_rio.services.routing import calcular_rota
from monitor_rio.services.traffic import (
    consultar_cor_vigilia,
    consultar_corredores_expressos,
    consultar_incidentes_tomtom,
    inspecionar_ponto_via,
    invalidar_cache_transito,
)
from monitor_rio.services.weather import (
    consultar_alerta_rio_chuvas,
    consultar_clima_bairros,
    consultar_radar_nuvens,
)

logger = logging.getLogger("monitor_rio.api")

WEB_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"


class RouteRequest(BaseModel):
    origin_lat: float = Field(..., ge=-23.5, le=-22.4)
    origin_lon: float = Field(..., ge=-44.2, le=-42.6)
    dest_lat: float = Field(..., ge=-23.5, le=-22.4)
    dest_lon: float = Field(..., ge=-44.2, le=-42.6)
    avoid_tolls: bool = False
    route_type: str = Field(default="fastest", pattern="^(fastest|shortest|eco)$")


class ConfigUpdateRequest(BaseModel):
    refresh_interval_seconds: int | None = Field(default=None, ge=20, le=120)
    tomtom_api_key: str | None = None
    persist_env: bool = False


def _montar_resumo_executivo(
    corredores_data: dict[str, Any],
    incidentes: list[dict[str, Any]],
    clima: list[dict[str, Any]],
    alerta_rio: list[dict[str, Any]],
) -> dict[str, Any]:
    graves = sum(1 for i in incidentes if i.get("cat_id") in {1, 8, 11})
    estacoes_chuva = sum(1 for e in alerta_rio if (e.get("m15", 0) > 0 or e.get("h01", 0) > 0))
    maior_chuva_15m = max((e.get("m15", 0.0) for e in alerta_rio), default=0.0)
    clima_centro = clima[0] if clima else None

    return {
        "indice_fluidez": corredores_data.get("indice_fluidez"),
        "corredor_mais_lento": corredores_data.get("mais_lento"),
        "total_incidentes": len(incidentes),
        "incidentes_graves": graves,
        "estacoes_com_chuva": estacoes_chuva,
        "maior_chuva_15m": round(maior_chuva_15m, 1),
        "clima_centro": clima_centro,
    }


def create_app() -> FastAPI:
    started_at = time.time()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        setup_logging()
        try:
            yield
        finally:
            close_http_session()

    app = FastAPI(
        title="Monitor Trânsito Rio",
        description=(
            "Painel profissional de monitoramento urbano do Rio de Janeiro: "
            "corredores expressos, obras e acidentes, Alerta Rio, radar de chuvas animado e rotas Waze."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
        return response

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(TEMPLATES_DIR / "index.html")

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "uptime_seconds": int(time.time() - started_at),
            "hora_br": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
            "has_tomtom_key": bool(settings.tomtom_api_key),
        }

    @app.get("/api/bootstrap")
    def api_bootstrap() -> dict[str, Any]:
        return {
            "version": __version__,
            "config": settings.public_dict(),
            "bairros": [
                {"nome": nome, "lat": lat, "lon": lon}
                for nome, lat, lon in INDICE_BAIRROS
            ],
        }

    @app.get("/api/dashboard")
    def api_dashboard(force: bool = Query(default=False)) -> dict[str, Any]:
        """Executa todas as consultas em paralelo com cache TTL por serviço."""
        chave = settings.tomtom_api_key.strip()

        with ThreadPoolExecutor(max_workers=7) as pool:
            f_corredores = pool.submit(consultar_corredores_expressos, chave, force)
            f_clima = pool.submit(consultar_clima_bairros, force)
            f_radar = pool.submit(consultar_radar_nuvens, force)
            f_alerta = pool.submit(consultar_alerta_rio_chuvas, force)
            f_inc = pool.submit(consultar_incidentes_tomtom, chave, force)
            f_cor = pool.submit(consultar_cor_vigilia, force)
            f_news = pool.submit(consultar_noticias_rio, 12, force)

            corredores_data, h_corr = f_corredores.result()
            clima, h_clima = f_clima.result()
            radar, h_radar = f_radar.result()
            alerta_rio, h_alerta = f_alerta.result()
            incidentes, h_tomtom = f_inc.result()
            cor, h_cor = f_cor.result()
            noticias, h_g1 = f_news.result()

        saude = [
            {
                "servico": "Trânsito Google",
                "nivel": "ok",
                "status": "Ao vivo",
                "ms": 0,
                "itens": "PT-BR",
            },
            h_corr,
            h_tomtom,
            h_clima,
            h_alerta,
            h_radar,
            h_g1,
            h_cor,
        ]

        resumo = _montar_resumo_executivo(corredores_data, incidentes, clima, alerta_rio)

        return {
            "version": __version__,
            "atualizado_em": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
            "resumo": resumo,
            "corredores": corredores_data.get("corredores", []),
            "clima": clima,
            "radar": radar,
            "alerta_rio": alerta_rio,
            "incidentes": incidentes,
            "cor": cor,
            "noticias": noticias,
            "saude": saude,
        }

    @app.get("/api/corridors")
    def api_corridors(force: bool = Query(default=False)) -> dict[str, Any]:
        dados, health = consultar_corredores_expressos(settings.tomtom_api_key, force=force)
        return {"dados": dados, "saude": health}

    @app.get("/api/inspect")
    def api_inspect(
        lat: float = Query(..., ge=-23.5, le=-22.4),
        lon: float = Query(..., ge=-44.2, le=-42.6),
        zoom: int = Query(default=14, ge=8, le=20),
    ) -> dict[str, Any]:
        return inspecionar_ponto_via(lat, lon, zoom, settings.tomtom_api_key)

    @app.get("/api/search")
    def api_search(
        q: str = Query(..., min_length=1, max_length=140),
        limit: int = Query(default=7, ge=1, le=12),
    ) -> dict[str, Any]:
        locais = buscar_locais_rio(q, limit=limit, api_key=settings.tomtom_api_key)
        return {
            "ok": bool(locais),
            "locais": locais,
        }

    @app.get("/api/tiles/tomtom/{style}/{z}/{x}/{y}.png", include_in_schema=False)
    def api_tomtom_tile(style: str, z: int, x: int, y: int) -> Response:
        """Proxy seguro de tiles HD 512px da TomTom mantendo a API key oculta no servidor."""
        chave = settings.tomtom_api_key.strip()
        if not chave:
            raise HTTPException(status_code=503, detail="Chave TomTom não configurada")
        if not (0 <= z <= 20 and 0 <= x < (1 << z) and 0 <= y < (1 << z)):
            raise HTTPException(status_code=400, detail="Coordenadas de tile inválidas")

        style_urls = {
            "main": (
                f"https://api.tomtom.com/map/1/tile/basic/main/{z}/{x}/{y}.png"
                f"?tileSize=512&language=pt-BR&key={chave}",
                3600,
            ),
            "night": (
                f"https://api.tomtom.com/map/1/tile/basic/night/{z}/{x}/{y}.png"
                f"?tileSize=512&language=pt-BR&key={chave}",
                3600,
            ),
            "flow_day": (
                f"https://api.tomtom.com/traffic/map/4/tile/flow/relative0/{z}/{x}/{y}.png"
                f"?tileSize=512&key={chave}",
                45,
            ),
            "flow_night": (
                f"https://api.tomtom.com/traffic/map/4/tile/flow/relative0-dark/{z}/{x}/{y}.png"
                f"?tileSize=512&key={chave}",
                45,
            ),
        }
        entry = style_urls.get(style)
        if not entry:
            raise HTTPException(status_code=404, detail="Estilo de tile desconhecido")

        url, max_age = entry
        try:
            r = get_http_session().get(url, timeout=8)
            if r.status_code != 200:
                raise HTTPException(status_code=502, detail=f"TomTom Tile HTTP {r.status_code}")
            return Response(
                content=r.content,
                media_type="image/png",
                headers={"Cache-Control": f"public, max-age={max_age}"},
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=502, detail=type(exc).__name__) from exc

    @app.post("/api/route")
    def api_route(req: RouteRequest) -> dict[str, Any]:
        return calcular_rota(
            o_lat=req.origin_lat,
            o_lon=req.origin_lon,
            d_lat=req.dest_lat,
            d_lon=req.dest_lon,
            api_key=settings.tomtom_api_key,
            avoid_tolls=req.avoid_tolls,
            route_type=req.route_type,
        )

    @app.get("/api/config")
    def api_get_config() -> dict[str, Any]:
        return settings.public_dict()

    @app.post("/api/config")
    def api_update_config(req: ConfigUpdateRequest, request: Request) -> dict[str, Any]:
        # Protecao CSRF leve: navegador de outro site nao pode trocar a chave.
        # Requisicoes locais sem Origin/Referer (scripts, testes) seguem como antes.
        origem = request.headers.get("origin") or request.headers.get("referer")
        if origem:
            from urllib.parse import urlparse
            if urlparse(origem).netloc != request.headers.get("host", ""):
                raise HTTPException(status_code=403, detail="origem nao permitida")
        key_changed = False
        if req.refresh_interval_seconds is not None:
            settings.refresh_interval_seconds = req.refresh_interval_seconds
        if req.tomtom_api_key is not None:
            new_key = req.tomtom_api_key.strip()
            if new_key != settings.tomtom_api_key:
                settings.tomtom_api_key = new_key
                key_changed = True
        if key_changed:
            invalidar_cache_transito()
        if req.persist_env:
            try:
                persist_settings_to_env(settings)
            except OSError as exc:
                logger.exception("Falha ao persistir .env")
                raise HTTPException(
                    status_code=500, detail=f"Falha ao salvar .env: {exc}"
                ) from exc
        return {"ok": True, "config": settings.public_dict()}

    return app


app = create_app()
