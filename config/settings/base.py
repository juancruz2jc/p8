# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/base.py
# -----------------------------------------------------------------------------
# Configuración COMPARTIDA (desarrollo y producción): apps instaladas,
# plantillas, base de datos (DB_MOTOR: sqlite por defecto o postgres, ver
# motor_bd.py), estáticos, correo, chatbot, idioma/hora.
# - Nueva app: agrégala a INSTALLED_APPS ('apps.<nombre>') y crea sus urls.
# - Nuevo context processor (variable disponible en TODAS las plantillas):
#   agrégalo en TEMPLATES[0]['OPTIONS']['context_processors'].
# - Nueva variable de entorno: léela con os.getenv(...) aquí y documéntala en
#   .env.example.
# - Tras tocar STATIC*/STORAGES: python manage.py collectstatic.
# Probar: python manage.py check  y  python manage.py test --parallel 1
# =============================================================================
from pathlib import Path
import os
import sys
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'dev-key-p8-construccion-change-in-production')

ALLOWED_HOSTS = os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

# Necesario para exponer el sitio detrás de un túnel (ej. cloudflared quick
# tunnel): el navegador envía Origin/Host del dominio del túnel, distinto
# al host donde corre Django, y Django 4+ lo rechaza si no está aquí.
CSRF_TRUSTED_ORIGINS = [
    o for o in os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if o
]

# N55: base de los enlaces absolutos que salen del sitio (correos, CSV,
# WhatsApp, og:image): apps/core/url_publica.py. Vacía = host de la petición.
# En producción la valida settings/production.py (https://, sin ruta).
URL_PUBLICA = os.getenv('URL_PUBLICA', '').strip().rstrip('/')

# N57: /.well-known/security.txt (RFC 9116, apps/portal/views_archivos.py).
# Contacto (correo) y fecha de expiración AAAA-MM-DD; si falta uno, 404.
SECURITY_TXT_CONTACTO = os.getenv('SECURITY_TXT_CONTACTO', '').strip()
SECURITY_TXT_EXPIRA = os.getenv('SECURITY_TXT_EXPIRA', '').strip()

# El túnel (cloudflared) termina TLS y reenvía por HTTP en local; sin esto
# Django cree que la request es HTTP y rechaza el Origin https:// del túnel.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Log de accesos (apps/auditoria): tomar la IP de X-Forwarded-For solo si hay
# un proxy de confianza delante que la escriba; si no, cualquiera la falsifica.
AUDITORIA_CONFIAR_X_FORWARDED_FOR = os.getenv('AUDITORIA_CONFIAR_X_FORWARDED_FOR', 'False').lower() == 'true'

# Sesión del panel: expira tras SESSION_COOKIE_AGE segundos SIN actividad.
# SESSION_SAVE_EVERY_REQUEST renueva el vencimiento en cada request, así que
# el límite cuenta desde la última acción, no desde el login. El chatbot no
# usa la sesión de Django (identifica la conversación con su propio
# session_id, ver apps/chatbot/views.py), así que no le afecta.
SESSION_COOKIE_AGE = int(os.getenv('DJANGO_SESSION_COOKIE_AGE', 1800))
SESSION_SAVE_EVERY_REQUEST = True

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',  # N57: sitemap.xml
    'rest_framework',
    'drf_spectacular',
    'apps.portal',
    'apps.chatbot',
    'apps.core',
    'apps.admin_panel',
    'apps.catalog',
    'apps.apu',
    'apps.quotations',
    'apps.agenda',
    'apps.requests_mgmt',
    'apps.auditoria',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.core.middleware_seguridad.EncabezadosSeguridadMiddleware',  # N52
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.portal.context_processors.site_context',
                'apps.chatbot.context_processors.chatbot_context',
                'apps.core.url_publica.url_sitio',  # N55: {{ url_sitio }}
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# N53: el motor se elige con DB_MOTOR (sqlite por defecto | postgres). Con
# sqlite todo queda como antes (DJANGO_SQLITE_PATH o db.sqlite3, IMMEDIATE y
# WAL); con postgres se leen DB_NOMBRE, DB_USUARIO, DB_CLAVE, DB_HOST y
# DB_PUERTO. Detalle en config/settings/motor_bd.py y docs/migracion_postgres.md.
from django.core.exceptions import ImproperlyConfigured  # noqa: E402

from . import motor_bd  # noqa: E402

try:
    DB_MOTOR = motor_bd.motor(os.environ)
    DATABASES = {'default': motor_bd.configurar(os.environ, BASE_DIR)}
except motor_bd.ConfiguracionInvalida as _error_bd:
    raise ImproperlyConfigured(str(_error_bd)) from None

# Respaldo diario (manage.py respaldar_bd). Solo protege contra una falla del
# disco si la carpeta está en otro medio.
RESPALDOS_DIR = os.getenv('DJANGO_RESPALDOS_DIR') or BASE_DIR / 'respaldos'
RESPALDOS_CONSERVAR = int(os.getenv('DJANGO_RESPALDOS_CONSERVAR') or 14)
# N53: carpeta de pg_dump/pg_restore (PostgreSQL 18). Vacía o sin el archivo: se busca en el PATH.
PG_BIN = os.getenv('DB_PG_BIN') or r'C:\Program Files\PostgreSQL\18\bin'

# La redefine production.py; la usan los comandos que no deben correr sin
# confirmación sobre datos reales (ver limpiar_agenda).
ES_PRODUCCION = False

# Login del panel y de /admin/: bloqueo por intentos fallidos.
AUTHENTICATION_BACKENDS = ['apps.auditoria.backends.BackendConBloqueoDeIntentos']
LOGIN_MAX_INTENTOS_FALLIDOS = 5
LOGIN_VENTANA_BLOQUEO_MINUTOS = 15

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'es-co'
TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# STATICFILES_STORAGE se eliminó en Django 5.1: en Django 6 no tenía efecto.
# El manifiesto agrega un hash al nombre de cada estático (caché "immutable"
# de un año en WhiteNoise) y genera copias .gz y .br. Requiere collectstatic
# antes de arrancar con DEBUG=False. development.py lo reemplaza por el
# almacenamiento simple para que runserver y las pruebas no dependan de él.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    # N57: el de WhiteNoise sin reescribir static/vendor/ (apps/core/almacenamiento.py).
    'staticfiles': {'BACKEND': 'apps.core.almacenamiento.AlmacenamientoEstaticos'},
}

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Chatbot
CHATBOT_PATH = os.getenv('CHATBOT_PATH', str(BASE_DIR / 'chatbot_p8'))
CHATBOT_MODEL = os.getenv('CHATBOT_MODEL', 'qwen2.5:7b')
OLLAMA_BASE_URL = os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434')
# Una conversación sin solicitud y sin actividad por más de estos minutos se
# muestra como "abandonada" en el panel (se calcula al leer, ver
# apps/chatbot/models.py ChatSession.con_resultado_actual).
CHATBOT_ABANDONO_MINUTOS = int(os.getenv('CHATBOT_ABANDONO_MINUTOS', 30))

# Modelo de lenguaje (apps/chatbot/engine/llm_cliente.py). LLM_PROVEEDOR:
# local (Ollama) | nube (API compatible con OpenAI, con respaldo al local) |
# ninguno (solo reglas). La clave de la nube SOLO por variable de entorno.
LLM_PROVEEDOR = os.getenv('LLM_PROVEEDOR', 'local').strip().lower() or 'local'
LLM_NUBE_URL_BASE = os.getenv('LLM_NUBE_URL_BASE', '')
LLM_NUBE_CLAVE = os.getenv('LLM_NUBE_CLAVE', '')
LLM_NUBE_MODELO = os.getenv('LLM_NUBE_MODELO', '')
LLM_LOCAL_MODELO = os.getenv('LLM_LOCAL_MODELO') or CHATBOT_MODEL
LLM_TIMEOUT_NUBE_S = float(os.getenv('LLM_TIMEOUT_NUBE_S', 8))
LLM_TIMEOUT_LOCAL_S = float(os.getenv('LLM_TIMEOUT_LOCAL_S', 25))
# Cupo de la nube por minuto (por debajo del límite del plan gratuito) y
# llamadas simultáneas a cualquier modelo (la siguiente va a reglas).
LLM_NUBE_RPM_MAX = int(os.getenv('LLM_NUBE_RPM_MAX', 25))
LLM_MAX_CONCURRENTES = int(os.getenv('LLM_MAX_CONCURRENTES', 2))
# Llamadas simultáneas por proveedor (la siguiente va a reglas, sin cola).
# Local: sin valor propio usa LLM_MAX_CONCURRENTES (2).
LLM_MAX_CONCURRENTES_LOCAL = int(os.getenv('LLM_MAX_CONCURRENTES_LOCAL')) if os.getenv('LLM_MAX_CONCURRENTES_LOCAL') else None
LLM_MAX_CONCURRENTES_NUBE = int(os.getenv('LLM_MAX_CONCURRENTES_NUBE', 6))
# Clasificador de intención por turno (apps/chatbot/engine/rules/intencion_turno.py):
# modelo local (por defecto el mismo LLM_LOCAL_MODELO) y plazo máximo; si
# vence, el turno se trata como "ambiguo" y se hace una pregunta aclaratoria.
LLM_LOCAL_MODELO_CLASIFICADOR = os.getenv('LLM_LOCAL_MODELO_CLASIFICADOR') or LLM_LOCAL_MODELO
LLM_TIMEOUT_CLASIFICADOR_S = float(os.getenv('LLM_TIMEOUT_CLASIFICADOR_S', 10))
# Frase corta de reconocimiento ("Entiendo, una casa de dos pisos...") hecha
# por el modelo en vez de plantillas. Apagado: con proveedor local se usan
# plantillas, sin llamar al modelo.
RECONOCIMIENTO_CON_MODELO = os.getenv('RECONOCIMIENTO_CON_MODELO', 'False').strip().lower() in ('1', 'true', 'si', 'sí')
# Trabajos que p8 NO ofrece (palabras, separadas por coma). Solo con algo en
# esta lista el chat puede decir "no ofrecemos"; vacía, todo lo que no está
# en el catálogo se ofrece como "trabajo especial".
CHATBOT_NO_OFRECIDOS = [p.strip().lower() for p in os.getenv('CHATBOT_NO_OFRECIDOS', '').split(',') if p.strip()]
# Capa de intención: consultar al modelo cuando las reglas no deciden (con
# LLM_PROVEEDOR=ninguno nunca se consulta). Las pruebas automáticas lo apagan
# (development.py) y simulan el modelo donde lo necesitan.
INTENCION_CON_MODELO = os.getenv('INTENCION_CON_MODELO', 'True').strip().lower() in ('1', 'true', 'si', 'sí')
# Entendimiento por modelo en cualquier paso, el NIVEL 3 (apps/chatbot/engine/
# entendimiento_modelo.py y decision_modelo.py; ver docs/orden_decision_turno.md).
# Actúa con LLM_PROVEEDOR=nube y, si ENTENDIMIENTO_LOCAL está activo, también
# con LLM_PROVEEDOR=local (Ollama). Con ninguno: reglas y respaldo cálido. El
# modelo de respaldo de la nube se lee de LLM_NUBE_MODELO_RESPALDO.
ENTENDIMIENTO_CON_MODELO = os.getenv('ENTENDIMIENTO_CON_MODELO', 'True').strip().lower() in ('1', 'true', 'si', 'sí')
# Nivel 3 con el modelo local (instrucciones cortas, salida JSON, mismas
# guardas): activo por defecto. False: con local deciden las reglas y el asesor.
ENTENDIMIENTO_LOCAL = os.getenv('ENTENDIMIENTO_LOCAL', 'True').strip().lower() in ('1', 'true', 'si', 'sí')
# Plazo del nivel 3 local, en segundos; al vencer, respaldo cálido (motivo timeout).
LLM_LOCAL_TIMEOUT = float(os.getenv('LLM_LOCAL_TIMEOUT', 12))
# Primera llamada al modelo local tras la inactividad (carga en memoria): este
# plazo y, si vence, no cuenta para el cortacircuitos (Parte 7c, G25).
LLM_LOCAL_TIMEOUT_FRIO = float(os.getenv('LLM_LOCAL_TIMEOUT_FRIO', 40))
# Precalentar el modelo local al arrancar el servidor (en un hilo, sin
# bloquear). Solo con LLM_PROVEEDOR=local; CHATBOT_PRECARGAR=0 también lo apaga.
CHATBOT_PRECALENTAR_LOCAL = os.getenv('CHATBOT_PRECALENTAR_LOCAL', 'True').strip().lower() in ('1', 'true', 'si', 'sí')
# ¿Corren las pruebas (manage.py test o pytest)? Nunca se precalienta el
# modelo ni se llama de verdad a la nube o a Ollama (apps/core/guarda_red.py).
EN_PRUEBAS = (len(sys.argv) > 1 and sys.argv[1] == 'test') or 'pytest' in sys.modules
# manage.py test con la guarda de red: una prueba que intente una llamada real
# al modelo falla con un mensaje claro (apps/core/test_runner.py).
TEST_RUNNER = 'apps.core.test_runner.RunnerSinRed'
# Cortacircuitos del modelo (local o nube; engine/circuito_modelo.py): tras
# MODELO_CIRCUITO_FALLOS_SESION fallos seguidos (plazo vencido, caído, error)
# en una conversación, el modelo se omite MODELO_CIRCUITO_MIN_SESION minutos
# en ella (respaldo directo, sin esperar); con MODELO_CIRCUITO_FALLOS_GLOBAL
# fallos en MODELO_CIRCUITO_VENTANA_MIN minutos, MODELO_CIRCUITO_MIN_GLOBAL
# minutos para todas. Después, una llamada de prueba lo vuelve a cerrar.
MODELO_CIRCUITO_FALLOS_SESION = int(os.getenv('MODELO_CIRCUITO_FALLOS_SESION', 2))
MODELO_CIRCUITO_MIN_SESION = float(os.getenv('MODELO_CIRCUITO_MIN_SESION', 3))
MODELO_CIRCUITO_FALLOS_GLOBAL = int(os.getenv('MODELO_CIRCUITO_FALLOS_GLOBAL', 4))
MODELO_CIRCUITO_VENTANA_MIN = float(os.getenv('MODELO_CIRCUITO_VENTANA_MIN', 5))
MODELO_CIRCUITO_MIN_GLOBAL = float(os.getenv('MODELO_CIRCUITO_MIN_GLOBAL', 2))
LLM_NUBE_MODELO_RESPALDO = os.getenv('LLM_NUBE_MODELO_RESPALDO', '')
# Modo del chat (docs/modo_conductor.md): "conductor" = el modelo entiende y
# conversa en todo el texto libre y el código valida (engine/conductor.py);
# "reglas" = el motor de siempre (reglas y plantillas, el modelo de apoyo).
# Fuera de desarrollo, "reglas" hasta que el dueño lo cambie.
LLM_MODO = os.getenv('LLM_MODO', 'reglas').strip().lower() or 'reglas'
# N19: rango referencial por m² (lo calcula el código con los precios del
# catálogo) cuando el cliente no sabe las medidas o pide precio sin medidas.
# Solo en el modo conductor, una vez por conversación. Apagado fuera de
# desarrollo hasta que el dueño lo active (engine/estimado_referencial.py).
CONDUCTOR_ESTIMADO_ACTIVO = os.getenv('CONDUCTOR_ESTIMADO_ACTIVO', 'False').strip().lower() in ('1', 'true', 'si', 'sí')
# N23: con la medida en m² conocida, el total aproximado al pedir precio (docs/modo_conductor.md).
CONDUCTOR_ESTIMADO_TOTAL_ACTIVO = os.getenv('CONDUCTOR_ESTIMADO_TOTAL_ACTIVO', 'False').strip().lower() in (
    '1', 'true', 'si', 'sí')
# Plazo de la nube para el turno del conductor, en segundos (10 a 12; fuera de
# ese rango se ajusta al borde). Si vence o falla, UN reintento con el
# siguiente modelo de LLM_NUBE_MODELOS.
LLM_CONDUCTOR_TIMEOUT_S = float(os.getenv('LLM_CONDUCTOR_TIMEOUT_S', 11))
# N18: plazos del modelo LOCAL en el modo conductor (un solo intento). Tibio:
# el modelo ya está cargado. Frío: la primera llamada tras más de 5 minutos
# sin uso o tras reiniciar el servidor (carga el modelo en memoria). Ningún
# plazo pasa de 85 s (el túnel corta a ~100 s): un valor mayor se recorta y se
# avisa en el registro (llm_cliente.plazo_con_techo).
LLM_LOCAL_TIMEOUT_S = float(os.getenv('LLM_LOCAL_TIMEOUT_S', 45))
LLM_LOCAL_TIMEOUT_FRIO_S = float(os.getenv('LLM_LOCAL_TIMEOUT_FRIO_S', 80))
# N18: interruptor por proveedor (engine/interruptor.py): tras estos fallos
# seguidos no se llama a ese proveedor durante la pausa; luego, una prueba.
LLM_INTERRUPTOR_FALLOS = int(os.getenv('LLM_INTERRUPTOR_FALLOS', 2))
LLM_INTERRUPTOR_PAUSA_S = float(os.getenv('LLM_INTERRUPTOR_PAUSA_S', 180))
# Esfuerzo de razonamiento que se pide a la nube a los modelos que razonan
# (entendimiento_modelo.ajustes_modelo: gpt-oss, qwen3, deepseek-r1...). G26:
# por defecto "low" (vacío dejaba razonar sin límite y agotar los tokens de
# salida -> 400 json_validate_failed). "none" o "-" para no enviarlo.
LLM_NUBE_ESFUERZO = os.getenv('LLM_NUBE_ESFUERZO', 'low')
# Tope de tokens de salida del entendimiento en la nube (antes 180 fijo).
LLM_NUBE_MAX_TOKENS = int(os.getenv('LLM_NUBE_MAX_TOKENS', 600))
# Cómo ocultar el razonamiento (son excluyentes): "include_reasoning" (envía
# include_reasoning=false; el de gpt-oss), "reasoning_format" (envía
# reasoning_format="hidden"; qwen3, deepseek-r1) o "ninguno".
LLM_NUBE_OCULTAR_RAZONAMIENTO = os.getenv('LLM_NUBE_OCULTAR_RAZONAMIENTO', 'include_reasoning')
# Ajustes propios de un modelo (JSON): esfuerzo, max_tokens, ocultar, p. ej.
# {"qwen/qwen3-32b": {"esfuerzo": "none", "ocultar": "reasoning_format"},
#  "llama-3.1-8b-instant": {"esfuerzo": "-", "ocultar": "ninguno"}}.
LLM_NUBE_AJUSTES_POR_MODELO = os.getenv('LLM_NUBE_AJUSTES_POR_MODELO', '')
# Minutos que un modelo que devolvió 400 json_validate_failed queda como
# «frágil» (la rotación lo salta).
LLM_NUBE_FRAGIL_MIN = float(os.getenv('LLM_NUBE_FRAGIL_MIN', 5))
# Plazo total de una llamada de entendimiento, llamadas máximas por
# conversación y espera antes del reintento tras un "límite excedido".
ENTENDIMIENTO_PLAZO_S = float(os.getenv('ENTENDIMIENTO_PLAZO_S', 6))  # N41: 6 s (antes 4)
# N46 (3b): tope de todo el turno (todas las llamadas al modelo). Al vencer, reglas.
CONDUCTOR_PLAZO_TURNO_S = float(os.getenv('CONDUCTOR_PLAZO_TURNO_S', 8))
ENTENDIMIENTO_MAX_LLAMADAS_SESION = int(os.getenv('ENTENDIMIENTO_MAX_LLAMADAS_SESION', 40))
ENTENDIMIENTO_ESPERA_LIMITE_S = float(os.getenv('ENTENDIMIENTO_ESPERA_LIMITE_S', 1.5))
# Instrucciones del modelo: completa (6 ejemplos, predeterminada) o corta
# (3 ejemplos, menos de 600 tokens; para cuando el cupo diario no alcanza).
ENTENDIMIENTO_INSTRUCCIONES = os.getenv('ENTENDIMIENTO_INSTRUCCIONES', 'completa').strip().lower() or 'completa'
# Presupuesto de la nube POR MODELO (apps/chatbot/engine/presupuesto_nube.py).
# LLM_NUBE_MODELOS: modelos en orden de uso, separados por coma (si un modelo
# llega a su cupo o responde "límite excedido", se pasa al siguiente). Vacía:
# LLM_NUBE_MODELO y luego LLM_NUBE_MODELO_RESPALDO.
LLM_NUBE_MODELOS = os.getenv('LLM_NUBE_MODELOS', '')
# N20: SEGUNDO proveedor en la nube (Gemini, API compatible con OpenAI). Orden
# del modo conductor: Groq (LLM_NUBE_*) -> este -> local (LLM_RESPALDO_LOCAL=1)
# -> reglas. Sin clave o sin modelos queda apagado, sin error. La clave SOLO
# en variables de entorno (nunca en archivos del repositorio).
LLM_NUBE2_CLAVE = os.getenv('LLM_NUBE2_CLAVE', '')
LLM_NUBE2_URL_BASE = os.getenv('LLM_NUBE2_URL_BASE',
                               'https://generativelanguage.googleapis.com/v1beta/openai/')
LLM_NUBE2_MODELOS = os.getenv('LLM_NUBE2_MODELOS', '')  # sin valor por defecto
LLM_NUBE2_ESFUERZO = os.getenv('LLM_NUBE2_ESFUERZO', 'low')
LLM_NUBE2_TIMEOUT_S = float(os.getenv('LLM_NUBE2_TIMEOUT_S', 15))
LLM_NUBE2_JSON_MODO = os.getenv('LLM_NUBE2_JSON_MODO', 'prompt')  # response_format | prompt
# N21: tokens de salida del segundo proveedor (si razona, cuentan; probar 1500).
LLM_NUBE2_MAX_TOKENS = int(os.getenv('LLM_NUBE2_MAX_TOKENS', 500))
LLM_RESPALDO_LOCAL = os.getenv('LLM_RESPALDO_LOCAL', '0')
# Presupuesto del turno del conductor (todos los intentos): máximo 85 s.
LLM_PRESUPUESTO_TURNO_S = float(os.getenv('LLM_PRESUPUESTO_TURNO_S', 85))
# Cupos de cada modelo, por debajo de los del proveedor: tokens contados
# (entrada - caché + salida) por minuto y por día, y llamadas por día (las
# llamadas por minuto son LLM_NUBE_RPM_MAX). LLM_NUBE_LIMITES_POR_MODELO:
# JSON con valores propios de un modelo, p. ej.
# {"openai/gpt-oss-20b": {"tpm": 6500, "tpd": 180000, "rpm": 25, "rpd": 950}}.
LLM_NUBE_TPM_MAX = int(os.getenv('LLM_NUBE_TPM_MAX', 6500))
LLM_NUBE_TPD_MAX = int(os.getenv('LLM_NUBE_TPD_MAX', 180000))
LLM_NUBE_RPD_MAX = int(os.getenv('LLM_NUBE_RPD_MAX', 950))
LLM_NUBE_LIMITES_POR_MODELO = os.getenv('LLM_NUBE_LIMITES_POR_MODELO', '')
# N41: tokens de salida que se RESERVAN por llamada (la salida esperada; el
# techo sigue siendo max_tokens). Al volver se ajusta con el uso real.
LLM_NUBE_RESERVA_SALIDA = int(os.getenv('LLM_NUBE_RESERVA_SALIDA', 250))
# N41: topes locales de Gemini (nube2), que antes no tenía: llamadas por
# minuto y tokens por día. Tokens por minuto y llamadas por día, sin tope
# salvo que se fijen. Al alcanzarlos, el turno sigue con las reglas.
LLM_NUBE2_RPM_MAX = int(os.getenv('LLM_NUBE2_RPM_MAX', 60))
LLM_NUBE2_TPD_MAX = int(os.getenv('LLM_NUBE2_TPD_MAX', 1500000))
LLM_NUBE2_TPM_MAX = os.getenv('LLM_NUBE2_TPM_MAX', '')
LLM_NUBE2_RPD_MAX = os.getenv('LLM_NUBE2_RPD_MAX', '')

# Tablero de gestión (apps/chatbot/tablero.py y sugerencias.py).
# TABLERO_UMBRALES: JSON con los umbrales de las sugerencias S1 a S8 que se
# quieran cambiar (los demás quedan con su valor por defecto, ver
# sugerencias.UMBRALES), p. ej. {"S5_p95_ms": 6000, "S8_pct_persona": 30}.
def _json_env(nombre: str) -> dict:
    import json
    try:
        valor = json.loads(os.getenv(nombre, '') or '{}')
    except ValueError:
        return {}
    return valor if isinstance(valor, dict) else {}


TABLERO_UMBRALES = _json_env('TABLERO_UMBRALES')
# Meta del medidor "Tiempo de respuesta" del tablero: p50 en SEGUNDOS. Solo
# cambia el color del medidor (verde si el p50 está en la meta o por debajo).
TABLERO_META_P50_S = float(os.getenv('TABLERO_META_P50_S', 3) or 3)
# Botón "Redactar resumen" del informe semanal: usa el modelo de la nube con
# las cifras ya calculadas (nunca datos personales). Apagado por defecto; sin
# nube configurada el botón no aparece.
INFORME_RESUMEN_IA = os.getenv('INFORME_RESUMEN_IA', 'False').strip().lower() in ('1', 'true', 'si', 'sí')
# Cuánto queda cargado el modelo local en memoria tras cada llamada.
OLLAMA_KEEP_ALIVE = os.getenv('OLLAMA_KEEP_ALIVE', '30m')
# Igual, con el nombre del modelo local (Parte 7a); si está, manda sobre
# OLLAMA_KEEP_ALIVE. También define cuándo una llamada es «en frío».
LLM_LOCAL_KEEP_ALIVE = os.getenv('LLM_LOCAL_KEEP_ALIVE', '')  # vacío: OLLAMA_KEEP_ALIVE

# Protección del chat (apps/chatbot/limites.py): mensajes por minuto por
# sesión y por IP (respuesta 429), largo máximo de un mensaje y mensajes
# máximos por conversación.
CHATBOT_LIMITE_SESION_MIN = int(os.getenv('CHATBOT_LIMITE_SESION_MIN', 20))
# N52: 150 por IP (antes 60): el piloto tiene 5–30 personas detrás de la misma
# red; 30 personas × ~4 mensajes por minuto = 120.
CHATBOT_LIMITE_IP_MIN = int(os.getenv('CHATBOT_LIMITE_IP_MIN', 150))
CHATBOT_MENSAJE_MAX = int(os.getenv('CHATBOT_MENSAJE_MAX', 1000))
CHATBOT_MENSAJES_MAX_SESION = int(os.getenv('CHATBOT_MENSAJES_MAX_SESION', 200))
# Solo detrás de un proxy de confianza (Cloudflare): leer la IP del cliente de
# Cf-Connecting-Ip / X-Forwarded-For. En desarrollo, REMOTE_ADDR.
CHATBOT_CONFIAR_PROXY = os.getenv('CHATBOT_CONFIAR_PROXY', '0').strip().lower() in ('1', 'true', 'si', 'sí')

# N52: límites contra el abuso (SEGURIDAD_LIMITES, encendido por defecto; ver
# docs/seguridad_chatbot.md). Con el interruptor apagado rigen los CHATBOT_*
# de arriba. Las cifras por IP cuentan a todos los que salen por la misma red
# (el piloto: 5–30 personas detrás de un mismo router).
SEGURIDAD_MENSAJE_MAX = int(os.getenv('SEGURIDAD_MENSAJE_MAX', 600))
SEGURIDAD_MENSAJES_MAX_SESION = int(os.getenv('SEGURIDAD_MENSAJES_MAX_SESION', 120))
SEGURIDAD_IP_SESIONES_HORA = int(os.getenv('SEGURIDAD_IP_SESIONES_HORA', 60))
SEGURIDAD_REPETIDOS_MIN = int(os.getenv('SEGURIDAD_REPETIDOS_MIN', 5))
# N57: consultas fallidas de /chatbot/api/estado/ por minuto por IP (luego 429).
SEGURIDAD_ESTADO_FALLIDOS_MIN = int(os.getenv('SEGURIDAD_ESTADO_FALLIDOS_MIN', 20))
SEGURIDAD_SOLICITUDES_CONTACTO_DIA = int(os.getenv('SEGURIDAD_SOLICITUDES_CONTACTO_DIA', 3))
SEGURIDAD_SOLICITUDES_IP_DIA = int(os.getenv('SEGURIDAD_SOLICITUDES_IP_DIA', 5))
# Cuerpo máximo de una petición JSON del chat (bytes).
SEGURIDAD_CUERPO_MAX = int(os.getenv('SEGURIDAD_CUERPO_MAX', 16384))

# Prioridad estratégica de una solicitud (apps/chatbot/engine/rules/perfiles.py):
# además de empresas y entidades públicas, es "alta" si el área supera
# OPORTUNIDAD_GRANDE_M2 o el presupuesto supera OPORTUNIDAD_GRANDE_PRESUPUESTO
# (pesos). Las cifras las define el dueño de p8: mientras estén vacías (None)
# esas dos reglas no aplican.
OPORTUNIDAD_GRANDE_M2 = os.getenv('OPORTUNIDAD_GRANDE_M2') or None
OPORTUNIDAD_GRANDE_PRESUPUESTO = os.getenv('OPORTUNIDAD_GRANDE_PRESUPUESTO') or None

# Ubicación de la obra (Fase 3, ver apps/chatbot/engine/geocodificador.py).
# GEOCODER: nominatim | ninguno. Nominatim exige un User-Agent con contacto:
# sin GEOCODER_CONTACTO (correo o URL de p8) no se llama al servicio.
GEOCODER = os.getenv('GEOCODER', 'nominatim')
GEOCODER_CONTACTO = os.getenv('GEOCODER_CONTACTO', '')
# Punto desde el que se mide la distancia en línea recta (sede, Popayán).
BASE_LAT = float(os.getenv('BASE_LAT', '2.4448'))
BASE_LNG = float(os.getenv('BASE_LNG', '-76.6147'))

# Flag de debug TEMPORAL para el Paso 2 del rediseño (protocolo de
# opciones/botones backend->frontend). Habilita un menú hardcodeado de
# prueba disparado por el mensaje "test menu" (ver router.py). False por
# defecto — se enciende explícitamente en development.py. Quitar junto con
# el menú de prueba una vez el árbol de servicios real (Paso 3) esté
# conectado.
CHATBOT_TEST_MENU_ENABLED = os.getenv('CHATBOT_TEST_MENU_ENABLED', 'False') == 'True'

# WhatsApp
WHATSAPP_NUMBER = os.getenv('WHATSAPP_NUMBER', '+573122198088')
# Plazo que se le dice al cliente al pedir una persona (vacío: no se promete
# un tiempo hasta que el dueño lo defina). Ej.: «Te llamamos hoy mismo.»
CONTACTO_PERSONA_TIEMPO = os.getenv('CONTACTO_PERSONA_TIEMPO', '')
# ¿Hay atención en vivo por el chat? (docs/escalera_contacto.md, E4). Mientras
# sea False, ante «ahora mismo / en vivo» el chat responde con honestidad que
# por aquí no puede pasarlo con alguien y ofrece que lo contacten.
CONTACTO_EN_VIVO = os.getenv('CONTACTO_EN_VIVO', 'False').strip().lower() in ('1', 'true', 'si', 'sí')

# Email. Desarrollo: consola (imprime, no envía). Producción: CORREO_ACTIVO
# (config/settings/correo.py, N57B). Todo envío pasa por apps/core/correo.py.
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
CORREO_ACTIVO = False
CORREO_RESPONDER_A = os.getenv('CORREO_RESPONDER_A', '')
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', 587))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_TIMEOUT = 15  # el aviso del chatbot se envía dentro de la petición del cliente
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL') or EMAIL_HOST_USER or 'webmaster@localhost'

# Bandeja del equipo de p8 que recibe las notificaciones de Agenda (cita
# nueva por revisar, confirmación de cita) — ver apps/agenda/email.py.
# Por defecto reutiliza la misma cuenta que envía (no hay una bandeja
# administrativa separada configurada todavía).
NOTIFICACIONES_ADMIN_EMAIL = os.getenv('NOTIFICACIONES_ADMIN_EMAIL', EMAIL_HOST_USER)

# Django REST Framework
REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# DRF Spectacular (OpenAPI 3)
SPECTACULAR_SETTINGS = {
    'TITLE': 'Web p8 API',
    'DESCRIPTION': (
        'API JSON del asistente conversacional de p8: envío de mensajes, consulta del estado '
        'de la conversación y creación de sesiones.'
    ),
    'VERSION': '1.0.0',
    'TAGS': [
        {
            'name': 'Chatbot',
            'description': (
                'Endpoints que usa el widget de chat del portal. Son anónimos; los dos POST están '
                'exentos de CSRF (RNF-SEG-03).'
            ),
        },
    ],
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
}


# Logs de las apps propias: celulares y correos enmascarados siempre
# (apps.chatbot.privacidad.FiltroDatosContacto). Nivel por variable de entorno.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'sin_datos_contacto': {'()': 'apps.chatbot.privacidad.FiltroDatosContacto'},
    },
    'handlers': {
        'consola_apps': {
            'class': 'logging.StreamHandler',
            'filters': ['sin_datos_contacto'],
        },
    },
    'loggers': {
        'apps': {
            'handlers': ['consola_apps'],
            'level': os.getenv('APPS_LOG_LEVEL', 'WARNING'),
            'propagate': False,
        },
    },
}
