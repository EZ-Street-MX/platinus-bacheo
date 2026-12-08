"""Resume resultados observados por detector y horizonte desde una base local."""
from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from .config import HORIZONS, ROOT


def evaluate(path: Path, *, phase: str | None = None) -> dict:
    coverage = {horizon: Counter() for horizon in HORIZONS}
    groups = {}
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        source = db.execute("SELECT v FROM meta WHERE k='source'").fetchone()
        if source != ("binance",):
            raise ValueError("Se requiere una base de mercado real identificada como binance.")
        rows = db.execute(
            "SELECT t,horizon,evidence,fwd_ret,mfe,mae FROM signals "
            "WHERE ? IS NULL OR phase=? ORDER BY horizon,t,rowid", (phase, phase)
        )
        for t, horizon, evidence, ret, high, low in rows:
            if horizon not in coverage:
                continue
            counts = coverage[horizon]
            if ret is None:
                counts["pending"] += 1
                continue
            if ret == -999 or not all(
                isinstance(value, (int, float)) and math.isfinite(value)
                for value in (ret, high, low)
            ):
                counts["unavailable"] += 1
                continue
            counts["labeled"] += 1
            directions: dict[str, set[str]] = {}
            for token in (evidence or "").split(","):
                if len(token) > 1 and token[-1] in "+-":
                    directions.setdefault(token[:-1], set()).add(token[-1])
            for detector, sides in directions.items():
                if len(sides) != 1:
                    counts["conflicting_detector_rows"] += 1
                    continue
                stats = groups.setdefault((horizon, detector), Counter())
                if stats["n"] and t < stats["last_t_ms"] + HORIZONS[horizon]:
                    stats["overlap_skipped"] += 1
                    continue
                if not stats["n"]:
                    stats["first_t_ms"] = t
                stats["last_t_ms"] = t
                if "+" not in sides:
                    signed_ret, favorable, adverse = -ret, -low, -high
                else:
                    signed_ret, favorable, adverse = ret, high, low
                stats["n"] += 1
                stats["wins" if signed_ret > 0 else "losses" if signed_ret < 0 else "ties"] += 1
                stats["returns"] += signed_ret
                stats["favorable"] += favorable
                stats["adverse"] += adverse
    return {
        "source": "binance",
        "phase": phase,
        "coverage": {h: {key: counts[key] for key in
                         ("labeled", "pending", "unavailable", "conflicting_detector_rows")}
                     for h, counts in coverage.items()},
        "detectors": [
            {
                "horizon": horizon, "detector": detector,
                **{key: stats[key] for key in ("n", "wins", "losses", "ties", "overlap_skipped",
                                               "first_t_ms", "last_t_ms")},
                "mean_return_bps": stats["returns"] * 10_000 / stats["n"],
                "mean_mfe_bps": stats["favorable"] * 10_000 / stats["n"],
                "mean_mae_bps": stats["adverse"] * 10_000 / stats["n"],
            }
            for (horizon, detector), stats in sorted(groups.items())
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(os.environ.get("BTCI_DB", ROOT / "data" / "btcintel.sqlite")))
    parser.add_argument("--phase", choices=("anticipacion", "en_curso", "formandose", "neutral"))
    args = parser.parse_args()
    try:
        report = evaluate(args.db, phase=args.phase)
    except (sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
