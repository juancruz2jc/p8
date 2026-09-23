from decimal import Decimal, ROUND_HALF_UP

from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin
from apps.admin_panel.roles import is_admin_principal
from apps.apu.calculo import calcular_totales
from apps.apu.forms import APUForm, APUItemCantidadForm, APUItemCatalogoForm, APUItemLibreForm
from apps.apu.models import APU, APUCostParameter, APUItem
from apps.catalog.models import CatalogItem, CostParameter
from apps.portal.models import ProjectInquiry

ITEMS_TBODY_ID = 'apu-items-tbody'
BLOQUEADO_MSG = 'Este APU está marcado como completo — volvé a borrador para editarlo.'


def _render_totales(apu, request) -> str:
    """Fragmento de subtotales/total (apu/_totales.html), siempre insertado
    con hx-swap-oob="true" junto a la respuesta "principal" de cada vista
    que agrega/edita/elimina una línea o (des)marca un parámetro. Evita
    tener que cablear hx-trigger entre el contenedor de líneas, el de
    parámetros y el panel de totales — cada mutación simplemente trae su
    propia actualización de totales pegada a la respuesta."""
    return render_to_string(
        'apu/_totales.html',
        {'apu': apu, 'totales': calcular_totales(apu)},
        request=request,
    )


class APUAccessMixin(RoleRequiredMixin):
    """Ambos roles tienen acceso completo a APU (Anexo 1 Fase 2c) — a
    diferencia de Catálogo, acá no hay distinción de solo lectura, así que
    no hace falta fijar `allowed_groups`: se queda con el default de
    RoleRequiredMixin (ambos grupos)."""
    pass


# ══════════════════════════════════════════════════════════════════════════
# Páginas completas
# ══════════════════════════════════════════════════════════════════════════

class APUListView(PanelViewMixin, ListView):
    """Trabajador ve sus propios APUs; Administrador Principal ve todos —
    es solo el alcance del LISTADO. Confirmado explícitamente: cualquiera
    de los dos roles puede abrir/editar cualquier APU por URL directa, no
    es una frontera de seguridad entre usuarios."""
    model = APU
    template_name = 'apu/apu_list.html'
    context_object_name = 'apus'
    active_nav_key = 'apu'

    def get_queryset(self):
        qs = APU.objects.select_related('creado_por')
        if not is_admin_principal(self.request.user):
            qs = qs.filter(creado_por=self.request.user)
        return qs


class APUCreateView(PanelViewMixin, CreateView):
    """Addendum Módulo 3, Paso 3 (vínculo APU <-> Solicitudes): con
    `?solicitud=<pk>` en la URL (puesto por el botón "Crear APU desde esta
    solicitud" del admin de ProjectInquiry, ver apps/portal/admin.py), esta
    misma vista precarga cliente/proyecto y deja el APU ya vinculado —
    sigue siendo la vía normal de creación cuando ese parámetro no viene,
    sin ningún cambio de comportamiento para ese caso."""
    model = APU
    form_class = APUForm
    template_name = 'apu/apu_form.html'
    active_nav_key = 'apu'

    def dispatch(self, request, *args, **kwargs):
        solicitud_id = request.GET.get('solicitud') or request.POST.get('solicitud')
        self.inquiry = ProjectInquiry.objects.filter(pk=solicitud_id).first() if solicitud_id else None
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        initial = super().get_initial()
        if self.inquiry:
            initial['nombre_proyecto'] = self.inquiry.descripcion or ''
            initial['cliente_nombre'] = self.inquiry.cliente_nombre or ''
            initial['cliente_telefono'] = self.inquiry.cliente_telefono or ''
        return initial

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['inquiry'] = self.inquiry
        return ctx

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        if self.inquiry:
            form.instance.proyecto_inquiry = self.inquiry
        response = super().form_valid(form)
        if self.inquiry:
            _crear_item_sugerido_desde_solicitud(self.object, self.inquiry)
        return response

    def get_success_url(self):
        return reverse('admin_panel:apu_detalle', args=[self.object.pk])


def _crear_item_sugerido_desde_solicitud(apu: APU, inquiry: ProjectInquiry) -> None:
    """Pre-llena el APU con lo que el árbol del chatbot ya resolvió — un
    punto de partida EDITABLE, nunca un dato final: cada línea queda como
    una línea libre normal, que el admin puede corregir/borrar igual que
    cualquier otra (ver APUItemEditRowView/APUItemDeleteView).

    Addendum (selección de múltiples servicios): si la solicitud tiene
    `servicios_detalle` (una solicitud armada con el árbol nuevo, sea de
    uno o varios servicios), crea UNA línea POR servicio ahí listado, cada
    una con su propio precio/cantidad/roles. Si `servicios_detalle` viene
    vacío (solicitudes de antes de este addendum, o creadas a mano), cae
    al comportamiento anterior: una sola línea armada con los campos
    "unitarios" de la solicitud."""
    if inquiry.servicios_detalle:
        for detalle in inquiry.servicios_detalle:
            _crear_item_desde_detalle(apu, detalle)
        return

    if not inquiry.descripcion and not inquiry.roles_identificados:
        return

    descripcion = inquiry.descripcion or 'Servicio identificado por el chatbot'
    if inquiry.roles_identificados:
        descripcion += f" — mano de obra sugerida: {', '.join(inquiry.roles_identificados)}"

    precio_sugerido = _precio_medio(inquiry.precio_solo_mano_obra)
    if precio_sugerido is None:
        descripcion += ' (sin precio de referencia — completar)'
        precio_sugerido = Decimal('0.00')

    cantidad = Decimal('1')
    if inquiry.area_o_longitud:
        cantidad = Decimal(str(inquiry.area_o_longitud)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    APUItem.objects.create(
        apu=apu,
        descripcion_libre=descripcion[:255],
        cantidad=cantidad,
        precio_unitario_snapshot=precio_sugerido,
        tipo_snapshot=CatalogItem.TipoItem.MANO_DE_OBRA,
    )


def _crear_item_desde_detalle(apu: APU, detalle: dict) -> None:
    """Una línea de APU a partir de UN ítem de `ProjectInquiry.servicios_detalle`
    — mismo criterio que la línea única legacy (`_crear_item_sugerido_desde_solicitud`),
    aplicado por servicio: precio sugerido = punto medio del rango "elegido"
    (respeta la preferencia de precio que haya dado el cliente para ESE
    servicio), cantidad = su área/longitud si tenía, si no 1."""
    nombre = detalle.get('nombre') or 'Servicio identificado por el chatbot'
    descripcion = nombre
    roles = detalle.get('roles') or []
    if roles:
        descripcion += f" — mano de obra sugerida: {', '.join(roles)}"

    rango = _rango_elegido_detalle(detalle)
    precio_sugerido = _precio_medio(rango)
    if precio_sugerido is None:
        descripcion += ' (sin precio de referencia — completar)'
        precio_sugerido = Decimal('0.00')

    cantidad = Decimal('1')
    area = detalle.get('area_o_longitud')
    if area:
        cantidad = Decimal(str(area)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    APUItem.objects.create(
        apu=apu,
        descripcion_libre=descripcion[:255],
        cantidad=cantidad,
        precio_unitario_snapshot=precio_sugerido,
        tipo_snapshot=CatalogItem.TipoItem.MANO_DE_OBRA,
    )


def _rango_elegido_detalle(detalle: dict) -> dict | None:
    """El rango de precio "elegido" de un ítem de `servicios_detalle`: si
    tenía área/longitud usa el total ya multiplicado, si no la tarifa
    base; prioriza el campo de la preferencia que dio el cliente para ESE
    servicio, y si no se preguntó (un solo nivel disponible) usa el que
    exista. Mismo criterio que `ConversationManager._rango_elegido_servicio`."""
    if detalle.get('incluido_sin_costo'):
        return None
    preferencia = detalle.get('preferencia_precio')
    if detalle.get('area_o_longitud'):
        mo = detalle.get('precio_total_solo_mano_obra')
        cm = detalle.get('precio_total_con_materiales')
    else:
        mo = detalle.get('precio_solo_mano_obra')
        cm = detalle.get('precio_con_materiales')
    if preferencia == 'con_materiales':
        return cm
    if preferencia == 'solo_mano_obra':
        return mo
    return mo or cm


def _precio_medio(rango) -> Decimal | None:
    """`rango` es el JSONField crudo de ProjectInquiry (`{"min": X, "max":
    Y}` o None) — se sugiere el punto medio como precio unitario de
    partida; el admin lo ajusta con el dato real de costos internos, que
    el chatbot no conoce (esos precios son de referencia para el cliente,
    no un análisis de costo)."""
    if not rango or rango.get('min') is None or rango.get('max') is None:
        return None
    medio = (Decimal(str(rango['min'])) + Decimal(str(rango['max']))) / 2
    return medio.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class APUBuildView(PanelViewMixin, TemplateView):
    """Página de construcción del APU: líneas, parámetros, totales."""
    template_name = 'apu/apu_build.html'
    active_nav_key = 'apu'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        apu = get_object_or_404(APU, pk=kwargs['pk'])
        marcados_ids = set(apu.parametros.values_list('cost_parameter_id', flat=True))
        ctx['apu'] = apu
        ctx['items'] = apu.items.select_related('catalog_item').all()
        # Se combina acá (en vez de un filtro de template tipo `in`) para no
        # necesitar un template filter custom solo para esto.
        ctx['parametros_con_estado'] = [
            {'parametro': p, 'marcado': p.pk in marcados_ids}
            for p in CostParameter.objects.filter(activo=True)
        ]
        ctx['totales'] = calcular_totales(apu)
        ctx['form_catalogo'] = APUItemCatalogoForm()
        return ctx


class APUMarcarCompletoView(APUAccessMixin, View):
    def post(self, request, pk):
        apu = get_object_or_404(APU, pk=pk)
        apu.estado = APU.Estado.COMPLETO
        apu.save(update_fields=['estado', 'fecha_actualizacion'])
        return redirect('admin_panel:apu_detalle', pk=apu.pk)


class APUVolverBorradorView(APUAccessMixin, View):
    def post(self, request, pk):
        apu = get_object_or_404(APU, pk=pk)
        apu.estado = APU.Estado.BORRADOR
        apu.save(update_fields=['estado', 'fecha_actualizacion'])
        return redirect('admin_panel:apu_detalle', pk=apu.pk)


# ══════════════════════════════════════════════════════════════════════════
# Líneas del APU (fragmentos HTMX)
# ══════════════════════════════════════════════════════════════════════════

class APUItemRowView(APUAccessMixin, View):
    """GET .../<pk>/ — fila en modo lectura (usado por "Cancelar")."""

    def get(self, request, pk):
        item = get_object_or_404(APUItem, pk=pk)
        html = render_to_string('apu/_item_row.html', {'item': item, 'apu': item.apu}, request=request)
        return HttpResponse(html)


class APUItemAddCatalogoView(APUAccessMixin, View):
    """POST — agrega una línea desde el catálogo. El formulario de "agregar
    desde catálogo" está siempre visible en la página (no usa el patrón
    trigger/form/cancelar de Catálogo, es la acción principal acá) — al
    guardar, se limpia solo y la nueva fila se inserta via hx-swap-oob."""

    def post(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)

        form = APUItemCatalogoForm(request.POST)
        if form.is_valid():
            catalog_item = form.cleaned_data['catalog_item']
            item = APUItem.objects.create(
                apu=apu,
                catalog_item=catalog_item,
                cantidad=form.cleaned_data['cantidad'],
                precio_unitario_snapshot=catalog_item.precio_base,
                tipo_snapshot=catalog_item.tipo,
            )
            row_html = render_to_string(
                'apu/_item_row.html',
                {'item': item, 'apu': apu, 'oob_target': ITEMS_TBODY_ID},
                request=request,
            )
            form_html = render_to_string(
                'apu/_item_form_catalogo.html',
                {'form': APUItemCatalogoForm(), 'apu': apu},
                request=request,
            )
            return HttpResponse(form_html + row_html + _render_totales(apu, request))

        html = render_to_string('apu/_item_form_catalogo.html', {'form': form, 'apu': apu}, request=request)
        return HttpResponse(html)


class APUItemLibreTriggerView(APUAccessMixin, View):
    """GET .../nueva-libre/cancelar/ -> vuelve a mostrar el botón "+ Línea libre"."""

    def get(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        html = render_to_string('apu/_item_libre_trigger.html', {'apu': apu}, request=request)
        return HttpResponse(html)


class APUItemAddLibreView(APUAccessMixin, CreateView):
    """GET .../nueva-libre/ -> fragmento con formulario vacío.
    POST .../nueva-libre/ -> igual patrón que Catálogo: fila nueva vía
    hx-swap-oob + el botón "+ Línea libre" de nuevo como contenido principal."""
    model = APUItem
    form_class = APUItemLibreForm
    template_name = 'apu/_item_form_libre.html'

    def dispatch(self, request, *args, **kwargs):
        self.apu = get_object_or_404(APU, pk=kwargs['apu_pk'])
        response = super().dispatch(request, *args, **kwargs)
        return response

    def get(self, request, *args, **kwargs):
        if not self.apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if not self.apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['apu'] = self.apu
        return ctx

    def form_valid(self, form):
        form.instance.apu = self.apu
        self.object = form.save()
        row_html = render_to_string(
            'apu/_item_row.html',
            {'item': self.object, 'apu': self.apu, 'oob_target': ITEMS_TBODY_ID},
            request=self.request,
        )
        trigger_html = render_to_string('apu/_item_libre_trigger.html', {'apu': self.apu}, request=self.request)
        return HttpResponse(trigger_html + row_html + _render_totales(self.apu, self.request))

    def form_invalid(self, form):
        html = render_to_string(self.template_name, {'form': form, 'apu': self.apu}, request=self.request)
        return HttpResponse(html)


class APUItemEditRowView(APUAccessMixin, UpdateView):
    """GET/POST .../<pk>/editar/ — el form (y el template del fragmento)
    depende de si la línea está vinculada al catálogo (solo cantidad
    editable) o es libre (descripción/tipo/cantidad/precio editables)."""
    model = APUItem

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.object.apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        return super().dispatch(request, *args, **kwargs)

    def get_form_class(self):
        return APUItemCantidadForm if self.object.catalog_item_id else APUItemLibreForm

    def get_template_names(self):
        if self.object.catalog_item_id:
            return ['apu/_item_edit_row_catalogo.html']
        return ['apu/_item_edit_row_libre.html']

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['item'] = self.object
        return ctx

    def form_valid(self, form):
        self.object = form.save()
        row_html = render_to_string('apu/_item_row.html', {'item': self.object, 'apu': self.object.apu}, request=self.request)
        return HttpResponse(row_html + _render_totales(self.object.apu, self.request))

    def form_invalid(self, form):
        html = render_to_string(self.get_template_names()[0], {'form': form, 'item': self.object}, request=self.request)
        return HttpResponse(html)


class APUItemDeleteView(APUAccessMixin, View):
    def post(self, request, pk):
        item = get_object_or_404(APUItem, pk=pk)
        apu = item.apu
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        item.delete()
        # Respuesta vacía de "contenido principal" (además de los totales,
        # marcados oob) -> htmx swappea outerHTML vacío en la fila = la borra.
        return HttpResponse(_render_totales(apu, request))


# ══════════════════════════════════════════════════════════════════════════
# Parámetros del APU (checklist, fragmento HTMX)
# ══════════════════════════════════════════════════════════════════════════

class APUParametroToggleView(APUAccessMixin, View):
    """POST — marca/desmarca un CostParameter para este APU. Si ya estaba
    marcado, lo desmarca (borra el snapshot); si no, lo crea con los datos
    ACTUALES del CostParameter (snapshot, igual que las líneas)."""

    def post(self, request, apu_pk, parametro_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)

        parametro = get_object_or_404(CostParameter, pk=parametro_pk)
        existente = APUCostParameter.objects.filter(apu=apu, cost_parameter=parametro).first()
        if existente:
            existente.delete()
            marcado = False
        else:
            APUCostParameter.objects.create(
                apu=apu,
                cost_parameter=parametro,
                nombre_snapshot=parametro.nombre,
                tipo_snapshot=parametro.tipo,
                aplica_a_snapshot=parametro.aplica_a,
                valor_snapshot=parametro.valor,
            )
            marcado = True

        checkbox_html = render_to_string(
            'apu/_parametro_checkbox.html',
            {'apu': apu, 'parametro': parametro, 'marcado': marcado},
            request=request,
        )
        return HttpResponse(checkbox_html + _render_totales(apu, request))
