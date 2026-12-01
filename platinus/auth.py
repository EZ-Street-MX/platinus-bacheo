"""Autenticación opcional: solo con PLATINUS_PASSWORD (sesión por cookie firmada o HTTP Basic)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import os
import secrets
import time
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

COOKIE = "platinus_sesion"
SESION_S = 12 * 3600
MAX_INTENTOS = 10
VENTANA_S = 600
MAX_IPS = 1000
MAX_FALLOS_GLOBALES = 100  # tope total por ventana: X-Forwarded-For falsificable sin proxy
MAX_BODY_BYTES = 8 * 1024 * 1024
MAX_BODY_ORTOFOTO_BYTES = 513 * 1024 * 1024
RUTAS_LIBRES = frozenset({"/api/health", "/login", "/logout"})
_SECRETO_ALEATORIO = secrets.token_bytes(32)
_fallos: dict[str, list[float]] = {}


def password() -> str | None:
    return os.environ.get("PLATINUS_PASSWORD") or None


def _secreto() -> bytes:
    s = os.environ.get("PLATINUS_SECRET")
    return s.encode() if s else _SECRETO_ALEATORIO


def _firma(msg: str) -> str:
    return hmac.new(_secreto(), msg.encode(), hashlib.sha256).hexdigest()


def crear_token(ahora: float | None = None) -> str:
    exp = str(int((ahora or time.time()) + SESION_S))
    return f"{exp}.{_firma(exp)}"


def token_valido(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    exp, firma = token.split(".", 1)
    if not hmac.compare_digest(firma, _firma(exp)):
        return False
    return exp.isdigit() and int(exp) > time.time()


def password_correcta(candidata: str) -> bool:
    esperada = password() or ""
    return hmac.compare_digest(
        hashlib.sha256(candidata.encode()).digest(), hashlib.sha256(esperada.encode()).digest()
    )


def _ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[-1].strip()  # la añade el proxy de confianza
    return request.client.host if request.client else "?"


def _bloqueado(ip: str) -> bool:
    ahora = time.time()
    if len(_fallos) > MAX_IPS:  # acota memoria y evita eludir el límite rotando X-Forwarded-For
        for k in [k for k, v in _fallos.items() if not v or ahora - v[-1] >= VENTANA_S]:
            del _fallos[k]
    recientes = [t for t in _fallos.get(ip, []) if ahora - t < VENTANA_S]
    _fallos[ip] = recientes
    global_ = sum(len(v) for v in _fallos.values())
    return len(recientes) >= MAX_INTENTOS or global_ >= MAX_FALLOS_GLOBALES


def _registrar_fallo(ip: str) -> None:
    _fallos.setdefault(ip, []).append(time.time())


def _basic_ok(request: Request) -> bool | None:
    """True/False si trae cabecera Basic; None si no la trae."""
    cab = request.headers.get("authorization", "")
    if not cab.lower().startswith("basic "):
        return None
    try:
        _, _, clave = base64.b64decode(cab[6:], validate=True).decode().partition(":")
    except ValueError:
        return False
    return password_correcta(clave)


def _seguro(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


PAGINA_LOGIN = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PLATINUS · Iniciar sesión</title>
<style>body{{font-family:system-ui,sans-serif;background:#1c2530;color:#222;display:flex;min-height:100vh;
align-items:center;justify-content:center;margin:0}}form{{background:#fff;padding:2rem;border-radius:8px;
width:19rem;box-shadow:0 4px 20px #0006}}h1{{margin:0 0 .2rem;letter-spacing:.2em;font-size:1.6rem}}
p{{margin:0 0 1rem;color:#666;font-size:.9rem}}input,button{{width:100%;box-sizing:border-box;padding:.6rem;
margin-top:.6rem;font-size:1rem}}button{{background:#2f6fed;color:#fff;border:0;border-radius:4px;cursor:pointer}}
.e{{color:#b00020;font-size:.9rem;margin-top:.6rem}}</style></head><body>
<form method="post" action="/login"><h1>PLATINUS</h1><p>Medición de carpeta asfáltica</p>
<input type="password" name="password" placeholder="Contraseña" autofocus required
autocomplete="current-password">
<button type="submit">Iniciar sesión</button>{error}</form></body></html>"""


def _login_html(error: str = "", status: int = 200) -> HTMLResponse:
    msg = f'<div class="e">{html.escape(error)}</div>' if error else ""
    return HTMLResponse(PAGINA_LOGIN.format(error=msg), status_code=status)


def _poner_cookie(resp: Response, request: Request) -> None:
    resp.set_cookie(
        COOKIE,
        crear_token(),
        max_age=SESION_S,
        httponly=True,
        samesite="lax",
        secure=_seguro(request),
        path="/",
    )


async def _login(request: Request) -> Response:
    if request.method == "GET":
        return _login_html()
    ip = _ip(request)
    if _bloqueado(ip):
        return _login_html("Demasiados intentos. Espera unos minutos.", 429)
    cuerpo = parse_qs((await request.body()).decode(errors="replace"))
    if password_correcta((cuerpo.get("password") or [""])[0]):
        resp = RedirectResponse("/", status_code=303)
        _poner_cookie(resp, request)
        return resp
    _registrar_fallo(ip)
    return _login_html("Contraseña incorrecta.", 401)


async def middleware(request: Request, call_next):
    ruta = request.url.path
    try:
        tam = int(request.headers.get("content-length", "0"))
    except ValueError:
        tam = 0
    limite = MAX_BODY_ORTOFOTO_BYTES if ruta == "/api/ortofotos" else MAX_BODY_BYTES
    if "chunked" in request.headers.get("transfer-encoding", "").lower() and ruta != "/api/ortofotos":
        return JSONResponse({"detail": "Se requiere Content-Length"}, status_code=411)
    if tam > limite:
        return JSONResponse({"detail": "Petición demasiado grande"}, status_code=413)

    if password() is not None:
        if ruta == "/login" and request.method in ("GET", "POST"):
            resp = await _login(request)
        elif ruta == "/logout":
            resp = RedirectResponse("/login", status_code=303)
            resp.delete_cookie(COOKIE, path="/")
        elif ruta in RUTAS_LIBRES or token_valido(request.cookies.get(COOKIE)):
            resp = await call_next(request)
        else:
            ip = _ip(request)
            basic = _basic_ok(request)
            if basic is not None and _bloqueado(ip):
                resp = JSONResponse({"detail": "Demasiados intentos"}, status_code=429)
            elif basic:
                resp = await call_next(request)
            else:
                if basic is False:
                    _registrar_fallo(ip)
                if ruta.startswith("/api/"):
                    resp = JSONResponse(
                        {"detail": "No autenticado"},
                        status_code=401,
                        headers={"WWW-Authenticate": 'Basic realm="PLATINUS"'},
                    )
                else:
                    resp = RedirectResponse("/login", status_code=303)
    else:
        resp = await call_next(request)

    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    # Los proveedores de mosaicos (OSM) exigen Referer: enviar solo el origen a otros sitios.
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return resp
