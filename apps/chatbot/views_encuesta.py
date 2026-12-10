# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/views_encuesta.py
# -----------------------------------------------------------------------------
# N50: ENCUESTA DE SATISFACCIÓN.
# - EncuestaView: POST /chatbot/api/encuesta/ (lo llama static/js/chat.js).
#   A diferencia del chat, este endpoint SÍ exige CSRF (header X-CSRFToken;
#   el token sale de data-csrf en templates/components/chat_widget.html).
#   Cuerpo: {session_id, calificacion 1–10, recomendaria si|tal_vez|no,
#   observaciones (opcional, ≤500), momento}. Respuestas: 201 {ok, reply};
#   400 {error} (dato inválido); 404 (sesión inexistente); 409 (la sesión ya
#   respondió); 413 (cuerpo > 4 KB); 429 (mismo límite de frecuencia del
#   chat, apps/chatbot/limites.py).
# - EncuestaListView (/admin-p8/encuestas/) y EncuestaCSVView
#   (/admin-p8/encuestas.csv): promedio, distribución 1–10, porcentajes de
#   «Sí/Tal vez/No», tabla con filtro de fechas y exportación. Permisos en
#   apps/admin_panel/roles.py ('encuestas', 'encuestas_csv').
# Lógica (cuándo se ofrece, validación, cifras): apps/chatbot/encuestas.py.
# Probar: python manage.py test apps.chatbot.test_encuestas
# =============================================================================
import csv
import json
import logging

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.views import View
from django.views.generic import ListView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin

from . import encuestas, limites
from .models import ChatSession, EncuestaSatisfaccion
from .tablero import _fecha

logger = logging.getLogger(__name__)


def _error(texto: str, status: int) -> JsonResponse:
    return JsonResponse({'error': texto}, status=status)


class EncuestaView(View):
    """POST /chatbot/api/encuesta/ — guarda la encuesta de una sesión."""

    http_method_names = ['post']

    def post(self, request):
        if not limites.permitir_ip(limites.ip_del_cliente(request)):
            return JsonResponse({'error': limites.MENSAJE_DEMASIADOS}, status=429, headers={'Retry-After': '60'})
        if len(request.body or b'') > encuestas.MAX_CUERPO_BYTES:
            return _error('La respuesta es demasiado larga.', 413)
        try:
            cuerpo = json.loads(request.body or b'')
        except (json.JSONDecodeError, ValueError):
            return _error('JSON inválido', 400)
        if not isinstance(cuerpo, dict):
            return _error('JSON inválido', 400)
        session_id = cuerpo.get('session_id')
        if not isinstance(session_id, str) or not session_id:
            return _error('Falta la sesión', 400)
        if not limites.permitir_sesion(session_id):
            return JsonResponse({'error': limites.MENSAJE_DEMASIADOS}, status=429, headers={'Retry-After': '60'})
        try:
            session = ChatSession.objects.get(session_id=session_id)
        except (ChatSession.DoesNotExist, ValueError, ValidationError):
            return _error('Sesión inexistente', 404)
        if encuestas.ya_respondida(session):
            return _error('Esta conversación ya tiene encuesta.', 409)
        respuestas, motivo = encuestas.validar(cuerpo, session)
        if respuestas is None:
            return _error(f'Dato inválido: {motivo}', 400)
        try:
            with transaction.atomic():
                encuestas.guardar(session, respuestas)
        except IntegrityError:
            # Dos envíos casi simultáneos: el segundo choca con la sesión única.
            return _error('Esta conversación ya tiene encuesta.', 409)
        return JsonResponse({'ok': True, 'reply': encuestas.GRACIAS}, status=201)


def _filtros(params) -> dict:
    desde, hasta = _fecha(params.get('desde', '')), _fecha(params.get('hasta', ''))
    if desde and hasta and hasta < desde:
        desde, hasta = hasta, desde
    return {'desde': desde, 'hasta': hasta}


def _encuestas_filtradas(params):
    f = _filtros(params)
    qs = EncuestaSatisfaccion.objects.all()
    if f['desde']:
        qs = qs.filter(fecha__date__gte=f['desde'])
    if f['hasta']:
        qs = qs.filter(fecha__date__lte=f['hasta'])
    return qs.order_by('-fecha', '-pk'), f


class EncuestaListView(PanelViewMixin, ListView):
    """Sección «Encuestas» del panel: cifras arriba y la tabla debajo."""

    template_name = 'chatbot/panel/encuestas.html'
    context_object_name = 'encuestas'
    active_nav_key = 'encuestas'
    paginate_by = 25

    def get_queryset(self):
        return _encuestas_filtradas(self.request.GET)[0]

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        qs, f = _encuestas_filtradas(self.request.GET)
        ctx['resumen'] = encuestas.resumen(qs)
        ctx['filtros'] = {k: v.isoformat() if v else '' for k, v in f.items()}
        params = self.request.GET.copy()
        params.pop('page', None)
        ctx['query_filtros'] = params.urlencode()
        return ctx


class EncuestaCSVView(RoleRequiredMixin, View):
    """Las encuestas del rango (mismo filtro que la tabla) en CSV."""

    def get(self, request):
        qs, f = _encuestas_filtradas(request.GET)
        sufijo = '_'.join(v.isoformat() for v in (f['desde'], f['hasta']) if v) or 'todas'
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = f'attachment; filename="encuestas_{sufijo}.csv"'
        respuesta.write('﻿')  # Excel abre bien las tildes
        escritor = csv.writer(respuesta)
        escritor.writerow(['fecha', 'calificacion', 'recomendaria', 'observaciones', 'momento',
                           'mensajes_cliente', 'solicitud', 'conversacion'])
        for fila in encuestas.filas(qs):
            escritor.writerow([
                fila['fecha'].astimezone().strftime('%Y-%m-%d %H:%M'), fila['calificacion'], fila['recomendaria'],
                _sin_formula(fila['observaciones']), fila['momento'], fila['mensajes_cliente'],
                fila['solicitud_id'] or '',
                request.build_absolute_uri(reverse('admin_panel:conversacion_detalle', args=[fila['sesion_id']])),
            ])
        return respuesta


def _sin_formula(texto: str) -> str:
    """El texto del cliente no se abre como fórmula en Excel."""
    return "'" + texto if texto[:1] in ('=', '+', '-', '@') else texto
