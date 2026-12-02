# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/catalog/views.py
# -----------------------------------------------------------------------------
# Catálogo y parámetros de costo en el panel, con edición en línea (HTMX):
# cada fila tiene vista de lectura (_row), edición (_edit_row) y alta
# (_create_form / _new_trigger). Para agregar un campo editable: modelo +
# forms.py + las plantillas templates/catalog/_item_*.html.
# =============================================================================
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.views import View
from django.views.generic import TemplateView
from django.views.generic.edit import CreateView, UpdateView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin
from apps.catalog import importacion
from apps.catalog.forms import CategoriaItemForm, CatalogItemForm, CostParameterForm
from apps.catalog.models import CategoriaItem, CatalogItem, CostParameter

# ══════════════════════════════════════════════════════════════════════════
# Base reutilizable: "listado con edición inline de fila vía HTMX".
#
# Construida sobre HtmxTemplateMixin (apps/admin_panel/mixins.py) — ese mixin
# resuelve el problema genérico de "página completa vs. fragmento"; estas
# clases de acá resuelven el flujo COMPLETO de una fila editable (ver/editar/
# cancelar/crear/activar-desactivar) sobre ese mecanismo. Los 3 recursos de
# este módulo (CategoriaItem, CatalogItem, CostParameter) son subclases que
# solo fijan `model`/`form_class`/nombres de template — no repiten la lógica
# de fragment-swap. Los módulos de APU/Cotizaciones (fases futuras) pueden
# copiar este mismo patrón de base + subclases delgadas.
#
# Nota de HTML: las filas de edición NO usan <form> (un <form> no es
# contenido válido dentro de <tr>/<tbody> — el parser HTML lo saca fuera de
# la tabla). En su lugar, el botón "Guardar" hace `hx-post` con
# `hx-include="closest tr"` para juntar los inputs de esa fila (incluido el
# {% csrf_token %} embebido como input hidden). El formulario de ALTA sí usa
# <form> porque vive en un <div> fuera de la tabla (ver templates).
# ══════════════════════════════════════════════════════════════════════════

class RowFragmentView(RoleRequiredMixin):
    """Base común de todas las vistas que devuelven UN fragmento de fila
    (nunca una página completa)."""
    model = None
    row_template = None
    row_context_object_name = 'obj'

    def render_row(self, obj, **extra_context):
        html = render_to_string(
            self.row_template,
            {self.row_context_object_name: obj, **extra_context},
            request=self.request,
        )
        return HttpResponse(html)


class RowDetailView(RowFragmentView, View):
    """GET .../<pk>/ — fila en modo lectura. Usado por el botón "Cancelar"
    al salir de edición sin guardar (vuelve a pedir el estado real en BD,
    descartando lo que se haya tipeado)."""

    def get(self, request, pk):
        obj = get_object_or_404(self.model, pk=pk)
        return self.render_row(obj)


class RowEditView(RowFragmentView, UpdateView):
    """GET .../<pk>/editar/ -> fragmento con el formulario de esa fila.
    POST .../<pk>/editar/ -> guarda; responde la fila en modo lectura si es
    válido. Si no, re-muestra el mismo formulario con errores — Django
    re-liga los datos ya tipeados al form automáticamente, no se pierden."""
    form_template = None

    def get_template_names(self):
        return [self.form_template]

    def get_form_kwargs(self):
        # ids únicos por fila: sin esto, editar una fila con el formulario de
        # alta abierto (o dos filas a la vez) repetía id="id_nombre" en la
        # página — un <label for> o aria-describedby apuntaba al campo
        # equivocado.
        kwargs = super().get_form_kwargs()
        kwargs['auto_id'] = f'id_{self.model._meta.model_name}{self.object.pk}_%s'
        return kwargs

    def get_context_data(self, **kwargs):
        # UpdateView expone la instancia como "object" por defecto; los
        # templates de este módulo usan "obj" (mismo nombre que render_row())
        # para no tener dos convenciones distintas entre el GET inicial del
        # formulario y las respuestas de form_valid/form_invalid.
        ctx = super().get_context_data(**kwargs)
        ctx[self.row_context_object_name] = self.object
        return ctx

    def form_valid(self, form):
        self.object = form.save()
        return self.render_row(self.object)

    def form_invalid(self, form):
        html = render_to_string(
            self.form_template,
            {'form': form, self.row_context_object_name: self.object},
            request=self.request,
        )
        return HttpResponse(html)


class RowCreateView(RowFragmentView, CreateView):
    """GET .../nueva/ -> fragmento con formulario vacío (reemplaza el botón
    "+ Agregar").
    POST .../nueva/ -> si es válido, responde en un solo viaje DOS cosas:
    (1) la fila nueva, que se inserta sola ARRIBA de la tabla (justo bajo el
    formulario, que ahora está arriba) vía hx-swap-oob, y (2) el botón
    "+ Agregar" de nuevo — el contenido "normal" de la respuesta, que
    reemplaza el formulario de alta en su hx-target de siempre.
    Si no es válido, re-muestra el formulario con errores.

    La fila va dentro de <template><tbody hx-swap-oob="afterbegin:#...">:
    con "afterbegin" htmx inserta el CONTENIDO del elemento marcado (aquí,
    la <tr> completa), y el <template> evita que el navegador le quite las
    etiquetas de fila/celda al leerla fuera de una tabla. Antes la <tr>
    misma llevaba el hx-swap-oob y se insertaban solo sus celdas sueltas."""
    form_template = None
    trigger_template = None
    tbody_id = None

    def get_template_names(self):
        return [self.form_template]

    def form_valid(self, form):
        self.object = form.save()
        row_html = render_to_string(
            self.row_template,
            {self.row_context_object_name: self.object},
            request=self.request,
        )
        trigger_html = render_to_string(self.trigger_template, {}, request=self.request)
        fila_oob = f'<template><tbody hx-swap-oob="afterbegin:#{self.tbody_id}">{row_html}</tbody></template>'
        return HttpResponse(trigger_html + fila_oob)

    def form_invalid(self, form):
        html = render_to_string(self.form_template, {'form': form}, request=self.request)
        return HttpResponse(html)


class RowNewTriggerView(RowFragmentView, View):
    """GET .../nueva/cancelar/ -> vuelve a mostrar el botón "+ Agregar"
    (usado por el botón Cancelar del formulario de alta)."""
    trigger_template = None

    def get(self, request):
        html = render_to_string(self.trigger_template, {}, request=self.request)
        return HttpResponse(html)


class RowToggleActiveView(RowFragmentView, View):
    """POST .../<pk>/toggle/ -> invierte `activo` y responde la fila
    actualizada. Es "desactivar/activar" (soft), nunca borra el registro —
    los ítems/parámetros pueden estar referenciados por historial o (en
    fases futuras) por APU/cotizaciones ya generadas."""

    def post(self, request, pk):
        obj = get_object_or_404(self.model, pk=pk)
        obj.activo = not obj.activo
        obj.save(update_fields=['activo'])
        return self.render_row(obj)


# ── CategoriaItem ────────────────────────────────────────────────────────

class CategoriaDetailRowView(RowDetailView):
    model = CategoriaItem
    row_template = 'catalog/_categoria_row.html'


class CategoriaEditRowView(RowEditView):
    model = CategoriaItem
    form_class = CategoriaItemForm
    row_template = 'catalog/_categoria_row.html'
    form_template = 'catalog/_categoria_edit_row.html'


class CategoriaCreateRowView(RowCreateView):
    model = CategoriaItem
    form_class = CategoriaItemForm
    row_template = 'catalog/_categoria_row.html'
    form_template = 'catalog/_categoria_create_form.html'
    trigger_template = 'catalog/_categoria_new_trigger.html'
    tbody_id = 'categorias-tbody'


class CategoriaNewTriggerView(RowNewTriggerView):
    trigger_template = 'catalog/_categoria_new_trigger.html'


class CategoriaToggleActiveView(RowToggleActiveView):
    model = CategoriaItem
    row_template = 'catalog/_categoria_row.html'


# ── CatalogItem ───────────────────────────────────────────────────────────

class ItemDetailRowView(RowDetailView):
    model = CatalogItem
    row_template = 'catalog/_item_row.html'


class ItemEditRowView(RowEditView):
    model = CatalogItem
    form_class = CatalogItemForm
    row_template = 'catalog/_item_row.html'
    form_template = 'catalog/_item_edit_row.html'


class ItemCreateRowView(RowCreateView):
    model = CatalogItem
    form_class = CatalogItemForm
    row_template = 'catalog/_item_row.html'
    form_template = 'catalog/_item_create_form.html'
    trigger_template = 'catalog/_item_new_trigger.html'
    tbody_id = 'items-tbody'


class ItemNewTriggerView(RowNewTriggerView):
    trigger_template = 'catalog/_item_new_trigger.html'


class ItemToggleActiveView(RowToggleActiveView):
    model = CatalogItem
    row_template = 'catalog/_item_row.html'


# ── CostParameter ─────────────────────────────────────────────────────────

class ParametroDetailRowView(RowDetailView):
    model = CostParameter
    row_template = 'catalog/_parametro_row.html'


class ParametroEditRowView(RowEditView):
    model = CostParameter
    form_class = CostParameterForm
    row_template = 'catalog/_parametro_row.html'
    form_template = 'catalog/_parametro_edit_row.html'


class ParametroCreateRowView(RowCreateView):
    model = CostParameter
    form_class = CostParameterForm
    row_template = 'catalog/_parametro_row.html'
    form_template = 'catalog/_parametro_create_form.html'
    trigger_template = 'catalog/_parametro_new_trigger.html'
    tbody_id = 'parametros-tbody'


class ParametroNewTriggerView(RowNewTriggerView):
    trigger_template = 'catalog/_parametro_new_trigger.html'


class ParametroToggleActiveView(RowToggleActiveView):
    model = CostParameter
    row_template = 'catalog/_parametro_row.html'


# ══════════════════════════════════════════════════════════════════════════
# Páginas completas (extienden templates/admin_panel/_panel_base.html —
# nav, sidebar, etc. vía PanelViewMixin).
# ══════════════════════════════════════════════════════════════════════════

# Listas paginadas: con muchos ítems la página no debe crecer sin fin.
CATEGORIAS_POR_PAGINA = 10
ITEMS_POR_PAGINA = 15


class CatalogPageView(PanelViewMixin, TemplateView):
    """Página "Catálogo": dos secciones — Categorías e Ítems del catálogo.
    El listado de ítems soporta búsqueda por nombre y filtro por categoría
    vía query params normales (?q=...&categoria=<id>). El formulario los pide
    por htmx y reemplaza solo el bloque de ítems (hx-select), sin recargar."""
    template_name = 'catalog/catalog_page.html'
    active_nav_key = 'catalogo'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        get = self.request.GET
        ctx['categorias'] = Paginator(CategoriaItem.objects.all(), CATEGORIAS_POR_PAGINA).get_page(get.get('pag_cat'))

        items = CatalogItem.objects.select_related('categoria').all()
        query = get.get('q', '').strip()
        categoria_id = get.get('categoria', '').strip()
        if query:
            items = items.filter(Q(nombre__icontains=query) | Q(palabras_clave__icontains=query))
        if categoria_id:
            items = items.filter(categoria_id=categoria_id)
        ctx['items'] = Paginator(items, ITEMS_POR_PAGINA).get_page(get.get('pag'))
        # Cada paginación conserva la búsqueda y la página de la otra lista.
        ctx['qs_para_categorias'] = urlencode({k: v for k, v in {
            'q': query, 'categoria': categoria_id, 'pag': get.get('pag', '')}.items() if v})
        ctx['qs_para_items'] = urlencode({k: v for k, v in {
            'q': query, 'categoria': categoria_id, 'pag_cat': get.get('pag_cat', '')}.items() if v})
        ctx['search_query'] = query
        ctx['categoria_filtro'] = categoria_id
        ctx['todas_las_categorias'] = CategoriaItem.objects.filter(activo=True)
        return ctx


class ParametrosCostoPageView(PanelViewMixin, TemplateView):
    template_name = 'catalog/parametros_costo_page.html'
    active_nav_key = 'parametros_costo'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['parametros'] = CostParameter.objects.all()
        return ctx


# Página del historial de precios de un ítem: los últimos 10 cambios y
# paginación para ver los anteriores.
HISTORIAL_POR_PAGINA = 10


class CatalogItemDetailView(PanelViewMixin, TemplateView):
    """Detalle de un ítem del catálogo: datos + historial de cambios de
    precio (precio anterior → nuevo, del más reciente al más antiguo). El
    historial lo llena solo CatalogItem.save(); aquí solo se consulta."""
    template_name = 'catalog/item_detail.html'
    active_nav_key = 'catalogo'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        item = get_object_or_404(CatalogItem, pk=kwargs['pk'])
        ctx['item'] = item
        ctx['historial'] = Paginator(item.historial_precios.all(), HISTORIAL_POR_PAGINA).get_page(
            self.request.GET.get('pag'))
        return ctx


# ══════════════════════════════════════════════════════════════════════════
# Importación masiva desde CSV (ver apps/catalog/importacion.py). Dos pasos
# en la misma página: subir el archivo -> informe (nuevas, duplicadas con
# la decisión de actualizar o ignorar, filas con error) -> confirmar. El
# análisis se guarda en la sesión entre un paso y otro.
# ══════════════════════════════════════════════════════════════════════════

SESION_IMPORTACION = 'catalogo_importacion'


class ImportarCatalogoView(PanelViewMixin, TemplateView):
    template_name = 'catalog/importar.html'
    active_nav_key = 'catalogo'

    def get(self, request, *args, **kwargs):
        request.session.pop(SESION_IMPORTACION, None)
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if request.POST.get('accion') == 'confirmar':
            return self._confirmar(request)
        return self._analizar(request)

    def _analizar(self, request):
        archivo = request.FILES.get('archivo')
        if not archivo:
            return self.render_to_response(self.get_context_data(error='Elige un archivo CSV.'))
        if not archivo.name.lower().endswith(('.csv', '.txt')):
            return self.render_to_response(self.get_context_data(error='El archivo debe ser .csv.'))
        if archivo.size > importacion.MAX_BYTES:
            return self.render_to_response(self.get_context_data(error='El archivo pesa más de 2 MB.'))
        try:
            analisis = importacion.analizar_csv(archivo.read())
        except ValueError as exc:
            return self.render_to_response(self.get_context_data(error=str(exc)))
        analisis['archivo'] = archivo.name
        request.session[SESION_IMPORTACION] = analisis
        return self.render_to_response(self.get_context_data(analisis=analisis))

    def _confirmar(self, request):
        analisis = request.session.pop(SESION_IMPORTACION, None)
        if not analisis:
            messages.error(request, 'La importación expiró o ya se aplicó. Vuelve a subir el archivo.')
            return redirect('admin_panel:catalogo_importar')
        filas = {d['fila'] for d in analisis['duplicadas']
                 if request.POST.get(f"decision-{d['fila']}") == 'actualizar'}
        resumen = importacion.importar(analisis, filas)
        return self.render_to_response(self.get_context_data(resumen=resumen, analisis=analisis))


class PlantillaCatalogoCSVView(RoleRequiredMixin, View):
    """GET — CSV de ejemplo con las columnas que espera la importación."""

    def get(self, request):
        respuesta = HttpResponse(importacion.plantilla_csv(), content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="plantilla_catalogo.csv"'
        return respuesta
