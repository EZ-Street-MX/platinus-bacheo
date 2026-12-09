"""Almacenamiento SQLite (WAL) con escrituras por lotes. Solo datos REALES en la base principal;
el modo simulador escribe en otra base (`sim.sqlite`)."""
from __future__ import annotations

import json
import sqlite3
import time
import zlib
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS trades(t INTEGER, price REAL, qty REAL, sell INTEGER, mkt TEXT);
CREATE INDEX IF NOT EXISTS ix_trades_t ON trades(t);
CREATE TABLE IF NOT EXISTS book_snap(t INTEGER, mkt TEXT, mid REAL, bids BLOB, asks BLOB);
CREATE INDEX IF NOT EXISTS ix_book_t ON book_snap(t);
CREATE TABLE IF NOT EXISTS liquidations(t INTEGER, side TEXT, price REAL, qty REAL, usd REAL, venue TEXT);
CREATE TABLE IF NOT EXISTS oi(t INTEGER, oi REAL);
CREATE TABLE IF NOT EXISTS funding(t INTEGER, mark REAL, idx REAL, rate REAL, next_t INTEGER);
CREATE TABLE IF NOT EXISTS book_bins(t INTEGER, mkt TEXT, mid REAL, bin_frac REAL, bids BLOB, asks BLOB);
CREATE INDEX IF NOT EXISTS ix_bins_t ON book_bins(t);
CREATE TABLE IF NOT EXISTS ctx(t INTEGER, k TEXT, v REAL);
CREATE UNIQUE INDEX IF NOT EXISTS ux_ctx ON ctx(k, t);
CREATE TABLE IF NOT EXISTS signals(t INTEGER, horizon TEXT, bias TEXT, score REAL, intensity INTEGER, phase TEXT,
    price REAL, stop REAL, inval REAL, evidence TEXT, fwd_ret REAL, mfe REAL, mae REAL);
CREATE INDEX IF NOT EXISTS ix_sig ON signals(horizon, t);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, t INTEGER, type TEXT, horizon TEXT, dir INTEGER,
    intensity INTEGER, price REAL, title TEXT, text TEXT, snapshot TEXT, outcome TEXT);
CREATE TABLE IF NOT EXISTS advice(id INTEGER PRIMARY KEY AUTOINCREMENT, side INTEGER, open_t INTEGER, entry REAL,
    stop REAL, tp1 REAL, tp2 REAL, comp REAL, close_t INTEGER, exit REAL, result_pct REAL, why_exit TEXT);
CREATE TABLE IF NOT EXISTS bias_changes(t INTEGER, dir INTEGER, price REAL, score REAL, event TEXT);
CREATE TABLE IF NOT EXISTS bias_state(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS predictions(id INTEGER PRIMARY KEY AUTOINCREMENT, t INTEGER, price REAL, dir INTEGER,
    target REAL, invalidation REAL, bands TEXT, source TEXT, validated INTEGER);
CREATE TABLE IF NOT EXISTS paper(id INTEGER PRIMARY KEY AUTOINCREMENT, horizon TEXT, side INTEGER, open_t INTEGER,
    entry REAL, stop REAL, close_t INTEGER, exit REAL, net_bps REAL, reason TEXT, intensity INTEGER);
"""

PRED_COLS = {"grp": "INTEGER", "scenario": "TEXT", "tipo": "TEXT", "trigger": "REAL", "entry": "REAL", "stop": "REAL",
             "tp1": "REAL", "tp2": "REAL", "operable": "INTEGER", "status": "TEXT", "result": "TEXT", "entry_t": "INTEGER",
             "tp1_t": "INTEGER", "result_t": "INTEGER", "detail": "TEXT"}


class Store:
    def __init__(self, path: Path, source: str):
        self.path = Path(path)
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        have = {r[1] for r in self.db.execute("PRAGMA table_info(predictions)")}
        for col, typ in PRED_COLS.items():   # migración: columnas del setup (escenarios) y su evaluación
            if col not in have:
                self.db.execute(f"ALTER TABLE predictions ADD COLUMN {col} {typ}")
        self.db.execute("INSERT OR IGNORE INTO meta VALUES('source', ?)", (source,))
        stored = self.db.execute("SELECT v FROM meta WHERE k='source'").fetchone()[0]
        if stored != source:
            raise RuntimeError(f"La base {self.path} contiene datos '{stored}', no '{source}'. No se mezclan fuentes.")
        self.db.commit()
        self.buf: dict[str, list[tuple]] = {"trades": [], "liquidations": [], "oi": [], "funding": [], "book_snap": [],
                                            "signals": [], "book_bins": [], "ctx": []}
        self.last_flush = time.time()

    def add(self, table: str, row: tuple) -> None:
        self.buf[table].append(row)

    def add_book(self, t: int, mkt: str, mid: float, bids: list, asks: list) -> None:
        z = lambda x: zlib.compress(json.dumps(x, separators=(",", ":")).encode(), 6)  # noqa: E731
        self.buf["book_snap"].append((t, mkt, mid, z(bids), z(asks)))

    def add_bins(self, t: int, mkt: str, mid: float, bin_frac: float, bids: list, asks: list) -> None:
        z = lambda x: zlib.compress(json.dumps(x, separators=(",", ":")).encode(), 6)  # noqa: E731
        self.buf["book_bins"].append((t, mkt, mid, bin_frac, z(bids), z(asks)))

    def add_ctx(self, t: int, key: str, v: float) -> None:
        """Serie de contexto (clave, valor) con `t` = instante en que el dato ya era conocido (causal)."""
        self.buf["ctx"].append((int(t), key, float(v)))

    def flush(self) -> None:
        q = {"trades": "INSERT INTO trades VALUES(?,?,?,?,?)", "liquidations": "INSERT INTO liquidations VALUES(?,?,?,?,?,?)",
             "oi": "INSERT INTO oi VALUES(?,?)", "funding": "INSERT INTO funding VALUES(?,?,?,?,?)",
             "book_snap": "INSERT INTO book_snap VALUES(?,?,?,?,?)",
             "book_bins": "INSERT INTO book_bins VALUES(?,?,?,?,?,?)", "ctx": "INSERT OR IGNORE INTO ctx VALUES(?,?,?)",
             "signals": "INSERT INTO signals(t,horizon,bias,score,intensity,phase,price,stop,inval,evidence) VALUES(?,?,?,?,?,?,?,?,?,?)"}
        with self.db:
            for k, rows in self.buf.items():
                if rows:
                    self.db.executemany(q[k], rows)
                    rows.clear()
        self.last_flush = time.time()

    # --- alertas / paper ---
    def insert_alert(self, a: dict) -> int:
        cur = self.db.execute(
            "INSERT INTO alerts(t,type,horizon,dir,intensity,price,title,text,snapshot) VALUES(?,?,?,?,?,?,?,?,?)",
            (a["t"], a["type"], a.get("horizon"), a.get("dir", 0), a.get("intensity", 0), a["price"], a["title"],
             a["text"], json.dumps(a.get("snapshot", {}))))
        self.db.commit()
        return int(cur.lastrowid)

    def set_alert_outcome(self, alert_id: int, outcome: dict) -> None:
        self.db.execute("UPDATE alerts SET outcome=? WHERE id=?", (json.dumps(outcome), alert_id))
        self.db.commit()

    def recent_alerts(self, limit: int = 100) -> list[dict]:
        rows = self.db.execute("SELECT id,t,type,horizon,dir,intensity,price,title,text,outcome FROM alerts "
                               "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        keys = ("id", "t", "type", "horizon", "dir", "intensity", "price", "title", "text", "outcome")
        out = [dict(zip(keys, r)) for r in rows]
        for o in out:
            o["outcome"] = json.loads(o["outcome"]) if o["outcome"] else None
        return out

    def insert_paper(self, p: dict) -> int:
        cur = self.db.execute("INSERT INTO paper(horizon,side,open_t,entry,stop,intensity) VALUES(?,?,?,?,?,?)",
                              (p["horizon"], p["side"], p["open_t"], p["entry"], p["stop"], p["intensity"]))
        self.db.commit()
        return int(cur.lastrowid)

    def close_paper(self, pid: int, close_t: int, exit_px: float, net_bps: float, reason: str) -> None:
        self.db.execute("UPDATE paper SET close_t=?, exit=?, net_bps=?, reason=? WHERE id=?",
                        (close_t, exit_px, net_bps, reason, pid))
        self.db.commit()

    def paper_rows(self, limit: int = 500) -> list[dict]:
        keys = ("id", "horizon", "side", "open_t", "entry", "stop", "close_t", "exit", "net_bps", "reason", "intensity")
        rows = self.db.execute(f"SELECT {','.join(keys)} FROM paper ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(keys, r)) for r in rows]

    def update_signal_outcomes(self, horizon: str, h_ms: int, now_ms: int, price_at) -> int:
        """Rellena retorno futuro de señales cuyo horizonte ya venció. price_at(t0, t1) -> (close, max, min) o None."""
        rows = self.db.execute("SELECT rowid, t, price FROM signals WHERE horizon=? AND fwd_ret IS NULL AND t<=? LIMIT 2000",
                               (horizon, now_ms - h_ms)).fetchall()
        n = 0
        for rid, t, p in rows:
            r = price_at(t, t + h_ms)
            if r is None:
                self.db.execute("UPDATE signals SET fwd_ret=-999 WHERE rowid=?", (rid,))  # sin datos (hueco)
                continue
            cl, mx, mn = r
            self.db.execute("UPDATE signals SET fwd_ret=?, mfe=?, mae=? WHERE rowid=?",
                            (cl / p - 1, mx / p - 1, mn / p - 1, rid))
            n += 1
        self.db.commit()
        return n
