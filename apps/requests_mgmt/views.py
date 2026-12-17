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
# - Historial (bloque "Historial" de la ficha): abrir la ficha por primera vez
#   registra "revisada"; cambiar el estado a mano, "contactada"/"descartada"
#   (apps/requests_mgmt/eventos.py). "Revisada" solo cuenta si la abre un
#   Administrador o un Asesor.
# - Roles (apps/admin_panel/roles.py): el Trabajador experto solo lee la
#   ficha; el Asesor gestiona pero no descarta (solo el Administrador).
# - Perfil del cliente y prioridad estratégica: filtros ?perfil= y
#   ?prioridad= del listado; la prioridad "alta" va primero en el orden.
#   Corrección a mano: SolicitudPerfilView (Administrador y Asesor), que
#   deja el origen en "manual", recalcula la prioridad
#   (requests_mgmt/prioridad.py) y registra "perfil_modificado".
# Probar: python manage.py test apps.requests_mgmt
# - N56: filtro ?origen=, etiqueta y sin WhatsApp al cliente en piloto/demo.
# =============================================================================
from urllib.parse import quote

from django.contrib import messages
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, ListView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin, exigir
from apps.admin_panel.roles import puede
from apps.agenda.services import crear_cita_desde_solicitud
from apps.core import origen as origen_mod
from apps.portal.models import ProjectInquiry
from apps.quotations.telefono import formatear_telefono_whatsapp
from apps.requests_mgmt.flujo import (
    CLAVES_PASOS, calcular_flujo, cita_activa, contexto_flujo, cotizaciones, siguiente_paso,
    solicitudes_con_relaciones, titulo_paso, visita_por_coordinar,
)
from apps.requests_mgmt.avisos import (
    AVISO_CORREO, AVISO_WHATSAPP, enviar_descarte_correo, mensaje_descarte, url_whatsapp_descarte,
)
from apps.requests_mgmt.eventos import registrar_evento, registrar_evento_unico
from apps.requests_mgmt.forms import SolicitudGestionForm, SolicitudPerfilForm
from apps.requests_mgmt.prioridad import prioridad_de_solicitud
from apps.requests_mgmt.models import EventoSolicitud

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
        por_defecto = 'todas' if (self.get_paso_filtro() or self.get_visita_filtro()) else 'pendiente'
        estado = self.request.GET.get('estado', por_defecto)
        return estado if estado in dict(FILTROS_ESTADO) else por_defecto

    def get_queryset(self):
        qs = origen_mod.filtrar(_solicitudes_con_relaciones(), origen_mod.leer_filtro(self.request))  # N56
        estado = self.get_estado_filtro()
        if estado != 'todas':
            qs = qs.filter(estado=estado)
        paso = self.get_paso_filtro()
        if paso:
            # El paso se calcula en Python (ver flujo.py): se filtra por pk.
            pks = [s.pk for s in qs if (sig := siguiente_paso(calcular_flujo(s))) and sig.clave == paso]
            qs = _solicitudes_con_relaciones().filter(pk__in=pks)
        if self.get_visita_filtro():
            # Visitas por coordinar (N14): sin fecha; se calcula en Python (flujo.py).
            pks = [s.pk for s in qs if visita_por_coordinar(s)]
            qs = _solicitudes_con_relaciones().filter(pk__in=pks)
        if self.request.GET.get('urgencia') == 'critica':
            qs = qs.filter(urgencia_detectada=ProjectInquiry.Urgencia.CRITICA)
        perfil = self.get_perfil_filtro()
        if perfil:
            qs = qs.filter(perfil_cliente=perfil)
        prioridad = self.get_prioridad_filtro()
        if prioridad:
            qs = qs.filter(prioridad_estrategica=prioridad)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(cliente_nombre__icontains=q) | Q(cliente_telefono__icontains=q)
                | Q(cliente_email__icontains=q) | Q(ubicacion_municipio__icontains=q)
                | Q(direccion__icontains=q) | Q(descripcion__icontains=q)
                | Q(referencia__icontains=q) | Q(departamento__icontains=q)
            )
        # Orden: 1) urgencia crítica; 2) prioridad estratégica alta (empresa,
        # entidad pública u oportunidad grande); 3) entre las pendientes,
        # mayor puntaje (las antiguas, "Sin calificar", al final de las
        # pendientes); 4) la más reciente. La prioridad estratégica entra
        # DESPUÉS de lo urgente: una gotera urgente sigue arriba.
        return qs.annotate(
            prioridad=Case(
                When(urgencia_detectada=ProjectInquiry.Urgencia.CRITICA, then=Value(0)),
                default=Value(1), output_field=IntegerField(),
            ),
            estrategica_orden=Case(
                When(prioridad_estrategica=ProjectInquiry.PrioridadEstrategica.ALTA, then=Value(0)),
                default=Value(1), output_field=IntegerField(),
            ),
            puntaje_orden=Case(
                When(estado=ProjectInquiry.EstadoSolicitud.PENDIENTE, then=Coalesce('puntaje', Value(0))),
                default=Value(-1), output_field=IntegerField(),
            ),
        ).order_by('prioridad', 'estrategica_orden', '-puntaje_orden', '-fecha_creacion')

    def get_visita_filtro(self) -> bool:
        return self.request.GET.get('visita') == 'por_coordinar'

    def get_perfil_filtro(self) -> str:
        perfil = self.request.GET.get('perfil', '')
        return perfil if perfil in ProjectInquiry.PerfilCliente.values else ''

    def get_prioridad_filtro(self) -> str:
        prioridad = self.request.GET.get('prioridad', '')
        return prioridad if prioridad in ProjectInquiry.PrioridadEstrategica.values else ''

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        for solicitud in ctx['solicitudes']:
            solicitud.siguiente = siguiente_paso(calcular_flujo(solicitud))
            solicitud.por_coordinar = visita_por_coordinar(solicitud)
        ctx['visita_filtro'] = self.get_visita_filtro()
        ctx['visitas_por_coordinar'] = sum(
            1 for s in _solicitudes_con_relaciones().exclude(estado='descartado') if visita_por_coordinar(s))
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
        ctx['perfil_filtro'] = self.get_perfil_filtro()
        ctx['prioridad_filtro'] = self.get_prioridad_filtro()
        ctx['perfiles_cliente'] = ProjectInquiry.PerfilCliente.choices
        ctx['prioridades'] = ProjectInquiry.PrioridadEstrategica.choices
        ctx['origen_filtro'] = origen_mod.leer_filtro(self.request)
        ctx['opciones_origen'] = origen_mod.OPCIONES_FILTRO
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
        # La primera vez que la abre alguien que la atiende (Administrador o
        # Asesor; el experto solo la consulta) cuenta como la revisión.
        if puede(self.request.user, 'solicitud_marcar_revisada'):
            registrar_evento_unico(solicitud, EventoSolicitud.Tipo.REVISADA, usuario=self.request.user)
        ctx['eventos'] = list(solicitud.eventos.select_related('usuario'))
        ctx['cambios_cliente'] = list(solicitud.cambios_cliente.all())  # N23
        ctx['flujo'] = contexto_flujo(solicitud, pagina='solicitud')
        ctx['cita'] = ctx['flujo']['cita']
        ctx['apus'] = list(solicitud.apus.all())
        ctx['cotizaciones'] = cotizaciones(solicitud)
        # Mensajes del chat como los vio el cliente (label del botón, no el
        # value interno del árbol). La sesión puede no existir si se borró.
        ctx['conversacion'] = (
            solicitud.session.get_history() if solicitud.session_id else solicitud.conversacion_chatbot
        )
        # Lo que el cliente preguntó y el chat no supo responder (respaldo).
        from apps.chatbot.conversaciones import preguntas_sin_responder
        ctx['preguntas_sin_responder'] = preguntas_sin_responder(solicitud.session if solicitud.session_id else None)
        ctx['gestion_form'] = kwargs.get('gestion_form') or SolicitudGestionForm(
            instance=solicitud, permitir_descarte=puede(self.request.user, 'solicitud_descartar'))
        if puede(self.request.user, 'solicitud_perfil'):
            ctx['perfil_form'] = SolicitudPerfilForm(initial={'perfil_cliente': solicitud.perfil_cliente})

        telefono = formatear_telefono_whatsapp(solicitud.cliente_telefono)
        if origen_mod.es_simulado(solicitud):
            # N56: piloto/demo sin WhatsApp (None tapa el del contexto global, que es el de la empresa).
            ctx['whatsapp_url'] = None
        elif telefono:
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
        # Descartar es definitivo: solo el Administrador (el Asesor ni ve la opción).
        if request.POST.get('estado') == ProjectInquiry.EstadoSolicitud.DESCARTADO:
            exigir(request, 'solicitud_descartar')
        form = SolicitudGestionForm(request.POST, instance=solicitud,
                                    permitir_descarte=puede(request.user, 'solicitud_descartar'))
        if not form.is_valid():
            # Se vuelve a pintar el detalle con el formulario y sus errores
            # (antes se redirigía y se perdía lo escrito y el aviso del campo).
            messages.error(request, 'No se pudo guardar: revisa los campos marcados.')
            detalle = SolicitudDetailView()
            detalle.setup(request, pk=pk)
            detalle.object = detalle.get_object()
            return detalle.render_to_response(detalle.get_context_data(gestion_form=form))

        estado_anterior = ProjectInquiry.objects.filter(pk=solicitud.pk).values_list('estado', flat=True).first()
        form.save()
        aviso = form.cleaned_data.get('avisar_por')
        if solicitud.estado != estado_anterior:
            if solicitud.estado == ProjectInquiry.EstadoSolicitud.CONTACTADO:
                registrar_evento(solicitud, EventoSolicitud.Tipo.CONTACTADA, usuario=request.user,
                                 detalle='Marcada a mano en la ficha')
            elif solicitud.estado == ProjectInquiry.EstadoSolicitud.DESCARTADO:
                registrar_evento(solicitud, EventoSolicitud.Tipo.DESCARTADA, usuario=request.user,
                                 detalle={AVISO_CORREO: 'Se le avisó por correo',
                                          AVISO_WHATSAPP: 'Se le avisó por WhatsApp'}.get(aviso, 'Sin aviso al cliente'))
        if aviso == AVISO_CORREO:
            try:
                enviar_descarte_correo(solicitud, usuario=request.user)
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


class SolicitudPerfilView(RoleRequiredMixin, View):
    """POST — el Administrador o el Asesor corrige el perfil del cliente.
    Queda con origen "manual", se recalcula la prioridad estratégica y se
    registra "perfil_modificado" en el Historial. No cambia el puntaje ni
    ningún precio."""

    def post(self, request, pk):
        solicitud = get_object_or_404(ProjectInquiry, pk=pk)
        detalle_url = reverse('admin_panel:solicitud_detalle', args=[solicitud.pk])
        form = SolicitudPerfilForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'Elige un perfil de la lista.')
            return redirect(detalle_url)
        nuevo = form.cleaned_data['perfil_cliente']
        if nuevo == solicitud.perfil_cliente:
            messages.info(request, 'El perfil ya era ese: no se cambió nada.')
            return redirect(detalle_url)
        anterior = solicitud.get_perfil_cliente_display()
        prioridad_anterior = solicitud.prioridad_estrategica
        solicitud.perfil_cliente = nuevo
        solicitud.perfil_origen = ProjectInquiry.PerfilOrigen.MANUAL
        solicitud.prioridad_estrategica = prioridad_de_solicitud(solicitud)
        solicitud.save(update_fields=['perfil_cliente', 'perfil_origen', 'prioridad_estrategica'])
        detalle = f'De «{anterior}» a «{solicitud.get_perfil_cliente_display()}»'
        if solicitud.prioridad_estrategica != prioridad_anterior:
            detalle += f'; prioridad estratégica: {solicitud.get_prioridad_estrategica_display().lower()}'
        registrar_evento(solicitud, EventoSolicitud.Tipo.PERFIL_MODIFICADO, usuario=request.user, detalle=detalle)
        messages.success(request, 'Perfil del cliente actualizado.')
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
