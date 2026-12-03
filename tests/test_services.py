"""Testes automatizados dos serviços e endpoints REST do Monitor Trânsito Rio."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from monitor_rio.data.rio_locations import INDICE_BAIRROS, dist_metros
from monitor_rio.services.cameras import _classificar_tipo, _pad_api_id
from monitor_rio.services.geocoding import buscar_locais_rio
from monitor_rio.services.routing import gerar_links_navegacao
from monitor_rio.services.traffic import _normalizar_desc_ptbr
from monitor_rio.web.routes import create_app


def test_haversine_distance_rio() -> None:
    # Centro -> Copacabana (~7.5 km)
    d = dist_metros(-22.9035, -43.1780, -22.9711, -43.1822)
    assert 7000 < d < 8200


def test_pad_api_id_and_camera_type() -> None:
    assert _pad_api_id("1") == "000001"
    assert _pad_api_id("007001") == "007001"
    assert _pad_api_id("CAM-4227") == "004227"
    assert _pad_api_id("") == ""
    assert _classificar_tipo("AV. ATLÂNTICA - FIXA") == "fixa"
    assert _classificar_tipo("COPACABANA VERÃO") == "verao"
    assert _classificar_tipo("PRAÇA PTZ MÓVEL") == "movel"
    assert _classificar_tipo("AV. PRES. VARGAS") == "comum"


def test_ptbr_normalization() -> None:
    assert _normalizar_desc_ptbr("Encerrado/a") == "Via interditada"
    assert _normalizar_desc_ptbr("Obras na estrada") == "Obras na via"
    assert _normalizar_desc_ptbr("Veículo avariado") == "Veículo enguiçado"


def test_waze_links_generation() -> None:
    links = gerar_links_navegacao(-22.9035, -43.1780, -22.9711, -43.1822, avoid_tolls=True)
    assert "waze.com/pt-BR/live-map/directions" in links["waze_directions_url"]
    assert "from=ll.-22.903500%2C-43.178000" in links["waze_directions_url"]
    assert "to=ll.-22.971100%2C-43.182200" in links["waze_directions_url"]
    assert "avoid_tolls=true" in links["waze_app_url"]
    assert "embed.waze.com/pt-BR/iframe" in links["waze_embed_mid_url"]
    assert "google.com/maps/dir/" in links["google_maps_url"]


def test_local_neighborhood_search() -> None:
    assert len(INDICE_BAIRROS) >= 160
    hits = buscar_locais_rio("Del Castilho", limit=5)
    assert hits and hits[0]["nome"] == "Del Castilho"
    assert hits[0]["origem"] == "local"


def test_api_bootstrap_and_static_index() -> None:
    app = create_app()
    client = TestClient(app)

    resp_html = client.get("/")
    assert resp_html.status_code == 200
    assert "Monitor Trânsito Rio" in resp_html.text

    resp_boot = client.get("/api/bootstrap")
    assert resp_boot.status_code == 200
    data = resp_boot.json()
    assert "config" in data
    assert len(data["bairros"]) >= 160


def test_live_cameras_dashboard_and_route() -> None:
    """Teste de integração real: valida >7.000 câmeras, incidentes TomTom e rota Waze."""
    app = create_app()
    client = TestClient(app)

    r_cams = client.get("/api/cameras")
    assert r_cams.status_code == 200
    cams_data = r_cams.json()
    assert len(cams_data["cameras"]) > 7000
    # Confirma padrão oficial de URL com apiId de 6 dígitos
    sample = cams_data["cameras"][0]
    assert len(sample["id"]) == 6
    assert sample["url"].startswith("https://appcor.cor-rio.work/camera/")

    r_dash = client.get("/api/dashboard")
    assert r_dash.status_code == 200
    dash = r_dash.json()
    assert len(dash["clima"]) >= 12
    assert len(dash["alerta_rio"]) >= 25
    assert len(dash["saude"]) == 8

    # Se TomTom key estiver configurada no .env, incidentes devem retornar sem erro 400
    tomtom_health = next(s for s in dash["saude"] if "TomTom" in s["servico"])
    if tomtom_health["nivel"] != "off":
        assert tomtom_health["nivel"] == "ok"

    # Rota Centro -> Copacabana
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
    import sys
    import traceback
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    funcs = [fn for name, fn in list(globals().items()) if name.startswith("test_") and callable(fn)]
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

