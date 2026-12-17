# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/views.py
# -----------------------------------------------------------------------------
# Pantallas de AGENDA del panel: listado (filtros), crear/editar, confirmar,
# cancelar y avisar al cliente. Filtro nuevo del listado: en
# AppointmentListView.get_queryset + botón en templates/agenda/appointment_list.html.
# - Historial de la solicitud: confirmar la visita registra "cita_confirmada"
#   y pasar a contactada registra "contactada" (requests_mgmt/eventos.py).
# N56: filtro ?origen=, etiqueta; piloto/demo sin avisos al cliente.
# N57B: al confirmar sale también el correo al cliente con fecha y hora
# (solo en el paso a confirmada); «Avisar por correo» queda como reenvío.
# N57B: correos por apps/core/correo.py (nunca lanzan al equipo; avisos al
# cliente lanzan si no salieron); fallos con «Reenviar» en la ficha.
# =============================================================================
from itertools import groupby
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin
from apps.agenda.avisos import TIPOS_AVISO, enviar_aviso_correo, mensaje_aviso, url_whatsapp
from apps.core import origen as origen_mod
from apps.core.origen import es_simulado
from apps.core.correo import enviar_tras_commit
from apps.core.url_publica import base_de_peticion
from apps.agenda.disponibilidad import cita_que_choca, etiqueta_dia, etiqueta_rango_horas
from apps.agenda.email import enviar_notificaciones_cita_confirmada
from apps.agenda.forms import AppointmentForm
from apps.agenda.models import Appointment
from apps.portal.models import ProjectInquiry
from apps.requests_mgmt.eventos import registrar_evento
from apps.requests_mgmt.flujo import flujo_de_solicitud
from apps.requests_mgmt.models import EventoSolicitud

# Orden del listado: clave del ?orden= -> campos de order_by.
ORDENES = {
    'fecha': ('Fecha: más próxima primero', (F('fecha_hora').asc(nulls_first=True),)),
    '-fecha': ('Fecha: más lejana primero', (F('fecha_hora').desc(nulls_last=True),)),
    'nombre': ('Cliente: A → Z', ('cliente_nombre', 'fecha_hora')),
    '-nombre': ('Cliente: Z → A', ('-cliente_nombre', 'fecha_hora')),
}
FILTROS_ESTADO = {
    'todas': 'Todas',
    'sin_horario': 'Sin horario',
    'por_confirmar': 'Por confirmar',
    'confirmadas': 'Confirmadas',
}


def marcar_solicitud_contactada(cita, usuario=None, detalle: str = '') -> None:
    """Confirmar la visita o avisarle al cliente de su horario ES el contacto
    con el cliente: la solicitud de origen pasa a "contactada" sin un clic
    aparte (ver apps/requests_mgmt/flujo.py). No toca una descartada."""
    inquiry = cita.proyecto_inquiry
    if inquiry and inquiry.estado == ProjectInquiry.EstadoSolicitud.PENDIENTE:
        inquiry.estado = ProjectInquiry.EstadoSolicitud.CONTACTADO
        inquiry.save(update_fields=['estado', 'fecha_actualizacion'])
        registrar_evento(inquiry, EventoSolicitud.Tipo.CONTACTADA, usuario=usuario, detalle=detalle)


class AppointmentListView(PanelViewMixin, ListView):
    """Próximas visitas (o pasadas/canceladas con ?ver=pasadas), con:
    - búsqueda (?q=) por cliente, proyecto, dirección o teléfono;
    - filtro por estado (?estado=) y orden (?orden=) por fecha o por nombre.
    Ordenadas por fecha se agrupan por lunes, como una agenda."""
    model = Appointment
    template_name = 'agenda/appointment_list.html'
    context_object_name = 'citas'
    active_nav_key = 'agenda'

    def _param(self, nombre, opciones, defecto):
        valor = self.request.GET.get(nombre, defecto)
        return valor if valor in opciones else defecto

    def get_queryset(self):
        qs = origen_mod.filtrar(Appointment.objects.select_related('proyecto_inquiry'),
                                origen_mod.leer_filtro(self.request))  # N56
        ahora = timezone.now()
        if self.request.GET.get('ver') == 'pasadas':
            qs = qs.filter(Q(fecha_hora__lt=ahora) | Q(estado=Appointment.Estado.CANCELADA))
            orden_defecto = '-fecha'
        else:
            qs = qs.exclude(estado=Appointment.Estado.CANCELADA).filter(
                Q(fecha_hora__isnull=True) | Q(fecha_hora__gte=ahora)
            )
            orden_defecto = 'fecha'
            estado = self._param('estado', FILTROS_ESTADO, 'todas')
            if estado == 'sin_horario':
                qs = qs.filter(fecha_hora__isnull=True)
            elif estado == 'por_confirmar':
                qs = qs.filter(estado=Appointment.Estado.PROPUESTA, fecha_hora__isnull=False)
            elif estado == 'confirmadas':
                qs = qs.filter(estado=Appointment.Estado.CONFIRMADA)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(cliente_nombre__icontains=q) | Q(titulo__icontains=q) | Q(ubicacion__icontains=q)
                | Q(cliente_telefono__icontains=q) | Q(proyecto_inquiry__descripcion__icontains=q)
            )
        self.orden = self._param('orden', ORDENES, orden_defecto)
        return qs.order_by(*ORDENES[self.orden][1])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        viendo_pasadas = self.request.GET.get('ver') == 'pasadas'
        citas = list(ctx['citas'])
        for cita in citas:
            if cita.fecha_hora:
                cita.rango_horas = etiqueta_rango_horas(cita.fecha_hora)
                cita.dia = etiqueta_dia(cita.fecha_hora)
        # Por fecha: bloques por día ("Lunes 19 de octubre"), y las que no
        # tienen horario en un bloque propio. Por nombre: una sola lista.
        if self.orden in ('fecha', '-fecha'):
            ctx['grupos'] = [
                {'titulo': dia or 'Sin horario asignado', 'citas': list(items)}
                for dia, items in groupby(citas, key=lambda c: getattr(c, 'dia', None))
            ]
        else:
            ctx['grupos'] = [{'titulo': None, 'citas': citas}] if citas else []
        ctx.update({
            'viendo_pasadas': viendo_pasadas,
            'total_citas': len(citas),
            'q': self.request.GET.get('q', '').strip(),
            'orden': self.orden,
            'ordenes': [(clave, etiqueta) for clave, (etiqueta, _) in ORDENES.items()],
            'estado_filtro': self._param('estado', FILTROS_ESTADO, 'todas'),
            'filtros_estado': FILTROS_ESTADO.items(),
            'origen_filtro': origen_mod.leer_filtro(self.request),
            'opciones_origen': origen_mod.OPCIONES_FILTRO,
        })
        if not viendo_pasadas:
            activas = Appointment.objects.exclude(estado=Appointment.Estado.CANCELADA).filter(
                Q(fecha_hora__isnull=True) | Q(fecha_hora__gte=timezone.now())
            )
            ctx['resumen'] = {
                'sin_horario': activas.filter(fecha_hora__isnull=True).count(),
                'por_confirmar': activas.filter(estado=Appointment.Estado.PROPUESTA, fecha_hora__isnull=False).count(),
                'confirmadas': activas.filter(estado=Appointment.Estado.CONFIRMADA).count(),
            }
        return ctx


class _CitaFormMixin:
    """Contexto común de crear/editar: el selector de franjas de lunes y,
    al editar, el flujo de la solicitud y los avisos al cliente."""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        cita = self.object
        ctx['solicitud'] = cita.proyecto_inquiry if cita else None
        ctx['flujo'] = flujo_de_solicitud(cita.proyecto_inquiry_id, pagina='cita') if cita else None
        if cita and cita.fecha_hora:
            ctx['horario_actual'] = {
                'dia': etiqueta_dia(cita.fecha_hora), 'horas': etiqueta_rango_horas(cita.fecha_hora),
            }
            ctx['horario_guardado'] = self.request.GET.get('guardado') == 'horario'
        ctx['visita_realizada'] = bool(cita and cita.visita_realizada)
        # Avisar al cliente: solo de un horario ya confirmado (si aún está
        # por confirmar, el siguiente paso es confirmar, no avisar) y de una
        # visita que todavía no se hizo.
        # N56: a los registros de piloto o demo no se les avisa.
        if (cita and cita.fecha_hora and cita.estado == Appointment.Estado.CONFIRMADA
                and not ctx['visita_realizada'] and not es_simulado(cita)):
            tipo = self.request.GET.get('aviso')
            ctx['aviso_destacado'] = tipo in TIPOS_AVISO
            tipo = tipo if tipo in TIPOS_AVISO else 'confirmada'
            ctx['aviso'] = {
                'tipo': tipo,
                'mensaje': mensaje_aviso(cita, tipo),
                'whatsapp': url_whatsapp(cita, tipo) and
                reverse('admin_panel:cita_avisar_whatsapp', args=[cita.pk]) + f'?tipo={tipo}',
                'correo': bool(cita.cliente_email),
            }
        # Visita ya confirmada y el flujo en el APU o después: el horario y los
        # avisos se pliegan (siguen a un clic) para no ocupar la pantalla. No
        # justo después de confirmar, cambiar el horario o con un aviso
        # pendiente, que es cuando sí hay que usarlos.
        ctx['plegar_visita'] = bool(
            ctx['flujo'] and ctx['flujo']['visita_cerrada'] and not ctx['visita_realizada']
            and not ctx.get('horario_guardado') and not ctx.get('aviso_destacado')
        )
        return ctx


class AppointmentCreateView(_CitaFormMixin, PanelViewMixin, CreateView):
    model = Appointment
    form_class = AppointmentForm
    template_name = 'agenda/appointment_form.html'
    active_nav_key = 'agenda'

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, 'Cita creada.' + (
            ' Cuando hables con el cliente, confírmala.' if self.object.fecha_hora else ''))
        return response

    def get_success_url(self):
        return reverse('admin_panel:cita_editar', args=[self.object.pk])


class AppointmentUpdateView(_CitaFormMixin, PanelViewMixin, UpdateView):
    model = Appointment
    form_class = AppointmentForm
    template_name = 'agenda/appointment_form.html'
    active_nav_key = 'agenda'

    def form_valid(self, form):
        # Antes de guardar: get_success_url (llamado dentro de form_valid)
        # necesita saber si el horario de una visita confirmada cambió.
        anterior = Appointment.objects.get(pk=self.object.pk).fecha_hora
        nueva = form.cleaned_data.get('franja')
        self.horario_cambiado = bool(nueva and anterior != nueva)
        self.reprogramada = bool(
            anterior and self.horario_cambiado and self.object.estado == Appointment.Estado.CONFIRMADA
        )
        response = super().form_valid(form)
        # Un horario nuevo se confirma junto al propio horario (?guardado=horario,
        # ver appointment_form.html): el mensaje de arriba de la página quedaba
        # fuera de vista y el dueño no se enteraba de que el cambio se guardó.
        if not self.horario_cambiado:
            messages.success(self.request, 'Cita actualizada.')
        return response

    def get_success_url(self):
        url = reverse('admin_panel:cita_editar', args=[self.object.pk])
        if not self.horario_cambiado:
            return url
        params = {'aviso': 'reprogramada'} if self.reprogramada else {}
        return f"{url}?{urlencode({**params, 'guardado': 'horario'})}#horario"


class AppointmentCancelView(RoleRequiredMixin, View):
    """POST — soft: cambia estado a 'cancelada', nunca borra el registro
    (mismo criterio de Catálogo: desactivar, no eliminar)."""

    def post(self, request, pk):
        cita = get_object_or_404(Appointment, pk=pk)
        if cita.visita_realizada:
            messages.error(request, 'La visita ya se realizó y se está armando el APU: no se puede cancelar.')
            return redirect('admin_panel:cita_editar', pk=cita.pk)
        cita.estado = Appointment.Estado.CANCELADA
        cita.save(update_fields=['estado'])
        messages.success(request, 'Cita cancelada.')
        return redirect('admin_panel:agenda')


class AppointmentConfirmView(RoleRequiredMixin, View):
    """POST — pasa la cita de 'propuesta' a 'confirmada', avisa al equipo por
    correo y deja al admin en la cita con los botones para avisarle al
    cliente (WhatsApp o correo, ver avisos.py). Exige que ya tenga horario."""

    def post(self, request, pk):
        cita = get_object_or_404(Appointment, pk=pk)

        if cita.estado == Appointment.Estado.CANCELADA:
            messages.error(request, 'No se puede confirmar una cita cancelada.')
            return redirect('admin_panel:agenda')
        if not cita.fecha_hora:
            messages.error(request, 'Elige primero el horario de la visita antes de confirmarla.')
            return redirect('admin_panel:cita_editar', pk=cita.pk)
        # Red de seguridad: nunca se confirma una visita encima de otra.
        otra = cita_que_choca(cita.fecha_hora, excluir_pk=cita.pk)
        if otra:
            messages.error(
                request,
                f'No se puede confirmar: el horario se cruza con «{otra.titulo}». Elige otro horario primero.',
            )
            return redirect('admin_panel:cita_editar', pk=cita.pk)

        # N57B: el correo al cliente sale solo en el paso a confirmada; volver
        # a pulsar «Confirmar» o reprogramar no lo repite («Avisar por correo»).
        ya_confirmada = cita.estado == Appointment.Estado.CONFIRMADA
        cita.estado = Appointment.Estado.CONFIRMADA
        cita.save(update_fields=['estado'])
        registrar_evento(cita.proyecto_inquiry, EventoSolicitud.Tipo.CITA_CONFIRMADA, usuario=request.user,
                         detalle=f'Visita: {timezone.localtime(cita.fecha_hora):%d/%m/%Y %H:%M}')
        marcar_solicitud_contactada(cita, usuario=request.user, detalle='Al confirmar la visita')

        # N57B: nunca lanza; si falló queda en auditoría y la ficha muestra
        # «Correo no enviado» con el botón Reenviar.
        resultado = enviar_notificaciones_cita_confirmada(cita, usuario=request.user,
                                                          base=base_de_peticion(request)).resultado
        if resultado is not None and resultado.estado == 'fallido':
            messages.warning(request, 'La visita quedó confirmada, pero no se pudo avisar al equipo por correo: '
                                      f'{resultado.motivo}')
        cliente = None
        if not ya_confirmada:
            # Mismas guardas que cualquier correo (piloto/demo, sin correo,
            # sin autorización de datos): apps/core/correo.py.
            cliente = enviar_tras_commit('aviso_cita', cita, parametros={'aviso': 'confirmada'},
                                         usuario=request.user, base=base_de_peticion(request)).resultado
        if cliente is not None and cliente.enviado:
            messages.success(request, f'Visita confirmada. Se le envió la fecha y hora por correo a '
                                      f'{cita.cliente_email}. Si quieres, avísale también por WhatsApp.')
        elif cliente is not None and cliente.estado == 'fallido':
            messages.warning(request, f'Visita confirmada, pero el correo al cliente no salió: {cliente.motivo}. '
                                      'Reenvíalo o avísale por WhatsApp.')
        elif resultado is None or resultado.estado != 'fallido':
            messages.success(request, 'Visita confirmada. Ahora avísale al cliente por WhatsApp o por correo.')
        return redirect(reverse('admin_panel:cita_editar', args=[cita.pk]) + '?aviso=confirmada')


class AppointmentAvisoWhatsAppView(RoleRequiredMixin, View):
    """GET — abre WhatsApp con el aviso ya escrito (en otra pestaña). Pasa
    por aquí en vez de enlazar wa.me directo para dejar la solicitud como
    contactada: avisarle su horario es el contacto con el cliente."""

    def get(self, request, pk):
        cita = get_object_or_404(Appointment, pk=pk)
        tipo = request.GET.get('tipo')
        tipo = tipo if tipo in TIPOS_AVISO else 'confirmada'
        if es_simulado(cita):  # N56
            messages.error(request, 'Es una cita de piloto o demo: no se le escribe al cliente.')
            return redirect('admin_panel:cita_editar', pk=cita.pk)
        url = url_whatsapp(cita, tipo)
        if not url:
            messages.error(request, 'La cita no tiene un celular válido o no tiene horario.')
            return redirect('admin_panel:cita_editar', pk=cita.pk)
        marcar_solicitud_contactada(cita, usuario=request.user, detalle='Aviso de la visita por WhatsApp')
        return redirect(url)


class AppointmentAvisoCorreoView(RoleRequiredMixin, View):
    """POST — le manda al cliente el aviso de su horario por correo."""

    def post(self, request, pk):
        cita = get_object_or_404(Appointment, pk=pk)
        tipo = request.POST.get('tipo')
        tipo = tipo if tipo in TIPOS_AVISO else 'confirmada'
        if not cita.cliente_email or not cita.fecha_hora:
            messages.error(request, 'La cita no tiene correo del cliente o no tiene horario.')
            return redirect('admin_panel:cita_editar', pk=cita.pk)
        try:
            enviar_aviso_correo(cita, tipo, usuario=request.user)
        except Exception as exc:
            messages.error(request, f'No se pudo enviar el correo: {exc}')
        else:
            marcar_solicitud_contactada(cita, usuario=request.user, detalle='Aviso de la visita por correo')
            messages.success(request, f'Aviso enviado a {cita.cliente_email}.')
        return redirect('admin_panel:cita_editar', pk=cita.pk)
