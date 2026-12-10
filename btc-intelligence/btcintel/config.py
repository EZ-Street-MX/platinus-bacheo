"""Configuración por variables de entorno (prefijo BTCI_). Sin claves de trading: solo datos públicos."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Carga ROOT/.env sin dependencias; las variables ya definidas en el entorno tienen prioridad."""
    if not path.exists():
        return
    raw = path.read_bytes()
    # El Bloc de notas de Windows puede guardar en UTF-8 con BOM, UTF-16 ("Unicode") o ANSI: nunca debe impedir arrancar.
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    for line in text.splitlines():
        line = line.split(" #")[0].strip().lstrip("\ufeff")
        if line.lower().startswith("export "):
            line = line[7:].strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":   # quitar comillas: KEY="valor"
                v = v[1:-1]
            os.environ.setdefault(k.strip(), v.strip())


_load_dotenv(ROOT / ".env")


def _env(name: str, default: str) -> str:
    return os.environ.get(f"BTCI_{name}", default)


def _f(name: str, default: float) -> float:
    return float(_env(name, str(default)))


def _b(name: str, default: bool) -> bool:
    return _env(name, "1" if default else "0").lower() in ("1", "true", "yes", "si", "sí")


# Horizontes de análisis: nombre -> (milisegundos, temporalidad de velas usada)
HORIZONS: dict[str, int] = {"30s": 30_000, "1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000,
                            "4h": 14_400_000, "1d": 86_400_000}


@dataclass
class Settings:
    symbol: str = field(default_factory=lambda: _env("SYMBOL", "BTCUSDT").upper())
    # "binance" = datos reales; "sim" = simulador SINTÉTICO para pruebas sin red (nunca se mezcla con datos reales)
    mode: str = field(default_factory=lambda: _env("MODE", "binance"))
    # Libro de órdenes a mantener: "futures" (más volumen en BTC) o "spot"
    book_market: str = field(default_factory=lambda: _env("BOOK_MARKET", "futures"))
    spot_rest: str = field(default_factory=lambda: _env("SPOT_REST", "https://api.binance.com"))
    spot_ws: str = field(default_factory=lambda: _env("SPOT_WS", "wss://stream.binance.com:9443"))
    fut_rest: str = field(default_factory=lambda: _env("FUT_REST", "https://fapi.binance.com"))
    # Desde 2025 Binance USD-M separa rutas: /public (profundidad) y /market (aggTrade, forceOrder, markPrice)
    fut_ws_public: str = field(default_factory=lambda: _env("FUT_WS_PUBLIC", "wss://fstream.binance.com/public"))
    fut_ws_market: str = field(default_factory=lambda: _env("FUT_WS_MARKET", "wss://fstream.binance.com/market"))
    # Bybit: liquidaciones completas (allLiquidation) gratis; Binance forceOrder solo envía 1 por segundo (subestima cascadas)
    bybit_ws: str = field(default_factory=lambda: _env("BYBIT_WS", "wss://stream.bybit.com/v5/public/linear"))
    use_bybit_liq: bool = field(default_factory=lambda: _b("BYBIT_LIQ", True))
    # Fuentes de contexto adicionales (todas públicas, sin clave). BTCI_EXTRA_FEEDS=0 desactiva todas; cada una tiene su flag.
    # Sus evidencias entran con peso 0 en el score (ver signals.MICRO_W) hasta que `learn` las valide; se graban siempre.
    extra_feeds: bool = field(default_factory=lambda: _b("EXTRA_FEEDS", True))
    feed_futdata: bool = field(default_factory=lambda: _b("FEED_FUTDATA", True))      # posicionamiento/taker/basis (REST 5 min)
    feed_spot: bool = field(default_factory=lambda: _b("FEED_SPOT", True))            # aggTrade SPOT => CVD spot vs perpetuo
    feed_coinbase: bool = field(default_factory=lambda: _b("FEED_COINBASE", True))    # prima Coinbase BTC-USD
    feed_deribit: bool = field(default_factory=lambda: _b("FEED_DERIBIT", True))      # DVOL
    book_bins: bool = field(default_factory=lambda: _b("BOOK_BINS", True))            # libro agregado ±2 % en bins de 0.05 %
    record_book_raw: bool = field(default_factory=lambda: _b("RECORD_BOOK_RAW", True))  # snapshots crudos (200 niveles)
    coinbase_ws: str = field(default_factory=lambda: _env("COINBASE_WS", "wss://ws-feed.exchange.coinbase.com"))
    coinbase_product: str = field(default_factory=lambda: _env("COINBASE_PRODUCT", "BTC-USD"))
    deribit_rest: str = field(default_factory=lambda: _env("DERIBIT_REST", "https://www.deribit.com/api/v2"))
    db_path: Path = field(default_factory=lambda: Path(_env("DB", str(ROOT / "data" / "btcintel.sqlite"))))
    host: str = field(default_factory=lambda: _env("HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(_env("PORT", "8000")))
    access_token: str = field(default_factory=lambda: _env("ACCESS_TOKEN", ""))
    telegram_token: str = field(default_factory=lambda: os.environ.get("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat: str = field(default_factory=lambda: os.environ.get("TELEGRAM_CHAT_ID", ""))
    # Telegram: por defecto solo avisos del asistente (entrar/salir); 0 = también alertas técnicas
    telegram_only_assistant: bool = field(default_factory=lambda: _b("TELEGRAM_ONLY_ASSISTANT", True))
    # Umbral mínimo de nocional (USD) para considerar una operación "grande"; el umbral real es dinámico (máx. con p99.5)
    big_trade_min_usd: float = field(default_factory=lambda: _f("BIG_TRADE_MIN_USD", 250_000))
    # Muro: nivel con tamaño >= k × mediana de niveles cercanos y nocional mínimo
    wall_k: float = field(default_factory=lambda: _f("WALL_K", 8.0))
    wall_min_usd: float = field(default_factory=lambda: _f("WALL_MIN_USD", 1_000_000))
    liq_cascade_usd: float = field(default_factory=lambda: _f("LIQ_CASCADE_USD", 2_000_000))
    # Grabación: snapshots del libro (top N por lado) cada X segundos; operaciones crudas
    record_book_every_s: float = field(default_factory=lambda: _f("RECORD_BOOK_EVERY_S", 5.0))
    record_book_levels: int = field(default_factory=lambda: int(_env("RECORD_BOOK_LEVELS", "200")))
    record_trades: bool = field(default_factory=lambda: _b("RECORD_TRADES", True))
    # Paper trading (sin dinero real)
    paper_enabled: bool = field(default_factory=lambda: _b("PAPER", True))
    paper_min_intensity: int = field(default_factory=lambda: int(_env("PAPER_MIN_INTENSITY", "45")))
    fee_bps: float = field(default_factory=lambda: _f("FEE_BPS", 4.0))  # comisión por lado (taker futuros ≈ 4–5 bps)
    slippage_bps: float = field(default_factory=lambda: _f("SLIPPAGE_BPS", 1.0))
    alert_min_intensity: int = field(default_factory=lambda: int(_env("ALERT_MIN_INTENSITY", "40")))
    lan_url: str | None = None   # se rellena al arrancar en modo red local
    calibration_path: Path = field(default_factory=lambda: Path(_env("CALIBRATION", str(ROOT / "data" / "calibration.json"))))

    def __post_init__(self) -> None:
        if self.mode == "sim" and "BTCI_DB" not in os.environ:
            # Los datos sintéticos van a un archivo separado para no contaminar el histórico real.
            self.db_path = ROOT / "data" / "sim.sqlite"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
