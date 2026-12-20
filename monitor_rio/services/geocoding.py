"""Serviço de busca estilo Google Maps (rua, número, CEP, estabelecimentos e bairros).

Motor principal: TomTom Fuzzy Search v2 (`typeahead=true`, focado no Rio de Janeiro),
com cache TTL de 30 minutos e deduplicação espacial.
Fallback automático: índice local de 175+ bairros + Nominatim OpenStreetMap.
"""

from __future__ import annotations

import logging
import unicodedata
from typing import Any
from urllib.parse import quote

from monitor_rio.config import RIO_NOMINATIM_VIEWBOX, settings
from monitor_rio.data.rio_locations import INDICE_BAIRROS, dist_metros
from monitor_rio.http_client import TTLCache, get_http_session

logger = logging.getLogger("monitor_rio.geocoding")

_SEARCH_CACHE = TTLCache(max_size=512)
_REVERSE_CACHE = TTLCache(max_size=256)

# Centro de referência do Rio para viés geográfico na busca
RIO_CENTER_LAT = -22.9068
RIO_CENTER_LON = -43.2096


def _normalizar(txt: str) -> str:
    return (
        unicodedata.normalize("NFD", txt or "")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
        .strip()
    )


def _eh_duplicado(candidato: dict[str, Any], lista: list[dict[str, Any]]) -> bool:
    nome_c = _normalizar(candidato["nome"])
    for item in lista:
        mesmo_nome = _normalizar(item["nome"]) == nome_c
        d = dist_metros(candidato["lat"], candidato["lon"], item["lat"], item["lon"])
        if mesmo_nome and d < 350:
            return True
        if d < 25 and candidato.get("tipo") == item.get("tipo"):
            return True
    return False


def _formatar_resultado_tomtom(item: dict[str, Any]) -> dict[str, Any] | None:
    pos = item.get("position") or {}
    if "lat" not in pos or "lon" not in pos:
        return None
    lat = round(float(pos["lat"]), 6)
    lon = round(float(pos["lon"]), 6)
    # Restringe à região metropolitana do Rio para não poluir com cidades distantes
    if not (-23.40 <= lat <= -22.50 and -44.10 <= lon <= -42.70):
        return None

    rtype = item.get("type") or ""
    addr = item.get("address") or {}
    poi = item.get("poi") or {}

    rua = (addr.get("streetName") or "").strip()
    numero = (addr.get("streetNumber") or "").strip()
    bairro = (
        addr.get("municipalitySubdivision")
        or addr.get("municipalitySecondarySubdivision")
        or ""
    ).strip()
    cidade = (addr.get("municipality") or "Rio de Janeiro").strip()
    cep = (addr.get("postalCode") or "").strip()
    freeform = (addr.get("freeformAddress") or "").strip()

    if rtype == "POI" and poi.get("name"):
        tipo = "poi"
        icone = "🏢"
        nome = poi["name"].strip()
        cats = poi.get("categories") or []
        categoria = cats[0].strip() if cats else ""
        via_txt = f"{rua}, {numero}" if (rua and numero) else rua
        partes_sub = [p for p in [via_txt, bairro, cidade] if p]
        detalhe = " • ".join(partes_sub) or freeform
        zoom = 17
    elif numero and rua:
        tipo = "endereco"
        icone = "🏠"
        nome = f"{rua}, {numero}"
        partes_sub = [p for p in [bairro, f"CEP {cep}" if cep else "", cidade] if p]
        detalhe = " • ".join(partes_sub) or freeform
        categoria = "Endereço exato"
        zoom = 18
    elif rtype in {"Street", "Cross Street"} or rua:
        tipo = "rua"
        icone = "🛣️"
        nome = rua or freeform
        partes_sub = [p for p in [bairro, f"CEP {cep}" if cep else "", cidade] if p]
        detalhe = " • ".join(partes_sub) or freeform
        categoria = "Via / Logradouro"
        zoom = 16
    else:
        tipo = "bairro"
        icone = "📍"
        nome = bairro or freeform or cidade
        partes_sub = [p for p in [cidade, addr.get("countrySubdivisionCode") or "RJ"] if p]
        detalhe = ", ".join(partes_sub)
        categoria = "Região / Bairro"
        zoom = 14

    return {
        "nome": nome,
        "detalhe": detalhe,
        "categoria": categoria,
        "tipo": tipo,
        "icone": icone,
        "zoom": zoom,
        "lat": lat,
        "lon": lon,
        "origem": "tomtom",
    }


def _buscar_tomtom_fuzzy(termo: str, api_key: str, limit: int = 7) -> list[dict[str, Any]]:
    url = f"https://api.tomtom.com/search/2/search/{quote(termo, safe='')}.json"
    try:
        r = get_http_session().get(
            url,
            params={
                "key": api_key,
                "typeahead": "true",
                "limit": min(max(limit + 3, 8), 15),
                "countrySet": "BR",
                "lat": RIO_CENTER_LAT,
                "lon": RIO_CENTER_LON,
                "radius": 55000,
                "language": "pt-BR",
                "idxSet": "PAD,Addr,POI,Str,Geo",
            },
            timeout=6,
        )
        if r.status_code != 200:
            return []

        resultados: list[dict[str, Any]] = []
        for raw in r.json().get("results") or []:
            item = _formatar_resultado_tomtom(raw)
            if item and not _eh_duplicado(item, resultados):
                resultados.append(item)
                if len(resultados) >= limit:
                    break
        return resultados
    except Exception as exc:
        logger.debug("Erro TomTom Fuzzy Search: %s", exc)
        return []


def _buscar_bairros_locais(termo: str, limit: int = 5) -> list[dict[str, Any]]:
    q_norm = _normalizar(termo)
    exatos: list[dict[str, Any]] = []
    parciais: list[dict[str, Any]] = []
    for nome, lat, lon in INDICE_BAIRROS:
        n_norm = _normalizar(nome)
        item = {
            "nome": nome,
            "detalhe": "Rio de Janeiro, RJ",
            "categoria": "Bairro / Ponto",
            "tipo": "bairro",
            "icone": "📍",
            "zoom": 14,
            "lat": lat,
            "lon": lon,
            "origem": "local",
        }
        if n_norm == q_norm or n_norm.startswith(q_norm):
            exatos.append(item)
        elif q_norm in n_norm:
            parciais.append(item)
    return (exatos + parciais)[:limit]


def _buscar_nominatim_fallback(termo: str, limit: int = 5) -> list[dict[str, Any]]:
    remotos: list[dict[str, Any]] = []
    try:
        r = get_http_session().get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": f"{termo}, Rio de Janeiro, RJ, Brasil",
                "format": "jsonv2",
                "addressdetails": 1,
                "limit": limit,
                "accept-language": "pt-BR",
                "viewbox": RIO_NOMINATIM_VIEWBOX,
                "bounded": 1,
            },
            timeout=7,
        )
        if r.status_code == 200:
            for item in r.json():
                addr = item.get("address") or {}
                rua = addr.get("road") or addr.get("pedestrian") or ""
                numero = addr.get("house_number") or ""
                bairro = addr.get("suburb") or addr.get("neighbourhood") or ""
                partes = [p.strip() for p in (item.get("display_name") or termo).split(",")]

                if rua and numero:
                    nome = f"{rua}, {numero}"
                    tipo, icone, zoom = "endereco", "🏠", 18
                elif rua:
                    nome = rua
                    tipo, icone, zoom = "rua", "🛣️", 16
                else:
                    nome = partes[0] if partes else termo
                    tipo, icone, zoom = "bairro", "📍", 15

                detalhe = " • ".join(p for p in [bairro, "Rio de Janeiro"] if p)
                remotos.append(
                    {
                        "nome": nome,
                        "detalhe": detalhe,
                        "categoria": "OpenStreetMap",
                        "tipo": tipo,
                        "icone": icone,
                        "zoom": zoom,
                        "lat": round(float(item["lat"]), 6),
                        "lon": round(float(item["lon"]), 6),
                        "origem": "nominatim",
                    }
                )
    except Exception:
        pass
    return remotos


def buscar_locais_rio(
    termo: str, limit: int = 7, api_key: str | None = None
) -> list[dict[str, Any]]:
    """Busca completa estilo Google Maps: rua + número + CEP + estabelecimentos + bairros."""
    q = (termo or "").strip()
    if not q:
        return []

    chave = (api_key if api_key is not None else settings.tomtom_api_key).strip()
    q_norm = _normalizar(q)
    cache_key = f"search:{'tt' if chave else 'osm'}:{q_norm}:{limit}"

    def _compute() -> list[dict[str, Any]]:
        locais_rapidos = _buscar_bairros_locais(q, limit=3)

        # Se tiver dígito (ex.: número da casa/CEP) ou 3+ chars, prioriza TomTom Fuzzy Search v2
        if chave and (len(q_norm) >= 2):
            tt_hits = _buscar_tomtom_fuzzy(q, chave, limit=limit)
            if tt_hits:
                combinados: list[dict[str, Any]] = []
                # Se a consulta bater exatamente com um bairro conhecido sem número, coloca no topo
                tem_numero = any(ch.isdigit() for ch in q)
                if not tem_numero and locais_rapidos and _normalizar(locais_rapidos[0]["nome"]) == q_norm:
                    combinados.append(locais_rapidos[0])
                for item in tt_hits:
                    if not _eh_duplicado(item, combinados):
                        combinados.append(item)
                for b in locais_rapidos:
                    if len(combinados) >= limit:
                        break
                    if not _eh_duplicado(b, combinados):
                        combinados.append(b)
                return combinados[:limit]

        # Fallback sem chave TomTom: bairros locais + Nominatim
        combinados = list(locais_rapidos)
        if len(combinados) < limit:
            for item in _buscar_nominatim_fallback(q, limit=limit - len(combinados)):
                if not _eh_duplicado(item, combinados):
                    combinados.append(item)
        return combinados[:limit]

    return _SEARCH_CACHE.get_or_compute(
        key=cache_key,
        ttl_seconds=1800.0,
        producer=_compute,
        should_cache=bool,
    )


def geocodificar_reverso(
    lat: float, lon: float, api_key: str | None = None
) -> tuple[str, str]:
    """Retorna (nome_da_via_com_numero, bairro) via TomTom Reverse Geocode ou Nominatim."""
    chave = (api_key if api_key is not None else settings.tomtom_api_key).strip()
    cache_key = f"{'tt' if chave else 'osm'}:{lat:.4f},{lon:.4f}"

    def _fetch() -> tuple[str, str]:
        via = "Via não identificada"
        bairro = "Rio de Janeiro"

        if chave:
            try:
                r = get_http_session().get(
                    f"https://api.tomtom.com/search/2/reverseGeocode/{lat:.6f},{lon:.6f}.json",
                    params={"key": chave, "language": "pt-BR"},
                    timeout=5,
                )
                if r.status_code == 200:
                    addrs = r.json().get("addresses") or []
                    if addrs:
                        addr = addrs[0].get("address") or {}
                        rua = (addr.get("streetName") or "").strip()
                        num = (addr.get("streetNumber") or "").strip()
                        sub = (addr.get("municipalitySubdivision") or "").strip()
                        if rua:
                            via = f"{rua}, {num}" if num else rua
                        if sub:
                            bairro = sub
                        if via != "Via não identificada":
                            return via, bairro
            except Exception:
                pass

        try:
            geo = get_http_session().get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"lat": lat, "lon": lon, "format": "jsonv2", "accept-language": "pt-BR"},
                timeout=6,
            )
            if geo.status_code == 200:
                addr = geo.json().get("address") or {}
                rua = (
                    addr.get("road")
                    or addr.get("pedestrian")
                    or addr.get("highway")
                    or addr.get("suburb")
                    or ""
                )
                num = addr.get("house_number") or ""
                if rua:
                    via = f"{rua}, {num}" if num else rua
                bairro = (
                    addr.get("suburb")
                    or addr.get("neighbourhood")
                    or addr.get("city_district")
                    or bairro
                )
        except Exception:
            pass
        return via, bairro

    return _REVERSE_CACHE.get_or_compute(
        key=cache_key,
        ttl_seconds=3600.0,
        producer=_fetch,
        should_cache=lambda pair: pair[0] != "Via não identificada",
    )
