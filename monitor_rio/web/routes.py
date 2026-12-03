"""Aplicação FastAPI e endpoints REST do Monitor Trânsito Rio."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from monitor_rio import __version__
from monitor_rio.config import ENV_FILE, FUSO_BR, settings
from monitor_rio.data.rio_locations import INDICE_BAIRROS
from monitor_rio.services.cameras import (
    buscar_cameras,
    carregar_cameras_rio,
    get_cameras_meta,
)
from monitor_rio.services.geocoding import buscar_locais_rio
from monitor_rio.services.news import consultar_noticias_rio
from monitor_rio.services.routing import calcular_rota
from monitor_rio.services.traffic import (
    consultar_cor_vigilia,
    consultar_incidentes_tomtom,
    inspecionar_ponto_via,
)
from monitor_rio.services.weather import (
    consultar_alerta_rio_chuvas,
    consultar_clima_bairros,
    consultar_radar_nuvens,
)

WEB_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"


class RouteRequest(BaseModel):
    origin_lat: float = Field(..., ge=-23.5, le=-22.4)
    origin_lon: float = Field(..., ge=-44.2, le=-42.6)
    dest_lat: float = Field(..., ge=-23.5, le=-22.4)
    dest_lon: float = Field(..., ge=-44.2, le=-42.6)
    avoid_tolls: bool = False
    route_type: str = "fastest"
    api_key: str | None = None


class ConfigUpdateRequest(BaseModel):
    refresh_interval_seconds: int | None = Field(default=None, ge=20, le=120)
    show_cameras_on_start: bool | None = None
    tomtom_api_key: str | None = None
    persist_env: bool = False


def _persistir_env() -> None:
    linhas = [
        f"TOMTOM_API_KEY={settings.tomtom_api_key}",
        f"REFRESH_INTERVAL_SECONDS={settings.refresh_interval_seconds}",
        f"SHOW_CAMERAS_ON_START={'true' if settings.show_cameras_on_start else 'false'}",
        f"HOST={settings.host}",
        f"PORT={settings.port}",
        "",
    ]
    ENV_FILE.write_text("\n".join(linhas), encoding="utf-8")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Monitor Trânsito Rio",
        description="Painel profissional de trânsito, câmeras COR, clima e rotas Waze do Rio de Janeiro.",
        version=__version__,
    )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(TEMPLATES_DIR / "index.html")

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
    def api_dashboard(api_key: str | None = Query(default=None)) -> dict[str, Any]:
        """Executa todas as consultas em paralelo para atualização rápida do painel."""
        chave = (api_key if api_key is not None else settings.tomtom_api_key).strip()

        with ThreadPoolExecutor(max_workers=7) as pool:
            f_cams = pool.submit(carregar_cameras_rio, False)
            f_clima = pool.submit(consultar_clima_bairros)
            f_radar = pool.submit(consultar_radar_nuvens)
            f_alerta = pool.submit(consultar_alerta_rio_chuvas)
            f_inc = pool.submit(consultar_incidentes_tomtom, chave)
            f_cor = pool.submit(consultar_cor_vigilia)
            f_news = pool.submit(consultar_noticias_rio, 12)

            _, h_cams = f_cams.result()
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
            h_tomtom,
            h_cams,
            h_clima,
            h_alerta,
            h_radar,
            h_g1,
            h_cor,
        ]

        return {
            "atualizado_em": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
            "clima": clima,
            "radar": radar,
            "alerta_rio": alerta_rio,
            "incidentes": incidentes,
            "cor": cor,
            "noticias": noticias,
            "cameras_meta": get_cameras_meta(),
            "saude": saude,
        }

    @app.get("/api/cameras")
    def api_cameras(
        refresh: bool = Query(default=False),
        q: str | None = Query(default=None),
        status: str = Query(default="todas"),
        limit: int = Query(default=80, ge=1, le=300),
    ) -> dict[str, Any]:
        """Retorna todas as câmeras (para o mapa) ou pesquisa filtrada (para a lista)."""
        if q is not None or status != "todas":
            if refresh:
                carregar_cameras_rio(force_refresh=True)
            filtradas = buscar_cameras(termo=q or "", status=status, limit=limit)
            return {
                "cameras": filtradas,
                "total_encontradas": len(filtradas),
                "meta": get_cameras_meta(),
            }

        cameras, health = carregar_cameras_rio(force_refresh=refresh)
        return {
            "cameras": cameras,
            "meta": get_cameras_meta(),
            "saude": health,
        }

    @app.get("/api/inspect")
    def api_inspect(
        lat: float = Query(..., ge=-23.5, le=-22.4),
        lon: float = Query(..., ge=-44.2, le=-42.6),
        zoom: int = Query(default=14, ge=8, le=20),
        api_key: str | None = Query(default=None),
    ) -> dict[str, Any]:
        chave = (api_key if api_key is not None else settings.tomtom_api_key).strip()
        return inspecionar_ponto_via(lat, lon, zoom, chave)

    @app.get("/api/search")
    def api_search(
        q: str = Query(..., min_length=1),
        include_cameras: bool = Query(default=True),
    ) -> dict[str, Any]:
        locais = buscar_locais_rio(q, limit=6)
        cams = buscar_cameras(q, limit=5) if include_cameras else []
        return {
            "ok": bool(locais or cams),
            "locais": locais,
            "cameras": cams,
        }

    @app.post("/api/route")
    def api_route(req: RouteRequest) -> dict[str, Any]:
        chave = (req.api_key if req.api_key is not None else settings.tomtom_api_key).strip()
        return calcular_rota(
            o_lat=req.origin_lat,
            o_lon=req.origin_lon,
            d_lat=req.dest_lat,
            d_lon=req.dest_lon,
            api_key=chave,
            avoid_tolls=req.avoid_tolls,
            route_type=req.route_type,
        )

    @app.get("/api/config")
    def api_get_config() -> dict[str, Any]:
        return settings.public_dict()

    @app.post("/api/config")
    def api_update_config(req: ConfigUpdateRequest) -> dict[str, Any]:
        if req.refresh_interval_seconds is not None:
            settings.refresh_interval_seconds = req.refresh_interval_seconds
        if req.show_cameras_on_start is not None:
            settings.show_cameras_on_start = req.show_cameras_on_start
        if req.tomtom_api_key is not None:
            settings.tomtom_api_key = req.tomtom_api_key.strip()
        if req.persist_env:
            try:
                _persistir_env()
            except OSError as e:
                raise HTTPException(status_code=500, detail=f"Falha ao salvar .env: {e}") from e
        return {"ok": True, "config": settings.public_dict()}

    return app


app = create_app()
