"""Genera la capa «Ciudad completa» (teselas en data/resultados/_ciudad). Incremental; `--completo` rehace.
Uso: PLATINUS_DATA_DIR=... python scripts/capa_ciudad.py [--completo]"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from platinus import capa_ciudad  # noqa: E402

if __name__ == "__main__":
    capa_ciudad.generar(completo="--completo" in sys.argv, log=print)
