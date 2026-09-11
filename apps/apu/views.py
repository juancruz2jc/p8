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
from apps.catalog.models import CostParameter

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
    model = APU
    form_class = APUForm
    template_name = 'apu/apu_form.html'
    active_nav_key = 'apu'

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('admin_panel:apu_detalle', args=[self.object.pk])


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
