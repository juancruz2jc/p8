# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/views_alertas.py
# -----------------------------------------------------------------------------
# Pantalla "Alertas" del panel (/admin-p8/alertas/): alertas de conversación
# (quejas, reclamos, abandono, pedidos de persona). Acceso: Administrador y
# Asesor (PERMISOS en apps/admin_panel/roles.py: alertas, alerta_detalle,
# alerta_gestion); el Trabajador experto no entra. Rutas en
# apps/admin_panel/urls.py; plantillas en templates/chatbot/panel/alerta_*.
# - Al abrir el listado se crean las alertas de abandono pendientes
#   (alertas.sincronizar_abandonos: el abandono se calcula al leer).
# - Filtros: tipo, subtipo (tipo de queja), estado, nivel y fechas
#   (creación). Orden: nivel (alto primero) y fecha (reciente primero).
# - Cambio de estado y notas: AlertaGestionView (POST), con historial.
# Probar: python manage.py test apps.chatbot.test_alertas
# =============================================================================
from datetime import date

from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import ListView, TemplateView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin

from . import alertas
from .conversaciones import etiqueta_ultimo_paso, transcripcion
from .engine import quejas
from .models import AlertaConversacion, ChatSession
from .privacidad import autorizo_datos


def _fecha(valor: str):
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


def filtrar(qs, f: dict):
    if f['tipo']:
        qs = qs.filter(tipo=f['tipo'])
    if f['subtipo']:
        qs = qs.filter(subtipo=f['subtipo'])
    if f['estado']:
        qs = qs.filter(estado=f['estado'])
    if f['nivel']:
        qs = qs.filter(nivel=f['nivel'])
    if f['desde']:
        qs = qs.filter(creada__date__gte=f['desde'])
    if f['hasta']:
        qs = qs.filter(creada__date__lte=f['hasta'])
    return qs


def contadores() -> dict:
    """Nuevas, en revisión y resueltas, y alertas por tipo de queja."""
    E = AlertaConversacion.Estado
    totales = AlertaConversacion.objects.aggregate(
        nuevas=Count('pk', filter=Q(estado=E.NUEVA)),
        en_revision=Count('pk', filter=Q(estado=E.EN_REVISION)),
        resueltas=Count('pk', filter=Q(estado=E.RESUELTA)),
        descartadas=Count('pk', filter=Q(estado=E.DESCARTADA)),
    )
    por_subtipo = dict(AlertaConversacion.objects.exclude(subtipo='').values_list('subtipo')
                       .annotate(n=Count('pk')).values_list('subtipo', 'n'))
    totales['por_tipo_queja'] = [(t, quejas.ETIQUETAS[t], por_subtipo.get(t, 0)) for t in quejas.TIPOS
                                 if por_subtipo.get(t)]
    return totales


class AlertaListView(PanelViewMixin, ListView):
    template_name = 'chatbot/panel/alerta_list.html'
    context_object_name = 'alertas'
    active_nav_key = 'alertas'
    paginate_by = 25

    def filtros(self) -> dict:
        g = self.request.GET
        tipo, subtipo, estado, nivel = (g.get(k, '') for k in ('tipo', 'subtipo', 'estado', 'nivel'))
        return {
            'tipo': tipo if tipo in AlertaConversacion.Tipo.values else '',
            'subtipo': subtipo if subtipo in quejas.TIPOS else '',
            'estado': estado if estado in AlertaConversacion.Estado.values else '',
            'nivel': nivel if nivel in AlertaConversacion.Nivel.values else '',
            'desde': _fecha(g.get('desde', '')),
            'hasta': _fecha(g.get('hasta', '')),
        }

    def get(self, request, *args, **kwargs):
        alertas.sincronizar_abandonos()
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = AlertaConversacion.objects.select_related('sesion', 'atendida_por')
        return filtrar(qs, self.filtros()).order_by('-peso_nivel', '-creada', '-pk')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        f = self.filtros()
        ctx['filtros'] = {**f, 'desde': f['desde'].isoformat() if f['desde'] else '',
                          'hasta': f['hasta'].isoformat() if f['hasta'] else ''}
        ctx['opciones_tipo'] = AlertaConversacion.Tipo.choices
        ctx['opciones_subtipo'] = [(t, quejas.ETIQUETAS[t]) for t in quejas.TIPOS]
        ctx['opciones_estado'] = AlertaConversacion.Estado.choices
        ctx['opciones_nivel'] = AlertaConversacion.Nivel.choices
        ctx['contadores'] = contadores()
        params = self.request.GET.copy()
        params.pop('page', None)
        ctx['query_filtros'] = params.urlencode()
        return ctx


class AlertaDetailView(PanelViewMixin, TemplateView):
    """La alerta (motivo, nivel, estado, notas, historial) y la conversación
    completa (con ocultamiento si el cliente no autorizó sus datos)."""
    template_name = 'chatbot/panel/alerta_detail.html'
    active_nav_key = 'alertas'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        alerta = get_object_or_404(AlertaConversacion.objects.select_related('sesion', 'atendida_por'),
                                   pk=kwargs['pk'])
        sesion = ChatSession.con_resultado_actual().get(pk=alerta.sesion_id)
        ctx['alerta'] = alerta
        ctx['conversacion'] = sesion
        ctx['etiqueta_paso'] = etiqueta_ultimo_paso(sesion.ultimo_paso)
        ctx['mensajes'] = transcripcion(sesion)
        ctx['quejas_cliente'] = list(sesion.messages.filter(role='user', es_queja=True).order_by('timestamp'))
        ctx['autorizo_datos'] = autorizo_datos(sesion)
        ctx['eventos'] = list(alerta.eventos.select_related('usuario'))
        ctx['otras_alertas'] = list(sesion.alertas.exclude(pk=alerta.pk))
        ctx['opciones_estado'] = AlertaConversacion.Estado.choices
        ctx['etiqueta_queja_sesion'] = quejas.ETIQUETAS.get(sesion.queja_tipo, '')
        return ctx


class AlertaGestionView(RoleRequiredMixin, View):
    """POST: cambio de estado y/o nota. Queda en el historial de la alerta."""
    http_method_names = ['post']

    def post(self, request, pk):
        alerta = get_object_or_404(AlertaConversacion, pk=pk)
        estado = request.POST.get('estado', '')
        nota = (request.POST.get('nota', '') or '').strip()[:2000]
        if estado and estado not in AlertaConversacion.Estado.values:
            messages.error(request, 'Ese estado no existe.')
            return redirect('admin_panel:alerta_detalle', pk=alerta.pk)
        cambio = alertas.cambiar_estado(alerta, estado, request.user, nota) if estado else False
        if not estado and nota:
            alertas.agregar_nota(alerta, nota, request.user)
        if cambio:
            messages.success(request, f'Alerta en estado «{alerta.get_estado_display()}».')
        elif nota:
            messages.success(request, 'Nota agregada.')
        else:
            messages.info(request, 'No hubo cambios.')
        return redirect('admin_panel:alerta_detalle', pk=alerta.pk)
