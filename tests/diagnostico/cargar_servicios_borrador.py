"""GUÍA DE MANTENIMIENTO — tests/diagnostico/cargar_servicios_borrador.py
N25: carga las 39 entradas de docs/conocimiento_propuesto/servicios_borrador.json en
apps/chatbot/engine/data/conocimiento_p8.json con estado «aprobado» (reemplaza las srv_* que
ya estén; las demás entradas no se tocan). Correr desde Web_p8:
  python tests/diagnostico/cargar_servicios_borrador.py
Cada entrada lleva: respuesta_aprobada = respuesta_corta (la plantilla «Sí hacemos X…»),
«que_incluye» (el detalle) o, si el borrador marca falta_contenido_general, solo la respuesta
corta y «sin_detalle»: true. Palabras clave, sinónimos y excluyentes tal cual. Se niega a
cargar si algún texto trae un precio ($ o cifras de miles). N27: si la fuente es FUENTE_ARQUITECTO
(texto validado por el arquitecto), va tal cual, con «validado_arquitecto» (fecha). Después: medir con
probar_conocimiento (docs/diagnostico_conocimiento/H_carga_servicios_N25.md)."""
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
BORRADOR = BASE / "docs" / "conocimiento_propuesto" / "servicios_borrador.json"
DESTINO = BASE / "apps" / "chatbot" / "engine" / "data" / "conocimiento_p8.json"
APROBACION = "borrador N17 ajustado y aprobado en N25 (docs/conocimiento_propuesto/servicios_borrador.json)"
# N27: los textos validados por el arquitecto llevan su fuente tal cual (sin la nota de aprobación).
FUENTE_ARQUITECTO = "validación del arquitecto, 6-dic-2026"
_PRECIO = re.compile(r"\$|\d{1,3}(?:[.,]\d{3})+|\bpesos\b", re.IGNORECASE)


def entrada_cargada(b: dict) -> dict:
    sin_detalle = bool(b.get("falta_contenido_general")) or not (b.get("detalle") or "").strip()
    salida = {
        "id": b["id"], "tema": "servicio", "nombre": b["nombre"],
        "palabras_clave": list(b["palabras_clave"]), "sinonimos": list(b.get("sinonimos") or []),
        "palabras_excluyentes": list(b.get("palabras_excluyentes") or []),
        "respuesta_aprobada": b["respuesta_corta"], "respuesta_corta": b["respuesta_corta"],
    }
    if sin_detalle:
        salida["sin_detalle"] = True
    else:
        salida["que_incluye"] = b["detalle"]
    fuente = b["fuente"] if b["fuente"] == FUENTE_ARQUITECTO else f"{b['fuente']}; {APROBACION}"
    salida.update({"estado": "aprobado", "fuente": fuente, "servicios_04": list(b.get("servicios_04") or [])})
    if b.get("validado_arquitecto"):
        salida["validado_arquitecto"] = b["validado_arquitecto"]
    for campo in ("respuesta_aprobada", "que_incluye"):
        if _PRECIO.search(salida.get(campo) or ""):
            sys.exit(f"{b['id']}: «{campo}» trae un precio; no se carga.")
    return salida


def main() -> None:
    borrador = json.loads(BORRADOR.read_text(encoding="utf-8"))["entradas"]
    base = json.loads(DESTINO.read_text(encoding="utf-8"))
    nuevas = [entrada_cargada(b) for b in borrador]
    ids = {e["id"] for e in nuevas}
    choque = ids & {e["id"] for e in base["entradas"] if not e["id"].startswith("srv_")}
    if choque:
        sys.exit(f"ids repetidos con entradas que no son de servicios: {sorted(choque)}")
    base["entradas"] = [e for e in base["entradas"] if not e["id"].startswith("srv_")] + nuevas
    with DESTINO.open("w", encoding="utf-8", newline="") as fh:  # LF, como el archivo original
        fh.write(json.dumps(base, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(nuevas)} entradas de servicios cargadas ({sum(1 for e in nuevas if e.get('sin_detalle'))} "
          f"sin detalle); total {len(base['entradas'])}.")


if __name__ == "__main__":
    main()
