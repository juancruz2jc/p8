# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: registro de accesos y bloqueo de login.
# Correr: python manage.py test apps.auditoria.tests
# (las marcadas pytest: python -m pytest apps/auditoria/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""Log de accesos: registra logins exitosos y fallidos (panel y admin de
Django), se consulta en el admin con filtros y es inmutable."""
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.auditoria.models import RegistroAcceso


class LogAccesosTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user('ana', password='clave-segura-123')
        self.usuario.groups.add(Group.objects.get(name='Administrador Principal'))
        self.login_panel = reverse('admin_panel:login')

    def _login(self, url, password, ip='190.24.10.5', **extra):
        return self.client.post(url, {'username': 'ana', 'password': password}, REMOTE_ADDR=ip, **extra)

    def test_login_exitoso_queda_registrado(self):
        self._login(self.login_panel, 'clave-segura-123')
        registro = RegistroAcceso.objects.get()
        self.assertEqual((registro.username, registro.usuario, registro.exito, registro.ip, registro.origen),
                         ('ana', self.usuario, True, '190.24.10.5', 'panel'))
        self.assertIsNotNone(registro.fecha)

    def test_login_fallido_tambien(self):
        self._login(self.login_panel, 'equivocada')
        self.client.post(self.login_panel, {'username': 'no-existe', 'password': 'x'}, REMOTE_ADDR='10.0.0.9')
        fallidos = RegistroAcceso.objects.filter(exito=False).order_by('id')
        self.assertEqual([(r.username, r.usuario, r.ip) for r in fallidos],
                         [('ana', self.usuario, '190.24.10.5'), ('no-existe', None, '10.0.0.9')])

    def test_login_del_admin_de_django(self):
        self._login(reverse('admin:login'), 'equivocada')
        self.assertEqual(RegistroAcceso.objects.get().origen, 'admin')

    def test_x_forwarded_for_solo_con_proxy_de_confianza(self):
        self._login(self.login_panel, 'x', HTTP_X_FORWARDED_FOR='1.2.3.4')
        with override_settings(AUDITORIA_CONFIAR_X_FORWARDED_FOR=True):
            self._login(self.login_panel, 'x', HTTP_X_FORWARDED_FOR='1.2.3.4, 10.0.0.1')
        self.assertEqual(list(RegistroAcceso.objects.order_by('id').values_list('ip', flat=True)),
                         ['190.24.10.5', '1.2.3.4'])

    def test_los_registros_son_inmutables(self):
        self._login(self.login_panel, 'equivocada')
        registro = RegistroAcceso.objects.get()
        registro.exito = True
        with self.assertRaises(PermissionDenied):
            registro.save()
        with self.assertRaises(PermissionDenied):
            registro.delete()
        with self.assertRaises(PermissionDenied):
            RegistroAcceso.objects.update(exito=True)
        with self.assertRaises(PermissionDenied):
            RegistroAcceso.objects.all().delete()
        self.assertFalse(RegistroAcceso.objects.get().exito)

    def test_borrar_un_usuario_conserva_su_log(self):
        self._login(self.login_panel, 'clave-segura-123')
        self.usuario.delete()
        registro = RegistroAcceso.objects.get()
        self.assertEqual((registro.username, registro.usuario), ('ana', None))

    def test_el_admin_es_solo_consulta_y_filtra(self):
        self._login(self.login_panel, 'equivocada')
        dev = User.objects.create_superuser('dev', password='dev-pass-123')
        self.client.force_login(dev)
        lista = reverse('admin:auditoria_registroacceso_changelist')
        r = self.client.get(lista, {'q': '190.24.10.5', 'exito__exact': '0'})
        self.assertContains(r, 'ana')
        registro = RegistroAcceso.objects.get(username='ana')
        self.assertEqual(self.client.get(reverse('admin:auditoria_registroacceso_add')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('admin:auditoria_registroacceso_delete', args=[registro.pk])).status_code, 403)
        r = self.client.post(reverse('admin:auditoria_registroacceso_change', args=[registro.pk]), {'exito': 'on'})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(RegistroAcceso.objects.get(pk=registro.pk).exito)


class BloqueoDeIntentosTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user('ana', password='clave-segura-123', is_staff=True)
        self.usuario.groups.add(Group.objects.get(name='Administrador Principal'))
        self.login_panel = reverse('admin_panel:login')

    def _intentar(self, password, ip='190.24.10.5', url=None):
        return self.client.post(url or self.login_panel, {'username': 'ana', 'password': password}, REMOTE_ADDR=ip)

    def _fallar(self, veces, **kwargs):
        for _ in range(veces):
            self._intentar('equivocada', **kwargs)

    def _entra(self, **kwargs) -> bool:
        self._intentar('clave-segura-123', **kwargs)
        return '_auth_user_id' in self.client.session

    def test_con_cuatro_fallos_todavia_puede_entrar(self):
        self._fallar(4)
        self.assertTrue(self._entra())

    def test_tras_cinco_fallos_la_clave_correcta_no_entra_y_queda_registrado(self):
        self._fallar(5)
        self.assertFalse(self._entra())
        self.assertEqual(RegistroAcceso.objects.filter(exito=False).count(), 6)

    def test_el_bloqueo_tambien_aplica_al_admin_de_django(self):
        admin = reverse('admin:login')
        self._fallar(5, url=admin)
        self.assertFalse(self._entra(url=admin))

    def test_desde_otra_ip_no_queda_bloqueado(self):
        self._fallar(5)
        self.assertTrue(self._entra(ip='190.24.10.6'))

    def test_pasada_la_ventana_vuelve_a_poder_entrar(self):
        self._fallar(5)
        with override_settings(LOGIN_VENTANA_BLOQUEO_MINUTOS=0):
            self.assertTrue(self._entra())

    def test_un_login_exitoso_reinicia_la_cuenta(self):
        self._fallar(4)
        self.assertTrue(self._entra())
        self.client.logout()
        self._fallar(4)
        self.assertTrue(self._entra())
