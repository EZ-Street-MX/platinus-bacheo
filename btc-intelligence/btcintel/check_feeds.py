"""Comprueba los alimentadores del servidor local con ``python -m btcintel.check_feeds``."""
from __future__ import annotations

import argparse
import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


# Mercado y profundidad emiten continuamente. OI se sondea cada 10 s y Bybit
# recibe pongs cada 15 s aunque no haya liquidaciones.
MAX_AGE_MS = {
    "binance_mercado": 10_000,
    "binance_libro": 10_000,
    "binance_oi": 20_000,
    "bybit_liq": 30_000,
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_health(health: dict) -> list[str]:
    """Enumera los requisitos que todavía no se cumplen."""
    if health.get("mode") != "binance":
        return ["el servidor debe estar en modo binance"]
    items = health.get("feeds")
    if not isinstance(items, list):
        return ["respuesta de salud inválida"]
    feeds = {feed["name"]: feed for feed in items
             if isinstance(feed, dict) and isinstance(feed.get("name"), str)}
    pending = []
    for name, max_age in MAX_AGE_MS.items():
        feed = feeds.get(name, {})
        age = feed.get("age_ms")
        count = feed.get("msgs")
        if feed.get("connected") is not True:
            pending.append(f"{name}: sin conexión")
        elif type(age) not in (int, float) or not 0 <= age <= max_age or type(count) is not int or count <= 0:
            pending.append(f"{name}: sin mensajes recientes")
    price = health.get("price")
    if type(price) not in (int, float) or not 0 < price < math.inf:
        pending.append("mercado: sin precio válido")
    if health.get("book_synced") is not True:
        pending.append("libro: sin sincronizar")
    return pending


def main() -> int:
    # Importar Settings carga el .env mediante el mecanismo de la aplicación.
    from .config import Settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait", type=float, default=120, metavar="SEGUNDOS",
                        help="plazo para esperar conexiones (por defecto, 120 s)")
    args = parser.parse_args()
    if not math.isfinite(args.wait) or args.wait <= 0:
        parser.error("--wait debe ser un número positivo y finito")
    cfg = Settings()
    if not 1 <= cfg.port <= 65535:
        parser.error("BTCI_PORT debe estar entre 1 y 65535")
    headers = {"Cookie": f"btci={cfg.access_token}"} if cfg.access_token else {}
    request = Request(f"http://127.0.0.1:{cfg.port}/api/health", headers=headers)
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    deadline = time.monotonic() + args.wait
    pending = ["el servidor local no respondió"]
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            with opener.open(request, timeout=min(2, remaining)) as response:
                health = json.load(response)
            pending = check_health(health) if isinstance(health, dict) else ["respuesta de salud inválida"]
            if not pending:
                print("Los cuatro feeds tienen actividad reciente y el libro está sincronizado.")
                print("La actividad de Bybit puede incluir pongs. /api/health no confirma la suscripción a liquidaciones.")
                return 0
            if isinstance(health, dict) and health.get("mode") == "sim":
                break
        except HTTPError as exc:
            pending = [f"el servidor local respondió con HTTP {exc.code}"]
            exc.close()
            if exc.code == 401:
                pending.append("Configura BTCI_ACCESS_TOKEN en .env con el token del servidor.")
                break
            if 300 <= exc.code < 400:
                break
        except (URLError, TimeoutError):
            pending = ["el servidor local no respondió"]
        except ValueError:
            pending = ["respuesta de salud inválida"]
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    for reason in pending:
        print(reason)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
