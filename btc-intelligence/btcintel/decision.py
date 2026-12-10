"""Fuente única de verdad de la dirección a operar: snapshot["decision"].

Reemplaza la lectura de varias fuentes que se contradicen (asistente, sesgo "Ahora", setup de Predecir, chips).
- Solo se reevalúa al cierre de cada vela de 15 m y con permanencia mínima (MIN_HOLD_MS) entre entradas.
- Una entrada se mantiene hasta stop / invalidación / objetivo / expiración; el precio puede invalidarla en cualquier momento.
- El setup sale de setup.build_setup (el mismo de /api/prediction); el asistente solo puede proponer la dirección del sesgo
  (o, con sesgo SIN VENTAJA, un setup técnico claro) y puede vetar si recomienda lo contrario.
"""
from __future__ import annotations

from .orderflow import confirma

STEP_MS = 900_000
MIN_HOLD_MS = 30 * 60_000          # permanencia mínima entre entradas (y tras salir)
SALIR_MS = 15 * 60_000             # la orden de salir se muestra hasta el siguiente cierre de 15 m
ENTRAR_MS = 15 * 60_000            # fase "entrar" hasta el siguiente cierre de 15 m
EXPIRA_MS = 72 * 3_600_000
SETUP_KEYS = ("entry", "stop", "tp1", "tp2", "rr1", "stop_reason", "tp_reasons", "zona", "tipo", "condicion")


def _f(p: float) -> str:
    return f"{p:,.0f}"


class DecisionEngine:
    def __init__(self) -> None:
        self.st: dict = {"accion": "ESPERAR", "fase": "esperar", "desde_ms": None, "precio_desde": None, "setup": None,
                         "razones": [], "cambia_si": "", "_inv": None, "_entry_t": None, "_exit_t": None, "_step": None,
                         "_cand": None}
        self.changes: list[dict] = []

    # ------------------------------------------------------------------ utilidades
    def _set(self, now: int, price: float, accion: str, fase: str, setup: dict | None, razones: list[str], inv=None) -> None:
        s = self.st
        if s["accion"] != accion:
            self.changes.append({"t": now, "de": s["accion"], "a": accion, "price": price})
        s.update(accion=accion, fase=fase, desde_ms=now, precio_desde=price, setup=setup, razones=razones[:3], _inv=inv)

    @staticmethod
    def _pick(setup: dict | None, direction: dict, advice: dict | None) -> dict | None:
        """Escenario operable que se puede proponer ahora (o None)."""
        if not setup or not setup.get("disponible"):
            return None
        esc = next((e for e in setup.get("escenarios", []) if e.get("id") == "principal"), None)
        if not esc or not esc.get("operable") or esc.get("stop") is None or esc.get("tp1") is None:
            return None
        bias = direction.get("dir_code") or 0
        if bias and esc["dir"] != bias:
            return None
        if not bias and not (esc.get("tecnico") and esc.get("zona")):
            return None
        act = (advice or {}).get("action")
        if act in ("LONG", "SHORT") and (1 if act == "LONG" else -1) != esc["dir"]:
            return None                      # el asistente ve lo contrario: no hay consenso, se espera
        return esc

    @staticmethod
    def _razon_flujo(flujo: dict | None, d: int) -> list[str]:
        """Razones de flujo a favor de la dirección d (+1/-1)."""
        return [r["texto"] for r in (flujo or {}).get("razones", []) if r["lado"] == d]

    def _cambia_si(self, direction: dict, setup: dict | None) -> str:
        s = self.st
        if s["accion"] != "ESPERAR":
            st = s["setup"] or {}
            tp = st.get("tp2") or st.get("tp1")
            inv = s.get("_inv")
            txt = f"Cambia si el precio cruza el stop {_f(st['stop'])}" if st.get("stop") else "Cambia si se invalida"
            if inv:
                txt += f" o la invalidación {_f(inv)}"
            return txt + (f", llega al objetivo {_f(tp)}" if tp else "") + " o pasan 72 h."
        parts = []
        if setup and setup.get("disponible"):
            for e in setup.get("escenarios", []):
                if e.get("id") == "long_si_rompe" and e.get("condicion"):
                    parts.append(f"LONG {e['condicion']}")
                elif e.get("id") == "short_si_pierde" and e.get("condicion"):
                    parts.append(f"SHORT {e['condicion']}")
        if not direction.get("dir_code"):
            base = "El sesgo debe pasar a LONG/SHORT o aparecer un setup técnico claro en el próximo cierre de 15 m"
        else:
            base = "Debe aparecer un setup con R:R suficiente sobre niveles reales en el próximo cierre de 15 m"
        return base + (". " + "; ".join(parts) if parts else ".")

    # ------------------------------------------------------------------ ciclo
    def update(self, now: int, price: float, direction: dict, advice: dict | None, get_setup, usdt=None,
               flujo: dict | None = None, usar_flujo: bool = False) -> dict:
        """get_setup(): callable perezoso -> build_setup(...) (solo se llama al cierre de vela de 15 m).
        usdt: callable(setup_dict) -> dict con tamaño en USDT (opcional).
        flujo: snapshot["orderflow"] (orderflow.agregar). Sin usar_flujo (data/orderflow.json) solo aporta razones;
        con él además VETA entradas con flujo contrario (|score| >= UMBRAL) y las confirma si coincide."""
        s = self.st
        step = now // STEP_MS
        if price != price or not price:
            return self.view()
        # 1) invalidación / objetivo / expiración: en cualquier momento (precio en vivo)
        if s["accion"] in ("LONG", "SHORT") and s["fase"] in ("entrar", "en_operacion"):
            d = 1 if s["accion"] == "LONG" else -1
            st = s["setup"]
            why = None
            if d * (price - st["stop"]) <= 0:
                why = f"Stop {_f(st['stop'])} cruzado: la idea se invalidó."
            elif s["_inv"] and d * (price - s["_inv"]) <= 0:
                why = f"Invalidación del sesgo {_f(s['_inv'])} cruzada."
            elif d * (price - (st.get("tp2") or st["tp1"])) >= 0:
                why = f"Objetivo {_f(st.get('tp2') or st['tp1'])} alcanzado: cerrar."
            elif now - s["desde_ms"] >= EXPIRA_MS:
                why = "La idea expiró (72 h)."
            if why:
                s["_exit_t"] = now
                self._set(now, price, "ESPERAR", "salir", None, [why])
                s["cambia_si"] = "Espera un nuevo setup (mínimo 30 min)."
                s["_step"] = step
                return self.view()
            if s["fase"] == "entrar" and now - s["desde_ms"] >= ENTRAR_MS:
                s["fase"] = "en_operacion"
        # 2) la orden de salir se muestra hasta el siguiente cierre de 15 m
        if s["fase"] == "salir" and now - s["desde_ms"] >= SALIR_MS:
            s["fase"] = "esperar"
            s["accion"] = "ESPERAR"
        # 3) evaluación de entrada: solo al cierre de vela de 15 m y con permanencia mínima
        if s["accion"] == "ESPERAR" and step != s["_step"]:
            s["_step"] = step
            last = max(s["_entry_t"] or 0, s["_exit_t"] or 0)
            setup = get_setup()
            esc = self._pick(setup, direction, advice) if now - last >= MIN_HOLD_MS else None
            conf = confirma(flujo, esc["dir"]) if esc is not None else 0
            if esc is not None and usar_flujo and conf < 0:
                s["_veto"] = self._razon_flujo(flujo, -esc["dir"]) or [f"score {flujo['score']:+.2f}"]
                esc = None
            else:
                s.pop("_veto", None)
            if esc is not None:
                d = esc["dir"]
                su = {k: esc.get(k) for k in SETUP_KEYS}
                su["tp_reasons"] = list(esc.get("tp_reasons") or [])
                su["entrada"] = su["entry"]                       # alias para la web
                if usdt:
                    su["usdt"] = usdt(su)
                raz = list(direction.get("reasons") or [])[:2] or [esc.get("nota") or "Setup técnico sobre niveles reales"]
                fr = self._razon_flujo(flujo, d)
                if fr:
                    raz = raz[:1] + fr[:1]
                    if usar_flujo and conf > 0:
                        raz[-1] += " (confirma)"
                raz.append(f"R:R {esc['rr1']} hacia {su['tp_reasons'][0]}" if su["tp_reasons"] else f"R:R {esc['rr1']}")
                s["_entry_t"] = now
                inv = direction.get("invalidation") if direction.get("dir_code") == d else None
                self._set(now, price, "LONG" if d > 0 else "SHORT", "entrar", su, raz, inv)
            if s["accion"] == "ESPERAR":
                s["razones"] = (["Sin ventaja clara: " + (direction.get("reasons") or ["sin sesgo definido"])[0]]
                                if not direction.get("dir_code") else ["Hay sesgo " + direction["dir"] + " pero aún sin entrada válida (R:R/niveles)"])
                if s.get("_veto"):
                    s["razones"] = ["Flujo de órdenes en contra: " + s["_veto"][0]] + s["razones"][:1]
                elif flujo and flujo.get("razones"):
                    s["razones"] = s["razones"][:1] + [flujo["razones"][0]["texto"]]
                if s["desde_ms"] is None:
                    s["desde_ms"], s["precio_desde"] = now, price
            s["cambia_si"] = self._cambia_si(direction, setup)
        elif s["accion"] != "ESPERAR":
            s["cambia_si"] = self._cambia_si(direction, None)
        return self.view()

    def view(self) -> dict:
        v = {k: x for k, x in self.st.items() if not k.startswith("_")}
        a = v["accion"]
        v["titular"] = ({"LONG": "Comprar (LONG)", "SHORT": "Vender (SHORT)"}[a] + (" ahora" if v["fase"] == "entrar" else " en curso")
                        if a in ("LONG", "SHORT") else "Cerrar la operación" if v["fase"] == "salir" else "Esperar: sin ventaja clara")
        return v
