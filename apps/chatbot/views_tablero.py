# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/views_tablero.py
# -----------------------------------------------------------------------------
# TABLERO DE GESTIÓN del panel (/admin-p8/tablero/) e INFORME SEMANAL
# imprimible (/admin-p8/tablero/informe/). Acceso: Administrador y Asesor
# (PERMISOS en apps/admin_panel/roles.py: tablero, tablero_informe,
# tablero_quejas_csv, tablero_sugerencia, tablero_resumen_ia); el
# Trabajador experto no entra.
# - Métricas: apps/chatbot/tablero.py. Sugerencias: apps/chatbot/sugerencias.py.
# - Periodo: ?semana=AAAA-MM-DD (se toma el lunes) o ?desde=&hasta= (libre).
# - Quejas: filtros ?tipo= y ?nivel=; exportación CSV con los mismos filtros.
# - Resumen con IA: solo si INFORME_RESUMEN_IA=True y la nube está
#   configurada; recibe SOLO cifras (tablero.numeros_sin_datos_personales).
# Plantillas: templates/chatbot/panel/tablero.html, informe_semanal.html y
# _tablero_metricas.html (común a las dos).
# - Gráficos (dic-2026): apps/chatbot/tablero_graficos.py arma `g` (SVG) con
#   las métricas y los datos nuevos (serie diaria, actividad día-hora,
#   kpis con variación, consumo de la nube). Meta del medidor de tiempo:
#   settings.TABLERO_META_P50_S (segundos, 3 por defecto).
# Probar: python manage.py test apps.chatbot.test_tablero
# =============================================================================
import csv
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.http import urlencode
from django.views import View
from django.views.generic import TemplateView

from apps.core.url_publica import url_absoluta
from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin

from . import sugerencias as sg
from . import tablero as t
from . import tablero_graficos as tg
from .engine import llm_cliente
from .engine import quejas as q
from .models import SugerenciaSemanal

logger = logging.getLogger(__name__)

SISTEMA_RESUMEN = (
    "Eres analista del chat de atención de p8, constructora de Popayán (Colombia). Recibes SOLO cifras "
    "de una semana en JSON. Escribe en español de Colombia un resumen de 4 a 6 frases para el equipo: qué "
    "mejoró, qué empeoró y qué revisar primero. No inventes cifras ni nombres; usa solo las del JSON."
)


def ia_disponible() -> bool:
    return (bool(getattr(settings, 'INFORME_RESUMEN_IA', False))
            and llm_cliente.proveedor() == llm_cliente.PROVEEDOR_NUBE and llm_cliente.nube_configurada())


def _filtros_quejas(params) -> dict:
    tipo, nivel = params.get('tipo', ''), params.get('nivel', '')
    return {'tipo': tipo if tipo in q.TIPOS else '', 'nivel': nivel if nivel in q.NIVELES else ''}


def _params_rango(rango: t.Rango) -> str:
    if rango.es_semana:
        return urlencode({'semana': rango.desde.isoformat()})
    return urlencode({'desde': rango.desde.isoformat(), 'hasta': rango.hasta.isoformat()})


def contexto_tablero(params, defecto=None) -> dict:
    rango = t.rango_de(params, defecto)
    metricas = t.calcular(rango)
    anterior = t.calcular(rango.anterior())
    filtros = _filtros_quejas(params)
    sugerencias = sg.generar(rango, metricas)
    meta_p50_s = float(getattr(settings, 'TABLERO_META_P50_S', 3) or 3)
    serie = t.serie_diaria(rango)
    actividad = t.matriz_dia_hora(rango)
    nube = t.consumo_nube(rango)
    graficos = tg.construir(metricas, anterior, serie, actividad, nube, t.respuestas_por_origen(rango),
                            _params_rango(rango), filtros, meta_p50_s)
    return {
        'rango': rango, 'm': metricas, 'anterior': anterior,
        'comparacion': t.resumen_comparado(metricas, anterior),
        'sugerencias': sugerencias,
        'tarjetas_sugerencias': tg.tarjetas_sugerencias(sugerencias),
        'serie': serie, 'actividad': actividad, 'nube': nube, 'g': graficos,
        'kpis': t.kpis(metricas, anterior),
        'meta_p50_s': meta_p50_s,
        'rangos_rapidos': tg.rangos_rapidos(rango),
        'umbrales': sg.umbrales(),
        'ultimas_quejas': t.ultimas_quejas(rango, **filtros),
        'filtros_quejas': filtros,
        'opciones_tipo': [(x, q.ETIQUETAS[x]) for x in q.TIPOS],
        'opciones_nivel': [(x, x.capitalize()) for x in q.NIVELES],
        'params_rango': _params_rango(rango),
        'params_anterior': _params_rango(rango.anterior()),
        'params_siguiente': _params_rango(rango.siguiente()),
        'estados_sugerencia': SugerenciaSemanal.Estado.choices,
        'ia_disponible': ia_disponible(),
    }


class TableroView(PanelViewMixin, TemplateView):
    template_name = 'chatbot/panel/tablero.html'
    active_nav_key = 'tablero'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(contexto_tablero(self.request.GET))
        return ctx


class InformeSemanalView(PanelViewMixin, TemplateView):
    """Página imprimible. Sin periodo en la URL: la última semana completa."""
    template_name = 'chatbot/panel/informe_semanal.html'
    active_nav_key = 'tablero'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        defecto = t.semana_anterior_completa().desde
        ctx.update(contexto_tablero(self.request.GET, defecto))
        ctx['resumen_ia'] = (self.request.session.get('resumen_ia') or {}).get(ctx['params_rango'], '')
        return ctx


class QuejasCSVView(RoleRequiredMixin, View):
    """Todas las quejas del periodo (con los filtros) en CSV, enmascaradas."""

    def get(self, request):
        rango = t.rango_de(request.GET)
        filtros = _filtros_quejas(request.GET)
        filas = t.filas_quejas(t.mensajes_queja(rango, **filtros).order_by('-timestamp', '-pk'))
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = f'attachment; filename="quejas_{rango.desde}_{rango.hasta}.csv"'
        respuesta.write('﻿')  # Excel abre bien las tildes
        escritor = csv.writer(respuesta)
        escritor.writerow(['fecha', 'tipo', 'nivel', 'extracto', 'estado_alerta', 'conversacion'])
        for f in filas:
            escritor.writerow([f['fecha'].astimezone().strftime('%Y-%m-%d %H:%M'), f['tipo_etiqueta'], f['nivel'],
                               f['extracto'], f['estado'],
                               url_absoluta(request, reverse('admin_panel:conversacion_detalle',
                                                                  args=[f['sesion_id']]))])
        return respuesta


class SugerenciaGestionView(RoleRequiredMixin, View):
    """POST: marcar una sugerencia como aplicada, descartada o nueva, con nota."""
    http_method_names = ['post']

    def post(self, request, pk):
        sugerencia = get_object_or_404(SugerenciaSemanal, pk=pk)
        if sg.marcar(sugerencia, request.POST.get('estado', ''), request.user, request.POST.get('nota', '')):
            messages.success(request, f'Sugerencia {sugerencia.regla} marcada como '
                                      f'«{sugerencia.get_estado_display().lower()}».')
        else:
            messages.error(request, 'Ese estado no existe.')
        return redirect(f"{reverse('admin_panel:tablero')}?{urlencode({'semana': sugerencia.semana.isoformat()})}")


class ResumenIAView(RoleRequiredMixin, View):
    """POST: redacta el resumen del informe con el modelo (solo cifras)."""
    http_method_names = ['post']

    def post(self, request):
        rango = t.rango_de(request.POST)
        destino = f"{reverse('admin_panel:tablero_informe')}?{_params_rango(rango)}"
        if not ia_disponible():
            messages.info(request, 'El resumen con IA no está disponible.')
            return redirect(destino)
        numeros = json.dumps(t.numeros_sin_datos_personales(t.calcular(rango)), ensure_ascii=False, default=str)
        respuesta = llm_cliente.completar(SISTEMA_RESUMEN, numeros, tarea='resumen_informe',
                                          sistema_nube=SISTEMA_RESUMEN, mensaje_nube=numeros, max_tokens=400,
                                          temperatura=0.2, marcar_traza=False, en_turno=False)
        if respuesta is None or not (respuesta.texto or '').strip():
            messages.error(request, 'No se pudo redactar el resumen en este momento. Intenta más tarde.')
            return redirect(destino)
        guardados = dict(request.session.get('resumen_ia') or {})
        guardados[_params_rango(rango)] = respuesta.texto.strip()[:3000]
        request.session['resumen_ia'] = guardados
        return redirect(destino)
