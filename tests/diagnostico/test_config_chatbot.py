# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_config_chatbot.py  (N54)
# -----------------------------------------------------------------------------
# Producción debe responder como el piloto evaluado el 10 y 11 de diciembre.
#   ProduccionIgualPilotoTests: la configuración efectiva del chat
#     (manage.py config_chatbot, apps/chatbot/config_efectiva.py) con
#     config.settings.production y el bloque operacion/env_produccion_chatbot.txt
#     frente a config.settings.piloto con las variables de start_piloto.ps1.
#     Solo puede diferir lo de config_efectiva.DISTINTAS_A_PROPOSITO.
#     Si .env.produccion ya tiene LLM_PROVEEDOR=nube, compara también ese archivo.
#   StartProduccionSecoTests: start_produccion.ps1 (y start_piloto.ps1) sin
#     errores de sintaxis; -Seco con y sin nube, sin claves en la salida.
#   PoliticaPrivacidadTests: con la nube, la política dice que hay un servicio
#     externo de procesamiento fuera de Colombia.
# Cada configuración corre en un proceso aparte, sin base de datos ni red y
# con claves ficticias. Probar:
#   python manage.py test tests.diagnostico.test_config_chatbot --parallel 1
# =============================================================================
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from apps.chatbot import config_efectiva

PROYECTO = Path(settings.BASE_DIR)
PILOTO_PS1 = PROYECTO / 'operacion' / 'start_piloto.ps1'
PRODUCCION_PS1 = PROYECTO / 'operacion' / 'start_produccion.ps1'
PLANTILLA = PROYECTO / 'operacion' / 'env_produccion_chatbot.txt'
ENV_PRODUCCION = PROYECTO / '.env.produccion'
PREFIJOS_CHAT = re.compile(r'^(LLM_|CONDUCTOR_|SEGURIDAD_|CHATBOT_|ENTENDIMIENTO_|PRECIOS_EN_VINETAS$)')
CLAVE_FICTICIA = 'clave-ficticia-de-prueba'


def leer_env(texto: str) -> dict:
    """Como _entorno.ps1: líneas NOMBRE=valor, sin comentarios, con trim."""
    valores = {}
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or linea.startswith('#') or '=' not in linea:
            continue
        nombre, valor = linea.split('=', 1)
        valores[nombre.strip()] = valor.strip()
    return valores


def variables_piloto() -> dict:
    """Las $env:NOMBRE = 'valor' de start_piloto.ps1 que tocan el chat (la
    última asignación gana: LLM_PROVEEDOR pasa de 'ninguno' a 'nube' antes de
    Waitress). Incluye el bloque de Gemini (se simula con Gemini activo)."""
    texto = PILOTO_PS1.read_text(encoding='utf-8-sig')
    valores = {}
    for nombre, valor in re.findall(r"^\s*\$env:([A-Z0-9_]+)\s*=\s*'([^']*)'", texto, re.M):
        if PREFIJOS_CHAT.match(nombre):
            valores[nombre] = valor
    return valores


def entorno_piloto(archivo: dict) -> dict:
    """_entorno.ps1 carga .env.produccion; start_piloto.ps1 borra las LLM_* y pone las suyas."""
    env = {k: v for k, v in archivo.items() if not k.startswith('LLM_')}
    env.update(variables_piloto())
    env.update(LLM_NUBE_CLAVE=CLAVE_FICTICIA, LLM_NUBE2_CLAVE=CLAVE_FICTICIA)
    return env


def entorno_produccion(archivo: dict) -> dict:
    env = dict(archivo)
    env.update(LLM_NUBE_CLAVE=CLAVE_FICTICIA, LLM_NUBE2_CLAVE=CLAVE_FICTICIA, CHATBOT_PRECARGAR='1')
    return env


def config_efectiva_de(env_chat: dict, modulo: str) -> dict:
    """manage.py config_chatbot --json en un proceso aparte con solo estas variables del chat."""
    base = {k: v for k, v in os.environ.items()
            if not PREFIJOS_CHAT.match(k) and not k.startswith(('DB_', 'DJANGO_', 'EMAIL_'))}
    tmp = tempfile.mkdtemp(prefix='p8_config_chat_')
    try:
        base.update(env_chat)
        precargar = base.get('CHATBOT_PRECARGAR', '1') != '0'
        base.update(
            DJANGO_SETTINGS_MODULE=modulo,
            DJANGO_SECRET_KEY='clave-de-prueba-solo-para-este-proceso-' + 'x' * 30,
            DB_MOTOR='sqlite', DJANGO_SQLITE_PATH=str(Path(tmp) / 'sin_uso.sqlite3'),
            CHATBOT_PRECARGAR='0',  # nunca cargar el índice en la prueba
            PYTHONIOENCODING='utf-8',
        )
        r = subprocess.run([sys.executable, 'manage.py', 'config_chatbot', '--json'], cwd=PROYECTO, env=base,
                           capture_output=True, text=True, encoding='utf-8', timeout=180)
        if r.returncode != 0:
            raise AssertionError(f'config_chatbot falló ({modulo}): {r.stderr[-2000:]}')
        datos = json.loads(r.stdout.strip().splitlines()[-1])
        datos['chatbot']['CHATBOT_PRECARGAR'] = precargar
        return datos
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class ProduccionIgualPilotoTests(SimpleTestCase):

    def comparar(self, archivo: dict):
        piloto = config_efectiva_de(entorno_piloto(archivo), 'config.settings.piloto')
        produccion = config_efectiva_de(entorno_produccion(archivo), 'config.settings.production')
        difieren = config_efectiva.diferencias(produccion['chatbot'], piloto['chatbot'])
        self.assertEqual(difieren, {}, 'Producción y piloto difieren en el chat (producción, piloto): '
                                       + json.dumps(difieren, ensure_ascii=False))
        # Lo esencial del piloto, explícito.
        c = produccion['chatbot']
        self.assertEqual(c['LLM_MODO'], 'conductor')
        self.assertEqual(c['proveedor_efectivo'], 'nube')
        self.assertTrue(c['nube2_activa'])
        self.assertTrue(c['CONDUCTOR_ESTIMADO_ACTIVO'] and c['CONDUCTOR_ESTIMADO_TOTAL_ACTIVO'])
        self.assertTrue(all(c[f'SEGURIDAD_{n}'] for n in config_efectiva.INTERRUPTORES_SEGURIDAD))
        self.assertEqual(c['nube_faltantes'], [])
        # Distinto a propósito: correo y topes de solicitudes.
        # N57B: producción usa SMTP solo con CORREO_ACTIVO=1 (si no, archivo);
        # el piloto, siempre archivo.
        esperado = 'smtp' if produccion['correo']['activo'] else 'filebased'
        self.assertIn(esperado, produccion['correo']['backend'])
        self.assertIn('filebased', piloto['correo']['backend'])
        self.assertFalse(piloto['correo']['activo'])
        self.assertEqual(c['SEGURIDAD_SOLICITUDES_IP_DIA'], 5)
        self.assertEqual(piloto['chatbot']['SEGURIDAD_SOLICITUDES_IP_DIA'], 40)
        return produccion, piloto

    def test_plantilla_propuesta_igual_al_piloto(self):
        self.comparar(leer_env(PLANTILLA.read_text(encoding='utf-8')))

    def test_env_produccion_real_si_ya_usa_la_nube(self):
        if not ENV_PRODUCCION.exists():
            self.skipTest('sin .env.produccion en este equipo')
        archivo = leer_env(ENV_PRODUCCION.read_text(encoding='utf-8-sig', errors='replace'))
        if archivo.get('LLM_PROVEEDOR', '').lower() != 'nube':
            self.skipTest('.env.produccion todavía no tiene LLM_PROVEEDOR=nube')
        for clave in ('LLM_NUBE_CLAVE', 'LLM_NUBE2_CLAVE'):
            self.assertNotIn(clave, archivo, f'{clave} no debe estar en .env.produccion')
        self.comparar(archivo)

    def test_la_plantilla_no_trae_claves(self):
        archivo = leer_env(PLANTILLA.read_text(encoding='utf-8'))
        self.assertFalse([k for k in archivo if 'CLAVE' in k or 'KEY' in k])

    def test_diferencias_detecta_un_cambio(self):
        a = {'LLM_MODO': 'conductor', 'SEGURIDAD_SOLICITUDES_IP_DIA': 5}
        b = {'LLM_MODO': 'reglas', 'SEGURIDAD_SOLICITUDES_IP_DIA': 40}
        self.assertEqual(config_efectiva.diferencias(a, b), {'LLM_MODO': ('conductor', 'reglas')})


@unittest.skipUnless(os.name == 'nt' and shutil.which('powershell'), 'PowerShell de Windows')
class StartProduccionSecoTests(SimpleTestCase):
    MARCAS = ('MARCA-CLAVE-GROQ-NO-DEBE-SALIR', 'MARCA-CLAVE-GEMINI-NO-DEBE-SALIR', 'MARCA-CLAVE-BD-NO-DEBE-SALIR',
              'MARCA-CLAVE-CORREO-NO-DEBE-SALIR')

    def test_sintaxis(self):
        for ruta in (PRODUCCION_PS1, PILOTO_PS1, PROYECTO / 'operacion' / '_entorno.ps1'):
            orden = ("$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile("
                     f"'{ruta}', [ref]$null, [ref]$e); $e.Count")
            r = subprocess.run(['powershell', '-NoProfile', '-Command', orden], capture_output=True, text=True,
                               timeout=60)
            self.assertEqual(r.stdout.strip(), '0', f'{ruta.name}: {r.stdout} {r.stderr}')

    def seco(self, lineas_chat: str) -> str:
        tmp = tempfile.mkdtemp(prefix='p8_seco_')
        try:
            archivo = Path(tmp) / 'env_prueba.txt'
            archivo.write_text(
                'DJANGO_SECRET_KEY=clave-de-prueba-solo-para-este-proceso-' + 'x' * 30 + '\n'
                'EMAIL_HOST=smtp.example.com\nEMAIL_HOST_USER=avisos@example.com\n'
                'EMAIL_HOST_PASSWORD=valor-de-prueba\nNOTIFICACIONES_ADMIN_EMAIL=avisos@example.com\n'
                'DB_MOTOR=postgres\nDB_NOMBRE=p8_produccion\nDB_USUARIO=p8_app_prod\n'
                'DB_HOST=127.0.0.1\nDB_PUERTO=5432\n' + lineas_chat, encoding='utf-8')
            env = dict(os.environ, LLM_NUBE_CLAVE=self.MARCAS[0], LLM_NUBE2_CLAVE=self.MARCAS[1],
                       DB_CLAVE=self.MARCAS[2], CORREO_CLAVE_APP=self.MARCAS[3], LLM_MODO='reglas')
            r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(PRODUCCION_PS1),
                                '-Seco', '-EnvPrueba', str(archivo)],
                               cwd=PROYECTO, env=env, capture_output=True, text=True, timeout=300,
                               stdin=subprocess.DEVNULL)
            salida = r.stdout + r.stderr
            self.assertEqual(r.returncode, 0, salida[-3000:])
            for marca in self.MARCAS + (CLAVE_FICTICIA, 'valor-de-prueba'):
                self.assertNotIn(marca, salida)
            self.assertIn('MODO SECO', salida)
            self.assertIn('PostgreSQL p8_produccion', salida)
            self.assertIn('no se pidieron claves', salida)
            return salida
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_seco_con_nube(self):
        salida = self.seco(PLANTILLA.read_text(encoding='utf-8'))
        self.assertIn('modo conductor, proveedor nube', salida)
        self.assertIn('openai/gpt-oss-20b, qwen/qwen3.8-27b, openai/gpt-oss-120b', salida)
        self.assertIn('TPM 6500  TPD 180000  RPM 25  RPD 950', salida)
        self.assertIn('Gemini:          se preguntaria al arrancar (gemini-3.5-flash-lite)', salida)
        self.assertIn('Estimados:       rango si, total si', salida)
        self.assertIn('inyeccion si, limites si, enlaces si, encabezados si', salida)
        # N57B: sin CORREO_ACTIVO=1 el correo va a archivo, aunque haya clave en el .env.
        self.assertIn('Correo:          en archivo (logs_produccion\\correos): no sale correo real', salida)
        self.assertIn('.env.produccion trae EMAIL_HOST_PASSWORD: se ignoro', salida)
        self.assertIn('No se revisa: el chat usa la nube', salida)

    def test_seco_con_correo_activo(self):
        # N57B: CORREO_ACTIVO=1 anuncia Gmail con la cuenta; la clave heredada
        # de la terminal (CORREO_CLAVE_APP) no se usa ni se muestra.
        salida = self.seco('LLM_PROVEEDOR=local\nCORREO_ACTIVO=1\n')
        self.assertIn('Correo:          Gmail (avisos@example.com): al arrancar se pide la contrasena', salida)
        self.assertNotIn('Gmail activo', salida)

    def test_seco_sin_nube_como_antes(self):
        salida = self.seco('LLM_PROVEEDOR=local\n')
        self.assertIn('modo reglas, proveedor local', salida)  # LLM_MODO de la terminal no cuenta
        self.assertIn('Modelo local:    qwen2.5:7b (Ollama)', salida)
        self.assertIn('Estimados:       rango no, total no', salida)
        self.assertIn('Se revisaria que Ollama responda', salida)
        self.assertNotIn('Groq', salida)

    def test_env_prueba_solo_con_seco(self):
        r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(PRODUCCION_PS1),
                            '-EnvPrueba', str(PLANTILLA)],
                           cwd=PROYECTO, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('-EnvPrueba solo se acepta con -Seco', r.stdout + r.stderr)


class PoliticaPrivacidadTests(SimpleTestCase):

    def test_con_nube_nombra_el_servicio_externo(self):
        with override_settings(LLM_PROVEEDOR='nube'):
            html = self.client.get('/politica-privacidad/').content.decode()
        self.assertIn('servicios externos de procesamiento ubicados fuera de Colombia: Groq (Groq, Inc., Estados Unidos)', html)
        self.assertIn('la API de Gemini de Google (Google LLC, Estados Unidos)', html)
        self.assertIn('Última actualización: 16 de diciembre de 2026.', html)
        self.assertNotIn('no se envían a servicios externos', html)

    def test_sin_nube_lo_dice(self):
        with override_settings(LLM_PROVEEDOR='local'):
            html = self.client.get('/politica-privacidad/').content.decode()
        self.assertIn('no se envían a servicios externos de inteligencia artificial', html)
