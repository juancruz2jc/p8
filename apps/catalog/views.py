from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView
from django.views.generic.edit import CreateView, UpdateView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin
from apps.admin_panel.roles import ADMIN_GROUP
from apps.catalog.forms import CategoriaItemForm, CatalogItemForm, CostParameterForm
from apps.catalog.models import CategoriaItem, CatalogItem, CostParameter, PriceHistory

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
    (nunca una página completa). Solo Administrador Principal puede crear/
    editar/activar-desactivar (Anexo 1, Fase 2b: el Trabajador ve los
    listados completos pero no puede escribir — bloqueado acá con 403
    explícito si entra por URL directa, y oculto en la UI vía `can_write`
    en las páginas de listado)."""
    allowed_groups = (ADMIN_GROUP,)
    model = None
    row_template = None
    row_context_object_name = 'obj'

    def render_row(self, obj, **extra_context):
        html = render_to_string(
            self.row_template,
            {self.row_context_object_name: obj, 'can_write': True, **extra_context},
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
            {self.row_context_object_name: self.object, 'can_write': True},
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
# nav, sidebar, can_write, etc. vía PanelViewMixin). Visibles para AMBOS
# roles (Anexo 1 Fase 2b: visibilidad de módulo no cambia, solo la
# capacidad de escritura dentro de él).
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


class CatalogItemDetailView(PanelViewMixin, TemplateView):
    """Detalle de un ítem del catálogo: datos + historial de precios +
    botón "Registrar precio actual en historial" (acción manual, separada
    de la edición del precio — ver RegistrarPrecioActualView)."""
    template_name = 'catalog/item_detail.html'
    active_nav_key = 'catalogo'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        item = get_object_or_404(CatalogItem, pk=kwargs['pk'])
        ctx['item'] = item
        ctx['historial'] = item.historial_precios.all()
        return ctx


class RegistrarPrecioActualView(RoleRequiredMixin, View):
    """POST .../<pk>/registrar-precio/ — crea un PriceHistory con el
    precio_base ACTUAL del ítem y la fecha de hoy. Deliberadamente NO
    automático: editar precio_base (ItemEditRowView) no toca el historial;
    esta es la única forma de agregar una entrada, a propósito, cuando el
    Administrador Principal decide "dejar constancia" del precio vigente."""
    allowed_groups = (ADMIN_GROUP,)

    def post(self, request, pk):
        item = get_object_or_404(CatalogItem, pk=pk)
        PriceHistory.objects.create(
            catalog_item=item,
            precio=item.precio_base,
            fecha=timezone.localdate(),
        )
        return redirect('admin_panel:catalogo_item_detalle', pk=item.pk)
