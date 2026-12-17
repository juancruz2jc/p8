# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/views_correo.py  (N57B)
# -----------------------------------------------------------------------------
# Botón «Reenviar» de los avisos «Correo no enviado» del panel (plantilla
# components/_correo_estado.html, etiqueta {% correo_estado objeto %}).
# Vuelve a armar el correo con los datos de hoy (apps/core/correo.reenviar)
# y deja un registro nuevo en auditoría. La cotización tiene su propio
# reenvío (cotizacion_reenviar, solo Administrador), que además la marca
# como Enviada: aquí no se reenvía.
# =============================================================================
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from apps.admin_panel.mixins import RoleRequiredMixin
from apps.auditoria.models import EnvioCorreo
from apps.core import correo
from apps.core.url_publica import base_de_peticion


class CorreoReenviarView(RoleRequiredMixin, View):
    """POST — reenvía el correo de un intento fallido."""

    def post(self, request, pk):
        envio = get_object_or_404(EnvioCorreo, pk=pk)
        volver = request.POST.get('volver') or ''
        if not url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
            volver = 'admin_panel:dashboard'
        if envio.tipo == 'cotizacion':
            messages.error(request, 'La cotización se reenvía desde su ficha.')
            return redirect(volver)
        resultado = correo.reenviar(envio, usuario=request.user, base=base_de_peticion(request))
        if resultado.enviado:
            messages.success(request, f'Correo reenviado: {correo.etiqueta(envio.tipo)}.')
        else:
            messages.error(request, f'El correo no se envió: {resultado.motivo}')
        return redirect(volver)
