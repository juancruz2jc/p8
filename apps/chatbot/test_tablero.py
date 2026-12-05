# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_tablero.py
# -----------------------------------------------------------------------------
# PRUEBAS del tablero de gestión (docs/tablero_gestion.md) con datos
# sintéticos: cada métrica con su fórmula, cada sugerencia (caso que la
# dispara y caso que no), enmascarado de extractos, selector de semana,
# permisos por rol, idempotencia, CSV, informe, resumen con IA (simulado,
# nunca contra la nube) y el turno del chat que falla con una excepción.
# Correr: python manage.py test apps.chatbot.test_tablero
# =============================================================================
import json
from datetime import date, datetime, time, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP, ADMIN_Y_ASESOR, ASESOR_GROUP, EXPERTO_GROUP, PERMISOS
from apps.agenda.models import Appointment
from apps.chatbot import alertas, sugerencias as sg, tablero as t
from apps.chatbot import views as chat_views
from apps.chatbot.engine import llm_cliente
from apps.chatbot.models import AlertaConversacion, ChatMessage, ChatSession, SugerenciaSemanal
from apps.portal.models import ProjectInquiry
from apps.requests_mgmt.models import EventoSolicitud

LUNES = date(2026, 11, 16)
SEMANA = t.Rango.semana(LUNES)
ANTERIOR = SEMANA.anterior()
SIN_NUBE = dict(LLM_PROVEEDOR='ninguno', ENTENDIMIENTO_CON_MODELO=False, INTENCION_CON_MODELO=False,
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


def _momento(dia: date, hora: int = 10, minuto: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(dia, time(hora, minuto)))


def _sesion(dia: date = LUNES + timedelta(days=2), estado=None, paso='', resultado='en_curso', mensajes=1,
            textos=None) -> ChatSession:
    """Sesión del día dado, inactiva desde ese día (abandonada si no terminó)."""
    s = ChatSession.objects.create(intake_state=estado or {}, ultimo_paso=paso, resultado=resultado)
    for i, texto in enumerate(textos or [f'mensaje {i}' for i in range(mensajes)]):
        _mensaje(s, 'user', texto, _momento(dia, 10, i * 2))
    ChatSession.objects.filter(pk=s.pk).update(created_at=_momento(dia), updated_at=_momento(dia, 11))
    s.refresh_from_db()
    return s


def _mensaje(sesion, rol, texto, cuando, **campos) -> ChatMessage:
    m = ChatMessage.objects.create(session=sesion, role=rol, content=texto, **campos)
    ChatMessage.objects.filter(pk=m.pk).update(timestamp=cuando)
    m.refresh_from_db()
    return m


def _respuesta(sesion, dia=LUNES + timedelta(days=2), **campos) -> ChatMessage:
    return _mensaje(sesion, 'assistant', 'respuesta', _momento(dia, 10, 1), **campos)


def _usuario(rol: str) -> User:
    u = User.objects.create_user(f'u_{rol.replace(" ", "_").lower()}', password='pass12345')
    u.groups.add(Group.objects.get(name=rol))
    return u


# ---------------------------------------------------------------------------
# Rango y utilidades
# ---------------------------------------------------------------------------
class RangoTests(TestCase):

    def test_semana_de_cualquier_dia(self):
        r = t.rango_de({'semana': '2026-11-19'})
        self.assertEqual((r.desde, r.hasta), (LUNES, date(2026, 11, 22)))
        self.assertTrue(r.es_semana)
        self.assertEqual(r.anterior(), t.Rango(date(2026, 11, 9), date(2026, 11, 15)))
        self.assertEqual(r.siguiente().desde, date(2026, 11, 23))

    def test_rango_libre_e_invertido(self):
        r = t.rango_de({'desde': '2026-11-20', 'hasta': '2026-11-10'})
        self.assertEqual((r.desde, r.hasta, r.dias), (date(2026, 11, 10), date(2026, 11, 20), 11))
        self.assertFalse(r.es_semana)
        self.assertEqual(r.anterior(), t.Rango(date(2026, 10, 30), date(2026, 11, 9)))

    def test_por_defecto_la_semana_actual_y_fecha_invalida(self):
        hoy = timezone.localdate()
        self.assertEqual(t.rango_de({}).desde, hoy - timedelta(days=hoy.weekday()))
        self.assertEqual(t.rango_de({'semana': 'xx'}).desde, hoy - timedelta(days=hoy.weekday()))
        self.assertEqual(t.semana_anterior_completa(date(2026, 11, 19)).desde, date(2026, 11, 9))

    def test_limites_del_dia(self):
        s_dentro = _sesion(dia=SEMANA.hasta)
        s_fuera = _sesion(dia=SEMANA.hasta + timedelta(days=1))
        ids = set(t.conversaciones(SEMANA).values_list('pk', flat=True))
        self.assertIn(s_dentro.pk, ids)
        self.assertNotIn(s_fuera.pk, ids)

    def test_percentil_tasa_variacion(self):
        self.assertEqual(t.percentil([100, 200, 300, 400, 500, 600, 700, 800, 900, 1000], 50), 500)
        self.assertEqual(t.percentil([100, 200, 300, 400, 500, 600, 700, 800, 900, 1000], 95), 1000)
        self.assertEqual(t.percentil([5], 95), 5)
        self.assertIsNone(t.percentil([], 50))
        self.assertEqual(t.tasa(1, 3), 33.3)
        self.assertIsNone(t.tasa(1, 0))
        self.assertEqual(t.variacion(15, 10), 50.0)
        self.assertIsNone(t.variacion(3, 0))


class EnmascaradoTests(TestCase):

    def test_correo_telefono_y_nombres(self):
        texto = ('Soy Pedro Pérez, mi correo es pedro.perez@correo.com y mi cel 300 123 4567. '
                 'Ana Gómez también reclama')
        limpio = t.enmascarar(texto, ['Ana Gómez'])
        for dato in ('Pedro', 'Pérez', 'pedro.perez@correo.com', '300 123 4567', 'Ana', 'Gómez'):
            self.assertNotIn(dato, limpio)
        self.assertIn('[CORREO]', limpio)
        self.assertIn('[TELEFONO]', limpio)
        self.assertIn('[NOMBRE]', limpio)

    def test_me_llamo_y_numeros_cortos(self):
        limpio = t.enmascarar('me llamo Laura y quiero 3 metros, +57 3001234567')
        self.assertNotIn('Laura', limpio)
        self.assertNotIn('3001234567', limpio)
        self.assertIn('3 metros', limpio)

    def test_maximo_140(self):
        limpio = t.enmascarar('a' * 400)
        self.assertEqual(len(limpio), 140)
        self.assertTrue(limpio.endswith('…'))


# ---------------------------------------------------------------------------
# Métricas
# ---------------------------------------------------------------------------
class EmbudoTests(TestCase):

    def test_embudo_y_tasas(self):
        _sesion()  # solo saludó
        _sesion(estado={'idea': {'texto': 'pintar'}})  # con idea
        _sesion(estado={'idea': {'texto': 'piso'}, 'en_contacto': True}, paso='contacto_nombre')  # con datos
        con_solicitud = _sesion(estado={'finalizada': True}, paso='solicitud_registrada', resultado='solicitud')
        inquiry = ProjectInquiry.objects.create(session=con_solicitud, cliente_nombre='Ana')
        Appointment.objects.create(proyecto_inquiry=inquiry, titulo='Visita', estado=Appointment.Estado.CONFIRMADA,
                                   fecha_hora=timezone.now() + timedelta(days=3))
        otra = _sesion(estado={'finalizada': True}, resultado='solicitud')
        ProjectInquiry.objects.create(session=otra, cliente_nombre='Luis')  # visita sin confirmar
        _sesion(resultado='contacto', estado={'datos': {'nombre': 'Rosa Díaz'}})  # 6C
        ChatSession.objects.create()  # sin mensajes: no cuenta
        e = t.embudo(SEMANA)
        self.assertEqual((e['conversaciones'], e['con_idea'], e['con_datos'], e['solicitudes'], e['visitas'],
                          e['contactos_directos']), (6, 4, 3, 2, 1, 1))
        self.assertEqual(e['tasa_solicitud'], 33.3)    # 2 / 6
        self.assertEqual(e['tasa_visita'], 50.0)       # 1 / 2
        self.assertEqual(e['tasa_contacto'], 16.7)     # 1 / 6
        self.assertEqual(e['filas'][2]['sobre_anterior'], 75.0)  # con datos / con idea = 3 / 4

    def test_abandono_por_paso(self):
        for _ in range(3):
            _sesion(paso='contacto_celular')
        _sesion(paso='arbol_categoria')
        ProjectInquiry.objects.create(session=_sesion(paso='contacto_celular'), cliente_nombre='X')  # no abandona
        ab = t.abandono_por_paso(list(t.conversaciones(SEMANA)))
        self.assertEqual(ab['total'], 4)
        self.assertEqual(ab['tasa'], 80.0)
        self.assertEqual((ab['filas'][0]['paso'], ab['filas'][0]['n'], ab['filas'][0]['porcentaje']),
                         ('contacto_celular', 3, 75.0))


class RespuestasTests(TestCase):

    def setUp(self):
        self.s = _sesion()
        for ms in (100, 200, 300, 400):
            _respuesta(self.s, duracion_ms=ms, origen='reglas')
        for ms in (1000, 9000):
            _respuesta(self.s, duracion_ms=ms, origen='llm_nube', modelo_nube='m', tokens_entrada=1000,
                       tokens_salida=50, tokens_cache=600, tokens_contados=450)
        _respuesta(self.s, duracion_ms=50, origen='respaldo')
        _respuesta(self.s, duracion_ms=70, origen='reglas', motivo_descarte='precio')
        _respuesta(self.s, duracion_ms=80, origen='respaldo', motivo_descarte='excepcion')
        _respuesta(self.s, duracion_ms=None, origen='reglas', dia=ANTERIOR.desde)  # otra semana

    def test_tiempos_por_origen(self):
        ti = t.tiempos(SEMANA)
        self.assertEqual(ti['n'], 9)
        self.assertEqual((ti['p50'], ti['p95']), (200, 9000))
        reglas = next(f for f in ti['por_origen'] if f['origen'] == 'reglas')
        self.assertEqual((reglas['n'], reglas['p50'], reglas['p95']), (5, 200, 400))

    def test_origenes_descartes_y_tokens(self):
        og = t.origenes(SEMANA)
        self.assertEqual((og['total'], og['modelo'], og['reglas'], og['respaldo'], og['excepciones']), (9, 2, 5, 2, 1))
        self.assertEqual(og['pct_respaldo'], 22.2)
        self.assertEqual((og['descartes'], og['pct_descartes']), (1, 11.1))  # la excepción no es descarte
        self.assertEqual(og['motivos_descarte'], [{'motivo_descarte': 'precio', 'n': 1}])
        self.assertEqual(og['tokens']['contados'], 900)
        self.assertTrue(og['hay_nube'])

    def test_datos_rechazados(self):
        for rechazado in (True, False, False, False, True):
            _mensaje(self.s, 'user', 'x', _momento(LUNES), campo_dato='celular', dato_rechazado=rechazado)
        fila = t.datos_rechazados(SEMANA)[0]
        self.assertEqual((fila['campo'], fila['n'], fila['rechazados'], fila['porcentaje']), ('celular', 5, 2, 40.0))

    def test_dato_del_turno(self):
        s = ChatSession(ultimo_paso='contacto_celular', intake_state={'reintentos_campo_actual': 1})
        self.assertEqual(t.dato_del_turno('contacto_celular', 0, s, '12'), ('celular', True))
        self.assertEqual(t.dato_del_turno('contacto_celular', 1, s, '12'), ('celular', False))
        s2 = ChatSession(ultimo_paso='contacto_email', intake_state={'datos': {'celular': '+573001234567'}})
        self.assertEqual(t.dato_del_turno('contacto_celular', 0, s2, '3001234567'), ('celular', False))
        s3 = ChatSession(ultimo_paso='contacto_plazo', intake_state={'datos': {'direccion': None}})
        self.assertEqual(t.dato_del_turno('contacto_direccion', 1, s3, 'x'), ('direccion', True))
        self.assertEqual(t.dato_del_turno('arbol_categoria', 0, s, 'x'), ('', False))
        self.assertEqual(t.dato_del_turno('contacto_celular', 0, s, '__volver__'), ('', False))


class GestionTests(TestCase):

    def test_tiempos_de_revision_y_envio(self):
        horas = [(2, 24), (4, None), (None, None)]
        for revision, envio in horas:
            s = ProjectInquiry.objects.create(cliente_nombre='A')
            creada = _momento(LUNES + timedelta(days=1), 8)
            ProjectInquiry.objects.filter(pk=s.pk).update(fecha_creacion=creada)
            EventoSolicitud.objects.create(solicitud=s, tipo='solicitud_creada', fecha=creada)
            if revision:
                EventoSolicitud.objects.create(solicitud=s, tipo='revisada', fecha=creada + timedelta(hours=revision))
            if envio:
                EventoSolicitud.objects.create(solicitud=s, tipo='cotizacion_enviada',
                                               fecha=creada + timedelta(hours=envio))
        g = t.gestion(SEMANA)
        self.assertEqual((g['solicitudes'], g['revisadas'], g['sin_revisar']), (3, 2, 1))
        self.assertEqual(g['horas_revision_mediana'], 3.0)
        self.assertEqual((g['con_cotizacion'], g['horas_envio_mediana'], g['sin_cotizacion']), (1, 24.0, 2))


class QuejasMetricasTests(TestCase):

    def test_quejas_sobre_mensajes_no_alertas(self):
        sesiones = [_sesion() for _ in range(4)]
        _mensaje(sesiones[0], 'user', 'muy caro', _momento(LUNES), es_queja=True, tipo_queja='precio',
                 nivel_queja='bajo')
        _mensaje(sesiones[1], 'user', 'no me entiendes', _momento(LUNES), es_queja=True, tipo_queja='no_entiende',
                 nivel_queja='bajo')
        _mensaje(sesiones[2], 'user', 'tengo un reclamo', _momento(LUNES), es_queja=True,
                 tipo_queja='reclamo_empresa', nivel_queja='alto')
        alertas.asegurar_alerta(sesiones[2], 'reclamo_empresa', 'alto')
        antes = _sesion(dia=ANTERIOR.desde)
        _mensaje(antes, 'user', 'caro', _momento(ANTERIOR.desde), es_queja=True, tipo_queja='precio',
                 nivel_queja='bajo')
        self.assertEqual(AlertaConversacion.objects.count(), 1)
        qj = t.quejas(SEMANA)
        self.assertEqual(qj['total'], 3)              # 3 mensajes, aunque haya 1 alerta
        self.assertEqual(qj['por_100'], 75.0)         # 3 * 100 / 4 conversaciones
        self.assertEqual((qj['anterior'], qj['variacion']), (1, 200.0))
        self.assertEqual(qj['por_nivel'], {'bajo': 2, 'medio': 0, 'alto': 1})
        precio = next(f for f in qj['por_tipo'] if f['tipo'] == 'precio')
        self.assertEqual((precio['n'], precio['anterior'], precio['variacion'], precio['porcentaje']),
                         (1, 1, 0.0, 33.3))
        self.assertEqual([p['n'] for p in precio['serie']][-2:], [1, 1])

    def test_ultimas_quejas_nivel_estado_y_filtros(self):
        s = _sesion()
        s.intake_state = {'datos': {'nombre': 'Marta Ruiz'}}
        s.save(update_fields=['intake_state'])
        _mensaje(s, 'user', 'Marta Ruiz aquí, me cobraron de más, llamen al 3109876543', _momento(LUNES, 9),
                 es_queja=True, tipo_queja='reclamo_empresa', nivel_queja='alto')
        _mensaje(s, 'user', 'muy lento', _momento(LUNES, 10), es_queja=True, tipo_queja='lento', nivel_queja='bajo')
        alerta, _ = alertas.asegurar_alerta(s, 'reclamo_empresa', 'alto')
        alertas.cambiar_estado(alerta, 'en_revision', None)
        filas = t.ultimas_quejas(SEMANA)
        self.assertEqual([f['tipo'] for f in filas], ['lento', 'reclamo_empresa'])
        self.assertEqual((filas[0]['nivel'], filas[0]['estado']), ('bajo', 'Sin alerta'))
        self.assertEqual((filas[1]['nivel'], filas[1]['estado'], filas[1]['alerta_id']), ('alto', 'En revisión', alerta.pk))
        self.assertNotIn('Marta', filas[1]['extracto'])
        self.assertNotIn('3109876543', filas[1]['extracto'])
        self.assertEqual(len(t.ultimas_quejas(SEMANA, nivel='alto')), 1)
        self.assertEqual(len(t.ultimas_quejas(SEMANA, tipo='lento')), 1)
        for i in range(20):
            _mensaje(s, 'user', f'caro {i}', _momento(LUNES, 11), es_queja=True, tipo_queja='precio',
                     nivel_queja='bajo')
        self.assertEqual(len(t.ultimas_quejas(SEMANA)), 15)


class DistribucionTests(TestCase):

    def test_perfil_y_prioridad(self):
        for perfil, prioridad in (('empresa_privada', 'alta'), ('propietario_vivienda', 'normal'),
                                  ('propietario_vivienda', 'normal'), ('por_definir', 'normal')):
            p = ProjectInquiry.objects.create(cliente_nombre='A', perfil_cliente=perfil,
                                              prioridad_estrategica=prioridad)
            ProjectInquiry.objects.filter(pk=p.pk).update(fecha_creacion=_momento(LUNES))
        d = t.distribucion(SEMANA)
        perfiles = {f['valor']: (f['n'], f['porcentaje']) for f in d['perfiles']}
        self.assertEqual(perfiles['propietario_vivienda'], (2, 50.0))
        prioridades = {f['valor']: f['n'] for f in d['prioridades']}
        self.assertEqual(prioridades['alta'], 1)


# ---------------------------------------------------------------------------
# Sugerencias
# ---------------------------------------------------------------------------
class SugerenciasTests(TestCase):

    def reglas(self, **umbrales):
        with self.settings(TABLERO_UMBRALES=umbrales):
            return {s['regla']: s for s in sg.calcular(SEMANA)}

    def test_sin_datos_no_hay_sugerencias(self):
        self.assertEqual(self.reglas(), {})

    def test_s1_abandono_concentrado(self):
        for _ in range(4):
            _sesion(paso='contacto_celular')
        self.assertNotIn('S1', self.reglas())  # 4 < 5 conversaciones en el paso
        _sesion(paso='contacto_celular')
        for _ in range(5):
            _sesion(paso='arbol_categoria')
        _sesion(paso='inicio')
        s = self.reglas()['S1']   # 5 de 11 = 45,5 %
        self.assertEqual(s['evidencia']['abandonos_paso'], 5)
        self.assertEqual(len(s['evidencia']['ejemplos']), 3)
        self.assertEqual(s['prioridad'], 'media')
        self.assertNotIn('S1', self.reglas(S1_pct_abandonos=50))

    def test_s2_preguntas_en_respaldo(self):
        for i in range(3):
            s = _sesion(textos=['¿Hacen domos?'])
            _respuesta(s, origen='respaldo' if i < 2 else 'reglas', motivo_descarte='' if i < 2 else 'precio')
        _respuesta(_sesion(textos=['otra cosa']), origen='respaldo')
        s2 = self.reglas()['S2']
        self.assertEqual(s2['evidencia']['preguntas'][0]['veces'], 3)
        self.assertNotIn('S2', self.reglas(S2_min_repeticiones=4))

    def test_s3_trabajos_especiales(self):
        especial = {'servicios_acumulados': [{'nombre': 'Instalar domo', 'personalizado': True}]}
        for _ in range(2):
            _sesion(estado=especial)
        self.assertNotIn('S3', self.reglas())
        _sesion(estado={'arbol_resultado': {'nombre': 'instalar domo', 'personalizado': True}})
        self.assertEqual(self.reglas()['S3']['evidencia']['trabajos'][0]['veces'], 3)

    def _quejas(self, tipo, n, dia=LUNES):
        s = _sesion(dia=dia)
        for i in range(n):
            _mensaje(s, 'user', f'q{i}', _momento(dia), es_queja=True, tipo_queja=tipo, nivel_queja='bajo')

    def test_s4_tipo_dominante_o_en_subida(self):
        self._quejas('precio', 1)
        self._quejas('lento', 3)
        self.assertNotIn('S4', self.reglas())  # 4 quejas en total: menos de 5
        self._quejas('lento', 1)
        s4 = self.reglas()['S4']  # lento 4 de 5 = 80 %
        self.assertEqual(s4['evidencia']['tipos'][0]['tipo'], 'lento')
        self.assertNotIn('S4', self.reglas(S4_pct_del_total=90, S4_pct_subida=1000))

    def test_s4_subida_frente_a_la_semana_anterior(self):
        self._quejas('precio', 4, dia=ANTERIOR.desde)
        self._quejas('precio', 6)
        for tipo in ('lento', 'opciones', 'repite', 'no_entiende', 'otro'):
            self._quejas(tipo, 5)
        # precio: 6 de 31 (19,4 %) pero +50 % frente a 4.
        s4 = self.reglas(S4_pct_del_total=25)['S4']
        self.assertEqual([x['tipo'] for x in s4['evidencia']['tipos']], ['precio'])
        self.assertEqual(s4['evidencia']['tipos'][0]['variacion'], 50.0)

    def test_s5_lento_o_respaldo(self):
        s = _sesion()
        for _ in range(10):
            _respuesta(s, duracion_ms=500, origen='reglas')
        self.assertNotIn('S5', self.reglas())
        _respuesta(s, duracion_ms=9000, origen='reglas')
        self.assertIn('S5', self.reglas())   # p95 = 9000 > 8000
        self.assertNotIn('S5', self.reglas(S5_p95_ms=10000))
        for _ in range(3):
            _respuesta(s, duracion_ms=100, origen='respaldo')
        self.assertIn('S5', self.reglas(S5_p95_ms=10000))  # 3 de 14 = 21,4 % > 15 %

    def test_s6_dato_rechazado(self):
        s = _sesion()
        for rechazado in (True, False, False, False, False):
            _mensaje(s, 'user', 'x', _momento(LUNES), campo_dato='email', dato_rechazado=rechazado)
        self.assertIn('S6', self.reglas())  # 1 de 5 = 20 %
        self.assertNotIn('S6', self.reglas(S6_pct_rechazo=21))
        self.assertNotIn('S6', self.reglas(S6_min_intentos=6))

    def test_s7_descartes(self):
        s = _sesion()
        for i in range(10):
            _respuesta(s, origen='llm_nube', motivo_descarte='precio' if i == 0 else '')
        self.assertNotIn('S7', self.reglas())  # 10 % no es mayor que 10 %
        _respuesta(s, origen='reglas', motivo_descarte='promesa')
        self.assertIn('S7', self.reglas())     # 2 de 11 = 18,2 %

    def test_s8_piden_persona(self):
        sesiones = [_sesion() for _ in range(8)]
        alertas.asegurar_alerta(sesiones[0], 'pidio_persona', 'medio')
        _mensaje(sesiones[1], 'user', 'un humano', _momento(LUNES), es_queja=True, tipo_queja='quiere_persona',
                 nivel_queja='medio')
        self.assertNotIn('S8', self.reglas())  # 2 de 8 = 25 %, no mayor
        sesiones[2].intake_state = {'capa': {'pidio_persona': True}}
        sesiones[2].save(update_fields=['intake_state'])
        self.assertEqual(self.reglas()['S8']['evidencia']['pidieron_persona'], 3)

    def test_idempotente_por_semana_y_regla(self):
        for _ in range(5):
            _sesion(paso='contacto_celular')
        primera = sg.generar(SEMANA)
        segunda = sg.generar(SEMANA)
        self.assertEqual([s.pk for s in primera], [s.pk for s in segunda])
        self.assertEqual(SugerenciaSemanal.objects.filter(semana=LUNES, regla='S1').count(), 1)
        user = _usuario(ASESOR_GROUP)
        sg.marcar(primera[0], 'aplicada', user, 'Se cambió la pregunta')
        _sesion(paso='contacto_celular')
        sg.generar(SEMANA)
        s = SugerenciaSemanal.objects.get(semana=LUNES, regla='S1')
        self.assertEqual((s.estado, s.nota, s.usuario), ('aplicada', 'Se cambió la pregunta', user))
        self.assertEqual(s.evidencia['abandonos_paso'], 5, 'una sugerencia ya atendida no se toca')

    def test_rango_libre_no_se_guarda(self):
        for _ in range(5):
            _sesion(paso='contacto_celular')
        libre = t.Rango(LUNES, LUNES + timedelta(days=3))
        self.assertEqual([s['regla'] for s in sg.generar(libre)], ['S1'])
        self.assertFalse(SugerenciaSemanal.objects.exists())


# ---------------------------------------------------------------------------
# Pantallas, permisos, CSV, informe e IA
# ---------------------------------------------------------------------------
@override_settings(**SIN_NUBE)
class PantallaTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = _usuario(ADMIN_GROUP)
        cls.asesor = _usuario(ASESOR_GROUP)
        cls.experto = _usuario(EXPERTO_GROUP)
        s = _sesion(estado={'datos': {'nombre': 'Carlos Mejía'}})
        _mensaje(s, 'user', 'Carlos Mejía, el maestro que mandaron dejó sucio, escribo a carlos@x.com',
                 _momento(LUNES, 9), es_queja=True, tipo_queja='reclamo_empresa', nivel_queja='alto')
        for _ in range(5):
            _sesion(paso='contacto_celular')
        cls.sesion = s

    def test_permisos(self):
        nombres = ('tablero', 'tablero_informe', 'tablero_quejas_csv', 'tablero_sugerencia', 'tablero_resumen_ia')
        for nombre in nombres:
            self.assertEqual(PERMISOS[nombre], ADMIN_Y_ASESOR)
        sugerencia = SugerenciaSemanal.objects.create(semana=LUNES, regla='S9', texto='x')
        urls = [('get', reverse('admin_panel:tablero')), ('get', reverse('admin_panel:tablero_informe')),
                ('get', reverse('admin_panel:tablero_quejas_csv')),
                ('post', reverse('admin_panel:tablero_sugerencia', args=[sugerencia.pk])),
                ('post', reverse('admin_panel:tablero_resumen_ia'))]
        for metodo, url in urls:
            with self.subTest(url=url):
                self.client.force_login(self.experto)
                self.assertEqual(getattr(self.client, metodo)(url, {'estado': 'aplicada'}).status_code, 403)
                for user in (self.admin, self.asesor):
                    self.client.force_login(user)
                    self.assertIn(getattr(self.client, metodo)(url).status_code, (200, 302))
                self.client.logout()
                self.assertEqual(getattr(self.client, metodo)(url).status_code, 302)
        sugerencia.refresh_from_db()
        self.assertEqual((sugerencia.estado, sugerencia.usuario), ('nueva', None), 'el experto no pudo cambiarla')

    def test_tablero_muestra_metricas_quejas_y_sugerencias(self):
        self.client.force_login(self.asesor)
        r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2026-11-18'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['rango'], SEMANA)
        self.assertContains(r, 'data-metrica="conversaciones">6<')
        self.assertContains(r, 'Reclamo a la empresa')
        self.assertNotContains(r, 'Carlos')
        self.assertNotContains(r, 'carlos@x.com')
        self.assertContains(r, 'data-sugerencia="S1"')
        self.assertTrue(SugerenciaSemanal.objects.filter(semana=LUNES, regla='S1').exists())
        self.assertContains(r, '?semana=2026-11-09')  # semana anterior

    def test_filtro_de_quejas_y_rango_libre(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2026-11-18', 'nivel': 'bajo'})
        self.assertEqual(r.context['ultimas_quejas'], [])
        r = self.client.get(reverse('admin_panel:tablero'), {'desde': '2026-11-16', 'hasta': '2026-11-17'})
        self.assertFalse(r.context['rango'].es_semana)

    def test_csv_enmascarado(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:tablero_quejas_csv'), {'semana': '2026-11-18'})
        self.assertEqual(r.status_code, 200)
        contenido = r.content.decode('utf-8-sig')
        lineas = contenido.strip().splitlines()
        self.assertEqual(lineas[0], 'fecha,tipo,nivel,extracto,estado_alerta,conversacion')
        self.assertEqual(len(lineas), 2)
        self.assertIn('Reclamo a la empresa', lineas[1])
        self.assertNotIn('Carlos', contenido)
        self.assertNotIn('carlos@x.com', contenido)
        self.assertIn(f'/admin-p8/conversaciones/{self.sesion.pk}/', contenido)

    def test_marcar_sugerencia(self):
        s = SugerenciaSemanal.objects.create(semana=LUNES, regla='S2', texto='x')
        self.client.force_login(self.asesor)
        r = self.client.post(reverse('admin_panel:tablero_sugerencia', args=[s.pk]),
                             {'estado': 'descartada', 'nota': 'No aplica'})
        self.assertEqual(r.status_code, 302)
        s.refresh_from_db()
        self.assertEqual((s.estado, s.nota, s.usuario), ('descartada', 'No aplica', self.asesor))
        self.assertIsNotNone(s.atendida_en)
        self.client.post(reverse('admin_panel:tablero_sugerencia', args=[s.pk]), {'estado': 'inventado'})
        s.refresh_from_db()
        self.assertEqual(s.estado, 'descartada')

    def test_informe_imprimible(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:tablero_informe'), {'semana': '2026-11-18'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '@media print')
        self.assertContains(r, 'data-comparacion="Conversaciones"')
        self.assertNotContains(r, 'data-boton="resumen-ia"')  # IA apagada
        # Sin periodo: la última semana completa.
        r = self.client.get(reverse('admin_panel:tablero_informe'))
        self.assertEqual(r.context['rango'], t.semana_anterior_completa())

    def test_resumen_ia_solo_si_esta_encendido_y_hay_nube(self):
        self.client.force_login(self.admin)
        url = reverse('admin_panel:tablero_resumen_ia')
        with patch.object(llm_cliente, 'completar') as completar:
            self.client.post(url, {'semana': '2026-11-18'})
            completar.assert_not_called()
        with self.settings(INFORME_RESUMEN_IA=True), \
                patch.object(llm_cliente, 'proveedor', return_value=llm_cliente.PROVEEDOR_NUBE), \
                patch.object(llm_cliente, 'nube_configurada', return_value=True), \
                patch.object(llm_cliente, 'completar',
                             return_value=llm_cliente.Respuesta('La semana tuvo 6 conversaciones.', 'llm_nube', 10)
                             ) as completar:
            r = self.client.get(reverse('admin_panel:tablero_informe'), {'semana': '2026-11-18'})
            self.assertContains(r, 'data-boton="resumen-ia"')
            r = self.client.post(url, {'semana': '2026-11-18'})
            self.assertEqual(r.status_code, 302)
            enviado = completar.call_args.kwargs['mensaje_nube']
            self.assertNotIn('Carlos', enviado)
            self.assertNotIn('carlos@x.com', enviado)
            self.assertNotIn('maestro', enviado)
            self.assertEqual(json.loads(enviado)['embudo']['conversaciones'], 6)
            r = self.client.get(reverse('admin_panel:tablero_informe'), {'semana': '2026-11-18'})
            self.assertContains(r, 'La semana tuvo 6 conversaciones.')

    def test_menu(self):
        self.client.force_login(self.asesor)
        r = self.client.get(reverse('admin_panel:dashboard'))
        self.assertIn('tablero', [i['key'] for i in r.context['nav_items']])
        self.client.force_login(self.experto)
        r = self.client.get(reverse('admin_panel:dashboard'))
        self.assertNotIn('tablero', [i['key'] for i in r.context['nav_items']])

    def test_comando_generar_informe_semanal(self):
        salida = StringIO()
        call_command('generar_informe_semanal', '--semana', '2026-11-18', stdout=salida)
        self.assertIn('Informe del 16/11/2026 al 22/11/2026', salida.getvalue())
        self.assertIn('[S1]', salida.getvalue())
        call_command('generar_informe_semanal', '--semana', '2026-11-18', stdout=StringIO())
        self.assertEqual(SugerenciaSemanal.objects.filter(semana=LUNES, regla='S1').count(), 1)


# ---------------------------------------------------------------------------
# Turno del chat que falla con una excepción (sin error 500)
# ---------------------------------------------------------------------------
@override_settings(**SIN_NUBE)
class ExcepcionTurnoTests(TestCase):

    def test_responde_con_respaldo_y_guarda_ambos_mensajes(self):
        r = self.client.post('/chatbot/api/mensaje/', data=json.dumps({'message': 'hola'}),
                             content_type='application/json')
        session_id = r.json()['session_id']
        with patch('apps.chatbot.views.router.handle_message', side_effect=RuntimeError('falla')):
            r = self.client.post('/chatbot/api/mensaje/',
                                 data=json.dumps({'message': 'quiero pintar', 'session_id': session_id}),
                                 content_type='application/json')
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual(datos['reply'], chat_views.RESPUESTA_EXCEPCION)
        self.assertEqual(datos['options'][0]['label'], 'Que una persona me contacte')
        sesion = ChatSession.objects.get(session_id=session_id)
        ultimos = list(sesion.messages.order_by('-timestamp', '-pk')[:2])
        self.assertEqual([m.role for m in ultimos], ['assistant', 'user'])
        self.assertEqual((ultimos[0].origen, ultimos[0].motivo_descarte), ('respaldo', 'excepcion'))
        self.assertEqual(ultimos[1].content, 'quiero pintar')
        # Cuenta en la métrica de respaldos (y no como descarte del validador).
        og = t.origenes(t.Rango.semana(timezone.localdate()))
        self.assertEqual((og['respaldo'], og['excepciones'], og['descartes']), (1, 1, 0))
        # La conversación sigue funcionando después.
        r = self.client.post('/chatbot/api/mensaje/',
                             data=json.dumps({'message': 'quiero pintar', 'session_id': session_id}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(r.json()['reply'], chat_views.RESPUESTA_EXCEPCION)
