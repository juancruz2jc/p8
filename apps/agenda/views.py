from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin
from apps.agenda.forms import AppointmentForm
from apps.agenda.models import Appointment


class AppointmentListView(PanelViewMixin, ListView):
    """Por defecto: solo próximas citas programadas (fecha_hora >= ahora,
    estado=programada), orden ascendente. Pasadas/canceladas solo con
    ?ver=pasadas — no se mezclan con las próximas salvo que se pida
    explícitamente (Fase 2e, Paso 3)."""
    model = Appointment
    template_name = 'agenda/appointment_list.html'
    context_object_name = 'citas'
    active_nav_key = 'agenda'

    def get_queryset(self):
        if self.request.GET.get('ver') == 'pasadas':
            return Appointment.objects.filter(
                Q(fecha_hora__lt=timezone.now()) | Q(estado=Appointment.Estado.CANCELADA)
            ).order_by('-fecha_hora')
        return Appointment.objects.filter(
            fecha_hora__gte=timezone.now(), estado=Appointment.Estado.PROGRAMADA
        ).order_by('fecha_hora')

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
