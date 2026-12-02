# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/models.py
# -----------------------------------------------------------------------------
# Registro INMUTABLE de inicios de sesión (no se edita ni borra).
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
