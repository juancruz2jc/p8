from urllib.parse import quote

from django.contrib import messages
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import DetailView, ListView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin
from apps.agenda.services import crear_cita_desde_solicitud
from apps.portal.models import ProjectInquiry
from apps.quotations.telefono import formatear_telefono_whatsapp
from apps.requests_mgmt.flujo import (
    CLAVES_PASOS, calcular_flujo, cita_activa, contexto_flujo, cotizaciones, siguiente_paso,
    solicitudes_con_relaciones, titulo_paso,
)
from apps.requests_mgmt.forms import SolicitudGestionForm

FILTROS_ESTADO = [
    ('pendiente', 'Por revisar'),
    ('contactado', 'Contactadas'),
    ('descartado', 'Descartadas'),
    ('todas', 'Todas'),
]


def _solicitudes_con_relaciones():
    return solicitudes_con_relaciones()


class SolicitudListView(PanelViewMixin, ListView):
    """Bandeja de entrada del panel: lo que llega del chatbot. Por defecto
    muestra solo las "Por revisar" (estado pendiente), con las de urgencia
    crítica arriba — es lo primero que el admin tiene que atender."""
    template_name = 'requests_mgmt/solicitud_list.html'
    context_object_name = 'solicitudes'
    active_nav_key = 'solicitudes'
    paginate_by = 25

    def get_paso_filtro(self) -> str | None:
        paso = self.request.GET.get('paso')
        return paso if paso in CLAVES_PASOS else None

    def get_estado_filtro(self) -> str:
        # Filtrando por paso (desde las tarjetas del inicio) se buscan todas
        # las solicitudes detenidas en él, estén contactadas o no.
        por_defecto = 'todas' if self.get_paso_filtro() else 'pendiente'
        estado = self.request.GET.get('estado', por_defecto)
        return estado if estado in dict(FILTROS_ESTADO) else por_defecto

    def get_queryset(self):
        qs = _solicitudes_con_relaciones()
        estado = self.get_estado_filtro()
        if estado != 'todas':
            qs = qs.filter(estado=estado)
        paso = self.get_paso_filtro()
        if paso:
            # El paso se calcula en Python (ver flujo.py): se filtra por pk.
            pks = [s.pk for s in qs if (sig := siguiente_paso(calcular_flujo(s))) and sig.clave == paso]
            qs = _solicitudes_con_relaciones().filter(pk__in=pks)
        if self.request.GET.get('urgencia') == 'critica':
            qs = qs.filter(urgencia_detectada=ProjectInquiry.Urgencia.CRITICA)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(cliente_nombre__icontains=q) | Q(cliente_telefono__icontains=q)
                | Q(cliente_email__icontains=q) | Q(ubicacion_municipio__icontains=q)
                | Q(direccion__icontains=q) | Q(descripcion__icontains=q)
            )
        return qs.annotate(
            prioridad=Case(
                When(urgencia_detectada=ProjectInquiry.Urgencia.CRITICA, then=Value(0)),
                default=Value(1), output_field=IntegerField(),
            )
        ).order_by('prioridad', '-fecha_creacion')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        for solicitud in ctx['solicitudes']:
            solicitud.siguiente = siguiente_paso(calcular_flujo(solicitud))
        conteos = ProjectInquiry.objects.aggregate(
            pendiente=Count('pk', filter=Q(estado='pendiente')),
            contactado=Count('pk', filter=Q(estado='contactado')),
            descartado=Count('pk', filter=Q(estado='descartado')),
            todas=Count('pk'),
        )
        ctx['filtros_estado'] = [
            {'clave': clave, 'label': label, 'conteo': conteos[clave]}
            for clave, label in FILTROS_ESTADO
        ]
        ctx['estado_filtro'] = self.get_estado_filtro()
        paso = self.get_paso_filtro()
        if paso:
            ctx['paso_filtro'] = {
                'numero': CLAVES_PASOS.index(paso) + 1,
                'total': len(CLAVES_PASOS),
                'titulo': titulo_paso(paso),
            }
        ctx['search_query'] = self.request.GET.get('q', '').strip()
        ctx['solo_criticas'] = self.request.GET.get('urgencia') == 'critica'
        return ctx


class SolicitudDetailView(PanelViewMixin, DetailView):
    """Ficha completa de una solicitud + el flujo de 3 pasos, con la acción
    del paso actual a un clic. Todo lo que el chatbot capturó (servicios,
    estimados, conversación) se ve acá, sin pasar por /admin/ de Django."""
    template_name = 'requests_mgmt/solicitud_detail.html'
    context_object_name = 'solicitud'
    active_nav_key = 'solicitudes'

    def get_queryset(self):
        return _solicitudes_con_relaciones().select_related('session')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        solicitud = self.object
        ctx['flujo'] = contexto_flujo(solicitud, pagina='solicitud')
        ctx['cita'] = ctx['flujo']['cita']
        ctx['apus'] = list(solicitud.apus.all())
        ctx['cotizaciones'] = cotizaciones(solicitud)
        # Mensajes del chat como los vio el cliente (label del botón, no el
        # value interno del árbol). La sesión puede no existir si se borró.
        ctx['conversacion'] = (
            solicitud.session.get_history() if solicitud.session_id else solicitud.conversacion_chatbot
        )
        ctx['gestion_form'] = kwargs.get('gestion_form') or SolicitudGestionForm(instance=solicitud)

        telefono = formatear_telefono_whatsapp(solicitud.cliente_telefono)
        if telefono:
            nombre = (solicitud.cliente_nombre or '').split(' ')[0]
            mensaje = (
                f"Hola {nombre}, te escribimos de p8 Construcción & Remodelación "
                "por la solicitud que dejaste en nuestro sitio web."
            )
            ctx['whatsapp_url'] = f"https://wa.me/{telefono}?text={quote(mensaje)}"
        return ctx


class SolicitudGestionView(RoleRequiredMixin, View):
    """POST — guarda estado + notas internas y vuelve al detalle."""

    def post(self, request, pk):
        solicitud = get_object_or_404(ProjectInquiry, pk=pk)
        form = SolicitudGestionForm(request.POST, instance=solicitud)
        if form.is_valid():
            form.save()
            messages.success(request, 'Solicitud actualizada.')
        else:
            messages.error(request, 'No se pudo guardar: revisa el estado y las notas.')
        return redirect('admin_panel:solicitud_detalle', pk=solicitud.pk)


class SolicitudAgendarView(RoleRequiredMixin, View):
    """POST — paso 1 (visita técnica): lleva al formulario de la cita de esta solicitud,
    creándola primero si no tiene ninguna activa (cancelada, o borrada al
    limpiar la agenda). Nunca duplica una cita que ya existe."""

    def post(self, request, pk):
        solicitud = get_object_or_404(_solicitudes_con_relaciones(), pk=pk)
        cita = cita_activa(solicitud)
        if cita is None:
            cita = crear_cita_desde_solicitud(solicitud)
            messages.success(request, 'Cita creada. Elige el lunes y la hora de la visita y guarda.')
        return redirect('admin_panel:cita_editar', pk=cita.pk)
