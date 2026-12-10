# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/precio_servicio.py
# -----------------------------------------------------------------------------
# N37 (Parte 1): una pregunta de precio que NOMBRA un servicio se responde por
# ESE servicio, en cualquier etapa (exploración, toma de datos, tras enviar):
# - con medida asignada: el total aproximado; sin medida: la referencia por m²
#   (el mismo cálculo de conductor._texto_precio, con solo ese servicio);
# - sin rango en el catálogo (rejas, portones, los «sin_detalle», los libres o
#   un precio oculto): SIN_RANGO («Las rejas se cotizan en la visita técnica,
#   según el diseño y la medida.»).
# Nunca el precio de otro servicio. Si nombra varios, uno por uno.
# - menciones(texto, estado): los servicios nombrados (respuesta_servicios.
#   servicios_mencionados) o, con «eso / ese / esa», el último servicio que
#   nombró el cliente (estado["ultimo_servicio"], ver recordar()).
# - texto(estado, menciones, m2): la respuesta sin pregunta final (la pregunta
#   siguiente la pone quien llama).
# - recordar(estado, texto, turno): guarda el último servicio nombrado (solo
#   si el mensaje nombró UNO).
# - _por_objeto: «precio del drywall»: la palabra no nombra un servicio sola;
#   los servicios en cuyas palabras clave aparece (máximo MAX_POR_OBJETO).
# Si el mensaje no nombra ninguno, quien llama sigue como antes (la ficha).
# Probar: python manage.py test tests.guiones.test_n37 --parallel 1
# N46 (2): si el servicio nombrado no es del catálogo pero su nombre lleva a
# UN solo servicio del 04 («2 sanitarios»), también su rango
# (con la cantidad del mensaje). Pintura de metal: METAL_SIN_PRECIO una vez.
# N47: la modalidad de la ficha (solo mano de obra) cuenta en el rango; sin
# fila y dependiente de la causa (goteras): estimado_siempre.SIN_PRECIO_CAUSA.
# N51-A: los servicios con rango van en UN bloque de formato_precios.texto.
# N51 (B6): un material de piso suelto que lleva a varios servicios («porcelanato»)
# se desempata con «piso en …» si eso lleva a uno solo de ellos.
# =============================================================================
import copy
import re
from typing import Optional

SIN_RANGO = "{nombre} se {verbo} en la visita técnica, según el diseño y la medida."
SIN_RANGO_MEDIDA = ", según el diseño y la medida."
_REFERENTE = re.compile(r"\b(?:eso|ese|esa|esos|esas|esto|este|esta|ellas?|ellos?)\b|\bson (?:muy |tan )?car[oa]s\b|"
                        r"\b(?:es|son|sale|salen) (?:muy |tan )?(?:car[oa]s?|barat[oa]s?)\b")


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "")


def recordar(estado: dict, texto: str, turno: Optional[int] = None) -> None:
    """El último servicio que nombró el cliente (para «eso», «son caras?»)."""
    from . import respuesta_servicios as rs
    try:
        menciones = rs.servicios_mencionados(texto, estado)
    except Exception:  # noqa: BLE001 — recordar nunca rompe el turno
        return
    if len(menciones) == 1:
        m = menciones[0]
        estado["ultimo_servicio"] = {"nombre": m.nombre, "palabra": m.palabra, "clave": m.clave_ficha,
                                     "det": m.det, "entrada": (m.entrada or {}).get("id"),
                                     "turno": estado.get("turnos") if turno is None else turno}


def _de_memoria(estado: dict):
    from . import respuesta_servicios as rs
    ultimo = estado.get("ultimo_servicio") or {}
    if not ultimo.get("nombre"):
        return None
    clave = ultimo.get("clave")
    if clave is None:
        # Se nombró antes de estar en la ficha: ¿ya está?
        from . import servicios_reglas as sr
        det = ultimo.get("det")
        presente = sr.presente(estado, det["id"]) if det else None
        if presente is None:
            presente = next((s for s in estado.get("servicios") or []
                             if rs._misma_familia(rs._nombre_ficha(s), ultimo.get("palabra") or ultimo["nombre"])), None)
        clave = presente["clave"] if presente else None
    entrada = rs._entrada(ultimo["entrada"]) if ultimo.get("entrada") else None
    return rs.Mencion(ultimo["nombre"], entrada, clave, bool(ultimo.get("det")), det=ultimo.get("det"),
                      palabra=ultimo.get("palabra") or "")


# N37: lo que se pregunta en «precio del drywall», «cuánto cuesta el drywall».
_OBJETO_PRECIO = re.compile(r"\b(?:precio|precios|valor|costo)\s+(?:de|del|de la|de los|de las)\s+([a-zñ]{4,})\b|"
                            r"\b(?:cuesta|cuestan|vale|valen|sale|salen)\s+(?:el|la|los|las|un|una|unos|unas)\s+"
                            r"([a-zñ]{4,})\b")
MAX_POR_OBJETO = 3


def _por_objeto(texto: str, estado: dict) -> list:
    """N37: la palabra que se pregunta no nombra un servicio por sí sola
    («drywall»): los servicios en cuyas palabras clave aparece («cielo en
    drywall», «muro en drywall»), cada uno con esa frase. Solo en la
    pregunta de precio y como último recurso."""
    from . import conocimiento as kb
    from . import respuesta_servicios as rs
    m = _OBJETO_PRECIO.search(_norm(texto))
    if not m:
        return []
    palabra = m.group(1) or m.group(2)
    salida, vistos = [], set()
    for e in kb.entradas():
        if e.get("tema") != kb.TEMA_SERVICIO or e.get("estado") != kb.APROBADO:
            continue
        frase = next((f for f in e.get("palabras_clave") or [] if palabra in _norm(f).split()), None)
        if frase is None:
            continue
        for mencion in rs.servicios_mencionados(frase, estado)[:1]:
            clave = mencion.clave_ficha or (mencion.det or {}).get("id") or mencion.nombre
            if clave in vistos:
                continue
            vistos.add(clave)
            if not mencion.det:
                mencion.palabra = frase.strip().lower()  # N39: con sus tildes
            salida.append(mencion)
    return salida[:MAX_POR_OBJETO]


def menciones(texto: str, estado: dict, referente: bool = True) -> list:
    from . import respuesta_servicios as rs
    encontradas = rs.servicios_mencionados(texto, estado)
    if not encontradas and not _REFERENTE.search(_norm(texto)):
        encontradas = _por_objeto(texto, estado)
    if encontradas or not referente or not _REFERENTE.search(_norm(texto)):
        return encontradas
    memoria = _de_memoria(estado)
    return [memoria] if memoria is not None else []


def nombre_de(m) -> str:
    """El nombre con que se responde: la palabra del cliente («rejas») si el
    servicio no está en el catálogo; si no, el nombre del servicio."""
    nombre = m.palabra if (m.palabra and not m.det) else m.nombre
    return (nombre or "").strip()


def _con_articulo(nombre: str) -> str:
    from . import estimado_referencial as er
    texto = er._nombre_con_articulo(nombre.lower())
    return texto[:1].upper() + texto[1:]


def _plural(nombre: str) -> bool:
    primera = _norm(nombre).split()[0] if _norm(nombre) else ""
    return primera.endswith("s") and primera not in ("mes", "gas", "cesped")


def sin_rango(nombre: str, servicio_: Optional[dict] = None) -> str:
    from . import estimado_siempre
    por_causa = estimado_siempre.sin_precio_por_causa(nombre)
    if por_causa:
        return por_causa  # N47 (3c): goteras: depende de la causa
    texto = SIN_RANGO.format(nombre=_con_articulo(nombre), verbo="cotizan" if _plural(nombre) else "cotiza")
    from . import medidas_cliente as mc
    if servicio_ is not None and mc.unidad(servicio_) == "unidad":
        texto = texto.replace(SIN_RANGO_MEDIDA, ".")  # N46 (2e): por unidad no hay «diseño y medida»
    return texto


def _servicio_de(m, estado: dict) -> Optional[dict]:
    """El servicio de la ficha, o uno de prueba con lo que detectó el
    detector (sin tocar la ficha)."""
    from . import conductor_estado as ce
    from . import servicios_reglas as sr
    if m.clave_ficha:
        return next((s for s in estado.get("servicios") or [] if s.get("clave") == m.clave_ficha), None)
    if m.det:
        prueba = ce.nuevo()
        servicio_, _ = sr.agregar(prueba, copy.deepcopy(m.det), "")
        return servicio_
    return None


def _nombrado(texto_precio: str, nombre: str) -> str:
    """El texto del precio siempre nombra el servicio («Con 30 m², …» no lo
    dice: «Para el enchape de cerámica, con 30 m², …»)."""
    raices = {p[:5] for p in _norm(nombre).split() if len(p) >= 5}
    if any(r in _norm(texto_precio) for r in raices):
        return texto_precio
    if texto_precio.startswith("Con "):
        return f"Para {_con_articulo(nombre).lower()}, c{texto_precio[1:]}"
    return f"{_con_articulo(nombre)}: {texto_precio[:1].lower()}{texto_precio[1:]}"


_BLOQUE = "__bloque_de_precios__"  # N51-A: dónde va el bloque único de precios
_REPARAR = re.compile(r"\b(?:repar|arregl|desali[nñ]|desajust|bota agua|gotea)\w*")


_GENERICAS = frozenset({"instalacion", "cambio", "cambiar", "instalar", "poner", "reparar", "arreglar", "metalica",
                        "seguridad", "interior", "aluminio", "madera"})


def medida_del_texto(servicio_: dict, crudo: str) -> dict:
    """N46 (2a): lo que la pregunta de precio dice de ESTE servicio: la
    cantidad («2 sanitarios», «4 ventanas») si se cobra por unidad, o el
    largo («son 10 metros») si se cobra por metro lineal. {} si nada."""
    from . import conductor_estado as ce
    from . import medidas_cliente as mc
    if not crudo or crudo.startswith("__"):
        return {}
    unidad = mc.unidad(servicio_)
    if unidad == "unidad" and not ce.sabido(servicio_.get("cantidad")):
        # El número justo antes de la pieza («4 ventanas», «2 sanitarios»).
        nombre = _norm(f"{(servicio_.get('tipo') or {}).get('valor') or ''} {servicio_.get('clave') or ''}")
        raices = {p[:5] for p in re.split(r"[^a-z]+", nombre) if len(p) >= 5 and p not in _GENERICAS}
        texto = mc.normalizar(crudo)
        for raiz in sorted(raices):
            m = re.search(r"(?:^|\s)(\d{1,3})\s+(?:[a-z]+\s+)?" + re.escape(raiz), texto)
            if m and 1 <= int(m.group(1)) <= 200:
                return {"cantidad": ce.campo(int(m.group(1)), ce.DICHO, crudo[:80])}
        return {}
    if unidad == "ml" and not ce.sabido(servicio_.get("medida")):
        texto = mc.normalizar(crudo)
        lectura = mc.leer(crudo)
        largo = (lectura.ml or lectura.largo) if lectura is not None else None
        if largo is None and not re.search(r"\d\s*(?:x|por)\s*\d", texto):
            metros = mc._METROS.findall(texto)
            largo = mc._f(metros[0]) if len(metros) == 1 else None
        if largo and 0 < largo <= 10000:
            return {"medida": ce.campo({"valor": float(largo), "unidad": "ml"}, ce.DICHO, crudo[:80])}
    return {}


def anotar_medida(estado: dict, encontradas: list, crudo: str) -> None:
    """N46: la cantidad o el largo dichos en la pregunta de precio quedan en
    la ficha si el servicio ya estaba anotado sin ese dato (antes se volvía a
    preguntar «¿Más o menos cuánto mide?»)."""
    for m in encontradas:
        if not m.clave_ficha:
            continue
        servicio_ = next((s for s in estado.get("servicios") or [] if s.get("clave") == m.clave_ficha), None)
        if servicio_ is None:
            continue
        dato = medida_del_texto(servicio_, crudo)
        if "medida" in dato:
            servicio_["medida"], servicio_["lineal"] = dato["medida"], True
        elif "cantidad" in dato:
            servicio_["cantidad"], servicio_["por_unidad"] = dato["cantidad"], True


def mismo_trabajo(a: str, b: str) -> bool:
    """N47: «Piso» y «cambiar el piso» son el mismo trabajo (comparten una
    raíz de 4 letras o más que no es un verbo genérico)."""
    raices = lambda t: {p[:5] for p in re.split(r"[^a-z]+", _norm(t)) if len(p) >= 4 and p not in _GENERICAS}  # noqa: E731
    return bool(raices(a) & raices(b))


def texto(estado: dict, encontradas: list, m2: Optional[float] = None, crudo: str = "") -> str:
    """La respuesta de precio, servicio por servicio (sin pregunta final).
    N46: con `crudo`, la cantidad o el largo dichos en la pregunta cuentan
    para el total (solo en el cálculo) y «reparar» aclara que el precio es
    de instalación."""
    from . import conductor
    from . import conductor_memoria as cmem
    from . import formato_precios as fp
    partes, bloques = [], []
    con_precio, sin_precio = [], []  # N47: nombres con rango y partes sin rango
    pinta_metal = bool(crudo and cmem.pintura_de_metal(crudo))
    for m in encontradas:
        nombre = nombre_de(m)
        servicio_ = _servicio_de(m, estado)
        # N46 (7): la pintura de rejas y portones es un servicio adicional sin
        # precio de referencia (nunca «La reja se cotiza…», que es fabricarla).
        if (servicio_ or {}).get("canonico_base") == cmem.CANONICO_PINTURA_METAL or (
                pinta_metal and ((getattr(m, "entrada", None) or {}).get("id") == "srv_rejas_portones"
                                 or cmem.pintura_de_metal(f"pintar {nombre}"))):
            if cmem.METAL_SIN_PRECIO not in partes:
                partes.append(cmem.METAL_SIN_PRECIO)
            continue
        if servicio_ is not None and estado.get("modalidad"):
            servicio_ = dict(servicio_, modalidad=estado["modalidad"])  # N47 (2c)
        if servicio_ is not None and crudo:
            servicio_ = dict(copy.deepcopy(servicio_), **medida_del_texto(servicio_, crudo))
            if _REPARAR.search(_norm(crudo)):
                servicio_["reparacion"] = True
        calculo, usado = None, servicio_
        if servicio_ is not None and not servicio_.get("libre"):
            parte, calculo = conductor._texto_precio({"servicios": [servicio_]}, m2)
        if calculo is None:
            # N46 (2): un trabajo de la base de conocimiento o libre («2
            # sanitarios») también tiene su rango si su nombre lleva a UN solo
            # servicio del 04 (con la cantidad del mensaje). Si lleva a varios
            # (techo -> cielos rasos; muros -> drywall) no: no es lo mismo.
            from . import estimado_referencial as er
            valores = [getattr(m, "palabra", ""), nombre] + ([crudo] if getattr(m, "det", None) else [])
            for valor in dict.fromkeys(v for v in valores if v):
                prueba = {"tipo": {"valor": valor, "origen": "dicho"}, "libre": True}
                claves, claro, _ = er.claves_del_servicio(prueba)
                if claves and not claro and "piso" not in _norm(valor):
                    # N51 (B6): «porcelanato» suelto = el piso en porcelanato (14),
                    # no el antideslizante «cerámica/porcelanato tratado» (18).
                    prueba_piso = {"tipo": {"valor": f"piso en {valor}", "origen": "dicho"}, "libre": True}
                    claves_piso, claro_piso, _ = er.claves_del_servicio(prueba_piso)
                    if claro_piso and claves_piso and claves_piso[0] in claves:
                        claves, claro = claves_piso, True
                if not (claro and claves):
                    continue
                # Un solo servicio del 04: como del catálogo (su unidad, para la cantidad).
                categoria, _, ident = claves[0].partition(":")
                prueba = {"tipo": {"valor": valor, "origen": "dicho"}, "flujo_id": ident,
                          "flujo_categoria": categoria, "modalidad": estado.get("modalidad")}
                if crudo:
                    prueba.update(medida_del_texto(prueba, crudo))
                parte, calculo = conductor._texto_precio({"servicios": [prueba]}, m2)
                if calculo is not None:
                    usado = prueba
                    break
        if calculo is None:
            partes.append(sin_rango(nombre, servicio_))
            sin_precio.append((partes[-1], nombre))
        elif fp.SALTO in parte:
            # N51-A: el formato único, un solo bloque para todos los servicios nombrados.
            con_precio.append(nombre)
            bloques += conductor._con_medida_supuesta([usado], m2)
            if _BLOQUE not in partes:
                partes.append(_BLOQUE)
        else:
            con_precio.append(nombre)
            # N46: con el nombre que dice el cálculo («la ventana en aluminio»), no el del catálogo.
            partes.append(_nombrado(parte, (calculo.get("cubre") or [nombre])[0] or nombre))
    # N47: el mismo trabajo dicho de dos formas («Piso» y «cambiar el piso»):
    # si uno tiene rango, el otro no dice «se cotiza en la visita».
    for parte, nombre in sin_precio:
        if any(mismo_trabajo(nombre, otro) for otro in con_precio) and parte in partes:
            partes.remove(parte)
    if _BLOQUE in partes:
        partes[partes.index(_BLOQUE)] = fp.texto(bloques)
    return " ".join(p for p in partes if p)
