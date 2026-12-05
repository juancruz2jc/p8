# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/models.py
# -----------------------------------------------------------------------------
# Registros INMUTABLES (no se editan ni borran): inicios de sesión
# (RegistroAcceso) y accesos denegados del panel (AccesoDenegado).
# =============================================================================
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models


class AccesoInmutableQuerySet(models.QuerySet):
    """Ni `update()` ni `delete()` en bloque: el log solo crece."""

    def update(self, **kwargs):
        raise PermissionDenied('El log de accesos no se puede modificar.')

    def delete(self):
        raise PermissionDenied('El log de accesos no se puede eliminar.')


class RegistroAcceso(models.Model):
    """Un inicio de sesión (exitoso o fallido) en el panel o en el admin de
    Django. Lo crean solo los receptores de apps/auditoria/signals.py y es
    inmutable: save() rechaza modificar un registro existente y delete()
    nunca borra (tampoco en bloque, ver AccesoInmutableQuerySet)."""

    class Origen(models.TextChoices):
        PANEL = 'panel', 'Panel p8'
        ADMIN_DJANGO = 'admin', 'Admin de Django'
        OTRO = 'otro', 'Otro'

    # El nombre tal como se escribió en el formulario: en un intento
    # fallido puede no corresponder a ningún usuario.
    username = models.CharField(max_length=150, verbose_name='Usuario', db_index=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Cuenta',
    )
    exito = models.BooleanField(verbose_name='Exitoso')
    fecha = models.DateTimeField(auto_now_add=True, verbose_name='Fecha y hora', db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP de origen', db_index=True)
    user_agent = models.TextField(blank=True, default='', verbose_name='Navegador')
    origen = models.CharField(max_length=10, choices=Origen.choices, default=Origen.OTRO)

    objects = AccesoInmutableQuerySet.as_manager()

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Registro de acceso'
        verbose_name_plural = 'Log de accesos'

    def __str__(self):
        resultado = 'OK' if self.exito else 'FALLIDO'
        return f'{self.username} · {resultado} · {self.ip or "sin IP"} · {self.fecha:%Y-%m-%d %H:%M}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionDenied('El log de accesos no se puede modificar.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied('El log de accesos no se puede eliminar.')


class AccesoDenegado(models.Model):
    """Un 403 del panel: un usuario con sesión intentó una vista o acción
    que su rol no permite. Lo crea apps/auditoria/denegados.py desde
    apps/admin_panel/mixins.denegar(). Inmutable como RegistroAcceso.
    Solo datos del usuario del panel: la ruta se guarda sin la query string
    (un ?q= podría traer el nombre o el celular de un cliente)."""

    username = models.CharField(max_length=150, verbose_name='Usuario', db_index=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Cuenta',
    )
    rol = models.CharField(max_length=50, blank=True, default='', verbose_name='Rol',
                           help_text='Vacío: el usuario no tenía ningún rol del panel.')
    ruta = models.CharField(max_length=255, verbose_name='Ruta')
    metodo = models.CharField(max_length=10, verbose_name='Método')
    permiso = models.CharField(max_length=60, blank=True, default='', verbose_name='Vista o acción')
    fecha = models.DateTimeField(auto_now_add=True, verbose_name='Fecha y hora', db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP de origen')

    objects = AccesoInmutableQuerySet.as_manager()

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Acceso denegado'
        verbose_name_plural = 'Accesos denegados'

    def __str__(self):
        return f'{self.username} · {self.rol or "sin rol"} · {self.metodo} {self.ruta} · {self.fecha:%Y-%m-%d %H:%M}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionDenied('El registro de accesos denegados no se puede modificar.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied('El registro de accesos denegados no se puede eliminar.')