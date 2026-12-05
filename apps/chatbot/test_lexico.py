# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_lexico.py
# -----------------------------------------------------------------------------
# PRUEBAS de: el léxico de servicios (engine/data/lexico_servicios.json) y
# su buscador (engine/lexico.py).
# Correr: python manage.py test apps.chatbot.test_lexico
# - Las frases son variantes PROPIAS (no las de las conversaciones de
#   evidencia): cinco por servicio armadas con el nombre del catálogo y cinco
#   o más por familia escritas como habla la gente, con errores de digitación.
# - Si agregas un servicio al catálogo, corre scripts/generar_lexico_servicios.py:
#   la prueba de cobertura lo exige.
# - Si una prueba falla sin que hayas querido cambiar eso, el error está en
#   el léxico o en el buscador, no en la prueba.
# =============================================================================
"""
test_lexico.py
==============
Léxico: normalización, tolerancia a errores, cobertura del catálogo y
resolución de trabajos (un servicio, una pregunta corta o trabajo especial).

    python manage.py test apps.chatbot.test_lexico
"""
import re

from django.test import SimpleTestCase

from apps.chatbot.engine import lexico
from apps.chatbot.engine.rules import idea_cliente

# Servicios que no son un trabajo que alguien pida con esas palabras: es una
# forma de cotizar ("con material aportado por el cliente"), no una obra.
NO_SE_PIDEN_POR_NOMBRE = {"pisos_paredes_pintura:10e"}

PLANTILLAS = (
    "quiero {n}",
    "necesito cotizar {n} en mi casa",
    "me pueden hacer {n}?",
    "cuánto me sale {n}",
    "para el apartamento: {n}, por favor",
)

# Cinco o más formas de pedir cada familia (con errores de digitación).
FAMILIAS = {
    "pisos": ["quiero cambiar el piso de la sala", "necesito piso nuevo para el local",
              "me toca arreglar los pisos de la casa", "cuanto vale poner piso en dos alcobas",
              "el pizo del comedor esta levantado"],
    "ceramica": ["quiero cambiar la ceramica del patio", "enchapar la zona de ropas",
                 "se cayeron unas baldosas de la cocina", "poner azulejo en la pared del lavadero",
                 "cambiar la serámica del corredor"],
    "paredes": ["arreglar las paredes de la sala", "tengo unos muros con grietas",
                "las paredez del cuarto estan feas", "hay que hacerle algo a las paredes del local",
                "necesito arreglo de muros en la casa"],
    "pintura": ["pintar la casa", "necesito pintura para el local", "quiero pintar mi apartamento",
                "me pintan la oficina?", "cuanto cobran por pintar"],
    "estuco": ["estucar la sala", "necesito estuco en las paredes", "resanar unas grietas antes de pintar",
               "quiero estuco acrilico", "el estuko de la pieza se esta cayendo"],
    "repello": ["repellar un muro", "necesito pañete en la pared nueva", "repello de una pared del patio",
                "hay que repellar la fachada por dentro", "quiero hacer un repeyo"],
    "cielo_raso": ["poner cielo raso en la sala", "quiero un cielo falso en drywall",
                   "cielo razo para la habitacion", "cambiar el cielorraso del local",
                   "instalar cielo raso en superboard"],
    "banos": ["remodelar el baño", "arreglar el baño de arriba", "quiero renovar los baños",
              "el bano social esta muy viejo", "necesito hacer algo en el baño principal"],
    "aparatos_bano": ["cambiar la ducha y la griferia", "instalar un inodoro nuevo", "poner un lavamanos",
                      "cambiar el sanitario del baño social", "instalar el calentador"],
    "cocina": ["remodelar la cocina", "arreglar la cocina", "quiero una cocina nueva",
               "renovar la cosina del apartamento", "cambiarle todo a la cocina"],
    "mesones": ["hacer un meson para la cocina", "cambiar el meson", "quiero un mesón nuevo",
                "poner meson en granito", "el meson del lavaplatos esta roto"],
    "plomeria": ["arreglar una fuga de agua", "cambiar la tuberia del baño", "tengo un daño en la plomeria",
                 "se tapó el desague", "cambiar tubos de agua potable"],
    "electricidad": ["arreglar las instalaciones electricas", "cambiar el cableado",
                     "poner tomas y switches nuevos", "necesito un electricista", "instalar un tablero electrico"],
    "puertas": ["cambiar la puerta principal", "instalar puertas en los cuartos", "poner una puerta de seguridad",
                "la puerta del baño esta dañada", "necesito puertas nuevas"],
    "ventanas": ["cambiar las ventanas", "poner ventanas en aluminio", "instalar una ventana nueva en la sala",
                 "las bentanas de la casa estan viejas", "ventana en pvc para la cocina"],
    "muebles": ["hacer un closet", "quiero muebles a medida", "closets para las alcobas",
                "un mueble para el televisor", "hacer un clóset empotrado"],
    "fachada": ["arreglar la fachada", "pintar la fachada de la casa", "enchapar el frente de la casa",
                "remodelar la fachada del local", "la fachada esta muy deteriorada"],
    "construccion": ["construir una casa", "hacer una casa desde cero", "levantar una casa en el lote",
                     "construccion de una bodega", "quiero construir en mi lote"],
}

# Trabajos que el catálogo no tiene: se anotan con las palabras del cliente.
ESPECIALES = {
    "herreria": ["pintar la reja del frente", "hacer un portón en hierro", "soldar una baranda",
                 "poner pasamanos en la escalera", "una reja para la ventana"],
    "exterior": ["arreglar el antejardín", "remodelar el jardín de la casa", "sembrar grama en el patio de atrás",
                 "adecuar la zona verde", "hacer el antejardin nuevo"],
}


def _alcanzables(resolucion: lexico.Resolucion) -> set:
    salida = set()
    for destino in resolucion.opciones or []:
        salida |= lexico.alcanzables(destino)
    return salida


class NormalizacionTests(SimpleTestCase):

    def test_sin_tildes_ni_mayusculas(self):
        self.assertEqual(lexico.normalizar("Mesón de GRANITO, baño"), lexico.normalizar("meson de granito bano"))

    def test_singular_y_plural(self):
        self.assertEqual(lexico.tokens("las paredes"), lexico.tokens("la pared"))
        self.assertEqual(lexico.tokens("los mesones"), lexico.tokens("el mesón"))

    def test_errores_pequenos(self):
        for escrito, correcto in [("paredez", "pared"), ("cerámika", "ceramica"), ("bentana", "ventana"),
                                  ("pbc", "pvc"), ("estuko", "estuco"), ("repeyo", "repello")]:
            with self.subTest(escrito=escrito):
                self.assertTrue(lexico.parecida(lexico.normalizar(escrito), correcto))

    def test_palabras_conocidas_no_se_confunden(self):
        # Dos palabras que existen no se toman una por otra por parecerse.
        self.assertNotEqual(lexico.resolver("poner un lavamanos").tipo, "especial")  # no "pasamanos"
        self.assertEqual(lexico.resolver("eso ya está hecho").tipo, "nada")  # no "techo"

    def test_un_numero_antes_es_como_es_el_lugar(self):
        # (Los "tres baños" de una descripción los separa idea_primero.entender.)
        for texto in ("mi casa es de dos pisos", "vivo en un segundo piso", "un edificio de cinco pisos"):
            with self.subTest(texto=texto):
                self.assertEqual(lexico.resolver(texto).tipo, "nada")


class CoberturaCatalogoTests(SimpleTestCase):

    def test_todos_los_servicios_del_catalogo_estan(self):
        catalogo = set(idea_cliente.catalogo_servicios())
        self.assertEqual(set(lexico.datos()["servicios"]), catalogo)

    def test_referencias_validas(self):
        catalogo = set(idea_cliente.catalogo_servicios())
        self.assertEqual(lexico.validar_referencias(lexico.datos(), catalogo), [])

    def test_cinco_variantes_por_servicio(self):
        for clave in sorted(lexico.datos()["servicios"]):
            if clave in NO_SE_PIDEN_POR_NOMBRE:
                continue
            nombre = re.sub(r"\s*\([^)]*\)", "", lexico.nombre_servicio(clave)).lower()
            for plantilla in PLANTILLAS:
                texto = plantilla.format(n=nombre)
                with self.subTest(clave=clave, texto=texto):
                    r = lexico.resolver(texto)
                    ok = (r.tipo == "servicio" and r.clave == clave) or (r.tipo == "elegir" and clave in _alcanzables(r))
                    self.assertTrue(ok, f"{texto!r} -> {r.tipo} {r.clave} {r.familia}")


class FamiliasTests(SimpleTestCase):

    def test_variantes_por_familia(self):
        for ident, frases in FAMILIAS.items():
            cubiertos = lexico.alcanzables({"familia": ident})
            for frase in frases:
                with self.subTest(familia=ident, frase=frase):
                    r = lexico.resolver(frase)
                    ok = (r.familia == ident or (r.tipo == "servicio" and r.clave in cubiertos)
                          or (r.tipo == "elegir" and _alcanzables(r) and _alcanzables(r) <= cubiertos))
                    self.assertTrue(ok, f"{frase!r} -> {r.tipo} {r.clave} {r.familia}")

    def test_pregunta_corta_con_maximo_cuatro_opciones(self):
        for frases in FAMILIAS.values():
            for frase in frases:
                r = lexico.resolver(frase)
                if r.tipo == "elegir":
                    with self.subTest(frase=frase):
                        self.assertTrue(r.pregunta)
                        self.assertLessEqual(len(r.opciones), 4)

    def test_lo_que_dice_decide_la_opcion(self):
        casos = {
            "techo en pvc": "pisos_paredes_pintura:10a",
            "cielo raso en pbc": "pisos_paredes_pintura:10a",
            "un mesón de granito": "bano_cocina_integral:24a",
            "cambiar el sanitario": "plomeria_electricidad:13a",
            "contrapiso para la casa nueva": "construccion_nueva:17",
            "muros de contención en el lote": "construccion_nueva:18",
            "quitar la cerámica vieja del piso": "pisos_paredes_pintura:1",
            "cambiar la cerámica, el repello está en buen estado": "pisos_paredes_pintura:2",
        }
        for texto, clave in casos.items():
            with self.subTest(texto=texto):
                r = lexico.resolver(texto)
                self.assertEqual((r.tipo, r.clave), ("servicio", clave))

    def test_palabras_ambiguas_preguntan(self):
        # "techo" puede ser el cielo raso o el tejado; "cocina integral", el
        # paquete o solo los muebles: se pregunta, no se adivina.
        for texto in ("arreglar el techo", "se me llueve el techo", "tengo goteras",
                      "quiero una cocina integral", "cambiar las tejas"):
            with self.subTest(texto=texto):
                r = lexico.resolver(texto)
                self.assertIn(r.tipo, ("elegir", "especial"))
                if r.tipo == "elegir":
                    self.assertTrue(r.pregunta)


class EspecialesTests(SimpleTestCase):

    def test_fuera_del_catalogo_es_trabajo_especial(self):
        for ident, frases in ESPECIALES.items():
            for frase in frases:
                with self.subTest(frase=frase):
                    r = lexico.resolver(frase)
                    self.assertEqual((r.tipo, r.especial), ("especial", ident))

    def test_cada_especial_tiene_pregunta_de_tamano(self):
        for ident, especial in lexico.datos()["especiales"].items():
            with self.subTest(especial=ident):
                self.assertTrue(especial.get("pregunta_tamano"))

    def test_sin_trabajo_no_inventa(self):
        for texto in ("hola buenas tardes", "gracias", "no sé", "mi correo es x@y.com", "Popayán"):
            with self.subTest(texto=texto):
                self.assertEqual(lexico.resolver(texto).tipo, "nada")
