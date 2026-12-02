# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/views.py
# -----------------------------------------------------------------------------
# Bandeja de SOLICITUDES del panel: listado con pestañas por estado,
# búsqueda, filtro de urgentes y por paso; ficha; gestión (estado/notas/
# descarte) y agendar.
# - Pestaña nueva: agrega (clave, etiqueta) a FILTROS_ESTADO + su conteo en
#   get_context_data (aggregate) + filtro en get_queryset.
# - Campo nuevo en la búsqueda: agrega Q(<campo>__icontains=q) en get_queryset.
# - Filtro nuevo (checkbox): léelo con self.request.GET.get(...) en
#   get_queryset, pásalo al contexto y agrega el input en solicitud_list.html.
# Probar: python manage.py test apps.requests_mgmt
# =============================================================================
from urllib.parse import quote

from django.contrib import messages
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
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
from apps.requests_mgmt.avisos import (
    AVISO_CORREO, AVISO_WHATSAPP, enviar_descarte_correo, mensaje_descarte, url_whatsapp_descarte,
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
                | Q(referencia__icontains=q) | Q(departamento__icontains=q)
            )
        # Lo urgente sigue primero; entre las pendientes, mayor puntaje primero
        # (las antiguas, "Sin calificar", al final de las pendientes).
        return qs.annotate(
            prioridad=Case(
                When(urgencia_detectada=ProjectInquiry.Urgencia.CRITICA, then=Value(0)),
                default=Value(1), output_field=IntegerField(),
            ),
            puntaje_orden=Case(
                When(estado=ProjectInquiry.EstadoSolicitud.PENDIENTE, then=Coalesce('puntaje', Value(0))),
                default=Value(-1), output_field=IntegerField(),
            ),
        ).order_by('prioridad', '-puntaje_orden', '-fecha_creacion')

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

        # Recién descartada con aviso por WhatsApp: el navegador no deja abrir
        # wa.me solo desde un POST sin que lo bloquee, así que se deja el botón
        # a la vista con el mensaje ya escrito (mismo patrón que la cita).
        if (self.request.GET.get('aviso_descarte') == AVISO_WHATSAPP
                and solicitud.estado == ProjectInquiry.EstadoSolicitud.DESCARTADO):
            url = url_whatsapp_descarte(solicitud)
            if url:
                ctx['aviso_descarte'] = {'url': url, 'mensaje': mensaje_descarte(solicitud)}
        return ctx


class SolicitudGestionView(RoleRequiredMixin, View):
    """POST — guarda estado + notas internas y vuelve al detalle. Al
    descartar exige el motivo y, si el admin lo eligió, le avisa al cliente
    por correo o le deja listo el mensaje de WhatsApp."""

    def post(self, request, pk):
        solicitud = get_object_or_404(ProjectInquiry, pk=pk)
        detalle_url = reverse('admin_panel:solicitud_detalle', args=[solicitud.pk])
        if solicitud.esta_descartada:
            # La ficha ya no muestra el formulario; esto cubre un POST viejo
            # o hecho a mano. Descartar es definitivo.
            messages.error(request, 'La solicitud está descartada: ya no se puede cambiar.')
            return redirect(detalle_url)
        form = SolicitudGestionForm(request.POST, instance=solicitud)
        if not form.is_valid():
            # Se vuelve a pintar el detalle con el formulario y sus errores
            # (antes se redirigía y se perdía lo escrito y el aviso del campo).
            messages.error(request, 'No se pudo guardar: revisa los campos marcados.')
            detalle = SolicitudDetailView()
            detalle.setup(request, pk=pk)
            detalle.object = detalle.get_object()
            return detalle.render_to_response(detalle.get_context_data(gestion_form=form))

        form.save()
        aviso = form.cleaned_data.get('avisar_por')
        if aviso == AVISO_CORREO:
            try:
                enviar_descarte_correo(solicitud)
            except Exception as exc:
                messages.warning(request, f'La solicitud quedó descartada, pero no se pudo enviar el correo: {exc}')
            else:
                messages.success(request, f'Solicitud descartada. Se le avisó a {solicitud.cliente_email}.')
        elif aviso == AVISO_WHATSAPP:
            messages.success(request, 'Solicitud descartada. Abre WhatsApp para enviarle el mensaje al cliente.')
            return redirect(f'{detalle_url}?aviso_descarte={AVISO_WHATSAPP}')
        else:
            messages.success(request, 'Solicitud actualizada.')
        return redirect(detalle_url)


class SolicitudAgendarView(RoleRequiredMixin, View):
    """POST — paso 1 (visita técnica): lleva al formulario de la cita de esta solicitud,
    creándola primero si no tiene ninguna activa (cancelada, o borrada al
    limpiar la agenda). Nunca duplica una cita que ya existe."""

    def post(self, request, pk):
        solicitud = get_object_or_404(_solicitudes_con_relaciones(), pk=pk)
        if solicitud.esta_descartada:
            messages.error(request, 'La solicitud está descartada: no se le puede agendar visita.')
            return redirect('admin_panel:solicitud_detalle', pk=solicitud.pk)
        cita = cita_activa(solicitud)
        if cita is None:
            cita = crear_cita_desde_solicitud(solicitud)
            messages.success(request, 'Cita creada. Elige el lunes y la hora de la visita y guarda.')
        return redirect('admin_panel:cita_editar', pk=cita.pk)
