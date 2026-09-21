from django.contrib import messages
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin
from apps.agenda.email import enviar_notificaciones_cita_confirmada
from apps.agenda.forms import AppointmentForm
from apps.agenda.models import Appointment


class AppointmentListView(PanelViewMixin, ListView):
    """Por defecto: próximas citas activas (propuesta o confirmada) — sin
    fecha todavía (recién creadas por el chatbot, esperando que el admin
    asigne fecha/hora) o con fecha futura, primero las sin fecha porque son
    las que más urge revisar. Pasadas/canceladas solo con ?ver=pasadas — no
    se mezclan con las próximas salvo que se pida explícitamente (Fase 2e,
    Paso 3; criterio de "propuesta/confirmada" agregado en el Paso 2 de la
    reconstrucción del Módulo 3)."""
    model = Appointment
    template_name = 'agenda/appointment_list.html'
    context_object_name = 'citas'
    active_nav_key = 'agenda'

    def get_queryset(self):
        if self.request.GET.get('ver') == 'pasadas':
            return Appointment.objects.filter(
                Q(fecha_hora__lt=timezone.now()) | Q(estado=Appointment.Estado.CANCELADA)
            ).order_by('-fecha_hora')
        return Appointment.objects.exclude(estado=Appointment.Estado.CANCELADA).filter(
            Q(fecha_hora__isnull=True) | Q(fecha_hora__gte=timezone.now())
        ).order_by(F('fecha_hora').asc(nulls_first=True))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['viendo_pasadas'] = self.request.GET.get('ver') == 'pasadas'
        return ctx


class AppointmentCreateView(PanelViewMixin, CreateView):
    model = Appointment
    form_class = AppointmentForm
    template_name = 'agenda/appointment_form.html'
    active_nav_key = 'agenda'
    success_url = reverse_lazy('admin_panel:agenda')

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        messages.success(self.request, 'Cita creada.')
        return super().form_valid(form)


class AppointmentUpdateView(PanelViewMixin, UpdateView):
    model = Appointment
    form_class = AppointmentForm
    template_name = 'agenda/appointment_form.html'
    active_nav_key = 'agenda'
    success_url = reverse_lazy('admin_panel:agenda')

    def form_valid(self, form):
        messages.success(self.request, 'Cita actualizada.')
        return super().form_valid(form)


class AppointmentCancelView(RoleRequiredMixin, View):
    """POST — soft: cambia estado a 'cancelada', nunca borra el registro
    (mismo criterio de Catálogo: desactivar, no eliminar)."""

    def post(self, request, pk):
        cita = get_object_or_404(Appointment, pk=pk)
        cita.estado = Appointment.Estado.CANCELADA
        cita.save(update_fields=['estado'])
        messages.success(request, 'Cita cancelada.')
        return redirect('admin_panel:agenda')


class AppointmentConfirmView(RoleRequiredMixin, View):
    """POST — acción explícita y separada de guardar la fecha (ver
    AppointmentUpdateView): pasa la cita de 'propuesta' a 'confirmada' y
    dispara el correo dual (cliente + equipo) con la fecha ya en firme.
    Exige que la cita ya tenga `fecha_hora` asignada — no tiene sentido
    "confirmar" una cita sin fecha. Funciona igual sin importar si la cita
    viene del chatbot (`proyecto_inquiry` set) o se creó a mano en el panel."""

    def post(self, request, pk):
        cita = get_object_or_404(Appointment, pk=pk)

        if cita.estado == Appointment.Estado.CANCELADA:
            messages.error(request, 'No se puede confirmar una cita cancelada.')
            return redirect('admin_panel:agenda')
        if not cita.fecha_hora:
            messages.error(request, 'Asigna primero una fecha y hora antes de confirmar la cita.')
            return redirect('admin_panel:cita_editar', pk=cita.pk)

        cita.estado = Appointment.Estado.CONFIRMADA
        cita.save(update_fields=['estado'])

        link_panel = request.build_absolute_uri(reverse('admin_panel:cita_editar', args=[cita.pk]))
        try:
            enviar_notificaciones_cita_confirmada(cita, link_panel)
        except Exception as exc:
            messages.warning(
                request,
                f'La cita quedó confirmada, pero hubo un problema enviando el correo: {exc}',
            )
        else:
            if cita.cliente_email:
                messages.success(request, 'Cita confirmada. Se notificó al equipo y al cliente.')
            else:
                messages.success(
                    request,
                    'Cita confirmada. Se notificó al equipo (el cliente no tiene correo registrado).',
                )
        return redirect('admin_panel:agenda')
