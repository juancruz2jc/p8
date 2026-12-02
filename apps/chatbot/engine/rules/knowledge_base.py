# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/knowledge_base.py
# -----------------------------------------------------------------------------
# PREGUNTAS FRECUENTES que responde el motor de reglas (sin IA). Para una
# FAQ nueva copia un bloque {id, categoria, palabras_clave, respuesta}: el id
# único, palabras_clave en minúscula (con o sin tilde) y la respuesta
# tomada de chatbot_p8/data/documentos/. No pongas precios aquí.
# =============================================================================
"""
knowledge_base.py
==================
Base de FAQ del motor de reglas, construida a partir de los documentos
fuente en `chatbot_p8/data/documentos/`:
    - 01_Cobertura_Geografica_P8.txt
    - 02_Politicas_y_Condiciones_P8.txt
    - 03_Portafolio_Proyectos_P8.txt
    - 05_Proceso_Trabajo_P8.txt
    - 06_Servicios_Construccion_P8.txt
    - 07_Servicios_Remodelacion_P8.txt

Cada entrada tiene:
    - id: identificador único.
    - categoria: agrupador temático.
    - palabras_clave: lista usada por `nlp_engine` para scoring simple
      (bag-of-words + regex de límites de palabra).
    - respuesta: texto final que el chatbot entrega al usuario.

Deliberadamente NO incluye precios exactos por servicio: la lista de
precios (`04_Precios_Remodelacion_y_Construccion_P8.txt`) tiene más de 50
ítems y cambia con frecuencia, así que esas preguntas se dejan sin match
aquí a propósito — el router (`router.py`) las escala al chatbot de IA,
que consulta la lista de precios completa y siempre actualizada por RAG.
"""

FAQ_BASE = [
    # ---------------- COBERTURA GEOGRÁFICA ----------------
    {
        "id": "cobertura_sede",
        "categoria": "cobertura",
        "palabras_clave": ["sede", "ubicados", "ubicada", "donde estan", "dónde están", "oficina"],
        "respuesta": (
            "Nuestra sede principal está en Popayán, Cauca, Colombia. Ahí concentramos "
            "la mayoría de nuestros proyectos de construcción y remodelación."
        ),
    },
    {
        "id": "cobertura_visita_gratis",
        "categoria": "cobertura",
        "palabras_clave": ["visita gratis", "cuesta la visita", "cobra la visita", "visita tiene costo", "diagnostico gratis"],
        "respuesta": (
            "Dentro de Popayán y sus zonas aledañas, la visita de inspección y "
            "diagnóstico es completamente gratuita, sin importar si al final aceptas "
            "o no la cotización."
        ),
    },
    {
        "id": "cobertura_nacional",
        "categoria": "cobertura",
        "palabras_clave": ["otras ciudades", "fuera de popayan", "trabajan en", "cobertura nacional", "nacional"],
        "respuesta": (
            "Sí trabajamos en cualquier ciudad o municipio de Colombia, siempre que el "
            "proyecto sea viable y rentable. Hemos trabajado antes en Cali, Medellín y "
            "Pereira, entre otras ciudades con buena conectividad. Fuera de Popayán "
            "evaluamos cada solicitud caso a caso según rentabilidad y accesibilidad del "
            "lugar, y los viáticos se acuerdan contigo antes de confirmar la visita."
        ),
    },
    {
        "id": "cobertura_viaticos",
        "categoria": "cobertura",
        "palabras_clave": ["viaticos", "viáticos", "costo desplazamiento", "transporte equipo"],
        "respuesta": (
            "Fuera de Popayán no cobramos una tarifa de visita fija; en su lugar se "
            "acuerdan los viáticos (pasajes, hospedaje si aplica y otros gastos "
            "logísticos). No hay tarifa fija: depende del destino, la duración y el "
            "medio de transporte, y se define directamente contigo."
        ),
    },
    # ---------------- POLÍTICAS Y CONDICIONES ----------------
    {
        "id": "precio_fijo",
        "categoria": "politicas",
        "palabras_clave": ["descuento", "rebaja", "negociar precio", "bajar el precio"],
        "respuesta": (
            "El precio de la cotización es fijo y definitivo una vez entregado; no "
            "manejamos descuentos ni rebajas. Esto garantiza que los materiales y la "
            "ejecución mantengan la calidad presupuestada."
        ),
    },
    {
        "id": "tipos_cotizacion",
        "categoria": "politicas",
        "palabras_clave": ["solo mano de obra", "materiales propios", "tipos de cotizacion", "modalidades"],
        "respuesta": (
            "Manejamos dos modalidades: (1) Solo mano de obra, si ya tienes o "
            "consigues tus materiales, y (2) Mano de obra + materiales, donde "
            "nosotros gestionamos y suministramos todo. Tú eliges la que prefieras."
        ),
    },
    {
        "id": "factores_precio",
        "categoria": "politicas",
        "palabras_clave": ["que sube el precio", "factores precio", "por que es mas caro", "aumenta el costo"],
        "respuesta": (
            "El precio puede subir por: número de trabajadores requeridos, trabajo "
            "en alturas (requiere certificación y seguros), subida de materiales a "
            "pisos superiores por parte de nuestro equipo, y uso de andamios. Si tú "
            "mismo subes los materiales, ese ítem no genera costo adicional."
        ),
    },
    {
        "id": "trabajo_alturas",
        "categoria": "politicas",
        "palabras_clave": ["trabajo en alturas", "andamios", "certificado alturas"],
        "respuesta": (
            "Para trabajos en alturas (fachadas, techos, pisos superiores desde "
            "1,80 m) usamos personal certificado en trabajo seguro en alturas, con "
            "arnés, líneas de vida y seguros. Estos costos de seguridad van "
            "incluidos en la cotización y no son negociables."
        ),
    },
    {
        "id": "garantia",
        "categoria": "politicas",
        "palabras_clave": ["garantia", "garantía", "cuanto dura la garantia"],
        "respuesta": (
            "Todos nuestros trabajos tienen 3 meses de garantía sobre la mano de "
            "obra, contados desde la entrega. La garantía no cubre mal uso, "
            "modificaciones de terceros ni fallas de materiales aportados por el "
            "cliente."
        ),
    },
    {
        "id": "tamano_proyecto",
        "categoria": "politicas",
        "palabras_clave": ["tamano minimo", "proyecto pequeno", "proyecto grande", "limite de tamano"],
        "respuesta": (
            "No tenemos límite de tamaño: atendemos desde pequeñas remodelaciones "
            "de un solo ambiente hasta construcciones completas."
        ),
    },
    {
        "id": "cambios_alcance",
        "categoria": "politicas",
        "palabras_clave": ["cambios durante la obra", "agregar trabajo", "adicional durante obra"],
        "respuesta": (
            "Si durante la obra pides trabajos adicionales que no estaban en la "
            "cotización original, estos se cotizan por separado; el precio inicial "
            "no cubre cambios no contemplados desde el principio."
        ),
    },
    # ---------------- PROCESO DE TRABAJO ----------------
    {
        "id": "proceso_general",
        "categoria": "proceso",
        "palabras_clave": ["como es el proceso", "cuales son los pasos", "como funciona el servicio"],
        "respuesta": (
            "El proceso tiene estas etapas: 1) Primer contacto, 2) Agendamiento de "
            "la visita de inspección, 3) Visita técnica (se mide el espacio y se "
            "diagnostica), 4) Elaboración de la cotización, 5) Envío de la "
            "cotización, y 6) Tu decisión: si aceptas, agendamos el inicio; si no, "
            "el proceso termina sin ningún costo para ti."
        ),
    },
    {
        "id": "tiempo_cotizacion",
        "categoria": "proceso",
        "palabras_clave": ["cuanto tarda la cotizacion", "cuando llega el presupuesto"],
        "respuesta": (
            "Después de la visita, la cotización puede tardar desde el día "
            "siguiente hasta algunos días, dependiendo de la complejidad del "
            "proyecto."
        ),
    },
    {
        "id": "presencia_visita",
        "categoria": "proceso",
        "palabras_clave": ["debo estar presente", "necesito estar en la visita", "tengo que estar en casa"],
        "respuesta": (
            "Las visitas técnicas se hacen los lunes, de 8 a. m. a "
            "6 p. m., y se recomienda que estés presente para resolver dudas "
            "sobre materiales y expectativas del resultado final."
        ),
    },
    {
        # Regla de agenda: ver apps/agenda/disponibilidad.py. El horario
        # concreto lo elige el cliente en el menú del último paso de la
        # solicitud, contra la disponibilidad real — esta FAQ nunca ofrece
        # fechas ni horas puntuales.
        "id": "dias_visita",
        "categoria": "proceso",
        "palabras_clave": [
            "dias hacen visitas", "dia hacen la visita", "dias de visita",
            "horario de visita", "horarios de visita", "que dia pueden venir",
            "que dias pueden venir", "cuando pueden venir",
        ],
        "respuesta": (
            "Las visitas técnicas se agendan los lunes, de 8 a. m. a "
            "6 p. m., en bloques de 2 horas. Al final de tu solicitud de "
            "cotización te mostramos un menú con los horarios que siguen "
            "disponibles para que elijas el que te sirva."
        ),
    },
    # ---------------- PORTAFOLIO ----------------
    {
        "id": "portafolio_general",
        "categoria": "portafolio",
        "palabras_clave": ["experiencia", "proyectos anteriores", "portafolio", "han hecho antes"],
        "respuesta": (
            "Tenemos experiencia en 4 sectores: residencial (conjuntos y "
            "condominios en Popayán como La Estación, Torres de Milano, Venezia, "
            "Monte Sol y Monte Mayor), educativo (SENA Popayán y Santander de "
            "Quilichao, Universidad Autónoma), militar/seguridad (Batallón "
            "Popayán, Batallón Girardot en Medellín, Cárcel de Mujeres e INPEC en "
            "Bogotá), y empresarial (ITC Comfacauca en Popayán)."
        ),
    },
    # ---------------- SERVICIOS DE CONSTRUCCIÓN (obra nueva) ----------------
    {
        "id": "fases_construccion",
        "categoria": "construccion",
        "palabras_clave": ["fases de construccion", "como se construye una casa", "etapas de obra"],
        "respuesta": (
            "Una construcción nueva sigue este orden: preparación del terreno "
            "(nivelación, descapote), cimentación (zapatas o losa), estructura "
            "(mampostería, pórticos o steel framing), entrepisos y cubierta, redes "
            "hidrosanitarias, redes eléctricas, contrapiso, obras complementarias y "
            "finalmente el cierre de obra gris antes de pasar a acabados."
        ),
    },
    {
        "id": "sistemas_construccion",
        "categoria": "construccion",
        "palabras_clave": ["mamposteria o drywall", "steel framing", "construccion liviana", "diferencia sistemas"],
        "respuesta": (
            "La mampostería tradicional es el sistema más usado en Colombia, pero "
            "más lenta. La construcción liviana (steel framing/drywall) es hasta 3 "
            "veces más rápida, genera menos escombros y es más liviana, aunque no "
            "se recomienda sola en zonas húmedas como baños y cocinas. También "
            "ofrecemos un sistema mixto combinando ambos."
        ),
    },
    {
        "id": "obra_gris_vs_acabados",
        "categoria": "construccion",
        "palabras_clave": ["obra gris", "obra negra", "incluye acabados"],
        "respuesta": (
            "La 'obra gris' es la construcción ya estructurada (cimentación, "
            "estructura, placas, redes embebidas) sin acabados. Los acabados "
            "(pisos, pañete, estuco, pintura, enchapes) se cotizan por separado "
            "como servicios de remodelación."
        ),
    },
    {
        "id": "requisitos_construccion",
        "categoria": "construccion",
        "palabras_clave": ["que necesito antes de construir", "planos y licencia", "licencia de construccion"],
        "respuesta": (
            "Generalmente se requieren los planos arquitectónicos y estructurales "
            "del proyecto, además de la licencia de construcción correspondiente. "
            "Confírmanos si necesitas ayuda con esa gestión o si ya cuentas con "
            "esos documentos."
        ),
    },
    # ---------------- SERVICIOS DE REMODELACIÓN ----------------
    {
        "id": "cielo_raso_materiales",
        "categoria": "remodelacion",
        "palabras_clave": ["cielo raso", "que material de cielo raso", "cielo raso bano"],
        "respuesta": (
            "Para cielo raso manejamos PVC (el más económico, ideal para baños), "
            "pañete/drywall (acabado liso, se puede pintar), superboard "
            "(fibrocemento, resistente a humedad y fuego) y policarbonato "
            "(traslúcido, para patios y terrazas). Si tú aportas el material, solo "
            "cobramos la instalación."
        ),
    },
    {
        "id": "pisos_opciones",
        "categoria": "remodelacion",
        # Sin "enchape" como palabra clave suelta: con el umbral de una
        # coincidencia interceptaba cualquier pregunta que la mencionara,
        # incluidas las de precio de servicios de enchape ("¿cuál es el
        # precio de enchape faltante?"), y respondía este texto sin cifras en
        # vez de dejar que el asesor citara la tarifa del catálogo.
        "palabras_clave": ["cambiar el piso", "opcion economica piso"],
        "respuesta": (
            "Si el repello (base bajo la cerámica) está en buen estado, la opción "
            "más económica es cambiar solo la cerámica sobre ese repello. Si el "
            "repello está dañado o con humedad, hay que reponerlo antes de "
            "enchapar de nuevo, lo cual sube el costo."
        ),
    },
    {
        "id": "repello_vs_estuco",
        "categoria": "remodelacion",
        "palabras_clave": ["diferencia repello estuco", "que es repello", "que es estuco"],
        "respuesta": (
            "El repello es la capa base de cemento y arena que nivela la pared; el "
            "estuco es el acabado fino que se aplica sobre el repello para dejar la "
            "superficie lisa y lista para pintar (o como acabado final, en técnicas "
            "como el estuco periciano)."
        ),
    },
]
