"""Mode navigateur : lance le serveur et ouvre l'application dans le navigateur.

  python server.py                       → http://127.0.0.1:8000 (cet ordinateur uniquement)
  python server.py --host 0.0.0.0        → accessible depuis le réseau (utiliser HTTPS en production, voir README)
"""
import argparse
import threading
import webbrowser

import uvicorn

from app.main import app


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    url = f"http://{'127.0.0.1' if a.host in ('0.0.0.0', '127.0.0.1') else a.host}:{a.port}"
    print(f"GRH démarré : {url}  (Ctrl+C pour arrêter)")
    if not a.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
