# 🚦 Monitor Trânsito Rio — Centro de Operações Pessoal

Painel profissional de monitoramento urbano do **Rio de Janeiro** com trânsito em tempo real, mais de **7.300 câmeras da Prefeitura/COR**, **Planejador de Rotas com Integração Waze**, **Pluviômetros oficiais do Alerta Rio**, radar de chuvas e notícias do G1 Rio.

---

## ✨ Principais Melhorias em Relação à Versão Anterior (v7)

1. **Correção das Câmeras da Prefeitura/COR (~3.684 → ~7.304 câmeras):**
   - A versão anterior consultava o arquivo legado `camera_api_json.json` (novembro/2025, com apenas 3.684 câmeras), deixando milhares de câmeras presentes no app COR.Rio de fora.
   - Agora o painel carrega e mescla a base completa atualizada (`public/cameras.json` + registros exclusivos legados + `public/status.json`), padronizando o `apiId` em 6 dígitos com o link oficial do app (`https://appcor.cor-rio.work/camera/{apiId}/?app=1`).
   - Inclui busca instantânea por rua/túnel/código, filtro de câmeras verificadas online, **⭐ Favoritas salvas localmente** e cache em disco.

2. **Rota do Waze + Traçador de Rotas com Trânsito Ao Vivo:**
   - Defina **Origem** e **Destino** por bairro, rua, GPS atual ou clicando diretamente em qualquer ponto/via no mapa.
   - Calcula até **3 rotas alternativas** com trânsito em tempo real (TomTom Routing API + fallback automático OSRM), destacando trechos lentos diretamente na linha do trajeto.
   - Mostra automaticamente as **câmeras COR ao longo da rota**, **acidentes/obras no trajeto** e **instruções passo a passo em PT-BR**.
   - **Integração completa com Waze:**
     - **🚗 Abrir Rota Completa no Waze** (`waze.com/pt-BR/live-map/directions` com Origem → Destino).
     - **📱 Navegar no App Waze** (Deep Link oficial `waze.com/ul`).
     - **🗺️ Ver no Waze Embutido** (foca a aba Waze Live na Origem, Meio do Trajeto ou Destino).
     - **📲 QR Code Waze** gerado localmente para escanear com o celular e já sair dirigindo.

3. **Correção de Bug Crítico nos Incidentes TomTom:**
   - A API TomTom Incident Details v5 rejeitava `language=pt-BR` com `HTTP 400`. Agora usa `pt-PT` (suportado oficialmente) com normalização para Português do Brasil, restaurando todas as obras, acidentes e interdições ao vivo.

4. **Pluviômetros Oficiais do Alerta Rio (Prefeitura do Rio):**
   - Integração com as **33 estações pluviométricas oficiais** (`websempre.rio.rj.gov.br/json/chuvas`), exibindo acumulados de 15 min, 1h, 4h e 24h no mapa e na barra lateral.

5. **Arquitetura Profissional, Rápida e Modular:**
   - Backend **FastAPI** com coleta paralela (`ThreadPoolExecutor`), atualizando todo o painel em ~1 segundo sem reenviar as 7.300 câmeras a cada ciclo.
   - Frontend modular em ES Modules com layout *Control Room* tela cheia, barra lateral recolhível, pausa de auto-refresh e modal de configurações.

---

## 📁 Estrutura do Projeto

```text
Monitor/
├── app.py                              # Inicializador do servidor local (FastAPI + Uvicorn)
├── iniciar_painel.bat                  # Atalho de 1 clique para Windows
├── requirements.txt                    # Dependências Python
├── .env.example                        # Modelo de configuração de ambiente
├── monitor_rio/
│   ├── config.py                       # Leitura de .env e configurações globais
│   ├── data/
│   │   └── rio_locations.py            # 175+ bairros/pontos do Rio e tabelas WMO/TomTom
│   ├── services/
│   │   ├── cameras.py                  # Base unificada de 7.300+ câmeras COR + cache + busca
│   │   ├── traffic.py                  # Incidentes TomTom, fluxo de via e vigília COR
│   │   ├── routing.py                  # Rotas com trânsito real + links oficiais Waze
│   │   ├── weather.py                  # Open-Meteo, Radar RainViewer e Alerta Rio
│   │   ├── news.py                     # Feed RSS G1 Rio
│   │   └── geocoding.py                # Autocomplete local + Nominatim
│   └── web/
│       ├── routes.py                   # Endpoints REST da API FastAPI
│       ├── templates/index.html        # Interface principal
│       └── static/
│           ├── css/styles.css          # Tema Control Room Dark
│           └── js/                     # Módulos ES6 (app, map, routing, cameras, ui, api)
├── colab/
│   └── painel_transito_rio_colab.py    # Versão atualizada v8 para Google Colab
└── tests/
    └── test_services.py                # Testes automatizados
```

---

## 🚀 Como Executar Localmente

### 1. Instalar dependências (primeira vez)
```bash
pip install -r requirements.txt
```

### 2. Configurar `.env` (opcional — já configurado)
Copie `.env.example` para `.env` e ajuste sua `TOMTOM_API_KEY`, porta ou intervalo se desejar. Você também pode alterar tudo pela engrenagem **⚙️** dentro do painel.

### 3. Iniciar o painel
- **Windows (1 clique):** dê duplo clique em `iniciar_painel.bat`
- **Terminal:**
  ```bash
  python app.py
  ```
O painel abrirá automaticamente em **http://127.0.0.1:8000**.

---

## 📓 Uso no Google Colab

Se preferir continuar usando no Google Colab, abra `colab/painel_transito_rio_colab.py` e cole o conteúdo em uma célula — ele já inclui as mais de 7.300 câmeras, correção do TomTom, Alerta Rio e a barra de Rota Waze.

---

## 🧪 Executar Testes

```bash
pytest -v
```
