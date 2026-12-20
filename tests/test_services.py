"""Testes unitários e de integração do Monitor Trânsito Rio v9.1."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from monitor_rio.config import Settings, persist_settings_to_env
from monitor_rio.data.rio_locations import (
    CORREDORES_EXPRESSOS,
    INDICE_BAIRROS,
    dist_metros,
)
from monitor_rio.http_client import CircuitBreaker, TTLCache
from monitor_rio.services.geocoding import buscar_locais_rio
from monitor_rio.services.routing import gerar_links_navegacao
from monitor_rio.services.traffic import _classificar_fluxo, _normalizar_desc_ptbr
from monitor_rio.web.routes import create_app


def test_haversine_distance_rio() -> None:
    d = dist_metros(-22.9035, -43.1780, -22.9711, -43.1822)
    assert 7000 < d < 8200


def test_ptbr_normalization_and_flow_classification() -> None:
    assert _normalizar_desc_ptbr("Encerrado/a") == "Via interditada"
    assert _normalizar_desc_ptbr("Obras na estrada") == "Obras na via"
    assert _normalizar_desc_ptbr("Veículo avariado") == "Veículo enguiçado"

    txt, _, pct = _classificar_fluxo(60, 60, False)
    assert txt == "Trânsito livre" and pct == 100
    txt_closed, _, pct_closed = _classificar_fluxo(0, 60, True)
    assert txt_closed == "Via interditada" and pct_closed == 0
    txt_slow, _, pct_slow = _classificar_fluxo(10, 60, False)
    assert "Parado" in txt_slow and pct_slow < 25


def test_ttl_cache_and_circuit_breaker() -> None:
    cache = TTLCache(max_size=2)
    calls = {"n": 0}

    def produce() -> int:
        calls["n"] += 1
        return calls["n"]

    assert cache.get_or_compute("k", 5.0, produce) == 1
    assert cache.get_or_compute("k", 5.0, produce) == 1
    assert cache.get_or_compute("k", 5.0, produce, force=True) == 2

    cache.set("short", "ok", 0.02)
    time.sleep(0.04)
    assert cache.get("short") == (False, None)

    cb = CircuitBreaker("test", failure_threshold=2, cooldown_seconds=30.0)
    assert cb.is_open()[0] is False
    cb.record_failure("SSLError")
    assert cb.is_open()[0] is False
    cb.record_failure("SSLError")
    opened, remaining, err = cb.is_open()
    assert opened is True and remaining > 0 and err == "SSLError"
    cb.reset()
    assert cb.is_open()[0] is False


def test_atomic_env_persistence_preserves_comments() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        env_path = Path(tmp) / ".env"
        env_path.write_text("# Comentario\nEXTRA_VAR=abc\nPORT=9000\n", encoding="utf-8")
        cfg = Settings(
            tomtom_api_key="KEY123",
            refresh_interval_seconds=60,
            host="127.0.0.1",
            port=8000,
        )
        persist_settings_to_env(cfg, path=env_path)
        content = env_path.read_text(encoding="utf-8")
        assert "# Comentario" in content
        assert "EXTRA_VAR=abc" in content
        assert "PORT=8000" in content
        assert "REFRESH_INTERVAL_SECONDS=60" in content


def test_waze_links_generation() -> None:
    links = gerar_links_navegacao(-22.9035, -43.1780, -22.9711, -43.1822, avoid_tolls=True)
    assert "waze.com/pt-BR/live-map/directions" in links["waze_directions_url"]
    assert "from=ll.-22.903500%2C-43.178000" in links["waze_directions_url"]
    assert "to=ll.-22.971100%2C-43.182200" in links["waze_directions_url"]
    assert "avoid_tolls=true" in links["waze_app_url"]
    assert "embed.waze.com/pt-BR/iframe" in links["waze_embed_mid_url"]
    assert "google.com/maps/dir/" in links["google_maps_url"]


def test_local_neighborhood_and_static_catalogs() -> None:
    assert len(INDICE_BAIRROS) >= 160
    assert len(CORREDORES_EXPRESSOS) == 8
    hits = buscar_locais_rio("Del Castilho", limit=5)
    assert hits and hits[0]["nome"] == "Del Castilho"
    assert hits[0]["origem"] == "local"


def test_api_health_security_headers_and_bootstrap() -> None:
    app = create_app()
    client = TestClient(app)

    resp_html = client.get("/")
    assert resp_html.status_code == 200
    assert "Monitor Trânsito Rio" in resp_html.text
    assert resp_html.headers.get("x-content-type-options") == "nosniff"
    assert resp_html.headers.get("x-frame-options") == "SAMEORIGIN"
    assert "no-cache" in (resp_html.headers.get("cache-control") or "")

    resp_health = client.get("/api/health")
    assert resp_health.status_code == 200
    assert resp_health.json()["status"] == "ok"

    resp_boot = client.get("/api/bootstrap")
    assert resp_boot.status_code == 200
    data = resp_boot.json()
    assert data["version"] == "9.2.0"
    assert len(data["bairros"]) >= 160

    # Valida busca estilo Google Maps (rua + número exato + POI)
    r_addr = client.get("/api/search", params={"q": "Rua Vinte e Quatro de Maio 1347"})
    assert r_addr.status_code == 200
    addr_data = r_addr.json()
    assert addr_data["ok"] is True and len(addr_data["locais"]) >= 1
    first = addr_data["locais"][0]
    assert "1347" in first["nome"] or "Vinte e Quatro" in first["nome"]
    assert first["zoom"] >= 16

    # Valida proxy seguro de tiles HD 512px da TomTom (quando chave está configurada)
    if data["config"]["has_tomtom_key"]:
        r_tile = client.get("/api/tiles/tomtom/night/14/6226/9263.png")
        assert r_tile.status_code == 200
        assert r_tile.headers.get("content-type") == "image/png"
        assert r_tile.content[:8] == b"\x89PNG\r\n\x1a\n"
        width = int.from_bytes(r_tile.content[16:20], "big")
        assert width == 512

    # Garante validação anti-SSRF / estilo inválido no proxy de tiles
    r_bad_tile = client.get("/api/tiles/tomtom/invalido/14/6226/9263.png")
    assert r_bad_tile.status_code in {404, 503}


def test_live_corridors_dashboard_and_route() -> None:
    """Teste de integração real: 8 corredores, incidentes, Alerta Rio, radar e rota Waze."""
    app = create_app()
    client = TestClient(app)

    r_dash = client.get("/api/dashboard")
    assert r_dash.status_code == 200
    dash = r_dash.json()
    assert len(dash["clima"]) >= 12
    assert len(dash["alerta_rio"]) >= 25
    assert len(dash["saude"]) == 8
    assert "resumo" in dash
    assert dash["radar"] is None or len(dash["radar"].get("frames", [])) >= 1

    tomtom_health = next(s for s in dash["saude"] if "TomTom" in s["servico"])
    if tomtom_health["nivel"] != "off":
        assert tomtom_health["nivel"] == "ok"
        assert len(dash["corredores"]) == 8
        assert dash["resumo"]["indice_fluidez"] is not None

    r_route = client.post(
        "/api/route",
        json={
            "origin_lat": -22.9035,
            "origin_lon": -43.1780,
            "dest_lat": -22.9711,
            "dest_lon": -43.1822,
            "avoid_tolls": False,
            "route_type": "fastest",
        },
    )
    assert r_route.status_code == 200
    rt = r_route.json()
    assert rt["ok"] is True
    assert len(rt["rotas"]) >= 1
    assert rt["rotas"][0]["distancia_km"] > 5
    assert "waze.com/pt-BR/live-map/directions" in rt["links"]["waze_directions_url"]


if __name__ == "__main__":
    import traceback

    funcs = [
        fn
        for name, fn in list(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    failures = 0
    for fn in funcs:
        try:
            fn()
            print(f"PASS: {fn.__name__}")
        except Exception:
            failures += 1
            print(f"FAIL: {fn.__name__}")
            traceback.print_exc()
    print(f"\nResultado: {len(funcs) - failures}/{len(funcs)} testes aprovados.")
    raise SystemExit(1 if failures else 0)
