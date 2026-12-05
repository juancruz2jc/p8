# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_tablero_diseno.py
# -----------------------------------------------------------------------------
# Pruebas del rediseño del tablero (dic-2026) con datos sintéticos: las
# agregaciones nuevas de apps/chatbot/tablero.py (serie diaria, matriz día x
# hora, variación frente al periodo anterior, origen y consumo de la nube),
# los chips de rango rápido, las tarjetas de sugerencias y que la pantalla y
# el informe pinten los gráficos con su estado vacío. Las fórmulas viejas
# siguen probadas en test_tablero.py (sin cambios).
# Correr: python manage.py test apps.chatbot.test_tablero_diseno
# =============================================================================
from datetime import date, timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP, ASESOR_GROUP
from apps.chatbot import tablero as t
from apps.chatbot import tablero_graficos as tg
from apps.chatbot.models import ChatSession, ConsumoNubeDia
from apps.chatbot.test_tablero import LUNES, SEMANA, _momento, _mensaje, _respuesta, _sesion
from apps.portal.models import ProjectInquiry


def _usuario(rol: str) -> User:
    u = User.objects.create_user(f'd_{rol.split()[0].lower()}', password='pass12345')
    u.groups.add(Group.objects.get(name=rol))
    return u


class SerieDiariaTests(TestCase):

    def test_cada_serie_suma_lo_mismo_que_su_tarjeta(self):
        martes, jueves = LUNES + timedelta(days=1), LUNES + timedelta(days=3)
        a = _sesion(dia=martes)
        b = _sesion(dia=martes, estado={'finalizada': True}, resultado='solicitud')
        ProjectInquiry.objects.create(session=b, cliente_nombre='Ana')
        c = _sesion(dia=jueves, estado={'capa': {'pidio_persona': True}})
        _mensaje(a, 'user', 'no me entiende', _momento(jueves, 9), es_queja=True, tipo_queja='no_entiende',
                 nivel_queja='bajo')
        _sesion(dia=LUNES - timedelta(days=1))  # fuera del rango
        serie = t.serie_diaria(SEMANA)
        self.assertEqual(len(serie['dias']), 7)
        self.assertEqual(serie['dias'][0], LUNES)
        self.assertEqual(serie['conversaciones'], [0, 2, 0, 1, 0, 0, 0])
        self.assertEqual(serie['solicitudes'], [0, 1, 0, 0, 0, 0, 0])
        self.assertEqual(serie['persona'], [0, 0, 0, 1, 0, 0, 0])
        self.assertEqual(serie['quejas'], [0, 0, 0, 1, 0, 0, 0])
        m = t.calcular(SEMANA)
        self.assertEqual(sum(serie['conversaciones']), m['embudo']['conversaciones'])
        self.assertEqual(sum(serie['solicitudes']), m['embudo']['solicitudes'])
        self.assertEqual(sum(serie['quejas']), m['quejas']['total'])
        self.assertEqual(sum(serie['persona']), m['persona']['n'])
        self.assertTrue(c.pk)

    def test_rango_sin_datos(self):
        serie = t.serie_diaria(t.Rango(date(2020, 1, 1), date(2020, 1, 3)))
        self.assertEqual(serie['conversaciones'], [0, 0, 0])


class MatrizDiaHoraTests(TestCase):

    def test_dia_de_la_semana_y_hora_local(self):
        s = _sesion(dia=LUNES + timedelta(days=2), mensajes=0)
        miercoles = LUNES + timedelta(days=2)
        _mensaje(s, 'user', 'hola', _momento(miercoles, 9, 5))
        _mensaje(s, 'user', 'otra', _momento(miercoles, 9, 40))
        _mensaje(s, 'user', 'noche', _momento(LUNES + timedelta(days=6), 21))
        _mensaje(s, 'assistant', 'no cuenta', _momento(miercoles, 9, 6))
        a = t.matriz_dia_hora(SEMANA)
        self.assertEqual(len(a['matriz']), 7)
        self.assertEqual(len(a['matriz'][0]), 24)
        self.assertEqual(a['matriz'][2][9], 2)
        self.assertEqual(a['matriz'][6][21], 1)
        self.assertEqual(a['total'], 3)
        self.assertEqual(a['pico'], {'dia': 'Mié', 'hora': 9, 'n': 2})

    def test_vacia(self):
        a = t.matriz_dia_hora(t.Rango(date(2020, 1, 6), date(2020, 1, 12)))
        self.assertEqual((a['total'], a['pico']), (0, None))


class VariacionTests(TestCase):

    def test_comparar(self):
        self.assertEqual(t.comparar(15, 10), {'valor': 15, 'anterior': 10, 'direccion': 'sube', 'tono': 'buena',
                                               'variacion': 50.0, 'diferencia': 5})
        self.assertEqual(t.comparar(15, 10, menor_es_mejor=True)['tono'], 'mala')
        self.assertEqual(t.comparar(5, 10, menor_es_mejor=True)['tono'], 'buena')
        self.assertEqual(t.comparar(5, 10, neutro=True)['tono'], 'neutra')
        igual = t.comparar(4, 4)
        self.assertEqual((igual['direccion'], igual['tono'], igual['variacion']), ('igual', 'neutra', 0.0))
        desde_cero = t.comparar(3, 0)
        self.assertEqual((desde_cero['variacion'], desde_cero['diferencia'], desde_cero['direccion']), (None, 3, 'sube'))
        self.assertIsNone(t.comparar(None, 3)['direccion'])

    def test_kpis_frente_al_periodo_anterior(self):
        for _ in range(3):
            _sesion(dia=LUNES + timedelta(days=1))
        _sesion(dia=LUNES - timedelta(days=3))  # semana anterior
        k = t.kpis(t.calcular(SEMANA), t.calcular(SEMANA.anterior()))
        self.assertEqual((k['conversaciones']['valor'], k['conversaciones']['anterior']), (3, 1))
        self.assertEqual(k['conversaciones']['variacion'], 200.0)
        self.assertEqual(k['conversaciones']['tono'], 'buena')
        self.assertEqual(k['abandonos']['tono'], 'mala')  # más abandonos es malo
        self.assertIsNone(k['p50']['direccion'])  # sin tiempos en ningún periodo


class OrigenYNubeTests(TestCase):

    def test_respuestas_por_origen_y_consumo(self):
        s = _sesion()
        _respuesta(s, origen='reglas', duracion_ms=100)
        _respuesta(s, origen='llm_nube', duracion_ms=2000)
        _respuesta(s, origen=None)
        self.assertEqual(t.respuestas_por_origen(SEMANA), {'reglas': 1, 'llm_nube': 1, '': 1})
        vacio = t.consumo_nube(SEMANA)
        self.assertEqual((vacio['dias_con_consumo'], vacio['pct_promedio']), (0, None))
        ConsumoNubeDia.objects.create(fecha=LUNES, modelo='m', llamadas=2, tokens_contados=1000)
        ConsumoNubeDia.objects.create(fecha=LUNES + timedelta(days=1), modelo='m', llamadas=1, tokens_contados=3000)
        with self.settings(LLM_NUBE_TPD_MAX=10000, LLM_NUBE_LIMITES_POR_MODELO=''):
            c = t.consumo_nube(SEMANA)
        self.assertEqual((c['dias_con_consumo'], c['promedio_dia'], c['pico_dia'], c['cupo_dia']), (2, 2000, 3000, 10000))
        self.assertEqual((c['pct_promedio'], c['pct_pico']), (20.0, 30.0))


class PresentacionTests(TestCase):

    def test_rangos_rapidos(self):
        hoy = date(2026, 11, 19)  # jueves
        chips = tg.rangos_rapidos(t.Rango.semana(hoy), hoy)
        self.assertEqual([c['etiqueta'] for c in chips], ['Hoy', '7 días', 'Semana', '30 días'])
        self.assertEqual(chips[2]['params'], 'semana=2026-11-16')
        self.assertEqual([c['activo'] for c in chips], [False, False, True, False])
        self.assertEqual(chips[0]['params'], 'desde=2026-11-19&hasta=2026-11-19')
        self.assertEqual(t.rango_de({'desde': '2026-10-21', 'hasta': '2026-11-19'}).dias, 30)

    def test_tarjetas_de_sugerencias(self):
        tarjetas = tg.tarjetas_sugerencias([
            {'regla': 'S1', 'evidencia': {'abandonos_paso': 5, 'porcentaje': 50.0, 'ejemplos': []}},
            {'regla': 'S2', 'evidencia': {'preguntas': [{'veces': 2}, {'veces': 3}], 'ejemplos': [{}]}},
            {'regla': 'S9', 'evidencia': {'ejemplos': [{}, {}]}}])
        self.assertEqual([x['casos'] for x in tarjetas], [5, 5, 2])
        self.assertEqual(tarjetas[0]['chips'][0], {'etiqueta': 'abandonos en ese paso', 'valor': 5})


@override_settings(LLM_PROVEEDOR='ninguno')
class PantallasTests(TestCase):

    def setUp(self):
        self.asesor = _usuario(ASESOR_GROUP)
        self.admin = _usuario(ADMIN_GROUP)

    def test_tablero_sin_datos_muestra_estados_vacios(self):
        self.client.force_login(self.asesor)
        r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2020-01-08'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Aún no hay datos en este periodo.')
        self.assertContains(r, 'data-metrica="conversaciones">0<')
        self.assertContains(r, 'Rango personalizado')
        for chip in ('Hoy', '7 días', 'Semana', '30 días'):
            self.assertContains(r, f'>{chip}</a>')

    def test_tablero_con_datos_pinta_los_graficos(self):
        s = _sesion(dia=LUNES + timedelta(days=1), estado={'finalizada': True}, resultado='solicitud')
        _respuesta(s, dia=LUNES + timedelta(days=1), origen='llm_local', duracion_ms=2400)
        _mensaje(s, 'user', 'quiero hablar con alguien', _momento(LUNES + timedelta(days=1), 11),
                 es_queja=True, tipo_queja='reclamo_empresa', nivel_queja='alto')
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2026-11-18'})
        html = r.content.decode()
        for marca in ('pd-embudo', 'pd-area-grafico', 'pd-mapa-calor', 'pd-apiladas', 'pd-donut-svg',
                      'pd-medidor', 'data-metrica="p50">2,4<'):
            self.assertIn(marca, html, marca)
        self.assertIn('tipo=reclamo_empresa#t-quejas', html)  # el donut filtra la lista
        self.assertIn('class="sr-only"><table><caption>Embudo de conversión', html)
        r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2026-11-18', 'tipo': 'reclamo_empresa'})
        self.assertEqual(len(r.context['ultimas_quejas']), 1)
        self.assertContains(r, 'aria-current="true"')

    def test_meta_del_medidor_configurable(self):
        s = _sesion(dia=LUNES + timedelta(days=1))
        _respuesta(s, dia=LUNES + timedelta(days=1), origen='reglas', duracion_ms=2400)
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2026-11-18'})
        self.assertEqual(r.context['meta_p50_s'], 3.0)
        self.assertIn('pd-segmento pd-ok', str(r.context['g']['medidor_p50']))
        with self.settings(TABLERO_META_P50_S=1):
            r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2026-11-18'})
        self.assertNotIn('pd-segmento pd-ok', str(r.context['g']['medidor_p50']))

    def test_informe_conserva_impresion_y_graficos(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:tablero_informe'), {'semana': '2026-11-18'})
        self.assertContains(r, '@media print')
        self.assertContains(r, 'data-comparacion="Conversaciones"')
        self.assertContains(r, 'panel_design.css')

    def test_tarjeta_de_queja_con_iniciales_y_sin_nombre(self):
        s = _sesion(dia=LUNES + timedelta(days=1), estado={'datos': {'nombre': 'Carlos Ruiz'}})
        _mensaje(s, 'user', 'Soy Carlos Ruiz y nadie me llamó', _momento(LUNES + timedelta(days=1), 12),
                 es_queja=True, tipo_queja='reclamo_empresa', nivel_queja='alto')
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:tablero'), {'semana': '2026-11-18'})
        self.assertContains(r, '>CR</span>')
        self.assertNotContains(r, 'Carlos')
        self.assertTrue(ChatSession.objects.exists())
