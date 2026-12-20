"""Ponto de entrada do Monitor Trânsito Rio v9.

Execute com:
    python app.py
Ou sem abrir o navegador automaticamente:
    python app.py --no-browser
"""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from monitor_rio import __version__
from monitor_rio.config import settings, setup_logging


def _abrir_navegador_apos_inicio(url: str) -> None:
    time.sleep(1.3)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description="Monitor Trânsito Rio — Painel Urbano")
    parser.add_argument("--host", default=settings.host, help="Host para escutar (padrão: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=settings.port, help="Porta HTTP (padrão: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Não abrir o navegador automaticamente")
    parser.add_argument("--reload", action="store_true", help="Ativar reload automático em desenvolvimento")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    print("=" * 68)
    print(f"  🚦 Monitor Trânsito Rio v{__version__} — Centro de Operações Pessoal")
    print(f"  🌐 Acesse no navegador: {url}")
    print(f"  🩺 Health check:        {url}/api/health")
    print("  🛑 Pressione CTRL+C para encerrar")
    print("=" * 68)

    if not args.no_browser:
        threading.Thread(target=_abrir_navegador_apos_inicio, args=(url,), daemon=True).start()

    uvicorn.run(
        "monitor_rio.web.routes:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
