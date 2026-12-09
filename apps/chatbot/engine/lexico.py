# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/lexico.py
# -----------------------------------------------------------------------------
# Buscador del LÉXICO DE SERVICIOS (data/lexico_servicios.json): de las
# palabras del cliente a familias, servicios del catálogo, trabajos
# especiales y espacios. Sin modelo de lenguaje.
# - Compara sin tildes, en singular ("paredes" = "pared"). Lo que SUENA igual
#   cuenta como igual (b/v, s/z, ce/se, k/c/qu, ll/y, la h muda: «bentana»,
#   «serámica», «estuko»). Un ERROR DE TIPEO (dic-2026, Parte 2b) se corrige
#   solo en palabras de 5 letras o más, a distancia 1, contra el léxico; las
#   palabras comunes del español (PROTEGIDAS) nunca se corrigen («varios»
#   no es «baño», «hecho» no es «techo»). Una coincidencia que salió de una
#   corrección de tipeo lleva Coincidencia.tipeo=True: idea_primero pide
#   confirmación («¿Te refieres a el baño?») antes de iniciar el trabajo.
# - Palabra común nueva que el léxico confunde: agrégala a PROTEGIDAS (y una
#   prueba en apps/chatbot/test_reparacion_ficha.py).
# - Palabras nuevas o sinónimos: edita el JSON (no este archivo). Después de
#   cambiar el catálogo: python scripts/generar_lexico_servicios.py.
# - resolver(texto) decide UN trabajo: servicio claro, opciones para elegir
#   (familia o varios servicios), trabajo especial o nada. Nunca inventa un
#   servicio: solo devuelve claves que existen en el catálogo.
# - N48 (1b): ajena(): un objeto que no es obra (preguntas_reglas.OBJETOS:
#   lavadora, zapatos, silla…) nunca se corrige por tipeo ni por prefijo
#   hacia el catálogo («lavadora» no es «lavabo», «zapatos» no es «zapata»);
#   «estudio de suelos» se quita antes de buscar (no es sala ni piso).
# Probar: python manage.py test apps.chatbot.test_lexico
# =============================================================================
"""
lexico.py
=========
Léxico de servicios: datos revisables (JSON) + buscador tolerante. Lo usan
`idea_primero.py` (entender la idea del cliente) y `faq_aprobada.py`
(comparar palabras con la misma normalización).
"""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

RUTA_LEXICO = Path(__file__).resolve().parent / "data" / "lexico_servicios.json"

STOPWORDS = {"de", "del", "la", "el", "los", "las", "un", "una", "unos", "unas", "mi", "mis", "tu", "tus", "su",
             "sus", "en", "para", "por", "con", "a", "al", "y", "o", "e", "que", "lo", "le", "les", "me", "te",
             "se", "nos", "muy", "este", "esta", "ese", "esa", "eso", "esto", "algo", "algun", "alguna", "algunas",
             "algunos", "todo", "toda", "todos", "todas", "otro", "otra", "como", "mas"}
# Palabras comunes que se parecen a una del léxico y NUNCA se corrigen.
PROTEGIDAS = {"hecho", "pecho", "dicho", "mucho", "techos", "puedo", "pueda", "quiero", "quisiera", "tengo",
              "tenia", "cuanto", "cuando", "donde", "piensa", "pienso", "sobre", "entre", "parece", "pasado",
              "pesos", "precio", "precios", "cosas", "casas", "cosa", "porque", "pueden", "puedes", "hacer",
              "hacen", "haces", "favor", "gracias", "buenas", "buenos", "noches", "tardes", "estas", "estoy",
              "mesas", "mesa", "pista", "pared", "plata", "pintor", "metro", "metros", "medio", "medida", "medidas",
              "banco", "vamos", "vengo", "venga", "parte", "partes", "cuarto", "cuatro", "pisar", "pasar", "pasos",
              "techar", "tejer", "cielos", "seria", "serian", "visita", "nuevo", "nueva", "saber", "decir",
              "correo", "correos", "telefono", "celular", "numero", "nombre", "omitido", "adentro", "afuera"}
# Palabras comunes del español (5 letras o más, en singular como las deja
# tokens()) que NUNCA se corrigen hacia el catálogo (Parte 2b, dic-2026):
# «varios» -> «vario» quedaba a una letra de «banio» (baño).
PROTEGIDAS |= {
    "vario", "varia", "varios", "varias", "mismo", "misma", "otros", "otras", "todos", "todas", "nada", "nadie",
    "ningun", "ninguno", "ninguna", "cualquier", "cualquiera", "bueno", "buena", "malo", "mala", "mejor", "peor",
    "mucha", "muchos", "pocos", "poca", "ahora", "antes", "luego", "despues", "entonces", "tambien", "siempre",
    "nunca", "todavia", "mientras", "aunque", "ademas", "quisiera", "queria", "quiere", "quieren", "necesita",
    "necesitan", "puede", "podria", "podrian", "tiene", "tienen", "tenemos", "hacemo", "hacia", "hecha", "hago",
    "maneja", "manejan", "manejo", "manejar", "maneran", "manera", "forma", "tema", "temas", "pregunta",
    "preguntar", "saben", "sabe", "sabia", "conocer", "conoce", "trabajo", "trabajar", "trabajan", "trabaja",
    "empresa", "ustede", "usted", "señor", "senor", "señora", "senora", "gente", "persona", "cliente", "familia",
    "semana", "tarde", "noche", "manana", "hora", "horas", "fecha", "tiempo", "dinero", "valor", "costo",
    "cuesta", "pagar", "pago", "barato", "barata", "caro", "cara", "grande", "pequeno", "pequena", "largo",
    "ancho", "alto", "bajo", "lugar", "sitio", "ciudad", "barrio", "pueblo", "vereda", "llegar", "llega",
    "venir", "viene", "vienen", "volver", "vuelvo", "seguir", "sigue", "sigamo", "listo", "lista", "claro",
    "perfecto", "gracia", "chao", "adios", "hasta", "desde", "sobre", "contra", "hacia", "segun", "durante",
    "porfa", "favor", "verdad", "cierto", "seguro", "segura", "bien", "dicen", "dices", "decia", "dije",
    "dijo", "dijiste", "habla", "hable", "hablar", "hablo", "entiendo", "entiende", "entender", "explica",
    "explicar", "mensaje", "respuesta", "servicio", "proceso", "cotizacion", "asesor", "equipo", "visitar",
    "solo", "unico", "unica", "algo", "cosa", "parte", "punto", "caso", "casos", "ejemplo", "idea", "ideas",
    "pienso", "creo", "crees", "quizas", "tal", "vez", "pronto", "rapido", "lento", "mitad", "medio",
}
NUMEROS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
           "diez": 10, "segundo": 2, "tercer": 3, "tercero": 3, "primer": 1, "primero": 1}


# ---------------------------------------------------------------------------
# Normalización
# ---------------------------------------------------------------------------
def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni puntuación (se conservan números)."""
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texto).split())


def singular(palabra: str) -> str:
    p = palabra
    if len(p) > 4 and p.endswith("ces"):
        return p[:-3] + "z"
    if len(p) > 5 and p.endswith("ches"):
        return p[:-2]  # "switches" -> "switch"
    if len(p) > 4 and p.endswith("es") and p[-3] in "lrndjy":
        return p[:-2]
    if len(p) > 3 and p.endswith("s") and not p.endswith("ss"):
        return p[:-1]
    return p


def tokens(texto: str, con_stopwords: bool = False) -> list:
    """Palabras normalizadas en singular (sin stopwords, salvo que se pidan)."""
    salida = []
    for palabra in normalizar(texto).split():
        if not con_stopwords and palabra in STOPWORDS:
            continue
        salida.append(singular(palabra))
    return salida


def _fonetica(palabra: str) -> str:
    """Cómo suena: b/v, s/z/ce/ci, k/c/qu, ll/y y la h muda se escriben igual
    («serámica» = «cerámica», «estuko» = «estuco»). No es un error de tipeo."""
    p = palabra.replace("v", "b").replace("z", "s").replace("h", "").replace("ll", "y")
    p = re.sub(r"c(?=[ei])", "s", p)
    p = p.replace("qu", "k").replace("c", "k")
    return p


def _distancia(a: str, b: str, maximo: int) -> int:
    """Distancia de edición con transposición (OSA), cortando en `maximo`+1."""
    if abs(len(a) - len(b)) > maximo:
        return maximo + 1
    previa2, previa = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        actual = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            costo = 0 if ca == cb else 1
            actual[j] = min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + costo)
            if previa2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                actual[j] = min(actual[j], previa2[j - 2] + 1)
        if min(actual) > maximo:
            return maximo + 1
        previa2, previa = previa, actual
    return previa[-1]


MAX_DISTANCIA_TIPEO = 1
MIN_LARGO_TIPEO = 5


def suena_igual(palabra: str, objetivo: str) -> bool:
    """Igual, o igual al oído (no es un error de tipeo: no pide confirmación)."""
    if palabra == objetivo:
        return True
    a, b = _fonetica(palabra), _fonetica(objetivo)
    return a == b or singular(a) == b


def parecida(palabra: str, objetivo: str) -> bool:
    """¿`palabra` (del cliente) es `objetivo` (del léxico) igual, igual al
    oído o con UN error de tipeo? El tipeo solo vale con 5 letras o más y
    nunca en una palabra común (PROTEGIDAS) ni conocida del léxico."""
    if palabra == objetivo:
        return True
    if ajena(palabra):
        return False  # N48 (1b): «lavadora» no es «lavabo», «zapatos» no es «zapata»
    if palabra in PROTEGIDAS or palabra in vocabulario():
        return False  # palabra conocida: solo vale igual ("lavamanos" no es "pasamanos")
    if suena_igual(palabra, objetivo):
        return True
    return es_tipeo(palabra, objetivo)


def ajena(palabra: str) -> bool:
    """N48 (1b): objetos que no son obra (preguntas_reglas.OBJETOS): nunca se
    corrigen hacia el catálogo; solo valen iguales."""
    from .preguntas_reglas import _es_objeto
    return _es_objeto(palabra)


# N48 (1b): «estudio de suelos» no es «estudio» (sala) ni «suelo» (piso).
_ESTUDIO_SUELOS = re.compile(r"\bestudios?\s+(?:de\s+(?:los\s+)?)?(?:suelos?|geot[eé]cnic\w*)\b|"
                             r"\bestudio\s+geot[eé]cnico\b", re.IGNORECASE)


def es_tipeo(palabra: str, objetivo: str) -> bool:
    """¿Una sola letra de diferencia (cambio, falta, sobra o dos letras
    trocadas), en palabras de 5 letras o más? (Sin las comprobaciones de
    palabra conocida, que hace parecida.)"""
    if len(palabra) < MIN_LARGO_TIPEO or len(objetivo) < MIN_LARGO_TIPEO:
        return False
    a, b = _fonetica(palabra), _fonetica(objetivo)
    return _distancia(a, b, MAX_DISTANCIA_TIPEO) <= MAX_DISTANCIA_TIPEO


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Entrada:
    tipo: str            # familia | ambiguo | especial | servicio | descripcion | espacio
    ident: str           # id de familia/ambiguo/especial/espacio o clave "categoria:id"
    partes: tuple        # palabras normalizadas (una frase = varias)
    prefijo: bool = False


@dataclass
class Coincidencia:
    entrada: Entrada
    inicio: int
    fin: int             # exclusivo
    conteo: bool = False  # "dos baños", "casa de dos pisos": describe, no pide
    # Parte 2b: alguna palabra calzó solo por un error de tipeo (no igual ni
    # igual al oído) y cuáles fueron (las del cliente, para la traza).
    tipeo: bool = False
    palabras: tuple = ()

    def disparador(self) -> dict:
        """Qué palabra del cliente activó esta coincidencia (para la traza)."""
        return {"regla": "lexico", "tipo": self.entrada.tipo, "ident": self.entrada.ident,
                "palabras": list(self.palabras), "tipeo": self.tipeo}


def _partes(palabra: str) -> tuple:
    prefijo = palabra.endswith("*")
    return tuple(tokens(palabra.rstrip("*"))), prefijo


@lru_cache(maxsize=1)
def datos() -> dict:
    return json.loads(RUTA_LEXICO.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def entradas() -> tuple:
    d = datos()
    salida = []

    def agregar(tipo, ident, palabras):
        for palabra in palabras or []:
            partes, prefijo = _partes(palabra)
            if partes:
                salida.append(Entrada(tipo, ident, partes, prefijo))

    for ident, fam in d.get("familias", {}).items():
        agregar("familia", ident, fam.get("palabras"))
    for ident, amb in d.get("ambiguos", {}).items():
        agregar("ambiguo", ident, amb.get("palabras"))
    for ident, esp in d.get("especiales", {}).items():
        agregar("especial", ident, esp.get("palabras"))
    for ident, palabras in d.get("espacios", {}).items():
        agregar("espacio", ident, palabras)
    for clave, serv in d.get("servicios", {}).items():
        agregar("servicio", clave, list(serv.get("palabras") or []) + list(serv.get("sinonimos") or []))
        agregar("descripcion", clave, serv.get("palabras_descripcion"))
    return tuple(salida)


@lru_cache(maxsize=1)
def vocabulario() -> frozenset:
    """Todas las palabras exactas del léxico."""
    return frozenset(p for e in entradas() for p in e.partes)


def recargar() -> None:
    """Tras editar el JSON sin reiniciar (pruebas)."""
    datos.cache_clear()
    entradas.cache_clear()
    vocabulario.cache_clear()
    servicios_de_palabra.cache_clear()


def familia(ident: str) -> Optional[dict]:
    return datos().get("familias", {}).get(ident)


def ambiguo(ident: str) -> Optional[dict]:
    return datos().get("ambiguos", {}).get(ident)


def especial(ident: str) -> Optional[dict]:
    return datos().get("especiales", {}).get(ident)


def nombre_servicio(clave: str) -> str:
    return (datos().get("servicios", {}).get(clave) or {}).get("nombre") or clave


# ---------------------------------------------------------------------------
# Búsqueda
# ---------------------------------------------------------------------------
_PRIORIDAD = {"especial": 0, "ambiguo": 1, "familia": 2, "servicio": 3, "espacio": 4, "descripcion": 5}


def _calza(palabra: str, parte: str, prefijo: bool) -> bool:
    if prefijo:
        return palabra.startswith(parte) or (len(palabra) >= 6 and not ajena(palabra)
                                             and parecida(palabra[:len(parte)], parte))
    return parecida(palabra, parte)


def _exacta(palabra: str, parte: str, prefijo: bool) -> bool:
    """¿Calza sin corregir tipeo (igual, igual al oído o por prefijo)?"""
    if prefijo:
        return palabra.startswith(parte) or suena_igual(palabra[:len(parte)], parte)
    return suena_igual(palabra, parte)


def buscar(texto: str) -> list:
    """Coincidencias del léxico en el texto. Una frase más larga tapa a las
    más cortas que caen en las mismas palabras ("muro perimetral" gana a
    "muro"); a igual largo gana el tipo más específico (_PRIORIDAD)."""
    crudas = tokens(_ESTUDIO_SUELOS.sub(" ", texto or ""), con_stopwords=True)
    # Índices de palabras con significado (sin stopwords) para las frases.
    utiles = [i for i, t in enumerate(crudas) if t not in STOPWORDS]
    palabras = [crudas[i] for i in utiles]
    encontradas = []
    for entrada in entradas():
        n = len(entrada.partes)
        for k in range(len(palabras) - n + 1):
            if entrada.tipo == "descripcion":
                # Palabras de la descripción: solo iguales (sin tolerar errores).
                if all(palabras[k + j] == entrada.partes[j] for j in range(n)):
                    encontradas.append(Coincidencia(entrada, k, k + n, palabras=tuple(palabras[k:k + n])))
                continue
            if all(_calza(palabras[k + j], entrada.partes[j], entrada.prefijo and j == n - 1) for j in range(n)):
                tipeo = not all(_exacta(palabras[k + j], entrada.partes[j], entrada.prefijo and j == n - 1)
                                for j in range(n))
                encontradas.append(Coincidencia(entrada, k, k + n, tipeo=tipeo,
                                                palabras=tuple(palabras[k:k + n])))
    encontradas.sort(key=lambda c: (-(c.fin - c.inicio), _PRIORIDAD[c.entrada.tipo], c.inicio))
    ocupadas, salida = {}, []
    for c in encontradas:
        rango = set(range(c.inicio, c.fin))
        # Mismas palabras, otro tipo: solo se guarda si es servicio/espacio
        # (aportan detalle: "piso" = familia pisos y también espacio).
        choca = [ocupadas[i] for i in rango if i in ocupadas]
        if any(o.fin - o.inicio > c.fin - c.inicio for o in choca):
            continue
        if any(o.entrada.tipo in ("especial", "ambiguo", "familia") and c.entrada.tipo in (
                "especial", "ambiguo", "familia") and o.entrada.ident != c.entrada.ident for o in choca):
            continue
        if any(o.entrada == c.entrada for o in choca):
            continue
        salida.append(c)
        for i in rango:
            ocupadas.setdefault(i, c)
    # "dos baños", "segundo piso", "4 cuartos": un conteo, no un pedido.
    for c in salida:
        idx = utiles[c.inicio]
        previa = crudas[idx - 1] if idx > 0 else ""
        if previa in NUMEROS or (previa.isdigit() and int(previa) >= 2):
            c.conteo = True
    salida.sort(key=lambda c: (c.inicio, _PRIORIDAD[c.entrada.tipo]))
    return salida


@lru_cache(maxsize=None)
def servicios_de_palabra(parte: str) -> frozenset:
    return frozenset(e.ident for e in entradas() if e.tipo == "servicio" and e.partes == (parte,))


# ---------------------------------------------------------------------------
# Resolución de UN trabajo
# ---------------------------------------------------------------------------
@dataclass
class Resolucion:
    tipo: str                       # servicio | elegir | especial | nada
    clave: Optional[str] = None     # servicio claro
    especial: Optional[str] = None  # id del trabajo especial
    opciones: list = field(default_factory=list)  # [{"etiqueta", destino...}]
    pregunta: str = ""
    nombre: str = ""                # cómo nombrarlo ("el mesón de la cocina")
    familia: Optional[str] = None


def alcanzables(destino: dict, _vistos: Optional[set] = None) -> set:
    """Todos los servicios a los que puede llevar una opción o familia."""
    vistos = _vistos if _vistos is not None else set()
    if destino.get("servicio"):
        return {destino["servicio"]}
    if destino.get("servicios"):
        return set(destino["servicios"])
    ident = destino.get("familia")
    if ident and ident not in vistos:
        vistos.add(ident)
        fam = familia(ident) or {}
        salida = set()
        for opcion in fam.get("opciones") or []:
            salida |= alcanzables(opcion, vistos)
        for atajo in fam.get("atajos_verbo") or []:
            salida |= alcanzables(atajo, vistos)
        return salida
    return set()


def _con_palabra(palabras: set, lista: list) -> bool:
    objetivos = [tokens(p) for p in lista or []]
    return any(o and all(any(parecida(w, x) for w in palabras) for x in o) for o in objetivos)


def destino_por_palabras(fam: dict, palabras: set) -> Optional[dict]:
    """Atajo de verbo u opción cuyas palabras ya dijo el cliente."""
    for atajo in fam.get("atajos_verbo") or []:
        if _con_palabra(palabras, atajo.get("verbos")):
            return atajo
    # Cada opción vale por la frase más larga suya que dijo ("repello en buen
    # estado" pesa más que "repello"); gana una sola, si no, se pregunta.
    puntajes = []
    for o in fam.get("opciones") or []:
        frases = list(o.get("verbos") or [])
        if len(tokens(o.get("etiqueta", ""))) <= 2:
            frases.append(o.get("etiqueta", ""))
        dichas = [len(tokens(f)) for f in frases if _con_palabra(palabras, [f])]
        if dichas:
            puntajes.append((max(dichas), o))
    if not puntajes:
        return None
    mejor = max(p for p, _ in puntajes)
    elegidas = [o for p, o in puntajes if p == mejor]
    return elegidas[0] if len(elegidas) == 1 else None


def resolver_destino(destino: dict, palabras: set, servicios_texto: set, nombre: str = "",
                     profundidad: int = 0) -> Resolucion:
    """Baja por familias mientras lo dicho por el cliente decida."""
    if destino.get("especial"):
        esp = especial(destino["especial"]) or {}
        return Resolucion("especial", especial=destino["especial"], nombre=esp.get("nombre", nombre))
    if destino.get("servicio"):
        return Resolucion("servicio", clave=destino["servicio"], nombre=nombre_servicio(destino["servicio"]))
    if destino.get("servicios"):
        claves = list(destino["servicios"])
        if servicios_texto & set(claves):
            claves = [c for c in claves if c in servicios_texto]
        if len(claves) == 1:
            return Resolucion("servicio", clave=claves[0], nombre=nombre_servicio(claves[0]))
        return Resolucion("elegir", opciones=[{"etiqueta": nombre_servicio(c), "servicio": c} for c in claves],
                          pregunta=f"¿Cuál de estos se parece más a lo que necesitas{(' con ' + nombre) if nombre else ''}?",
                          nombre=nombre)
    ident = destino.get("familia")
    fam = familia(ident) or {}
    nombre = fam.get("nombre") or nombre
    if profundidad < 4:
        directo = destino_por_palabras(fam, palabras)
        if directo is not None:
            return resolver_destino(directo, palabras, servicios_texto, nombre, profundidad + 1)
        # Un servicio dicho con su nombre que cae dentro de la familia.
        dentro = servicios_texto & alcanzables({"familia": ident})
        if len(dentro) == 1:
            clave = next(iter(dentro))
            return Resolucion("servicio", clave=clave, nombre=nombre_servicio(clave), familia=ident)
        opciones = fam.get("opciones") or []
        if len(opciones) == 1:
            return resolver_destino(opciones[0], palabras, servicios_texto, nombre, profundidad + 1)
        if dentro and len(dentro) <= 4:
            return Resolucion("elegir", opciones=[{"etiqueta": nombre_servicio(c), "servicio": c} for c in sorted(dentro)],
                              pregunta=fam.get("pregunta") or "", nombre=nombre, familia=ident)
    return Resolucion("elegir", opciones=list(fam.get("opciones") or []), pregunta=fam.get("pregunta") or "",
                      nombre=nombre, familia=ident)


def _servicios_del_texto(coincidencias: list) -> set:
    """Servicios nombrados con palabras propias del catálogo ("porcelanato",
    "granito", "pvc"). Varias palabras se cruzan: "cielo raso en pvc" -> 10a."""
    # Las palabras que ya nombran una familia, un ambiguo o un especial
    # ("pared", "techo") no cuentan aquí: esas abren su propia pregunta. Un
    # lugar ("lote", "patio") tampoco: dice dónde, no qué trabajo.
    cubiertas = {i for c in coincidencias if c.entrada.tipo in ("familia", "ambiguo", "especial", "espacio")
                 for i in range(c.inicio, c.fin)}
    conjuntos = []
    for c in coincidencias:
        if c.entrada.tipo != "servicio" or c.conteo or set(range(c.inicio, c.fin)) & cubiertas:
            continue
        conjuntos.append({e.ident for e in entradas() if e.tipo == "servicio" and e.partes == c.entrada.partes})
    if not conjuntos:
        return set()
    cruce = set.intersection(*conjuntos)
    return cruce if cruce else set.union(*conjuntos)


def resolver(texto: str, coincidencias: Optional[list] = None) -> Resolucion:
    """El trabajo que describe `texto` (un solo trabajo: ver idea_primero
    para separar varios)."""
    coincidencias = buscar(texto) if coincidencias is None else coincidencias
    # "casa de dos pisos", "segundo piso": pisos de altura, no un piso nuevo.
    coincidencias = [c for c in coincidencias if not (c.conteo and c.entrada.partes == ("piso",))]
    palabras = set(tokens(texto))
    especiales = [c for c in coincidencias if c.entrada.tipo == "especial"]
    if especiales:
        ident = especiales[0].entrada.ident
        return Resolucion("especial", especial=ident, nombre=(especial(ident) or {}).get("nombre", ""))
    servicios_texto = _servicios_del_texto(coincidencias)
    ambiguos = [c for c in coincidencias if c.entrada.tipo == "ambiguo"]
    familias = [c for c in coincidencias if c.entrada.tipo == "familia"]
    if ambiguos:
        amb = ambiguo(ambiguos[0].entrada.ident) or {}
        for regla in amb.get("resuelve_con") or []:
            if _con_palabra(palabras, regla.get("palabras")):
                return resolver_destino(regla, palabras, servicios_texto)
        if not (servicios_texto and familias):
            return Resolucion("elegir", opciones=list(amb.get("opciones") or []), pregunta=amb.get("pregunta", ""),
                              nombre=amb.get("nombre", ""))
    if familias:
        espacios = set(datos().get("espacios", {}))
        # La familia cuyas opciones "consumen" otras palabras dichas manda
        # ("pintar las paredes": paredes -> Pintarlas). Un lugar (baño,
        # cocina) cede ante el trabajo que se hace en él ("el piso del baño").
        def puntaje(c):
            fam = familia(c.entrada.ident) or {}
            usa = sum(1 for o in (fam.get("opciones") or []) + (fam.get("atajos_verbo") or [])
                      if _con_palabra(palabras, o.get("verbos")))
            lugar = c.entrada.ident in {"banos", "cocina"} or c.entrada.ident in espacios
            return (-usa, lugar, c.inicio)
        principal = sorted(familias, key=puntaje)[0]
        if servicios_texto and not (servicios_texto & alcanzables({"familia": principal.entrada.ident})):
            # Nombró un servicio que la familia no cubre ("contrapiso" con
            # "piso", "muros de contención" con "muros"): manda el servicio.
            claves = sorted(servicios_texto)
            if len(claves) == 1:
                return Resolucion("servicio", clave=claves[0], nombre=nombre_servicio(claves[0]))
            return resolver_destino({"servicios": claves}, palabras, servicios_texto)
        return resolver_destino({"familia": principal.entrada.ident}, palabras, servicios_texto)
    if servicios_texto:
        claves = sorted(servicios_texto)
        if len(claves) == 1:
            return Resolucion("servicio", clave=claves[0], nombre=nombre_servicio(claves[0]))
        return resolver_destino({"servicios": claves}, palabras, servicios_texto)
    # Por la descripción del catálogo: solo con 2 o más palabras propias del
    # mismo servicio (una sola palabra suelta adivina demasiado).
    conteo = {}
    for c in coincidencias:
        if c.entrada.tipo == "descripcion":
            conteo.setdefault(c.entrada.ident, set()).add(c.entrada.partes)
    por_descripcion = {clave for clave, partes in conteo.items() if len(partes) >= 2}
    if 1 <= len(por_descripcion) <= 3:
        return resolver_destino({"servicios": sorted(por_descripcion)}, palabras, set())
    return Resolucion("nada")


def espacios_en(texto: str) -> list:
    """Ids de espacios mencionados ("pieza" -> "cuarto"), en orden."""
    vistos = []
    for c in buscar(texto):
        ident = c.entrada.ident if c.entrada.tipo == "espacio" else None
        if ident and ident not in vistos:
            vistos.append(ident)
    return vistos


# ---------------------------------------------------------------------------
# Validación (la usa el generador)
# ---------------------------------------------------------------------------
def validar_referencias(d: dict, claves_catalogo: set) -> list:
    errores = []

    def revisar(origen: str, destino: dict):
        for clave in ([destino["servicio"]] if destino.get("servicio") else []) + list(destino.get("servicios") or []):
            if clave not in claves_catalogo:
                errores.append(f"{origen}: {clave}")
        if destino.get("familia") and destino["familia"] not in d.get("familias", {}):
            errores.append(f"{origen}: familia {destino['familia']}")
        if destino.get("especial") and destino["especial"] not in d.get("especiales", {}):
            errores.append(f"{origen}: especial {destino['especial']}")

    for ident, fam in d.get("familias", {}).items():
        for opcion in (fam.get("opciones") or []) + (fam.get("atajos_verbo") or []):
            revisar(f"familia {ident}", opcion)
    for ident, amb in d.get("ambiguos", {}).items():
        for opcion in (amb.get("opciones") or []) + (amb.get("resuelve_con") or []):
            revisar(f"ambiguo {ident}", opcion)
    return errores
