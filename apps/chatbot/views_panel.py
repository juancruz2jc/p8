# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/views_panel.py
# -----------------------------------------------------------------------------
# Pantalla "Conversaciones" del panel (/admin-p8/conversaciones/): TODAS las
# sesiones del chatbot, terminen o no en solicitud. Mismo acceso que el resto
# del panel (PanelViewMixin). Rutas en apps/admin_panel/urls.py; plantillas
# en templates/chatbot/panel/.
# - Filtro nuevo: léelo en ConversacionListView.get_queryset, pásalo al
#   contexto (filtros) y agrega el control en conversacion_list.html.
# - "Abandonada" se calcula al leer (ChatSession.con_resultado_actual).
# - "Otras interacciones de este cliente": apps/chatbot/clientes.py.
# Probar: python manage.py test apps.chatbot.test_conversaciones
# - N56: filtro ?origen= y etiqueta «Piloto»/«Demo» (apps/core/origen.py).
# =============================================================================
from datetime import date

from django.conf import settings
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from django.views.generic import ListView, TemplateView

from apps.admin_panel.mixins import PanelViewMixin
from apps.core import origen as origen_mod

from .clientes import contacto_de_sesion, interacciones_del_cliente
from .conversaciones import etiqueta_ultimo_paso, transcripcion
from .models import ChatMessage, ChatSession
from .privacidad import autorizo_datos

NIVELES = ('Prioritario', 'Calificado', 'Explorador', 'Curioso')
SIN_NIVEL = 'sin_nivel'


def _fecha(valor: str):
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


class ConversacionListView(PanelViewMixin, ListView):
    """Listado con filtros por resultado, nivel, último paso y fechas
    (inicio de la conversación), búsqueda y paginación. Más reciente
    actividad primero."""
    template_name = 'chatbot/panel/conversacion_list.html'
    context_object_name = 'conversaciones'
    active_nav_key = 'conversaciones'
    paginate_by = 25

    def filtros(self) -> dict:
        g = self.request.GET
        resultado = g.get('resultado', '')
        nivel = g.get('nivel', '')
        return {
            'resultado': resultado if resultado in ChatSession.Resultado.values else '',
            'nivel': nivel if nivel in (*NIVELES, SIN_NIVEL) else '',
            'paso': g.get('paso', '').strip()[:50],
            'desde': _fecha(g.get('desde', '')),
            'hasta': _fecha(g.get('hasta', '')),
            'q': g.get('q', '').strip()[:100],
            'origen': origen_mod.leer_filtro(self.request),  # N56
        }

    def get_queryset(self):
        f = self.filtros()
        qs = origen_mod.filtrar(ChatSession.con_resultado_actual(), f['origen'])
        if f['resultado']:
            qs = qs.filter(resultado_actual=f['resultado'])
        if f['nivel'] == SIN_NIVEL:
            qs = qs.filter(nivel='')
        elif f['nivel']:
            qs = qs.filter(nivel=f['nivel'])
        if f['paso']:
            qs = qs.filter(ultimo_paso=f['paso'])
        if f['desde']:
            qs = qs.filter(created_at__date__gte=f['desde'])
        if f['hasta']:
            qs = qs.filter(created_at__date__lte=f['hasta'])
        if f['q']:
            q = f['q']
            ids = ChatMessage.objects.filter(
                Q(content__icontains=q) | Q(display_content__icontains=q)
            ).values('session_id')
            qs = qs.filter(
                Q(pk__in=ids) | Q(inquiries__cliente_nombre__icontains=q)
                | Q(inquiries__cliente_telefono__icontains=q) | Q(inquiries__cliente_email__icontains=q)
            ).distinct()
        return qs.annotate(num_mensajes=Count('messages', distinct=True)).order_by('-updated_at', '-pk')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        for c in ctx['conversaciones']:
            c.etiqueta_paso = etiqueta_ultimo_paso(c.ultimo_paso)
            c.solicitud = c.inquiries.order_by('-fecha_creacion').first() if c.tiene_solicitud else None
        f = self.filtros()
        ctx['filtros'] = {**f, 'desde': f['desde'].isoformat() if f['desde'] else '',
                          'hasta': f['hasta'].isoformat() if f['hasta'] else ''}
        ctx['opciones_resultado'] = ChatSession.Resultado.choices
        ctx['opciones_origen'] = origen_mod.OPCIONES_FILTRO
        ctx['opciones_nivel'] = [(n, n) for n in NIVELES] + [(SIN_NIVEL, 'Sin nivel')]
        pasos = (ChatSession.objects.exclude(ultimo_paso='')
                 .values_list('ultimo_paso', flat=True).distinct().order_by('ultimo_paso'))
        ctx['opciones_paso'] = sorted(((p, etiqueta_ultimo_paso(p)) for p in pasos), key=lambda x: x[1])
        # Los filtros actuales como query string, para no perderlos al paginar.
        params = self.request.GET.copy()
        params.pop('page', None)
        ctx['query_filtros'] = params.urlencode()
        ctx['abandono_minutos'] = getattr(settings, 'CHATBOT_ABANDONO_MINUTOS', 30)
        return ctx


class ConversacionDetailView(PanelViewMixin, TemplateView):
    """Transcripción completa (con ocultamiento si no autorizó datos),
    solicitud si existe y otras interacciones del mismo cliente."""
    template_name = 'chatbot/panel/conversacion_detail.html'
    active_nav_key = 'conversaciones'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        sesion = get_object_or_404(ChatSession.con_resultado_actual(), pk=kwargs['pk'])
        ctx['conversacion'] = sesion
        ctx['etiqueta_paso'] = etiqueta_ultimo_paso(sesion.ultimo_paso)
        ctx['mensajes'] = transcripcion(sesion)
        ctx['autorizo_datos'] = autorizo_datos(sesion)
        from .conversaciones import preguntas_sin_responder
        ctx['preguntas_sin_responder'] = preguntas_sin_responder(sesion)
        ctx['solicitudes'] = list(sesion.inquiries.order_by('-fecha_creacion'))
        ctx['metricas'] = sesion.messages.filter(role='assistant').aggregate(
            respuestas=Count('pk'), duracion_media=Avg('duracion_ms'),
            reglas=Count('pk', filter=Q(origen=ChatMessage.Origen.REGLAS)),
            validador=Count('pk', filter=Q(origen=ChatMessage.Origen.VALIDADOR)),
            llm_local=Count('pk', filter=Q(origen=ChatMessage.Origen.LLM_LOCAL)),
            llm_nube=Count('pk', filter=Q(origen=ChatMessage.Origen.LLM_NUBE)),
            respaldo=Count('pk', filter=Q(origen=ChatMessage.Origen.RESPALDO)),
            descartes=Count('pk', filter=~Q(motivo_descarte='')),
        )
        celular, correo = contacto_de_sesion(sesion)
        ctx['tiene_contacto'] = bool(celular or correo)
        ctx['interacciones'] = interacciones_del_cliente(celular, correo, excluir_sesion=sesion)
        return ctx
