# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/views.py
# -----------------------------------------------------------------------------
# Pantallas del APU en el panel (lista con buscador, crear, armar con HTMX,
# medidas, enviar a cotización). Las vistas que devuelven un FRAGMENTO HTMX
# renderizan plantillas templates/apu/_*.html. Probar: python manage.py test apps.apu
# Historial de la solicitud de origen: crear el APU registra "apu_creado",
# marcarlo completo "apu_completo" y generar la cotización "cotizacion_creada"
# (apps/requests_mgmt/eventos.py).
# Roles: el Trabajador experto arma el APU y usa «Enviar a aprobación» (la
# cotización queda pendiente, sin correo); aprobar o enviar es del
# Administrador (matriz en apps/admin_panel/roles.py).
# N53: el nombre inicial del APU (descripción de la solicitud, máx. 200) y los
# servicios se recortan con «…»; el del nombre queda en el registro
# (apps/core/utils.recortar_con_aviso). Nunca un recorte silencioso.
# =============================================================================
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from apps.admin_panel.listados import BuscarOrdenarMixin
from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin, exigir
from apps.admin_panel.roles import puede
from apps.apu.calculo import calcular_totales
from apps.apu.forms import APUForm, APUItemCantidadForm, APUItemCatalogoForm, APUItemLibreForm
from apps.apu.mediciones import TIPOS, UNIDADES, UNIDADES_LIBRE, calcular, describir, tipo_sugerido
from apps.apu.models import APU, APUCostParameter, APUItem, APUMedicion
from apps.apu.recomendaciones import recomendar
from apps.apu.sugerencias import agregar_sugerencia, sugerencias_chatbot
from apps.catalog.models import CatalogItem, CategoriaItem, CostParameter
from apps.portal.models import ProjectInquiry
from apps.quotations.forms import QuotationEmailForm
from apps.quotations.models import Quotation
from apps.quotations.services import crear_o_regenerar_cotizacion
from apps.quotations.views import aprobar_y_enviar
from apps.requests_mgmt.eventos import registrar_evento
from apps.requests_mgmt.flujo import flujo_de_solicitud
from apps.requests_mgmt.models import EventoSolicitud
from apps.core.utils import marcar_recorte, recortar_con_aviso

BLOQUEADO_MSG = 'Este APU está marcado como completo — vuelve a borrador para editarlo.'


def _render_items_tbody(apu, request) -> str:
    """El cuerpo completo de la tabla de líneas, para reemplazarlo con
    hx-swap-oob al agregar o eliminar una línea. Va dentro de <template>: un
    <tbody>/<tr> suelto en una respuesta HTMX se interpreta fuera de una
    tabla y el navegador le quita las etiquetas de fila y celda (las líneas
    nuevas aparecían como texto suelto debajo del formulario). htmx 2 saca
    el contenido del <template> antes de hacer el swap."""
    html = render_to_string(
        'apu/_items_tbody.html',
        {'items': apu.items.select_related('catalog_item').order_by('servicio', 'id'), 'apu': apu, 'oob': True,
         'agrupar': len(servicios_del_apu(apu)) > 1},
        request=request,
    )
    return f'<template>{html}</template>'


def servicios_del_apu(apu) -> list[str]:
    """Los "proyectos" del APU entre los que se reparten las líneas: los
    servicios que el cliente pidió en el chatbot (uno o varios), más los
    que ya tengan líneas; si no hay ninguno (APU a mano), el nombre del
    proyecto. Sin repetir y en orden."""
    nombres = []
    inquiry = apu.proyecto_inquiry
    if inquiry and inquiry.servicios_detalle:
        nombres += [d.get('nombre') for d in inquiry.servicios_detalle if d.get('nombre')]
    elif inquiry and inquiry.descripcion:
        nombres.append(inquiry.descripcion)
    nombres += list(apu.items.exclude(servicio='').order_by('id').values_list('servicio', flat=True))
    if not nombres:
        nombres.append(apu.nombre_proyecto)
    vistos, unicos = set(), []
    for nombre in nombres:
        nombre = marcar_recorte(nombre, 200)  # N53: clave del servicio, con «…» (sin registro: se recalcula)
        if nombre.lower() not in vistos:
            vistos.add(nombre.lower())
            unicos.append(nombre)
    return unicos


def _servicio_valido(apu, valor: str) -> str:
    """El servicio pedido si es uno del APU; si no, el primero."""
    servicios = servicios_del_apu(apu)
    return valor if valor in servicios else servicios[0]


# Tarjetas por página: pocas, para que el APU no se alargue a medida que
# crece el catálogo (lo más relevante de las recomendaciones va primero).
RECOMENDADOS_POR_PAGINA = 4
RESULTADOS_POR_PAGINA = 6


def _contexto_selector(apu, servicio='', categoria='', q='', pag_rec=1, pag=1, error=None, agregado=None,
                       oob=False) -> dict:
    """Paso a paso para agregar líneas: 1) servicio del APU, 2) ítems
    recomendados para ese servicio, 3) búsqueda por categoría/texto."""
    servicio = _servicio_valido(apu, servicio)
    ya = set(apu.items.filter(servicio=servicio, catalog_item__isnull=False).values_list('catalog_item_id', flat=True))
    categorias = list(CategoriaItem.objects.filter(activo=True, items__activo=True).distinct().order_by('nombre'))
    categoria = categoria if categoria in {str(c.pk) for c in categorias} else ''
    resultados = None
    if categoria or q:
        qs = CatalogItem.objects.filter(activo=True).select_related('categoria')
        if categoria:
            qs = qs.filter(categoria_id=categoria)
        if q:
            qs = qs.filter(Q(nombre__icontains=q) | Q(palabras_clave__icontains=q) | Q(categoria__nombre__icontains=q))
        resultados = Paginator(qs.order_by('nombre'), RESULTADOS_POR_PAGINA).get_page(pag)
    recomendaciones = Paginator(recomendar(servicio, ya), RECOMENDADOS_POR_PAGINA).get_page(pag_rec)
    # Lo medido en la visita (m² o ml) pre-llena la cantidad de los ítems
    # que se cobran en esa misma unidad.
    medido = totales_medidos(apu, servicio)
    for item in [r.item for r in recomendaciones] + (list(resultados) if resultados else []):
        item.cantidad_sugerida = medido.get(item.unidad_medida) if item.unidad_medida in ('m2', 'ml') else None
    return {
        'apu': apu,
        'servicios': servicios_del_apu(apu),
        'servicio': servicio,
        'recomendaciones': recomendaciones,
        'categorias': categorias,
        'categoria': categoria,
        'q': q,
        'resultados': resultados,
        'pag_resultados': resultados.number if resultados else 1,
        'ya_en_el_servicio': ya,
        'error': error,
        'agregado': agregado,
        'hay_catalogo': CatalogItem.objects.filter(activo=True).exists(),
        'oob': oob,
    }


# ── Medidas de la visita ────────────────────────────────────────────────

def _detalle_de_servicio(apu, servicio: str) -> dict | None:
    """El ítem de `servicios_detalle` (lo que el cliente pidió en el chatbot)
    que corresponde a `servicio`, para sugerir el tipo de medida y mostrar
    la estimación que dio el cliente."""
    inquiry = apu.proyecto_inquiry
    for detalle in (inquiry.servicios_detalle if inquiry else None) or []:
        if marcar_recorte(detalle.get('nombre') or '', 200) == servicio:
            return detalle
    return None


def totales_medidos(apu, servicio: str) -> dict:
    """{unidad: total} de las medidas de un servicio ('m2' -> 42.50)."""
    totales = {}
    for m in apu.mediciones.filter(servicio=servicio):
        totales[m.unidad] = totales.get(m.unidad, Decimal('0')) + m.resultado
    return totales


def _contexto_medidas(apu, formularios=None) -> dict:
    """Un bloque por servicio del APU: sus medidas, el total y el formulario
    para agregar otra (con el tipo sugerido, o el que se esté usando)."""
    formularios = formularios or {}
    bloques = []
    for indice, servicio in enumerate(servicios_del_apu(apu)):
        detalle = _detalle_de_servicio(apu, servicio)
        mediciones = list(apu.mediciones.filter(servicio=servicio))
        for m in mediciones:
            m.detalle = describir(m)
            m.unidad_legible = UNIDADES.get(m.unidad, m.unidad)
        estimado = None
        if detalle and detalle.get('area_o_longitud'):
            cobro = detalle.get('unidad_cobro') or ''
            # N21: ventanas (por unidad) y mesones (por mesón) llegan contados.
            unidad = 'ml' if cobro.startswith('ml') else ('und' if cobro == 'unidad' else
                                                          ('mesones' if cobro == 'mesón' else 'm²'))
            estimado = f"{Decimal(str(detalle['area_o_longitud'])).normalize():f} {unidad}".replace('.', ',')
        form = formularios.get(indice, {})
        tipo = form.get('tipo') or (mediciones[-1].tipo if mediciones else None) \
            or tipo_sugerido(servicio, detalle) or 'superficie'
        bloques.append({
            'indice': indice,
            'servicio': servicio,
            'mediciones': mediciones,
            'totales': [(UNIDADES.get(u, u), t) for u, t in totales_medidos(apu, servicio).items()],
            'estimado_cliente': estimado,
            'form': {'tipo': tipo, 'definicion': TIPOS[tipo], 'datos': form.get('datos', {}),
                     'errores': form.get('errores', {}), 'abierto': bool(form.get('errores'))},
        })
    return {'apu': apu, 'bloques_medidas': bloques, 'tipos_medida': [(k, v['titulo']) for k, v in TIPOS.items()],
            'unidades_libre': [(u, UNIDADES[u]) for u in UNIDADES_LIBRE]}


def _render_medidas(apu, request, formularios=None) -> str:
    return render_to_string('apu/_medidas.html', _contexto_medidas(apu, formularios), request=request)


def _render_sugerencias(apu, request, oob=False) -> str:
    """El bloque "Referencia del chatbot" (vacío si no aplica). Va fuera de
    banda junto a las respuestas que cambian lo que sugiere: agregar o
    borrar una línea (se marca/desmarca "Agregada") y las medidas (cambian
    la cantidad sugerida)."""
    return render_to_string('apu/_sugerencias_chatbot.html', {
        'apu': apu, 'sugerencias': sugerencias_chatbot(apu) if apu.es_editable else [], 'oob': oob,
    }, request=request)


def _estado_selector(datos) -> dict:
    """Servicio, categoría, búsqueda y páginas en las que está el panel
    "Agregar línea" (viajan en cada petición para no perder la posición)."""
    return {
        'servicio': datos.get('servicio', ''), 'categoria': datos.get('categoria', ''),
        'q': datos.get('q', '').strip(), 'pag_rec': datos.get('pag_rec') or 1, 'pag': datos.get('pag') or 1,
    }


def _render_selector(apu, request, **estado) -> str:
    return render_to_string('apu/_selector_catalogo.html', _contexto_selector(apu, **estado), request=request)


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
    """Acceso a las acciones del APU. No fija `allowed_groups`: lo toma de la
    matriz de apps/admin_panel/roles.py por el nombre de la URL (hoy el
    Administrador y el Trabajador experto; el Asesor no). Aprobar o enviar
    la cotización desde el APU es aparte: exige 'cotizacion_aprobar'."""
    pass


# ══════════════════════════════════════════════════════════════════════════
# Páginas completas
# ══════════════════════════════════════════════════════════════════════════

class APUListView(BuscarOrdenarMixin, PanelViewMixin, ListView):
    """Todos los APU (el Administrador Principal es el único rol del panel)."""
    model = APU
    template_name = 'apu/apu_list.html'
    context_object_name = 'apus'
    active_nav_key = 'apu'
    campos_busqueda = ('nombre_proyecto', 'cliente_nombre', 'cliente_telefono', 'proyecto_inquiry__descripcion')
    placeholder_busqueda = 'Buscar por proyecto, cliente o teléfono…'
    ordenes = {
        'recientes': ('Actualizados: más recientes', ('-fecha_actualizacion',)),
        'antiguos': ('Actualizados: más antiguos', ('fecha_actualizacion',)),
        'proyecto': ('Proyecto: A → Z', ('nombre_proyecto',)),
        'cliente': ('Cliente: A → Z', ('cliente_nombre', '-fecha_actualizacion')),
    }

    def get_queryset(self):
        return self.buscar_y_ordenar(APU.objects.select_related('creado_por'))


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
            # N53: con «…» y registro si la descripción pasa de 200 (el admin lo ve y lo puede editar).
            initial['nombre_proyecto'] = recortar_con_aviso(self.inquiry.descripcion or '', 200, 'nombre_proyecto',
                                                            modelo='apu.APU', ref=f'solicitud={self.inquiry.pk}')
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
        # Nace vacío: la referencia del chatbot se muestra aparte y se agrega
        # con un clic (ver apps/apu/sugerencias.py).
        respuesta = super().form_valid(form)
        registrar_evento(self.inquiry, EventoSolicitud.Tipo.APU_CREADO, usuario=self.request.user,
                         detalle=f'APU #{self.object.pk}')
        return respuesta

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
        ctx['items'] = apu.items.select_related('catalog_item').order_by('servicio', 'id')
        # Subtítulos por servicio solo si el APU tiene varios (con uno solo, sobran).
        ctx['agrupar'] = len(servicios_del_apu(apu)) > 1
        # Se combina acá (en vez de un filtro de template tipo `in`) para no
        # necesitar un template filter custom solo para esto.
        ctx['parametros_con_estado'] = [
            {'parametro': p, 'marcado': p.pk in marcados_ids}
            for p in CostParameter.objects.filter(activo=True)
        ]
        ctx['totales'] = calcular_totales(apu)
        if apu.es_editable:
            ctx.update(_contexto_selector(apu, servicio=self.request.GET.get('servicio', '')))
        ctx.update(_contexto_medidas(apu))
        ctx['sugerencias'] = sugerencias_chatbot(apu) if apu.es_editable else []
        ctx['cotizacion'] = Quotation.objects.filter(apu=apu).first()
        # "Enviar cotización" con el correo ya cargado: el de la cotización
        # anterior (si se rechazó) o el que el cliente dejó en el chatbot.
        correo = (ctx['cotizacion'].cliente_email if ctx['cotizacion'] else '') or (
            apu.proyecto_inquiry.cliente_email if apu.proyecto_inquiry_id else '')
        ctx['form_envio'] = QuotationEmailForm(initial={'cliente_email': correo})
        # "Qué sigue": el flujo de la solicitud de origen (si viene del chatbot).
        ctx['flujo'] = flujo_de_solicitud(apu.proyecto_inquiry_id, pagina='apu')
        return ctx


class APUMarcarCompletoView(APUAccessMixin, View):
    def post(self, request, pk):
        apu = get_object_or_404(APU, pk=pk)
        estaba_completo = apu.estado == APU.Estado.COMPLETO
        apu.estado = APU.Estado.COMPLETO
        apu.save(update_fields=['estado', 'fecha_actualizacion'])
        if not estaba_completo:
            registrar_evento(apu.proyecto_inquiry, EventoSolicitud.Tipo.APU_COMPLETO, usuario=request.user,
                             detalle=f'APU #{apu.pk}')
        return redirect('admin_panel:apu_detalle', pk=apu.pk)


class APUEnviarCotizacionView(APUAccessMixin, View):
    """POST — "Enviar cotización", desde el propio APU: lo marca completo,
    genera (o regenera, si la anterior fue rechazada) el PDF y:
      - "Enviar sin revisar": la aprueba y la envía en el mismo paso. Solo
        el Administrador ('cotizacion_aprobar'); otro rol recibe 403 antes
        de que se cree nada, aunque mande el POST a mano.
      - "Revisar el PDF y enviar" (Administrador) o "Enviar a aprobación"
        (Trabajador experto): queda pendiente de aprobación, sin correo, y
        se abre la vista previa.
    """

    def post(self, request, pk):
        if request.POST.get('accion') == 'enviar':
            exigir(request, 'cotizacion_aprobar')
        apu = get_object_or_404(APU, pk=pk)
        existente = Quotation.objects.filter(apu=apu).first()
        if existente and existente.estado != Quotation.Estado.RECHAZADA:
            return redirect('admin_panel:cotizacion_detalle', pk=existente.pk)
        if not apu.items.exists():
            messages.error(request, 'Agrega al menos una línea al presupuesto antes de enviar la cotización.')
            return redirect('admin_panel:apu_detalle', pk=apu.pk)
        form = QuotationEmailForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'Escribe un correo válido del cliente para enviarle la cotización.')
            return redirect('admin_panel:apu_detalle', pk=apu.pk)

        estaba_completo = apu.estado == APU.Estado.COMPLETO
        apu.estado = APU.Estado.COMPLETO
        apu.save(update_fields=['estado', 'fecha_actualizacion'])
        if not estaba_completo:
            registrar_evento(apu.proyecto_inquiry, EventoSolicitud.Tipo.APU_COMPLETO, usuario=request.user,
                             detalle=f'APU #{apu.pk}')
        quotation = crear_o_regenerar_cotizacion(apu, form.cleaned_data['cliente_email'])
        registrar_evento(apu.proyecto_inquiry, EventoSolicitud.Tipo.COTIZACION_CREADA, usuario=request.user,
                         detalle=f'{quotation.numero_cotizacion}{" (regenerada)" if existente else ""}')

        if request.POST.get('accion') == 'enviar':
            aprobar_y_enviar(request, quotation)
            return redirect('admin_panel:cotizacion_detalle', pk=quotation.pk)
        if puede(request.user, 'cotizacion_aprobar'):
            messages.success(request, f'Cotización {quotation.numero_cotizacion} lista. Revisa el PDF y pulsa '
                                      '«Aprobar y enviar».')
        else:
            messages.success(request, f'Cotización {quotation.numero_cotizacion} enviada a aprobación. El '
                                      'Administrador la revisa y se la envía al cliente.')
        # Directo a la vista previa del PDF, con las acciones al lado.
        return redirect(reverse('admin_panel:cotizacion_detalle', args=[quotation.pk]) + '#vista-previa')


class APUVolverBorradorView(APUAccessMixin, View):
    """POST — reabre un APU completo para editarlo. Se rechaza en el servidor
    (no solo ocultando el botón en apu_build.html) si su cotización ya está
    Aprobada o Enviada: el PDF que tiene el cliente quedaría con otro total."""

    def post(self, request, pk):
        apu = get_object_or_404(APU, pk=pk)
        cotizacion = Quotation.objects.filter(apu=apu).first()
        if cotizacion and cotizacion.estado in (Quotation.Estado.APROBADA, Quotation.Estado.ENVIADA):
            return HttpResponseForbidden(
                f'La cotización {cotizacion.numero_cotizacion} ya está '
                f'{cotizacion.get_estado_display().lower()}: este APU no se puede reabrir.'
            )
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


class APUSelectorView(APUAccessMixin, View):
    """GET — el panel "Agregar línea" para otro servicio, categoría o
    búsqueda (lo pide htmx al tocar un servicio o una categoría, o al
    escribir en el buscador)."""

    def get(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        estado = _estado_selector(request.GET)
        parcial = {
            'resultados': 'apu/_selector_resultados.html',
            'recomendados': 'apu/_selector_recomendados.html',
        }.get(request.GET.get('solo'))
        if parcial:
            return HttpResponse(render_to_string(parcial, _contexto_selector(apu, **estado), request=request))
        return HttpResponse(_render_selector(apu, request, **estado))


class APUItemAddCatalogoView(APUAccessMixin, View):
    """POST — agrega un ítem del catálogo (recomendado o buscado) a un
    servicio del APU. Responde el panel "Agregar línea" de nuevo (con el
    mismo servicio/categoría/búsqueda y el ítem marcado como agregado) + la
    tabla y los totales actualizados vía hx-swap-oob."""

    def post(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        estado = _estado_selector(request.POST)
        estado['servicio'] = _servicio_valido(apu, estado['servicio'])

        form = APUItemCatalogoForm(request.POST)
        if not form.is_valid():
            item_id = request.POST.get('catalog_item')
            mensaje = form.errors.get('cantidad', form.errors.get('catalog_item', ['Revisa los datos.']))[0]
            return HttpResponse(_render_selector(apu, request, error={'item': item_id, 'mensaje': mensaje}, **estado))

        catalog_item = form.cleaned_data['catalog_item']
        # El mismo ítem, al mismo precio y en el mismo servicio ya está en el
        # APU: se suma la cantidad a esa línea en vez de repetirla (dos filas
        # "Lozas de porcelanato" con 12 y 3 m² se leen peor que una con 15
        # m²). Si el precio del catálogo cambió desde entonces, va en línea
        # aparte para no alterar el precio ya congelado de la primera.
        existente = apu.items.filter(
            catalog_item=catalog_item, precio_unitario_snapshot=catalog_item.precio_base,
            servicio=estado['servicio'],
        ).first()
        if existente:
            existente.cantidad += form.cleaned_data['cantidad']
            existente.save(update_fields=['cantidad'])
        else:
            APUItem.objects.create(
                apu=apu,
                catalog_item=catalog_item,
                cantidad=form.cleaned_data['cantidad'],
                precio_unitario_snapshot=catalog_item.precio_base,
                fecha_precio_snapshot=catalog_item.fecha_precio,
                tipo_snapshot=catalog_item.tipo,
                servicio=estado['servicio'],
            )
        return HttpResponse(
            _render_selector(apu, request, agregado=catalog_item.pk, **estado)
            + _render_items_tbody(apu, request) + _render_totales(apu, request)
        )


class APUSugerenciaAgregarView(APUAccessMixin, View):
    """POST — agrega al APU la línea que sugiere el chatbot para un servicio
    (`indice` en apps/apu/sugerencias.sugerencias_chatbot). Responde el
    bloque de sugerencias + la tabla y los totales vía hx-swap-oob."""

    def post(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        try:
            indice = int(request.POST.get('indice', ''))
        except ValueError:
            indice = -1
        agregar_sugerencia(apu, indice)
        return HttpResponse(
            _render_sugerencias(apu, request) + _render_items_tbody(apu, request) + _render_totales(apu, request)
        )


class APUItemLibreTriggerView(APUAccessMixin, View):
    """GET .../nueva-libre/cancelar/ -> vuelve a mostrar el botón "+ Línea libre"."""

    def get(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        servicio = _servicio_valido(apu, request.GET.get('servicio', ''))
        html = render_to_string('apu/_item_libre_trigger.html', {'apu': apu, 'servicio': servicio}, request=request)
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

    def _servicio(self):
        datos = self.request.POST if self.request.method == 'POST' else self.request.GET
        return _servicio_valido(self.apu, datos.get('servicio', ''))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['apu'] = self.apu
        ctx['servicio'] = self._servicio()
        return ctx

    def form_valid(self, form):
        form.instance.apu = self.apu
        form.instance.servicio = self._servicio()
        self.object = form.save()
        trigger_html = render_to_string('apu/_item_libre_trigger.html',
                                        {'apu': self.apu, 'servicio': self._servicio()}, request=self.request)
        return HttpResponse(
            trigger_html + _render_items_tbody(self.apu, self.request) + _render_totales(self.apu, self.request)
        )

    def form_invalid(self, form):
        html = render_to_string(self.template_name, {'form': form, 'apu': self.apu, 'servicio': self._servicio()},
                                request=self.request)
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

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['auto_id'] = f'id_apuitem{self.object.pk}_%s'
        return kwargs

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
        # Respuesta vacía de "contenido principal" (htmx swappea outerHTML
        # vacío en la fila = la borra) + la tabla completa, para que al
        # borrar la última línea vuelva a aparecer el mensaje de tabla vacía.
        return HttpResponse(_render_items_tbody(apu, request) + _render_totales(apu, request)
                            + _render_sugerencias(apu, request, oob=True))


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
        elif not parametro.activo:
            # Solo se agregan los activos; quitar uno ya marcado siempre se puede.
            raise Http404('El parámetro de costo está inactivo.')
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


# ══════════════════════════════════════════════════════════════════════════
# Medidas de la visita (fragmentos HTMX)
# ══════════════════════════════════════════════════════════════════════════

class APUMedidaFormView(APUAccessMixin, View):
    """GET — los campos del formulario de una medida para otro tipo (al
    cambiar el desplegable "Tipo de medida")."""

    def get(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        tipo = request.GET.get('tipo') if request.GET.get('tipo') in TIPOS else 'superficie'
        try:
            indice = int(request.GET.get('indice', 0))
        except ValueError:
            indice = 0
        bloque = {'indice': indice, 'form': {'tipo': tipo, 'definicion': TIPOS[tipo], 'datos': {}, 'errores': {}}}
        return HttpResponse(render_to_string('apu/_medida_campos.html', {
            'apu': apu, 'b': bloque, 'unidades_libre': [(u, UNIDADES[u]) for u in UNIDADES_LIBRE],
        }, request=request))


class APUMedidaAgregarView(APUAccessMixin, View):
    """POST — guarda una medida y responde la sección de medidas + el panel
    "Agregar línea" (fuera de banda), que ya rellena las cantidades con el
    nuevo total de ese servicio."""

    def post(self, request, apu_pk):
        apu = get_object_or_404(APU, pk=apu_pk)
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        servicio = _servicio_valido(apu, request.POST.get('servicio', ''))
        indice = servicios_del_apu(apu).index(servicio)
        tipo = request.POST.get('tipo') if request.POST.get('tipo') in TIPOS else 'superficie'
        valores, resultado, unidad, errores = calcular(tipo, request.POST)
        if errores:
            formularios = {indice: {'tipo': tipo, 'datos': request.POST, 'errores': errores}}
            return HttpResponse(_render_medidas(apu, request, formularios))
        APUMedicion.objects.create(
            apu=apu, servicio=servicio, tipo=tipo, espacio=request.POST.get('espacio', '').strip()[:100],
            valores=valores, resultado=resultado, unidad=unidad,
        )
        return HttpResponse(_render_medidas(apu, request, {indice: {'tipo': tipo}})
                            + _render_selector(apu, request, servicio=servicio, oob=True)
                            + _render_sugerencias(apu, request, oob=True))


class APUMedidaEliminarView(APUAccessMixin, View):
    def post(self, request, pk):
        medicion = get_object_or_404(APUMedicion, pk=pk)
        apu = medicion.apu
        if not apu.es_editable:
            return HttpResponseForbidden(BLOQUEADO_MSG)
        servicio = medicion.servicio
        medicion.delete()
        return HttpResponse(_render_medidas(apu, request)
                            + _render_selector(apu, request, servicio=servicio, oob=True)
                            + _render_sugerencias(apu, request, oob=True))
