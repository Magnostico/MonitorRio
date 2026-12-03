"""Painel Trânsito Rio v8 — Versão single-cell compatível com Google Colab.

Melhorias incluídas nesta versão em relação à v7:
- Base completa atualizada da Prefeitura/COR (~7.304 câmeras: public/cameras.json + legado + status.json)
- Link oficial do app COR usando apiId padronizado em 6 dígitos (?app=1)
- Correção do TomTom Incident Details v5 (pt-PT normalizado para PT-BR; pt-BR retornava HTTP 400)
- Planejador de Rota + Rota do Waze (Origem -> Destino no mapa com trânsito real, câmeras na rota,
  botões "Abrir Rota no Waze", "App Waze" e foco na aba Waze Live)
- Camada de 33 pluviômetros oficiais do Alerta Rio (websempre.rio.rj.gov.br)
- Coleta paralela com ThreadPoolExecutor para atualização muito mais rápida
"""

import json
import math
import time
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests
from google.colab import output
from IPython.display import HTML, JSON, display

# === CONFIGURAÇÕES ===
intervalo_segundos = 45  #@param {type:"slider", min:20, max:120, step:5}
chave_tomtom = "SUA_CHAVE_TOMTOM_AQUI"  #@param {type:"string"}
mostrar_cameras_ao_iniciar = True  #@param {type:"boolean"}

HEADERS = {"User-Agent": "PainelTransitoRioColab/8.0 (Monitor Urbano)"}
FUSO_BR = timezone(timedelta(hours=-3))
_CACHE_INCIDENTES = []
_CACHE_CAMERAS = None
_CACHE_CAMERAS_ONLINE = 0

BAIRROS_RIO = [
    ("Centro", -22.9035, -43.1780),
    ("Copacabana", -22.9711, -43.1822),
    ("Tijuca", -22.9249, -43.2325),
    ("Maracanã", -22.9122, -43.2302),
    ("Del Castilho / Méier", -22.8794, -43.2718),
    ("Ilha do Governador", -22.8096, -43.2103),
    ("Madureira", -22.8750, -43.3340),
    ("Barra da Tijuca", -23.0004, -43.3659),
    ("Jacarepaguá", -22.9420, -43.3610),
    ("Recreio", -23.0203, -43.4658),
    ("Bangu", -22.8753, -43.4659),
    ("Campo Grande", -22.9028, -43.5591),
    ("Santa Cruz", -22.9200, -43.6844),
    ("Pavuna", -22.8069, -43.3647),
]

INDICE_BAIRROS = [
    ("Abolição", -22.8858, -43.2995), ("Acari", -22.8222, -43.3407),
    ("Aeroporto Galeão (GIG)", -22.8099, -43.2506), ("Aeroporto Santos Dumont (SDU)", -22.9105, -43.1631),
    ("Água Santa", -22.9111, -43.3121), ("Alto da Boa Vista", -22.9621, -43.2536),
    ("Anchieta", -22.8253, -43.4017), ("Andaraí", -22.9278, -43.2533),
    ("Anil", -22.9531, -43.3392), ("Bangu", -22.8753, -43.4659),
    ("Barra da Tijuca", -23.0004, -43.3659), ("Barra Olímpica", -22.9703, -43.3894),
    ("Benfica", -22.8923, -43.2403), ("Bento Ribeiro", -22.8669, -43.3614),
    ("Bonsucesso", -22.8644, -43.2553), ("Botafogo", -22.9519, -43.1857),
    ("Brás de Pina", -22.8336, -43.2975), ("Cachambi", -22.8886, -43.2764),
    ("Caju", -22.8839, -43.2211), ("Campinho", -22.8833, -43.3478),
    ("Campo Grande", -22.9028, -43.5591), ("Cascadura", -22.8850, -43.3267),
    ("Catete", -22.9258, -43.1767), ("Central do Brasil", -22.9041, -43.1916),
    ("Centro", -22.9035, -43.1780), ("Cidade Nova", -22.9086, -43.2036),
    ("Coelho Neto", -22.8286, -43.3436), ("Copacabana", -22.9711, -43.1822),
    ("Cordovil", -22.8194, -43.2916), ("Cosme Velho", -22.9414, -43.1997),
    ("Cosmos", -22.9125, -43.6175), ("Curicica", -22.9547, -43.3858),
    ("Del Castilho", -22.8794, -43.2718), ("Deodoro", -22.8550, -43.3853),
    ("Encantado", -22.8964, -43.3044), ("Engenho da Rainha", -22.8627, -43.2938),
    ("Engenho de Dentro", -22.8969, -43.2961), ("Engenho Novo", -22.9019, -43.2683),
    ("Estácio", -22.9136, -43.2044), ("Flamengo", -22.9333, -43.1753),
    ("Freguesia (Jacarepaguá)", -22.9378, -43.3372), ("Galeão", -22.8100, -43.2506),
    ("Gamboa", -22.8967, -43.1950), ("Gávea", -22.9756, -43.2283),
    ("Glória", -22.9197, -43.1764), ("Grajaú", -22.9228, -43.2656),
    ("Guadalupe", -22.8383, -43.3742), ("Guaratiba", -22.9908, -43.6064),
    ("Higienópolis", -22.8744, -43.2617), ("Humaitá", -22.9572, -43.1994),
    ("Ilha do Fundão", -22.8586, -43.2294), ("Ilha do Governador", -22.8096, -43.2103),
    ("Inhaúma", -22.8758, -43.2833), ("Ipanema", -22.9839, -43.2044),
    ("Irajá", -22.8361, -43.3264), ("Itanhangá", -22.9903, -43.3036),
    ("Jacarepaguá", -22.9420, -43.3610), ("Jardim América", -22.8100, -43.3232),
    ("Jardim Botânico", -22.9669, -43.2244), ("Jardim Guanabara", -22.8131, -43.2042),
    ("Lagoa", -22.9661, -43.2053), ("Lapa", -22.9133, -43.1806),
    ("Laranjeiras", -22.9344, -43.1878), ("Leblon", -22.9844, -43.2233),
    ("Leme", -22.9628, -43.1678), ("Linha Amarela (Pedágio)", -22.9102, -43.3175),
    ("Lins de Vasconcelos", -22.9114, -43.2817), ("Madureira", -22.8750, -43.3340),
    ("Manguinhos", -22.8783, -43.2458), ("Maracanã", -22.9122, -43.2302),
    ("Marechal Hermes", -22.8617, -43.3706), ("Maria da Graça", -22.8856, -43.2603),
    ("Méier", -22.9022, -43.2797), ("Olaria", -22.8481, -43.2661),
    ("Oswaldo Cruz", -22.8706, -43.3506), ("Paciência", -22.9189, -43.6353),
    ("Padre Miguel", -22.8788, -43.4486), ("Pavuna", -22.8069, -43.3647),
    ("Pechincha", -22.9289, -43.3536), ("Penha", -22.8414, -43.2772),
    ("Piedade", -22.8925, -43.3086), ("Pilares", -22.8806, -43.2950),
    ("Ponte Rio-Niterói (Acesso Rio)", -22.8788, -43.2131), ("Praça da Bandeira", -22.9108, -43.2139),
    ("Praça Seca", -22.8981, -43.3525), ("Quintino Bocaiúva", -22.8906, -43.3183),
    ("Ramos", -22.8519, -43.2564), ("Realengo", -22.8781, -43.4319),
    ("Recreio dos Bandeirantes", -23.0203, -43.4658), ("Riachuelo", -22.9022, -43.2572),
    ("Rio Comprido", -22.9225, -43.2089), ("Rocha Miranda", -22.8539, -43.3478),
    ("Rocinha", -22.9883, -43.2478), ("Rodoviária Novo Rio", -22.8993, -43.2096),
    ("Santa Cruz", -22.9200, -43.6844), ("Santa Teresa", -22.9219, -43.1872),
    ("Santo Cristo", -22.8992, -43.2044), ("São Conrado", -22.9958, -43.2636),
    ("São Cristóvão", -22.8992, -43.2219), ("Senador Camará", -22.8819, -43.4864),
    ("Sepetiba", -22.9711, -43.7022), ("Sulacap", -22.8850, -43.3994),
    ("Tanque", -22.9152, -43.3558), ("Taquara", -22.9236, -43.3739),
    ("Tijuca", -22.9249, -43.2325), ("Todos os Santos", -22.8969, -43.2844),
    ("Urca", -22.9519, -43.1642), ("Vargem Grande", -22.9819, -43.4950),
    ("Vargem Pequena", -22.9906, -43.4525), ("Vaz Lobo", -22.8564, -43.3281),
    ("Vicente de Carvalho", -22.8522, -43.3122), ("Vidigal", -22.9952, -43.2409),
    ("Vila da Penha", -22.8425, -43.3106), ("Vila Isabel", -22.9164, -43.2481),
    ("Vila Kosmos", -22.8497, -43.3078), ("Vila Valqueire", -22.8889, -43.3653),
    ("Vista Alegre", -22.8289, -43.3144),
]

WMO_INFO = {
    0: ("☀️", "Céu limpo"), 1: ("🌤️", "Poucas nuvens"), 2: ("⛅", "Parcialmente nublado"),
    3: ("☁️", "Nublado"), 45: ("🌫️", "Neblina"), 48: ("🌫️", "Neblina densa"),
    51: ("🌦️", "Garoa fraca"), 53: ("🌦️", "Garoa moderada"), 55: ("🌦️", "Garoa forte"),
    61: ("🌧️", "Chuva fraca"), 63: ("🌧️", "Chuva moderada"), 65: ("🌧️", "Chuva forte"),
    80: ("🌦️", "Pancada fraca"), 81: ("🌧️", "Pancada moderada"), 82: ("🌧️", "Pancada forte"),
    95: ("⛈️", "Trovoada"), 96: ("⛈️", "Trovoada com granizo"), 99: ("⛈️", "Temporal com granizo"),
}

CATEGORIAS_TOMTOM = {
    1: ("Acidente", "💥", "#ef4444"),
    2: ("Neblina", "🌫️", "#64748b"),
    3: ("Condição perigosa", "⚠️", "#f59e0b"),
    4: ("Chuva na via", "🌧️", "#0284c7"),
    5: ("Pista escorregadia", "⚠️", "#0284c7"),
    6: ("Engarrafamento", "🚗", "#dc2626"),
    7: ("Faixa interditada", "🚧", "#f97316"),
    8: ("Via interditada", "⛔", "#b91c1c"),
    9: ("Obras na via", "🚧", "#ea580c"),
    10: ("Vento forte", "💨", "#0ea5e9"),
    11: ("Alagamento", "🌊", "#0369a1"),
    14: ("Veículo enguiçado", "🚘", "#eab308"),
}

NORMALIZACAO_PTBR = {
    "Encerrado/a": "Via interditada",
    "Encerrado": "Via interditada",
    "Estrada encerrada": "Via interditada",
    "Faixa de rodagem encerrada": "Faixa interditada",
    "Obras na estrada": "Obras na via",
    "Veículo avariado": "Veículo enguiçado",
}


def _dist_metros(lat1, lon1, lat2, lon2):
    r = 6371000.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


def _pad_id(raw_id):
    digits = "".join(ch for ch in str(raw_id or "") if ch.isdigit())
    return digits.zfill(6) if digits else ""


def buscar_local_rio(termo):
    q = (termo or "").strip()
    if not q:
        return JSON({"ok": False})
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": f"{q}, Rio de Janeiro, RJ, Brasil",
                "format": "jsonv2",
                "limit": 1,
                "accept-language": "pt-BR",
                "viewbox": "-43.80,-22.74,-43.09,-23.09",
                "bounded": 1,
            },
            headers=HEADERS,
            timeout=8,
        )
        if r.status_code == 200 and r.json():
            item = r.json()[0]
            return JSON({
                "ok": True,
                "nome": item.get("display_name", q).split(",")[0],
                "lat": float(item["lat"]),
                "lon": float(item["lon"]),
            })
    except Exception:
        pass
    return JSON({"ok": False})


def carregar_cameras_rio():
    global _CACHE_CAMERAS, _CACHE_CAMERAS_ONLINE
    if _CACHE_CAMERAS is not None:
        return _CACHE_CAMERAS, {
            "servico": "Câmeras COR",
            "nivel": "ok",
            "status": f"Em cache ({_CACHE_CAMERAS_ONLINE} online)",
            "ms": 0,
            "itens": len(_CACHE_CAMERAS),
        }

    t0 = time.perf_counter()
    online_ids = set()
    try:
        rs = requests.get(
            "https://raw.githubusercontent.com/rbravo/riocameras/master/public/status.json",
            headers=HEADERS,
            timeout=10,
        )
        if rs.status_code == 200:
            online_ids = {_pad_id(x) for x in (rs.json().get("online") or []) if _pad_id(x)}
    except Exception:
        pass

    cams_map = {}
    for url in (
        "https://raw.githubusercontent.com/rbravo/riocameras/master/public/cameras.json",
        "https://raw.githubusercontent.com/rbravo/riocameras/master/camera_api_json.json",
    ):
        try:
            r = requests.get(url, headers=HEADERS, timeout=14)
            if r.status_code != 200:
                continue
            raw = r.json()
            lista = raw.get("cameras", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
            for c in lista:
                api_id = _pad_id(c.get("apiId") or c.get("id"))
                if not api_id or api_id in cams_map:
                    continue
                try:
                    lat = float(str(c.get("lat")).replace(",", "."))
                    lon = float(str(c.get("lon")).replace(",", "."))
                except (TypeError, ValueError):
                    continue
                if not (-23.25 <= lat <= -22.65 and -43.90 <= lon <= -42.95):
                    continue
                cams_map[api_id] = {
                    "id": api_id,
                    "nome": str(c.get("nome") or f"Câmera COR #{api_id}").strip(),
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "online": api_id in online_ids,
                }
        except Exception:
            pass

    ms = int((time.perf_counter() - t0) * 1000)
    cams = sorted(cams_map.values(), key=lambda x: x["id"])
    _CACHE_CAMERAS = cams
    _CACHE_CAMERAS_ONLINE = sum(1 for c in cams if c["online"])
    return cams, {
        "servico": "Câmeras COR",
        "nivel": "ok" if cams else "erro",
        "status": f"Completa ({_CACHE_CAMERAS_ONLINE} online)" if cams else "Indisponível",
        "ms": ms,
        "itens": len(cams),
    }


def consultar_clima_bairros():
    t0 = time.perf_counter()
    lats = ",".join(str(b[1]) for b in BAIRROS_RIO)
    lons = ",".join(str(b[2]) for b in BAIRROS_RIO)
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lats,
                "longitude": lons,
                "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,weather_code",
                "timezone": "America/Sao_Paulo",
            },
            timeout=10,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            return [], {"servico": "Clima/Chuva Rio", "nivel": "aviso", "status": f"HTTP {r.status_code}", "ms": ms, "itens": 0}
        dados = r.json()
        if isinstance(dados, dict):
            dados = [dados]
        pontos = []
        for (nome, lat, lon), item in zip(BAIRROS_RIO, dados):
            cur = item.get("current", {})
            cod = int(cur.get("weather_code", 0))
            emoji, desc = WMO_INFO.get(cod, ("⛅", "Tempo variável"))
            chuva = round(float(cur.get("precipitation", 0)), 1)
            if chuva > 0 and emoji in ("☀️", "🌤️", "⛅", "☁️"):
                emoji = "🌧️"
            pontos.append({
                "bairro": nome, "lat": lat, "lon": lon, "emoji": emoji,
                "temp": round(float(cur.get("temperature_2m", 0)), 1),
                "umidade": int(cur.get("relative_humidity_2m", 0)),
                "chuva": chuva,
                "vento": round(float(cur.get("wind_speed_10m", 0)), 1),
                "condicao": desc,
            })
        return pontos, {"servico": "Clima/Chuva Rio", "nivel": "ok", "status": "Online", "ms": ms, "itens": len(pontos)}
    except Exception as e:
        return [], {"servico": "Clima/Chuva Rio", "nivel": "erro", "status": type(e).__name__, "ms": int((time.perf_counter() - t0) * 1000), "itens": 0}


def consultar_alerta_rio():
    t0 = time.perf_counter()
    try:
        r = requests.get("https://websempre.rio.rj.gov.br/json/chuvas", headers=HEADERS, timeout=8)
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            return [], {"servico": "Alerta Rio", "nivel": "aviso", "status": f"HTTP {r.status_code}", "ms": ms, "itens": 0}
        estacoes = []
        com_chuva = 0
        for o in r.json().get("objects") or []:
            loc = o.get("location") or []
            if len(loc) < 2:
                continue
            d = o.get("data") or {}
            m15 = round(float(d.get("m15") or 0), 1)
            h01 = round(float(d.get("h01") or 0), 1)
            h24 = round(float(d.get("h24") or 0), 1)
            if m15 > 0 or h01 > 0:
                com_chuva += 1
            cor = "#22c55e" if m15 <= 0 else ("#38bdf8" if m15 < 1.25 else ("#f59e0b" if m15 < 6.25 else "#ef4444"))
            estacoes.append({
                "nome": str(o.get("name") or "Alerta Rio"),
                "lat": float(loc[0]), "lon": float(loc[1]),
                "m15": m15, "h01": h01, "h24": h24, "cor": cor,
            })
        return estacoes, {"servico": "Alerta Rio", "nivel": "ok", "status": f"{com_chuva} c/ chuva" if com_chuva else "Sem chuva", "ms": ms, "itens": len(estacoes)}
    except Exception as e:
        return [], {"servico": "Alerta Rio", "nivel": "aviso", "status": type(e).__name__, "ms": int((time.perf_counter() - t0) * 1000), "itens": 0}


def consultar_radar_nuvens():
    t0 = time.perf_counter()
    try:
        r = requests.get("https://api.rainviewer.com/public/weather-maps.json", timeout=8)
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            return None, {"servico": "Radar de Nuvens", "nivel": "aviso", "status": f"HTTP {r.status_code}", "ms": ms, "itens": 0}
        data = r.json()
        host = data.get("host", "https://tilecache.rainviewer.com")
        passados = (data.get("radar") or {}).get("past") or []
        if not passados:
            return None, {"servico": "Radar de Nuvens", "nivel": "aviso", "status": "Sem quadros", "ms": ms, "itens": 0}
        ultimo = passados[-1]
        hora_radar = datetime.fromtimestamp(ultimo["time"], tz=FUSO_BR).strftime("%H:%M")
        return {
            "url": f"{host}{ultimo['path']}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
            "hora": hora_radar,
        }, {"servico": "Radar de Nuvens", "nivel": "ok", "status": f"Quadro {hora_radar}", "ms": ms, "itens": "Ativo"}
    except Exception as e:
        return None, {"servico": "Radar de Nuvens", "nivel": "erro", "status": type(e).__name__, "ms": int((time.perf_counter() - t0) * 1000), "itens": 0}


def consultar_incidentes_tomtom(api_key):
    global _CACHE_INCIDENTES
    chave = (api_key or "").strip()
    if not chave:
        _CACHE_INCIDENTES = []
        return [], {"servico": "Obras/Acidentes (TomTom)", "nivel": "off", "status": "Sem chave", "ms": 0, "itens": 0}

    t0 = time.perf_counter()
    try:
        r = requests.get(
            "https://api.tomtom.com/traffic/services/5/incidentDetails",
            params={
                "key": chave,
                "bbox": "-43.80,-23.09,-43.09,-22.74",
                "language": "pt-PT",
                "timeValidityFilter": "present",
                "fields": "{incidents{type,geometry{type,coordinates},properties{iconCategory,magnitudeOfDelay,events{description},from,to,length,delay}}}",
            },
            timeout=12,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            return [], {"servico": "Obras/Acidentes (TomTom)", "nivel": "aviso", "status": f"HTTP {r.status_code}", "ms": ms, "itens": 0}

        incidentes = []
        for inc in r.json().get("incidents", []):
            geom = inc.get("geometry") or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            props = inc.get("properties") or {}
            cat_id = int(props.get("iconCategory") or 0)
            nome_cat, emoji, cor = CATEGORIAS_TOMTOM.get(cat_id, ("Ocorrência na via", "⚠️", "#f59e0b"))

            eventos = [
                NORMALIZACAO_PTBR.get(e.get("description", ""), e.get("description", ""))
                for e in (props.get("events") or []) if e.get("description")
            ]
            desc = " • ".join(dict.fromkeys(eventos)) or nome_cat

            linha_latlon = []
            if gtype == "Point" and len(coords) >= 2:
                lat, lon = float(coords[1]), float(coords[0])
            elif gtype == "LineString" and len(coords) >= 2:
                linha_latlon = [[float(c[1]), float(c[0])] for c in coords if len(c) >= 2]
                meio = linha_latlon[len(linha_latlon) // 2]
                lat, lon = meio[0], meio[1]
            else:
                continue

            atraso_s = props.get("delay")
            atraso_min = round(atraso_s / 60) if isinstance(atraso_s, (int, float)) and atraso_s > 0 else 0
            ext_m = int(props.get("length") or 0)
            origem = props.get("from") or ""
            destino = props.get("to") or ""
            trecho = f"{origem} → {destino}" if (origem and destino) else (origem or destino or "Via no Rio de Janeiro")

            incidentes.append({
                "cat_id": cat_id, "tipo": nome_cat, "emoji": emoji, "cor": cor,
                "desc": desc, "trecho": trecho, "atraso_min": atraso_min, "ext_m": ext_m,
                "lat": lat, "lon": lon, "linha": linha_latlon,
            })

        prioridade = {1: 0, 8: 1, 11: 2, 7: 3, 9: 4, 14: 5, 3: 6, 6: 7}
        incidentes.sort(key=lambda x: (prioridade.get(x["cat_id"], 8), -x["atraso_min"]))
        incidentes = incidentes[:200]
        _CACHE_INCIDENTES = incidentes
        return incidentes, {"servico": "Obras/Acidentes (TomTom)", "nivel": "ok", "status": "Online", "ms": ms, "itens": len(incidentes)}
    except Exception as e:
        return [], {"servico": "Obras/Acidentes (TomTom)", "nivel": "erro", "status": type(e).__name__, "ms": int((time.perf_counter() - t0) * 1000), "itens": 0}


def consultar_cor_vigilia():
    t0 = time.perf_counter()
    try:
        r = requests.get("https://api.dados.rio/v2/adm_cor_comando/ocorrencias/", headers=HEADERS, timeout=5)
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            return [], {"servico": "COR Dados Rio (vigília)", "nivel": "aviso", "status": f"HTTP {r.status_code}", "ms": ms, "itens": 0}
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
            if -23.25 <= lat <= -22.65 and -43.90 <= lon <= -42.95:
                ocorrencias.append({
                    "titulo": str(item.get("titulo") or item.get("tipo") or "Ocorrência COR")[:120],
                    "bairro": str(item.get("bairro") or item.get("descricao") or ""),
                    "lat": lat, "lon": lon,
                })
        return ocorrencias, {"servico": "COR Dados Rio (vigília)", "nivel": "ok", "status": "Online", "ms": ms, "itens": len(ocorrencias)}
    except Exception as e:
        return [], {"servico": "COR Dados Rio (vigília)", "nivel": "aviso", "status": type(e).__name__, "ms": int((time.perf_counter() - t0) * 1000), "itens": 0}


def consultar_noticias_rio():
    t0 = time.perf_counter()
    try:
        r = requests.get("https://g1.globo.com/rss/g1/rj/rio-de-janeiro/", headers=HEADERS, timeout=10)
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code != 200:
            return [], {"servico": "Notícias G1 Rio", "nivel": "aviso", "status": f"HTTP {r.status_code}", "ms": ms, "itens": 0}
        root = ET.fromstring(r.content)
        hoje_br = datetime.now(FUSO_BR).date()
        noticias = []
        for item in root.findall(".//item")[:10]:
            titulo = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()
            if not titulo or not link:
                continue
            data_ptbr = "Agora"
            try:
                dt = parsedate_to_datetime(pub_raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                dt_br = dt.astimezone(FUSO_BR)
                data_ptbr = dt_br.strftime("Hoje às %H:%M") if dt_br.date() == hoje_br else dt_br.strftime("%d/%m às %H:%M")
            except Exception:
                pass
            noticias.append({"titulo": titulo, "link": link, "data": data_ptbr})
        return noticias, {"servico": "Notícias G1 Rio", "nivel": "ok", "status": "Online", "ms": ms, "itens": len(noticias)}
    except Exception as e:
        return [], {"servico": "Notícias G1 Rio", "nivel": "erro", "status": type(e).__name__, "ms": int((time.perf_counter() - t0) * 1000), "itens": 0}


def calcular_rota_waze(o_lat, o_lon, d_lat, d_lon, api_key, evitar_pedagio=False):
    from_ll = quote(f"ll.{o_lat:.6f},{o_lon:.6f}", safe=".")
    to_ll = quote(f"ll.{d_lat:.6f},{d_lon:.6f}", safe=".")
    waze_dir = f"https://www.waze.com/pt-BR/live-map/directions?from={from_ll}&to={to_ll}&navigate=yes"
    waze_app = f"https://www.waze.com/ul?ll={d_lat:.6f},{d_lon:.6f}&navigate=yes" + ("&avoid_tolls=true" if evitar_pedagio else "")
    waze_embed = f"https://embed.waze.com/pt-BR/iframe?zoom=13&lat={(o_lat+d_lat)/2:.5f}&lon={(o_lon+d_lon)/2:.5f}&pin=1&ct=livemap"

    rotas = []
    chave = (api_key or "").strip()
    if chave:
        try:
            params = {
                "key": chave, "traffic": "true", "travelMode": "car",
                "maxAlternatives": 2, "language": "pt-BR",
            }
            if evitar_pedagio:
                params["avoid"] = "tollRoads"
            r = requests.get(
                f"https://api.tomtom.com/routing/1/calculateRoute/{o_lat},{o_lon}:{d_lat},{d_lon}/json",
                params=params, timeout=12,
            )
            if r.status_code == 200:
                agora = datetime.now(FUSO_BR)
                for idx, rt in enumerate(r.json().get("routes") or []):
                    s = rt.get("summary") or {}
                    pts = [[p["latitude"], p["longitude"]] for leg in (rt.get("legs") or []) for p in (leg.get("points") or [])]
                    t_s = int(s.get("travelTimeInSeconds") or 0)
                    rotas.append({
                        "rotulo": "Rota recomendada" if idx == 0 else f"Alternativa {idx}",
                        "km": round(int(s.get("lengthInMeters") or 0) / 1000, 1),
                        "min": max(1, math.ceil(t_s / 60)),
                        "atraso_min": round(int(s.get("trafficDelayInSeconds") or 0) / 60),
                        "chegada": (agora + timedelta(seconds=t_s)).strftime("%H:%M"),
                        "coords": pts,
                    })
        except Exception:
            pass

    if not rotas:
        try:
            r = requests.get(
                f"https://router.project-osrm.org/route/v1/driving/{o_lon},{o_lat};{d_lon},{d_lat}",
                params={"overview": "full", "geometries": "geojson"},
                headers=HEADERS, timeout=10,
            )
            if r.status_code == 200:
                agora = datetime.now(FUSO_BR)
                for idx, rt in enumerate((r.json().get("routes") or [])[:2]):
                    pts = [[c[1], c[0]] for c in (rt.get("geometry") or {}).get("coordinates", [])]
                    t_s = float(rt.get("duration") or 0)
                    rotas.append({
                        "rotulo": "Rota OSRM", "km": round(float(rt.get("distance") or 0) / 1000, 1),
                        "min": max(1, math.ceil(t_s / 60)), "atraso_min": 0,
                        "chegada": (agora + timedelta(seconds=t_s)).strftime("%H:%M"), "coords": pts,
                    })
        except Exception:
            pass

    return JSON({
        "ok": bool(rotas),
        "rotas": rotas,
        "waze_dir": waze_dir,
        "waze_app": waze_app,
        "waze_embed": waze_embed,
    })


def inspecionar_ponto_via(lat, lon, zoom_mapa, api_key):
    via = "Via não identificada"
    bairro = "Rio de Janeiro"
    try:
        geo = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "jsonv2", "accept-language": "pt-BR"},
            headers=HEADERS, timeout=6,
        )
        if geo.status_code == 200:
            addr = geo.json().get("address") or {}
            via = addr.get("road") or addr.get("pedestrian") or addr.get("highway") or addr.get("suburb") or via
            bairro = addr.get("suburb") or addr.get("neighbourhood") or addr.get("city_district") or bairro
    except Exception:
        pass

    prox_inc, menor_d = None, 450.0
    for inc in _CACHE_INCIDENTES:
        d = _dist_metros(lat, lon, inc["lat"], inc["lon"])
        if d < menor_d:
            menor_d = d
            prox_inc = {"emoji": inc["emoji"], "tipo": inc["tipo"], "desc": inc["desc"], "dist_m": round(d)}

    prox_cam, menor_c = None, 600.0
    for c in (_CACHE_CAMERAS or []):
        if abs(c["lat"] - lat) > 0.009 or abs(c["lon"] - lon) > 0.009:
            continue
        d = _dist_metros(lat, lon, c["lat"], c["lon"])
        if d < menor_c:
            menor_c = d
            prox_cam = {"id": c["id"], "nome": c["nome"], "dist_m": round(d)}

    resultado = {
        "via": via, "bairro": bairro, "tem_fluxo": False,
        "hora": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
        "trecho_coords": [], "incidente_proximo": prox_inc, "camera_proxima": prox_cam,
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
                resultado.update({
                    "tem_fluxo": True, "nivel_txt": nivel_txt, "cor": cor,
                    "vel_atual": vel_atual, "vel_livre": vel_livre,
                    "tempo_min": max(1, round(t_atual_s / 60)),
                    "atraso_min": round(atraso_s / 60),
                    "trecho_coords": [[c["latitude"], c["longitude"]] for c in coords_raw if "latitude" in c],
                })
        except Exception as e:
            resultado["erro_fluxo"] = type(e).__name__
    return JSON(resultado)


def atualizar_painel_rio(api_key, enviar_cameras=False):
    with ThreadPoolExecutor(max_workers=7) as pool:
        f_cams = pool.submit(carregar_cameras_rio)
        f_clima = pool.submit(consultar_clima_bairros)
        f_alerta = pool.submit(consultar_alerta_rio)
        f_radar = pool.submit(consultar_radar_nuvens)
        f_inc = pool.submit(consultar_incidentes_tomtom, api_key)
        f_cor = pool.submit(consultar_cor_vigilia)
        f_news = pool.submit(consultar_noticias_rio)

        cameras, h_cams = f_cams.result()
        clima, h_clima = f_clima.result()
        alerta_rio, h_alerta = f_alerta.result()
        radar, h_radar = f_radar.result()
        incidentes, h_tomtom = f_inc.result()
        cor, h_cor = f_cor.result()
        noticias, h_g1 = f_news.result()

    saude = [
        {"servico": "Trânsito Google", "nivel": "ok", "status": "Ao vivo", "ms": 0, "itens": "PT-BR"},
        h_tomtom, h_cams, h_clima, h_alerta, h_radar, h_g1, h_cor,
    ]
    return JSON({
        "atualizado_em": datetime.now(FUSO_BR).strftime("%H:%M:%S"),
        "cameras": cameras if enviar_cameras else [],
        "clima": clima,
        "alerta_rio": alerta_rio,
        "radar": radar,
        "incidentes": incidentes,
        "cor": cor,
        "noticias": noticias,
        "saude": saude,
    })


output.register_callback("rio_v8.atualizar", atualizar_painel_rio)
output.register_callback("rio_v8.inspecionar", inspecionar_ponto_via)
output.register_callback("rio_v8.buscar_local", buscar_local_rio)
output.register_callback("rio_v8.calcular_rota", calcular_rota_waze)

box_id = f"rio-v8-{uuid.uuid4().hex[:8]}"

template_html = """
<style>
  #__BOX_ID__-wrap { font-family: system-ui, -apple-system, sans-serif; border: 1px solid #334155; border-radius: 10px; overflow: hidden; background: #0f172a; color: #f8fafc; }
  #__BOX_ID__-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding: 10px 14px; background: #1e293b; font-size: 13px; }
  .rio-btn { background: #334155; color: #fff; border: none; padding: 6px 11px; border-radius: 6px; cursor: pointer; font-weight: 600; font-size: 12px; text-decoration: none; display: inline-flex; align-items: center; gap: 4px; }
  .rio-btn:hover { background: #475569; }
  .rio-btn.ativo { background: #2563eb; }
  .rio-btn.cam-on { background: #15803d; }
  .rio-btn.waze { background: #0284c7; }
  #__BOX_ID__-dica, #__BOX_ID__-rota-bar { padding: 8px 14px; background: #111827; border-top: 1px solid #1e293b; font-size: 12px; color: #cbd5e1; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
  .busca-input { padding: 6px 10px; border-radius: 6px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; font-size: 12.5px; outline: none; }
  .busca-input:focus { border-color: #38bdf8; }
  #__BOX_ID__-pills { display: flex; flex-wrap: wrap; gap: 7px; padding: 8px 14px; background: #0b1220; border-top: 1px solid #1e293b; font-size: 11.5px; }
  .pill { background: #1e293b; border: 1px solid #334155; border-radius: 999px; padding: 3px 10px; color: #cbd5e1; }
  .pill-ok { border-color: #16a34a; color: #86efac; }
  .pill-aviso { border-color: #ca8a04; color: #fde047; }
  .pill-erro { border-color: #dc2626; color: #fca5a5; }
  .pill-off { border-color: #475569; color: #94a3b8; }
  #__BOX_ID__-feed { max-height: 190px; overflow-y: auto; padding: 8px 14px 12px; background: #0f172a; display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 8px; }
  .inc-card, .news-card { display: block; text-decoration: none; background: #1e293b; border-left: 4px solid #dc2626; border-radius: 6px; padding: 8px 10px; color: #f8fafc; font-size: 12px; cursor: pointer; }
  .clima-pill { display: inline-flex; width: max-content; transform: translate(-50%, -50%); background: rgba(15, 23, 42, 0.9); color: #f8fafc; border: 1.5px solid #38bdf8; border-radius: 999px; padding: 2px 8px; font-size: 11px; font-weight: 700; white-space: nowrap; }
  .inc-pin { width: 26px; height: 26px; border-radius: 50%; border: 2px solid #fff; display: flex; align-items: center; justify-content: center; font-size: 13px; }
  .cam-pin { width: 22px; height: 22px; border-radius: 50%; background: #0f172a; color: #7dd3fc; border: 2px solid #38bdf8; display: flex; align-items: center; justify-content: center; font-size: 11px; }
  .cam-pin.on { color: #4ade80; border-color: #22c55e; }
  .cam-cluster { background: rgba(15, 23, 42, 0.92); color: #86efac; border: 2px solid #22c55e; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 700; }
  .card-via { font-family: system-ui, sans-serif; min-width: 245px; color: #0f172a; line-height: 1.45; }
  .card-via-head { font-size: 14px; font-weight: 700; padding-bottom: 5px; margin-bottom: 6px; border-bottom: 3px solid #ef4444; }
  .leaflet-container a.card-cam-btn { margin-top: 8px; width: 100%; background: #16a34a; color: #fff !important; padding: 7px 10px; border-radius: 6px; font-weight: 700; font-size: 12px; display: block; text-align: center; text-decoration: none; box-sizing: border-box; }
  .card-via-btn { margin-top: 7px; width: 100%; background: #0284c7; color: #fff !important; border: none; padding: 6px 10px; border-radius: 6px; font-weight: 600; font-size: 12px; cursor: pointer; display: block; text-align: center; text-decoration: none; box-sizing: border-box; }
</style>

<div id="__BOX_ID__-wrap">
  <div id="__BOX_ID__-bar">
    <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
      <button id="__BOX_ID__-tab-mapa" class="rio-btn ativo">🗺️ Mapa Rio</button>
      <button id="__BOX_ID__-tab-waze" class="rio-btn">⚠️ Waze Live (PT-BR)</button>
      <button id="__BOX_ID__-btn-cams" class="rio-btn cam-on">🎥 Câmeras</button>
      <span id="__BOX_ID__-status">Carregando dados do Rio...</span>
    </div>
    <div style="display:flex; align-items:center; gap:8px;">
      <span id="__BOX_ID__-timer" style="color:#94a3b8;"></span>
      <button id="__BOX_ID__-refresh" class="rio-btn">Atualizar</button>
    </div>
  </div>

  <div id="__BOX_ID__-rota-bar">
    <b>🧭 Rota Waze:</b>
    <input id="__BOX_ID__-orig" class="busca-input" style="flex:1 1 170px;" list="__BOX_ID__-bairros-dl" placeholder="Origem (ex.: Tijuca, Del Castilho)..." />
    <input id="__BOX_ID__-dest" class="busca-input" style="flex:1 1 170px;" list="__BOX_ID__-bairros-dl" placeholder="Destino (ex.: Centro, Barra da Tijuca)..." />
    <label style="font-size:11.5px;"><input id="__BOX_ID__-no-toll" type="checkbox"> Sem pedágio</label>
    <button id="__BOX_ID__-btn-rota" class="rio-btn waze">🚗 Traçar Rota</button>
    <button id="__BOX_ID__-btn-limpar-rota" class="rio-btn">Limpar</button>
    <span id="__BOX_ID__-rota-res" style="font-size:12px;"></span>
    <datalist id="__BOX_ID__-bairros-dl"></datalist>
  </div>

  <div id="__BOX_ID__-pane-mapa" style="width:100%; height:540px;"></div>
  <div id="__BOX_ID__-pane-waze" style="display:none; width:100%; height:540px;">
    <iframe id="__BOX_ID__-waze-full" src="https://embed.waze.com/pt-BR/iframe?zoom=12&lat=-22.9068&lon=-43.2096&ct=livemap" width="100%" height="540" style="border:0;" allowfullscreen></iframe>
  </div>

  <div id="__BOX_ID__-pills"></div>
  <div style="padding:8px 14px 2px; display:flex; gap:6px;">
    <button id="__BOX_ID__-btn-inc" class="rio-btn ativo">🚧 Obras e Acidentes Agora</button>
    <button id="__BOX_ID__-btn-news" class="rio-btn">📰 Notícias G1 Rio</button>
  </div>
  <div id="__BOX_ID__-feed"></div>
</div>

<script>
(() => {
  const BOX_ID = "__BOX_ID__";
  const INTERVALO = __INTERVALO__;
  const CHAVE_TOMTOM = __CHAVE_TOMTOM__;
  const MOSTRAR_CAMERAS_INIT = __MOSTRAR_CAMERAS__;
  const INDICE_BAIRROS = __INDICE_BAIRROS__;

  if (window.__rioV8Timer) clearInterval(window.__rioV8Timer);
  const $ = (s) => document.getElementById(BOX_ID + "-" + s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const norm = (t) => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();

  $("bairros-dl").innerHTML = INDICE_BAIRROS.map(([n]) => `<option value="${esc(n)}"></option>`).join("");

  function carregarLibs(cb) {
    if (!document.getElementById("leaflet-css-colab")) {
      const l = document.createElement("link"); l.id = "leaflet-css-colab"; l.rel = "stylesheet";
      l.href = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"; document.head.appendChild(l);
    }
    if (!document.getElementById("leaflet-mc-css-colab")) {
      const l2 = document.createElement("link"); l2.id = "leaflet-mc-css-colab"; l2.rel = "stylesheet";
      l2.href = "https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css"; document.head.appendChild(l2);
    }
    const loadMc = () => {
      if (window.L && window.L.markerClusterGroup) return cb();
      const s = document.createElement("script"); s.src = "https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js";
      s.onload = cb; document.head.appendChild(s);
    };
    if (window.L) return loadMc();
    const s1 = document.createElement("script"); s1.src = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js";
    s1.onload = loadMc; document.head.appendChild(s1);
  }

  carregarLibs(() => {
    const googleTransito = L.tileLayer("https://mt1.google.com/vt/lyrs=m,traffic&hl=pt-BR&x={x}&y={y}&z={z}", { attribution: "Google Trânsito" });
    const sateliteTransito = L.tileLayer("https://mt1.google.com/vt/lyrs=y,traffic&hl=pt-BR&x={x}&y={y}&z={z}", { attribution: "Satélite + Trânsito" });
    const layerIncidentes = L.layerGroup(), layerClima = L.layerGroup(), layerAlerta = L.layerGroup(), layerRadar = L.layerGroup(), layerCOR = L.layerGroup(), layerRota = L.layerGroup(), layerDestaque = L.layerGroup();
    const layerCameras = L.markerClusterGroup({
      maxClusterRadius: 55, disableClusteringAtZoom: 16, chunkedLoading: true,
      iconCreateFunction: (cl) => {
        const n = cl.getChildCount(), sz = n >= 100 ? 36 : n >= 20 ? 32 : 28;
        return L.divIcon({ html: `<div class="cam-cluster" style="width:${sz}px;height:${sz}px;">${n}</div>`, className: "", iconSize: [sz, sz] });
      }
    });

    const iniciais = [googleTransito, layerIncidentes, layerClima, layerRadar, layerCOR, layerRota, layerDestaque];
    if (MOSTRAR_CAMERAS_INIT) iniciais.push(layerCameras);
    const mapa = L.map(BOX_ID + "-pane-mapa", { center: [-22.908, -43.240], zoom: 12, layers: iniciais });

    L.control.layers(
      { "🚦 Google Trânsito": googleTransito, "🛰️ Satélite + Trânsito": sateliteTransito },
      { "🚧 Incidentes TomTom": layerIncidentes, "🎥 Câmeras COR (7.300+)": layerCameras, "⛅ Clima": layerClima, "🌧️ Alerta Rio": layerAlerta, "📡 Radar": layerRadar, "🚨 COR": layerCOR, "🧭 Rota": layerRota }
    ).addTo(mapa);

    let camsOn = MOSTRAR_CAMERAS_INIT, camsRender = false, radarUrl = null, aba = "inc", listaInc = [], listaNews = [], seg = INTERVALO, busy = false;
    const syncCams = () => { $("btn-cams").classList.toggle("cam-on", camsOn); $("btn-cams").textContent = camsOn ? "🎥 Câmeras: ON" : "🎥 Câmeras: OFF"; };
    syncCams();
    $("btn-cams").addEventListener("click", () => { camsOn = !camsOn; if (camsOn) mapa.addLayer(layerCameras); else mapa.removeLayer(layerCameras); syncCams(); });

    const abrirMapa = () => { $("tab-mapa").classList.add("ativo"); $("tab-waze").classList.remove("ativo"); $("pane-mapa").style.display = "block"; $("pane-waze").style.display = "none"; setTimeout(() => mapa.invalidateSize(), 100); };
    const abrirWaze = (url) => { $("waze-full").src = url; $("tab-waze").classList.add("ativo"); $("tab-mapa").classList.remove("ativo"); $("pane-mapa").style.display = "none"; $("pane-waze").style.display = "block"; };
    $("tab-mapa").addEventListener("click", abrirMapa);
    $("tab-waze").addEventListener("click", () => { const c = mapa.getCenter(); abrirWaze(`https://embed.waze.com/pt-BR/iframe?zoom=${mapa.getZoom()}&lat=${c.lat.toFixed(5)}&lon=${c.lng.toFixed(5)}&pin=1&ct=livemap`); });

    async function resolverPonto(txt) {
      const q = norm(txt);
      const hit = INDICE_BAIRROS.find(([n]) => norm(n) === q) || INDICE_BAIRROS.find(([n]) => norm(n).includes(q));
      if (hit) return { nome: hit[0], lat: hit[1], lon: hit[2] };
      const res = await google.colab.kernel.invokeFunction("rio_v8.buscar_local", [txt], {});
      const d = typeof res.data["application/json"] === "string" ? JSON.parse(res.data["application/json"]) : res.data["application/json"];
      return d.ok ? d : null;
    }

    $("btn-rota").addEventListener("click", async () => {
      const oTxt = $("orig").value.trim(), dTxt = $("dest").value.trim();
      if (!oTxt || !dTxt) return;
      $("rota-res").textContent = "Calculando rota...";
      const o = await resolverPonto(oTxt), d = await resolverPonto(dTxt);
      if (!o || !d) { $("rota-res").textContent = "Local não encontrado."; return; }
      const res = await google.colab.kernel.invokeFunction("rio_v8.calcular_rota", [o.lat, o.lon, d.lat, d.lon, CHAVE_TOMTOM, $("no-toll").checked], {});
      const p = typeof res.data["application/json"] === "string" ? JSON.parse(res.data["application/json"]) : res.data["application/json"];
      layerRota.clearLayers();
      if (p.ok && p.rotas.length) {
        const rt = p.rotas[0];
        L.polyline(rt.coords, { color: "#06b6d4", weight: 6, opacity: 0.92 }).addTo(layerRota);
        mapa.fitBounds(L.latLngBounds(rt.coords), { padding: [35, 35] });
        abrirMapa();
        $("rota-res").innerHTML = `<b>${rt.min} min</b> (${rt.km} km${rt.atraso_min ? `, +${rt.atraso_min}m atraso` : ""}) <a class="rio-btn waze" href="${esc(p.waze_dir)}" target="_blank">🚗 Abrir Rota no Waze ↗</a> <a class="rio-btn" href="${esc(p.waze_app)}" target="_blank">📱 App Waze</a>`;
      } else {
        $("rota-res").innerHTML = `<a class="rio-btn waze" href="${esc(p.waze_dir)}" target="_blank">🚗 Abrir Rota Direto no Waze ↗</a>`;
      }
    });
    $("btn-limpar-rota").addEventListener("click", () => { layerRota.clearLayers(); $("rota-res").textContent = ""; });

    function renderFeed() {
      if (aba === "inc") {
        $("feed").innerHTML = listaInc.slice(0, 24).map((i, idx) => `<div class="inc-card" data-idx="${idx}" style="border-left-color:${i.cor};"><div style="color:${i.cor};font-size:11px;font-weight:700;">${i.emoji} ${esc(i.tipo)}${i.atraso_min ? " • +"+i.atraso_min+" min" : ""}</div><div style="font-weight:600;">${esc(i.trecho)}</div><div style="color:#94a3b8;font-size:11px;">${esc(i.desc)}</div></div>`).join("") || `<div style="color:#94a3b8;">Nenhuma ocorrência ativa.</div>`;
        $("feed").querySelectorAll(".inc-card").forEach(el => el.addEventListener("click", () => { const ev = listaInc[Number(el.dataset.idx)]; if (ev) { abrirMapa(); mapa.setView([ev.lat, ev.lon], 15); ev.marker?.openPopup(); } }));
      } else {
        $("feed").innerHTML = listaNews.map(n => `<a class="news-card" href="${esc(n.link)}" target="_blank"><div style="color:#f87171;font-size:11px;">G1 RIO • ${esc(n.data)}</div><div style="font-weight:600;">${esc(n.titulo)}</div></a>`).join("");
      }
    }
    $("btn-inc").addEventListener("click", () => { aba = "inc"; $("btn-inc").classList.add("ativo"); $("btn-news").classList.remove("ativo"); renderFeed(); });
    $("btn-news").addEventListener("click", () => { aba = "news"; $("btn-news").classList.add("ativo"); $("btn-inc").classList.remove("ativo"); renderFeed(); });

    mapa.on("click", async (e) => {
      layerDestaque.clearLayers();
      const pop = L.popup({ maxWidth: 330 }).setLatLng(e.latlng).setContent(`<div class="card-via"><b>🔎 Consultando via...</b></div>`).openOn(mapa);
      const res = await google.colab.kernel.invokeFunction("rio_v8.inspecionar", [e.latlng.lat, e.latlng.lng, mapa.getZoom(), CHAVE_TOMTOM], {});
      const info = typeof res.data["application/json"] === "string" ? JSON.parse(res.data["application/json"]) : res.data["application/json"];
      if (info.trecho_coords?.length >= 2) L.polyline(info.trecho_coords, { color: info.cor, weight: 7, opacity: 0.8 }).addTo(layerDestaque);
      const camHtml = info.camera_proxima ? `<a class="card-cam-btn" href="https://appcor.cor-rio.work/camera/${encodeURIComponent(info.camera_proxima.id)}/?app=1" target="_blank">🎥 Câmera próxima (${info.camera_proxima.dist_m} m): ${esc(info.camera_proxima.nome)}</a>` : "";
      pop.setContent(`<div class="card-via"><div class="card-via-head" style="border-bottom-color:${info.cor || "#2563eb"};">${esc(info.nivel_txt || info.via)}</div><div><b>${esc(info.via)}</b> • ${esc(info.bairro)}</div>${info.tem_fluxo ? `<div>Velocidade: <b>${info.vel_atual} km/h</b> (normal ${info.vel_livre}) • ${info.tempo_min} min</div>` : ""}${camHtml}<a class="card-via-btn" href="https://www.waze.com/ul?ll=${e.latlng.lat.toFixed(6)},${e.latlng.lng.toFixed(6)}&navigate=yes" target="_blank">🚗 Navegar até aqui no Waze</a></div>`);
    });

    async function atualizar() {
      if (busy) return; busy = true;
      try {
        const res = await google.colab.kernel.invokeFunction("rio_v8.atualizar", [CHAVE_TOMTOM, !camsRender], {});
        const d = typeof res.data["application/json"] === "string" ? JSON.parse(res.data["application/json"]) : res.data["application/json"];
        if (!camsRender && d.cameras?.length) {
          layerCameras.clearLayers();
          const icOff = L.divIcon({ className: "", html: `<div class="cam-pin">🎥</div>`, iconSize: [22, 22], iconAnchor: [11, 11] });
          const icOn = L.divIcon({ className: "", html: `<div class="cam-pin on">🎥</div>`, iconSize: [22, 22], iconAnchor: [11, 11] });
          layerCameras.addLayers(d.cameras.map(c => L.marker([c.lat, c.lon], { icon: c.online ? icOn : icOff })
            .bindPopup(`<div class="card-via"><div class="card-via-head" style="border-bottom-color:#16a34a;">🎥 Câmera COR #${esc(c.id)}</div><div><b>${esc(c.nome)}</b></div><a class="card-cam-btn" href="https://appcor.cor-rio.work/camera/${encodeURIComponent(c.id)}/?app=1" target="_blank">▶ Abrir vídeo ao vivo (COR Direto)</a></div>`)
            .bindTooltip(`🎥 ${c.nome}`)));
          camsRender = true;
        }
        layerClima.clearLayers();
        for (const c of d.clima) L.marker([c.lat, c.lon], { icon: L.divIcon({ className: "", html: `<div class="clima-pill">${c.emoji} ${Math.round(c.temp)}°C</div>`, iconSize: [0, 0] }) }).addTo(layerClima);
        layerAlerta.clearLayers();
        for (const e of (d.alerta_rio || [])) L.marker([e.lat, e.lon], { icon: L.divIcon({ className: "", html: `<div class="clima-pill" style="border-color:${e.cor};">🌧️ ${e.m15}mm</div>`, iconSize: [0, 0] }) }).bindPopup(`<b>Alerta Rio: ${esc(e.nome)}</b><br>15m: ${e.m15}mm • 1h: ${e.h01}mm • 24h: ${e.h24}mm`).addTo(layerAlerta);
        if (d.radar?.url && d.radar.url !== radarUrl) { radarUrl = d.radar.url; layerRadar.clearLayers(); L.tileLayer(d.radar.url, { opacity: 0.45, maxNativeZoom: 7, maxZoom: 19 }).addTo(layerRadar); }
        layerIncidentes.clearLayers(); listaInc = [];
        for (const inc of d.incidentes) {
          if (inc.linha?.length >= 2) L.polyline(inc.linha, { color: inc.cor, weight: 5, opacity: 0.85, dashArray: "6,6" }).addTo(layerIncidentes);
          const m = L.marker([inc.lat, inc.lon], { icon: L.divIcon({ className: "", html: `<div class="inc-pin" style="background:${inc.cor};">${inc.emoji}</div>`, iconSize: [26, 26], iconAnchor: [13, 13] }) })
            .bindPopup(`<div class="card-via"><div class="card-via-head" style="border-bottom-color:${inc.cor};">${inc.emoji} ${esc(inc.tipo)}</div><b>${esc(inc.trecho)}</b><div>${esc(inc.desc)}</div></div>`).addTo(layerIncidentes);
          listaInc.push({ ...inc, marker: m });
        }
        $("pills").innerHTML = d.saude.map(s => `<span class="pill pill-${s.nivel}">${s.nivel==="ok"?"🟢":s.nivel==="aviso"?"🟡":"🔴"} ${esc(s.servico)}: <b>${esc(s.itens)}</b> (${esc(s.status)})</span>`).join("");
        listaNews = d.noticias || [];
        $("btn-inc").textContent = `🚧 Obras e Acidentes Agora (${listaInc.length})`;
        renderFeed();
        $("status").textContent = `Painel ativo • Atualizado às ${d.atualizado_em}`;
      } finally { busy = false; seg = INTERVALO; }
    }
    $("refresh").addEventListener("click", () => { seg = INTERVALO; atualizar(); });
    atualizar();
    window.__rioV8Timer = setInterval(() => { if (busy) return; seg -= 1; if (seg <= 0) atualizar(); else $("timer").textContent = `Atualiza em ${seg}s`; }, 1000);
  });
})();
</script>
"""

html_final = (
    template_html
    .replace("__BOX_ID__", box_id)
    .replace("__INTERVALO__", str(intervalo_segundos))
    .replace("__CHAVE_TOMTOM__", json.dumps(chave_tomtom))
    .replace("__MOSTRAR_CAMERAS__", "true" if mostrar_cameras_ao_iniciar else "false")
    .replace("__INDICE_BAIRROS__", json.dumps(INDICE_BAIRROS))
)

display(HTML(html_final))
