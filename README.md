# 🚦 Monitor Trânsito Rio v9.2 — Centro de Operações Pessoal

Painel profissional de monitoramento urbano do **Rio de Janeiro** com leitura em tempo real dos **8 grandes corredores expressos**, obras e acidentes, **Planejador de Rotas com Integração Waze**, **Radar de Chuvas Animado**, **Pluviômetros oficiais do Alerta Rio** e notícias do G1 Rio.

---

## ✨ Funcionalidades Principais

* **🔎 Busca de Endereços Estilo Google Maps:** autocomplete em tempo real com **TomTom Fuzzy Search v2** para **rua + número exato, CEP, shoppings, hospitais, estabelecimentos e bairros** (com histórico recente, destaque de texto e navegação por teclado `↑ ↓ Enter`) tanto na busca global quanto em Origem/Destino das rotas.
* **🖥️ Mapa HD Retina 2× (`512×512`) & Zoom Suave:** Google Ruas + Trânsito HD (`scale=2`), **Modo Noturno Centro de Operações HD + Fluxo de Trânsito HD** (via proxy seguro que protege sua chave no backend), Satélite HD, TomTom Dia HD e Carto HD com seletor rápido de estilo em 1 clique.
* **🛣️ 8 Corredores Expressos em Tempo Real:** Ponte Rio-Niterói, Linha Vermelha, Linha Amarela, Av. Brasil, Túnel Rebouças, Túnel Santa Bárbara, Av. das Américas e Av. Presidente Vargas com velocidade atual vs. livre, barra de fluidez e **Índice de Fluidez do Rio**.
* **🧭 Planejador de Rotas + Waze + Rotas Salvas:** até 3 alternativas com trânsito real (TomTom + fallback OSRM), alertas detectados ao longo do trajeto, passo a passo em PT-BR, rotas favoritas em 1 clique, **Abrir Rota Completa no Waze**, **App Waze**, **Waze Embutido** e **QR Code para celular**.
* **🚧 Obras, Acidentes e Interdições Ao Vivo:** camada interativa no mapa + barra lateral com filtros por categoria e busca textual.
* **🔍 Inspeção de Qualquer Via:** clique em qualquer rua/avenida para consultar velocidade real, atraso, destaque do trecho, incidente próximo, **Google Street View**, **Waze** ou marcar como Origem/Destino de rota.
* **📡 Radar de Chuvas Animado + Alerta Rio:** animação contínua dos últimos quadros de nuvens (RainViewer), **33 pluviômetros oficiais da Prefeitura** e previsão de chance de chuva nas próximas 3 horas (Open-Meteo).
* **⌨️ Atalhos de Teclado:** `/` busca global, `R` rotas Waze, `F` atualizar agora, `B` recolher/expandir barra lateral e `Esc` fechar modais.

---

## 🏗️ Arquitetura e Engenharia

* **HTTP Connection Pooling + Retries ([http_client.py](monitor_rio/http_client.py)):** sessão compartilhada com pool persistente e retry seletivo para falhas transitórias (`502/503/504`).
* **Cache TTL por serviço + Circuit Breaker:** economiza quota das APIs externas e coloca automaticamente o endpoint instável `api.dados.rio` em pausa após falha, reduzindo atualizações em cache para ~40 ms.
* **Compressão GZip + Cabeçalhos de Segurança + `lifespan`:** `GZipMiddleware`, cabeçalhos `nosniff`/`SAMEORIGIN`/`Referrer-Policy`, cache-busting no frontend e health check em `/api/health`.
* **Segurança de Credenciais:** a `TOMTOM_API_KEY` nunca trafega em query strings e a persistência no `.env` é atômica, preservando comentários e variáveis extras.

---

## 📁 Estrutura do Projeto

```text
Monitor/
├── app.py                              # Inicializador do servidor local (FastAPI + Uvicorn)
├── iniciar_painel.bat                  # Atalho de 1 clique para Windows
├── requirements.txt                    # Dependências Python
├── .env.example                        # Modelo de configuração de ambiente
├── monitor_rio/
│   ├── config.py                       # Configurações, logging e escrita atômica de .env
│   ├── http_client.py                  # Connection pooling, TTLCache e CircuitBreaker
│   ├── data/
│   │   └── rio_locations.py            # 175+ bairros, 8 corredores expressos, tabelas WMO/TomTom
│   ├── services/
│   │   ├── traffic.py                  # Incidentes TomTom, 8 corredores expressos, fluxo e COR
│   │   ├── routing.py                  # Rotas com trânsito real + links oficiais Waze
│   │   ├── weather.py                  # Open-Meteo (atual + 3h), Radar animado e Alerta Rio
│   │   ├── news.py                     # Feed RSS G1 Rio com cache TTL
│   │   └── geocoding.py                # Autocomplete local + Nominatim com cache TTL
│   └── web/
│       ├── routes.py                   # API FastAPI (GZip, segurança, /api/health, /api/corridors)
│       ├── templates/index.html        # Interface Control Room v9.1
│       └── static/
│           ├── css/styles.css          # Design system dark + glassmorphism
│           └── js/                     # Módulos ES6 (app, map, routing, ui, api)
├── colab/
│   └── painel_transito_rio_colab.py    # Versão compatível para Google Colab
└── tests/
    └── test_services.py                # Testes unitários e de integração
```

---

## 🚀 Como Executar Localmente

```bash
pip install -r requirements.txt
python app.py
```
Ou dê duplo clique em `iniciar_painel.bat`. O painel abrirá em **http://127.0.0.1:8000**.

---

## 🧪 Executar Testes

```bash
python tests/test_services.py
```
