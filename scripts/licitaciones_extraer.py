"""Extrae registros de obra de pavimentación en Hermosillo desde fuentes públicas (issue #117).

Fuente usada: CompraNet histórico 2010-2022 (SABG) servido por la API CKAN datastore de
www.datos.gob.mx (resource 59d2ed60-ef81-48a4-96ba-46483e373bff). Los JSON crudos se guardan en
data/licitaciones/compranet_hist/ (fuera de git) con --descargar.

Salida: data/licitaciones/registros.csv (vía, tramo, año, tipo, m² si el texto lo declara, fuente).
Uso: python -m scripts.licitaciones_extraer [--descargar]
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
DATOS = Path("/home/user/platinus-bacheo/data/licitaciones")
CRUDO = DATOS / "compranet_hist"
RESOURCE = "59d2ed60-ef81-48a4-96ba-46483e373bff"
API = "https://www.datos.gob.mx/api/3/action/datastore_search"
CONSULTAS = ["Hermosillo", "Hillo", "Hmo", "Hermosillo pavimentacion", "Hermosillo carpeta",
             "Hermosillo recarpeteo", "Hermosillo M2", "Hermosillo blvd", "Hermosillo calle"]

PAVIMENTO = re.compile(r"(?i)paviment|carpeta|recarpet|asf[aá]lt|fresad|bache")
EXCLUIR = re.compile(r"(?i)supervis|control de calidad|suministro|estacionamiento|estudios? y proyecto|"
                     r"\bkm\.? ?\d|tramo:? hermosillo|carretera|caminos? |poblado|bah[ií]a de kino|"
                     r"miguel alem[aá]n|calle 1[0-9] |calle 36 norte|aeropuerto|instalaciones")
M2 = re.compile(r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?:m2|m²|mts2|metros cuadrados)", re.I)
TRAMO = re.compile(r"(?i)\b(?:entre|e/)\s*(.{3,60}?)\s+y\s+(.{3,60}?)(?:[,(;]|\s+en\s|$)")


def descargar() -> None:
    CRUDO.mkdir(parents=True, exist_ok=True)
    for q in CONSULTAS:
        url = API + "?" + urllib.parse.urlencode({"resource_id": RESOURCE, "q": q, "limit": 32000})
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (platinus-escolar)"})
        with urllib.request.urlopen(req, timeout=300) as r:
            (CRUDO / f"q_{q.replace(' ', '_')}.json").write_bytes(r.read())


def tipo_obra(t: str) -> str:
    t = t.lower()
    if re.search(r"bache", t) and not re.search(r"paviment|recarpet|reposici", t):
        return "bacheo"
    if re.search(r"recarpet|fresad|reposici[oó]n de carpeta|rehabilit|reencarpet|conservaci", t):
        return "recarpeteo/rehabilitacion"
    if re.search(r"paviment|construcci", t):
        return "pavimentacion_nueva"
    return "otro"


def cargar() -> list[dict]:
    regs: dict[str, dict] = {}
    for f in sorted(CRUDO.glob("*.json")):
        d = json.loads(f.read_text())
        recs = d["result"]["records"] if isinstance(d, dict) else d
        for r in recs:
            regs.setdefault(r["codigo_contrato"], r)
    return list(regs.values())


def extraer() -> pd.DataFrame:
    filas = []
    for r in cargar():
        texto = f"{r['titulo_contrato']} | {r['descripcion_contrato']}".replace("\n", " ")
        if not PAVIMENTO.search(texto) or EXCLUIR.search(texto):
            continue
        if not re.search(r"(?i)hermosillo|hillo|hmo", texto):
            continue
        # m² de la descripción (el título suele repetirla abreviada); respaldo: el título.
        m2 = [float(x.replace(",", "")) for x in M2.findall(r["descripcion_contrato"] or "")] or \
            [float(x.replace(",", "")) for x in M2.findall(r["titulo_contrato"] or "")]
        tramo = TRAMO.search(r["descripcion_contrato"] or "") or TRAMO.search(r["titulo_contrato"] or "")
        filas.append({
            "codigo_contrato": r["codigo_contrato"], "codigo_expediente": r["codigo_expediente"],
            "anio": (r.get("ff_fecha_inicio") or "")[:4], "tipo": tipo_obra(texto),
            "m2_texto": sum(m2) if m2 else None, "n_valores_m2": len(m2),
            "cruce_a": tramo.group(1).strip() if tramo else "",
            "cruce_b": tramo.group(2).strip() if tramo else "",
            "importe_mxn": r["importe"], "titulo": r["titulo_contrato"],
            "descripcion": r["descripcion_contrato"][:600],
            "fuente": f"{API}?resource_id={RESOURCE} (codigo_contrato={r['codigo_contrato']})",
        })
    return pd.DataFrame(filas).sort_values(["anio", "codigo_contrato"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--descargar", action="store_true")
    a = ap.parse_args()
    if a.descargar:
        descargar()
    df = extraer()
    df.to_csv(DATOS / "registros.csv", index=False)
    cand = df[(df.cruce_a != "") & (df.tipo != "bacheo")]
    cols = ["codigo_contrato", "codigo_expediente", "anio", "tipo", "m2_texto",
            "cruce_a", "cruce_b", "titulo"]
    cand[cols].to_csv(
        RAIZ / "docs/evaluacion/licitaciones_candidatas.csv", index=False)
    print(f"{len(df)} registros; con m² declarado: {df.m2_texto.notna().sum()}; "
          f"con tramo: {(df.cruce_a != '').sum()}")
    print(df.groupby("tipo").size().to_string())


if __name__ == "__main__":
    main()
