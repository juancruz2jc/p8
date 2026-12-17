# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: agenda, franjas de lunes, cruces y avisos.
# Correr: python manage.py test apps.agenda.tests
# (las marcadas pytest: python -m pytest apps/agenda/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
from datetime import datetime, timedelta

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.agenda.avisos import mensaje_aviso
from apps.agenda.disponibilidad import franjas_para_panel
from apps.agenda.models import Appointment
from apps.portal.models import ProjectInquiry


class AppointmentFlowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_ag', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.usuario = User.objects.create_user('usuario_ag', password='pass12345')
        self.usuario.groups.add(Group.objects.get(name='Administrador Principal'))

        self.ca = self.client_class()
        self.ca.login(username='admin_ag', password='pass12345')
        self.ct = self.client_class()
        self.ct.login(username='usuario_ag', password='pass12345')

        self.futura = Appointment.objects.create(
            titulo='Visita futura', fecha_hora=timezone.now() + timedelta(days=3),
            ubicacion='Popayán', cliente_nombre='Cliente A', creado_por=self.usuario,
        )
        self.pasada = Appointment.objects.create(
            titulo='Visita pasada', fecha_hora=timezone.now() - timedelta(days=3),
            ubicacion='Popayán', cliente_nombre='Cliente B', creado_por=self.usuario,
        )

    def test_listado_por_defecto_solo_muestra_futuras_programadas(self):
        r = self.ct.get('/admin-p8/agenda/')
        self.assertEqual(r.status_code, 200)
        content = r.content.decode('utf-8')
        self.assertIn('Visita futura', content)
        self.assertNotIn('Visita pasada', content)

    def test_ver_pasadas_muestra_la_pasada_no_la_futura(self):
        r = self.ct.get('/admin-p8/agenda/?ver=pasadas')
        content = r.content.decode('utf-8')
        self.assertIn('Visita pasada', content)
        self.assertNotIn('Visita futura', content)

    def test_puede_crear_editar_cancelar_sin_restriccion(self):
        # crear
        r = self.ct.post('/admin-p8/agenda/nueva/', {
            'titulo': 'Nueva visita', 'fecha_hora': '2026-12-01T10:00',
            'ubicacion': 'Cali', 'cliente_nombre': 'Cliente C', 'cliente_telefono': '', 'notas': '',
        })
        self.assertEqual(r.status_code, 302)
        cita = Appointment.objects.get(titulo='Nueva visita')
        self.assertEqual(cita.creado_por, self.usuario)
        # Addendum Paso 2: ya no queda "programada" de una — toda cita nace
        # 'propuesta', sin importar si ya tiene fecha, hasta que se confirme
        # explícitamente (ver AppointmentConfirmTests más abajo).
        self.assertEqual(cita.estado, Appointment.Estado.PROPUESTA)

        # editar una cita creada por OTRO usuario (sin ownership, mismo
        # criterio ya confirmado en Fase 2c para APU)
        r = self.ct.post(f'/admin-p8/agenda/{self.futura.pk}/editar/', {
            'titulo': 'Visita futura editada', 'fecha_hora': '2026-12-05T14:00',
            'ubicacion': 'Popayán', 'cliente_nombre': 'Cliente A', 'cliente_telefono': '', 'notas': '',
        })
        self.assertEqual(r.status_code, 302)
        self.futura.refresh_from_db()
        self.assertEqual(self.futura.titulo, 'Visita futura editada')

        # cancelar (soft)
        r = self.ct.post(f'/admin-p8/agenda/{self.futura.pk}/cancelar/')
        self.assertEqual(r.status_code, 302)
        self.futura.refresh_from_db()
        self.assertEqual(self.futura.estado, Appointment.Estado.CANCELADA)
        self.assertTrue(Appointment.objects.filter(pk=self.futura.pk).exists())  # no se borro

    def test_cancelada_desaparece_del_listado_principal_pero_no_de_bd(self):
        self.ct.post(f'/admin-p8/agenda/{self.futura.pk}/cancelar/')
        r = self.ct.get('/admin-p8/agenda/')
        self.assertNotIn('Visita futura', r.content.decode('utf-8'))

        r = self.ct.get('/admin-p8/agenda/?ver=pasadas')
        self.assertIn('Visita futura', r.content.decode('utf-8'))

        self.assertEqual(Appointment.objects.filter(pk=self.futura.pk).count(), 1)

    def test_admin_tambien_tiene_acceso_completo(self):
        r = self.ca.get('/admin-p8/agenda/nueva/')
        self.assertEqual(r.status_code, 200)
        r = self.ca.post(f'/admin-p8/agenda/{self.pasada.pk}/cancelar/')
        self.assertEqual(r.status_code, 302)
        self.pasada.refresh_from_db()
        self.assertEqual(self.pasada.estado, Appointment.Estado.CANCELADA)

    def test_google_event_id_reservado_sin_uso(self):
        self.assertIsNone(self.futura.google_event_id)
        campo = Appointment._meta.get_field('google_event_id')
        self.assertTrue(campo.blank)
        self.assertTrue(campo.null)

    def test_listado_por_defecto_incluye_propuesta_sin_fecha(self):
        # Addendum Paso 2: una cita recién creada por el chatbot no tiene
        # fecha_hora todavía — debe seguir apareciendo en "próximas" (es
        # justo la que más urge que el admin revise), no desaparecer.
        Appointment.objects.create(
            titulo='Cita del chatbot sin fecha', ubicacion='Por definir',
            cliente_nombre='Cliente Bot',
        )
        r = self.ct.get('/admin-p8/agenda/')
        content = r.content.decode('utf-8')
        self.assertIn('Cita del chatbot sin fecha', content)
        self.assertIn('Por definir', content)  # placeholder de fecha, no la ubicación homónima


@override_settings(NOTIFICACIONES_ADMIN_EMAIL='equipo@p8.test')
class AppointmentConfirmTests(TestCase):
    """Addendum Paso 2 (vínculo Agenda <-> Solicitudes): la acción explícita
    'Confirmar cita' — separada de solo guardar fecha_hora — y sus dos
    correos (equipo siempre, cliente si hay `cliente_email`)."""

    def setUp(self):
        self.usuario = User.objects.create_user('usuario_ag2', password='pass12345')
        self.usuario.groups.add(Group.objects.get(name='Administrador Principal'))
        self.ct = self.client_class()
        self.ct.login(username='usuario_ag2', password='pass12345')

        self.inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Ana Torres', cliente_email='ana@correo.com',
            cliente_telefono='3001234567', descripcion='Remodelación de baño',
        )
        # Simula lo que hace ChatMessageView tras crear la ProjectInquiry
        # (ver apps/chatbot/views.py::_crear_cita_y_notificar): sin fecha,
        # estado por defecto (propuesta), datos del cliente pre-llenados.
        self.cita_bot = Appointment.objects.create(
            proyecto_inquiry=self.inquiry,
            titulo='Visita técnica — Remodelación de baño',
            ubicacion='Popayán', cliente_nombre='Ana Torres',
            cliente_telefono='3001234567', cliente_email='ana@correo.com',
        )
        self.cita_manual = Appointment.objects.create(
            titulo='Visita manual', ubicacion='Cali',
            cliente_nombre='Carlos Ruiz', creado_por=self.usuario,
            fecha_hora=timezone.now() + timedelta(days=2),
        )

    def test_no_se_puede_confirmar_sin_fecha_hora(self):
        r = self.ct.post(f'/admin-p8/agenda/{self.cita_bot.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        self.cita_bot.refresh_from_db()
        self.assertEqual(self.cita_bot.estado, Appointment.Estado.PROPUESTA)
        self.assertEqual(len(mail.outbox), 0)

    def test_confirmar_cambia_estado_avisa_al_equipo_y_ofrece_avisar_al_cliente(self):
        self.cita_bot.fecha_hora = timezone.now() + timedelta(days=5)
        self.cita_bot.save(update_fields=['fecha_hora'])

        r = self.ct.post(f'/admin-p8/agenda/{self.cita_bot.pk}/confirmar/')
        self.assertRedirects(r, f'/admin-p8/agenda/{self.cita_bot.pk}/editar/?aviso=confirmada',
                             fetch_redirect_response=False)
        self.cita_bot.refresh_from_db()
        self.assertEqual(self.cita_bot.estado, Appointment.Estado.CONFIRMADA)
        # N57B: el aviso interno y, al confirmar, la fecha y hora al cliente.
        self.assertEqual([m.to for m in mail.outbox], [['equipo@p8.test'], ['ana@correo.com']])
        self.assertIn('Confirmamos tu visita técnica', mail.outbox[1].subject)
        self.inquiry.refresh_from_db()
        self.assertEqual(self.inquiry.estado, 'contactado')

    def test_confirmar_cita_sin_proyecto_inquiry_funciona_igual(self):
        # Cita manual, sin ProjectInquiry de origen y sin cliente_email ->
        # el flujo de confirmación no depende de que exista la solicitud.
        r = self.ct.post(f'/admin-p8/agenda/{self.cita_manual.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        self.cita_manual.refresh_from_db()
        self.assertEqual(self.cita_manual.estado, Appointment.Estado.CONFIRMADA)

        # Sin cliente_email -> solo se envía el correo al equipo, no falla.
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['equipo@p8.test'])

    def test_no_se_puede_confirmar_cita_cancelada(self):
        self.cita_manual.estado = Appointment.Estado.CANCELADA
        self.cita_manual.save(update_fields=['estado'])

        r = self.ct.post(f'/admin-p8/agenda/{self.cita_manual.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        self.cita_manual.refresh_from_db()
        self.assertEqual(self.cita_manual.estado, Appointment.Estado.CANCELADA)
        self.assertEqual(len(mail.outbox), 0)

    def test_preferencia_de_horario_se_ve_destacada_en_la_edicion(self):
        # Addendum (preferencias de horario), validación 3: el admin debe
        # verla clara y destacada AL MOMENTO de asignar fecha/confirmar —
        # en la misma página de edición, no en otro lado.
        self.cita_bot.preferencia_horario_cliente = 'Lunes en la mañana o martes a las 3pm'
        self.cita_bot.save(update_fields=['preferencia_horario_cliente'])

        r = self.ct.get(f'/admin-p8/agenda/{self.cita_bot.pk}/editar/')
        self.assertEqual(r.status_code, 200)
        content = r.content.decode('utf-8')
        self.assertIn('El cliente prefiere', content)
        self.assertIn('Lunes en la mañana o martes a las 3pm', content)

    def test_sin_preferencia_de_horario_no_muestra_el_bloque_destacado(self):
        # Cita manual (sin ProjectInquiry de origen): el campo queda vacío
        # y el bloque destacado simplemente no aparece — no rompe nada.
        r = self.ct.get(f'/admin-p8/agenda/{self.cita_manual.pk}/editar/')
        self.assertEqual(r.status_code, 200)
        content = r.content.decode('utf-8')
        self.assertNotIn('El cliente prefiere', content)


class DisponibilidadTests(TestCase):
    """Reglas de apps/agenda/disponibilidad.py: solo lunes, franjas de 2 h
    entre 8 a. m. y 6 p. m. de inicio, sin el lunes de hoy, sin choques."""

    def _aware(self, *args):
        return timezone.make_aware(datetime(*args))

    def test_proximos_lunes_excluye_hoy_aunque_sea_lunes(self):
        from datetime import date
        from apps.agenda.disponibilidad import proximos_lunes
        self.assertEqual(proximos_lunes(date(2026, 10, 18))[0], date(2026, 10, 19))  # domingo
        self.assertEqual(proximos_lunes(date(2026, 10, 19))[0], date(2026, 10, 26))  # lunes
        self.assertEqual(len(proximos_lunes(date(2026, 10, 18))), 4)

    def test_franjas_solo_lunes_de_8_a_18_cada_2_horas(self):
        from apps.agenda.disponibilidad import franjas_disponibles
        franjas = franjas_disponibles(ahora=self._aware(2026, 10, 18, 12, 0))
        self.assertEqual(len(franjas), 20)
        for f in franjas:
            local = timezone.localtime(f)
            self.assertEqual(local.weekday(), 0)
            self.assertIn(local.hour, (8, 10, 12, 14, 16))
            self.assertLessEqual(local.hour + 2, 19)  # termina a más tardar 6 p. m.

    def test_cita_activa_bloquea_las_franjas_con_las_que_se_cruza(self):
        from apps.agenda.disponibilidad import franjas_disponibles
        ahora = self._aware(2026, 10, 18, 12, 0)
        Appointment.objects.create(titulo='x', ubicacion='y', cliente_nombre='z',
                                   fecha_hora=self._aware(2026, 10, 19, 11, 0))
        Appointment.objects.create(titulo='x', ubicacion='y', cliente_nombre='z',
                                   fecha_hora=self._aware(2026, 10, 19, 16, 0),
                                   estado=Appointment.Estado.CANCELADA)
        horas_lunes_19 = [timezone.localtime(f).hour for f in franjas_disponibles(ahora)
                          if timezone.localtime(f).day == 19]
        self.assertEqual(horas_lunes_19, [8, 14, 16])  # 11:00 tapa 10 y 12; la cancelada no tapa nada

    def test_etiquetas_en_espanol(self):
        from apps.agenda.disponibilidad import etiqueta_franja
        self.assertEqual(etiqueta_franja(self._aware(2026, 10, 19, 10, 0)),
                         'Lunes 19 de octubre, 10:00 a. m. – 12:00 m.')
        self.assertEqual(etiqueta_franja(self._aware(2026, 10, 19, 16, 0)),
                         'Lunes 19 de octubre, 4:00 p. m. – 6:00 p. m.')

    def test_valor_de_franja_ida_y_vuelta_y_valores_invalidos(self):
        from apps.agenda.disponibilidad import parsear_valor_franja, valor_franja
        momento = self._aware(2026, 10, 19, 8, 0)
        self.assertEqual(parsear_valor_franja(valor_franja(momento)), momento)
        for malo in ('', 'lunes 8am', '__franja__mañana', '__franja__2026-13-40T08:00'):
            self.assertIsNone(parsear_valor_franja(malo))

    def test_reservable_rechaza_horas_fuera_de_franja_y_dias_no_lunes(self):
        from apps.agenda.disponibilidad import AgendaChatbot
        agenda = AgendaChatbot()
        for valor in ('__franja__2030-01-08T08:00',   # martes
                      '__franja__2030-01-07T09:00',   # lunes, no es inicio de franja
                      '__franja__2030-01-07T18:00',   # lunes, se pasaría de las 7 p. m.
                      '__franja__2020-01-06T08:00'):  # lunes pasado
            self.assertIsNone(agenda.reservable(valor), valor)


class AppointmentHorarioPorFranjasTests(TestCase):
    """El panel solo agenda en franjas de lunes (la misma regla del
    chatbot): se elige una franja libre de los próximos lunes y nunca dos
    citas activas se cruzan."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_choque', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_choque', password='pass12345')
        self.lunes = franjas_para_panel()[1]['franjas']  # un lunes futuro, con sus 5 franjas
        self.existente = Appointment.objects.create(
            titulo='Visita existente', ubicacion='Popayán', cliente_nombre='Cliente A',
            fecha_hora=self.lunes[1]['inicio'], estado=Appointment.Estado.CONFIRMADA,
            cliente_telefono='3001234567', cliente_email='a@correo.com',
        )

    def _datos(self, franja: str, **extra):
        datos = {'titulo': 'Nueva', 'franja': franja, 'ubicacion': 'Cali',
                 'cliente_nombre': 'Cliente B', 'cliente_telefono': '', 'cliente_email': '', 'notas': ''}
        datos.update(extra)
        return datos

    def _crear(self, franja: str):
        return self.client.post('/admin-p8/agenda/nueva/', self._datos(franja))

    def test_la_franja_ocupada_se_muestra_deshabilitada(self):
        r = self.client.get('/admin-p8/agenda/nueva/')
        ocupada = [f for g in r.context['form'].grupos_franjas for f in g['franjas']
                   if f['valor'] == self.lunes[1]['valor']][0]
        self.assertFalse(ocupada['libre'])
        self.assertContains(r, 'Ocupado')

    def test_no_permite_tomar_una_franja_ocupada(self):
        r = self._crear(self.lunes[1]['valor'])
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Elige uno de los horarios libres')
        self.assertFalse(Appointment.objects.filter(titulo='Nueva').exists())

    def test_no_acepta_horarios_fuera_de_las_franjas(self):
        r = self._crear('__franja__2030-03-06T11:30')  # miércoles, hora suelta
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Appointment.objects.filter(titulo='Nueva').exists())

    def test_crea_en_una_franja_libre(self):
        r = self._crear(self.lunes[2]['valor'])
        nueva = Appointment.objects.get(titulo='Nueva')
        self.assertRedirects(r, f'/admin-p8/agenda/{nueva.pk}/editar/')
        self.assertEqual(nueva.fecha_hora, self.lunes[2]['inicio'])

    def test_cita_sin_horario_por_ahora(self):
        self._crear('')
        self.assertIsNone(Appointment.objects.get(titulo='Nueva').fecha_hora)

    def test_guardar_sin_cambiar_conserva_el_horario(self):
        r = self.client.post(f'/admin-p8/agenda/{self.existente.pk}/editar/', self._datos(
            self.lunes[1]['valor'], titulo='Visita existente', cliente_nombre='Cliente A'))
        self.assertRedirects(r, f'/admin-p8/agenda/{self.existente.pk}/editar/')
        self.existente.refresh_from_db()
        self.assertEqual(self.existente.fecha_hora, self.lunes[1]['inicio'])

    def test_reprogramar_una_visita_confirmada_pide_avisar_al_cliente(self):
        r = self.client.post(f'/admin-p8/agenda/{self.existente.pk}/editar/', self._datos(
            self.lunes[3]['valor'], titulo='Visita existente', cliente_nombre='Cliente A',
            cliente_telefono='3001234567', cliente_email='a@correo.com'))
        self.assertRedirects(
            r, f'/admin-p8/agenda/{self.existente.pk}/editar/?aviso=reprogramada&guardado=horario#horario',
            fetch_redirect_response=False)
        self.existente.refresh_from_db()
        self.assertEqual(self.existente.fecha_hora, self.lunes[3]['inicio'])
        r = self.client.get(f'/admin-p8/agenda/{self.existente.pk}/editar/?aviso=reprogramada&guardado=horario')
        self.assertContains(r, 'Avísale del cambio de horario')
        self.assertContains(r, 'Tuvimos que mover tu visita técnica')
        self.assertContains(r, 'Cambio guardado.')

    def test_horario_nuevo_se_confirma_junto_al_horario(self):
        r = self.client.post(f'/admin-p8/agenda/{self.existente.pk}/editar/', self._datos(
            self.lunes[3]['valor'], titulo='Visita existente', cliente_nombre='Cliente A'), follow=True)
        self.assertContains(r, 'Cambio guardado.')
        # Sin cambiar el horario no aparece la confirmación junto a él.
        r = self.client.post(f'/admin-p8/agenda/{self.existente.pk}/editar/', self._datos(
            self.lunes[3]['valor'], titulo='Visita existente', cliente_nombre='Cliente A'), follow=True)
        self.assertNotContains(r, 'Cambio guardado.')
        self.assertContains(r, 'Cita actualizada.')

    def test_posponer_a_otro_lunes(self):
        otro_lunes = franjas_para_panel()[2]['franjas'][0]
        self.client.post(f'/admin-p8/agenda/{self.existente.pk}/editar/', self._datos(
            otro_lunes['valor'], titulo='Visita existente', cliente_nombre='Cliente A'))
        self.existente.refresh_from_db()
        self.assertEqual(self.existente.fecha_hora, otro_lunes['inicio'])

    def test_una_cita_cancelada_no_bloquea(self):
        self.existente.estado = Appointment.Estado.CANCELADA
        self.existente.save(update_fields=['estado'])
        self.assertEqual(self._crear(self.lunes[1]['valor']).status_code, 302)

    def test_no_confirma_una_cita_que_choca(self):
        otra = Appointment.objects.create(
            titulo='Otra', ubicacion='Cali', cliente_nombre='Cliente C',
            fecha_hora=self.existente.fecha_hora + timedelta(minutes=30),
        )
        r = self.client.post(f'/admin-p8/agenda/{otra.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        otra.refresh_from_db()
        self.assertEqual(otra.estado, Appointment.Estado.PROPUESTA)


class AvisosAlClienteTests(TestCase):
    """El admin elige cómo avisarle al cliente de su horario: WhatsApp (enlace
    con el mensaje ya escrito) o correo. Avisarle cuenta como contactarlo."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_aviso', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_aviso', password='pass12345')
        self.inquiry = ProjectInquiry.objects.create(cliente_nombre='Ana Torres', descripcion='Baño')
        self.cita = Appointment.objects.create(
            proyecto_inquiry=self.inquiry, titulo='Visita técnica — Baño', ubicacion='Calle 5 # 1-2, Popayán',
            cliente_nombre='Ana Torres', cliente_telefono='3001234567', cliente_email='ana@correo.com',
            fecha_hora=franjas_para_panel()[0]['franjas'][0]['inicio'], estado=Appointment.Estado.CONFIRMADA,
        )

    def test_mensaje_con_dia_hora_y_direccion(self):
        texto = mensaje_aviso(self.cita, 'confirmada')
        self.assertIn('Hola Ana', texto)
        self.assertIn('Confirmamos tu visita técnica para el lunes', texto)
        self.assertIn('Calle 5 # 1-2, Popayán', texto)

    def test_whatsapp_abre_el_mensaje_y_marca_contactada(self):
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/avisar-whatsapp/?tipo=confirmada')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('https://wa.me/573001234567?text='))
        self.inquiry.refresh_from_db()
        self.assertEqual(self.inquiry.estado, 'contactado')

    @override_settings(NOTIFICACIONES_ADMIN_EMAIL='equipo@p8.test')
    def test_correo_al_cliente(self):
        self.client.post(f'/admin-p8/agenda/{self.cita.pk}/avisar-correo/', {'tipo': 'reprogramada'})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['ana@correo.com'])
        self.assertIn('Cambio de horario', mail.outbox[0].subject)
        self.inquiry.refresh_from_db()
        self.assertEqual(self.inquiry.estado, 'contactado')

    def test_los_botones_solo_aparecen_con_la_visita_confirmada(self):
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/editar/')
        self.assertContains(r, 'Avisar por WhatsApp')
        self.assertContains(r, 'Reenviar por correo')  # N57B: el correo ya salió al confirmar
        self.cita.estado = Appointment.Estado.PROPUESTA
        self.cita.save(update_fields=['estado'])
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/editar/')
        self.assertNotContains(r, 'Avisar por WhatsApp')
        self.assertContains(r, 'Confirmar visita')


class ListadoAgendaTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user('admin_lista', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_lista', password='pass12345')
        franjas = franjas_para_panel()
        Appointment.objects.create(titulo='Visita baño', ubicacion='Popayán', cliente_nombre='Zoila Pérez',
                                   fecha_hora=franjas[0]['franjas'][0]['inicio'])
        Appointment.objects.create(titulo='Visita fachada', ubicacion='Timbío', cliente_nombre='Andrés Gil',
                                   fecha_hora=franjas[1]['franjas'][0]['inicio'], estado='confirmada')
        Appointment.objects.create(titulo='Visita cocina', ubicacion='Popayán', cliente_nombre='Beto Ruiz')

    def _nombres(self, r):
        return [c.cliente_nombre for g in r.context['grupos'] for c in g['citas']]

    def test_busca_por_proyecto_cliente_o_direccion(self):
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?q=fachada')), ['Andrés Gil'])
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?q=zoila')), ['Zoila Pérez'])
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?q=Timbío')), ['Andrés Gil'])

    def test_ordena_por_fecha_y_por_nombre(self):
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?orden=fecha')),
                         ['Beto Ruiz', 'Zoila Pérez', 'Andrés Gil'])  # sin horario primero
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?orden=-fecha')),
                         ['Andrés Gil', 'Zoila Pérez', 'Beto Ruiz'])
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?orden=nombre')),
                         ['Andrés Gil', 'Beto Ruiz', 'Zoila Pérez'])
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?orden=-nombre')),
                         ['Zoila Pérez', 'Beto Ruiz', 'Andrés Gil'])

    def test_filtra_por_estado(self):
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?estado=confirmadas')), ['Andrés Gil'])
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?estado=sin_horario')), ['Beto Ruiz'])
        self.assertEqual(self._nombres(self.client.get('/admin-p8/agenda/?estado=por_confirmar')), ['Zoila Pérez'])

    def test_agrupa_por_lunes_al_ordenar_por_fecha(self):
        r = self.client.get('/admin-p8/agenda/')
        titulos = [g['titulo'] for g in r.context['grupos']]
        self.assertEqual(titulos[0], 'Sin horario asignado')
        self.assertTrue(all(t.startswith('Lunes') for t in titulos[1:]))
