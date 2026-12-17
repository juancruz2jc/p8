# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/views.py
# -----------------------------------------------------------------------------
# Cotizaciones en el panel: lista, crear desde APU, aprobar/enviar,
# rechazar, reenviar, PDF y descarga pública por token.
# Historial de la solicitud de origen (apps/requests_mgmt/eventos.py):
# cotización generada, aprobada, rechazada, retirada (volver a editar el
# APU, que NO es un rechazo), enviada y solicitud contactada,
# cada uno con el usuario que lo hizo.
# Roles (apps/admin_panel/roles.py): aprobar, rechazar y enviar (también
# reenviar) son solo del Administrador; el Trabajador experto genera la
# cotización y la deja pendiente de aprobación.
# N57B: el correo de la cotización pasa por apps/core/correo.py (auditoría,
# enlace público con URL_PUBLICA); un fallo la deja aprobada con el motivo.
# =============================================================================
from urllib.parse import quote

from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.generic import FormView, ListView, TemplateView

from apps.core.url_publica import base_de_peticion, url_absoluta
from apps.admin_panel.listados import BuscarOrdenarMixin
from apps.admin_panel.mixins import PanelViewMixin, RoleRequiredMixin, exigir
from apps.apu.calculo import calcular_totales
from apps.apu.models import APU
from apps.portal.models import ProjectInquiry
from apps.quotations.email import enviar_correo_cotizacion
from apps.quotations.forms import QuotationEmailForm, QuotationRejectForm
from apps.quotations.models import Quotation
from apps.quotations.services import crear_o_regenerar_cotizacion
from apps.core.origen import es_simulado
from apps.quotations.telefono import formatear_telefono_whatsapp
from apps.requests_mgmt.eventos import registrar_evento
from apps.requests_mgmt.flujo import flujo_de_solicitud
from apps.requests_mgmt.models import EventoSolicitud



class QuotationListView(BuscarOrdenarMixin, PanelViewMixin, ListView):
    model = Quotation
    template_name = 'quotations/quotation_list.html'
    context_object_name = 'cotizaciones'
    active_nav_key = 'cotizaciones'
    campos_busqueda = ('numero_cotizacion', 'apu__nombre_proyecto', 'apu__cliente_nombre', 'cliente_email')
    placeholder_busqueda = 'Buscar por número, proyecto, cliente o correo…'
    ordenes = {
        'recientes': ('Más recientes primero', ('-fecha_creacion',)),
        'antiguas': ('Más antiguas primero', ('fecha_creacion',)),
        'proyecto': ('Proyecto: A → Z', ('apu__nombre_proyecto',)),
        'cliente': ('Cliente: A → Z', ('apu__cliente_nombre', '-fecha_creacion')),
    }

    def get_queryset(self):
        return self.buscar_y_ordenar(Quotation.objects.select_related('apu'))


class QuotationApuSelectView(PanelViewMixin, TemplateView):
    """"Nueva cotización" — lista los APU completo elegibles (sin
    Quotation, o con una Quotation rechazada que se puede regenerar).
    No vive nada de esto en apps/apu/ a propósito (restricción de esta
    fase) — se llega acá desde el nav "Cotizaciones", no desde el APU."""
    template_name = 'quotations/quotation_select_apu.html'
    active_nav_key = 'cotizaciones'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        elegibles = []
        for apu in APU.objects.filter(estado=APU.Estado.COMPLETO).select_related('creado_por'):
            existente = getattr(apu, 'quotation', None)
            if existente is None or existente.estado == Quotation.Estado.RECHAZADA:
                elegibles.append({'apu': apu, 'es_regeneracion': existente is not None})
        ctx['elegibles'] = elegibles
        return ctx


class QuotationCreateView(PanelViewMixin, FormView):
    """GET: pide cliente_email (o lo prellena si ya había uno, en caso de
    regeneración). POST: crea o regenera la Quotation y redirige al
    detalle."""
    template_name = 'quotations/quotation_create.html'
    form_class = QuotationEmailForm
    active_nav_key = 'cotizaciones'

    def dispatch(self, request, *args, **kwargs):
        self.apu = get_object_or_404(APU, pk=kwargs['apu_pk'])
        return super().dispatch(request, *args, **kwargs)

    def _bloqueo_no_elegible(self, request):
        """None si el APU es elegible para generar/regenerar; si no, la
        respuesta de redirect que corresponde (usado igual en GET y POST,
        por si alguien fuerza un POST directo sin pasar por el form)."""
        if self.apu.estado != APU.Estado.COMPLETO:
            messages.error(request, 'El APU debe estar en estado "Completo" para generar una cotización.')
            return redirect('admin_panel:cotizaciones_nueva')
        existente = getattr(self.apu, 'quotation', None)
        if existente is not None and existente.estado != Quotation.Estado.RECHAZADA:
            return redirect('admin_panel:cotizacion_detalle', pk=existente.pk)
        return None

    def get(self, request, *args, **kwargs):
        bloqueo = self._bloqueo_no_elegible(request)
        if bloqueo:
            return bloqueo
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        bloqueo = self._bloqueo_no_elegible(request)
        if bloqueo:
            return bloqueo
        return super().post(request, *args, **kwargs)

    def get_initial(self):
        existente = getattr(self.apu, 'quotation', None)
        return {'cliente_email': existente.cliente_email} if existente else {}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['apu'] = self.apu
        ctx['es_regeneracion'] = getattr(self.apu, 'quotation', None) is not None
        return ctx

    def form_valid(self, form):
        regenerada = getattr(self.apu, 'quotation', None) is not None
        quotation = crear_o_regenerar_cotizacion(self.apu, form.cleaned_data['cliente_email'])
        registrar_evento(self.apu.proyecto_inquiry, EventoSolicitud.Tipo.COTIZACION_CREADA,
                         usuario=self.request.user,
                         detalle=f'{quotation.numero_cotizacion}{" (regenerada)" if regenerada else ""}')
        messages.success(self.request, f'Cotización {quotation.numero_cotizacion} generada.')
        return redirect('admin_panel:cotizacion_detalle', pk=quotation.pk)


class QuotationDetailView(PanelViewMixin, TemplateView):
    template_name = 'quotations/quotation_detail.html'
    active_nav_key = 'cotizaciones'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        quotation = get_object_or_404(Quotation, pk=kwargs['pk'])
        ctx['quotation'] = quotation
        ctx['totales'] = calcular_totales(quotation.apu)
        ctx['reject_form'] = QuotationRejectForm()
        ctx['flujo'] = flujo_de_solicitud(quotation.apu.proyecto_inquiry_id, pagina='cotizacion')

        whatsapp_url = None
        telefono = formatear_telefono_whatsapp(quotation.apu.cliente_telefono)
        if telefono and quotation.estado in (Quotation.Estado.APROBADA, Quotation.Estado.ENVIADA) \
                and not es_simulado(quotation):  # N56: piloto/demo sin WhatsApp
            url_publica = url_absoluta(self.request,
                reverse('quotation_public_download', args=[quotation.public_token])
            )
            mensaje = (
                f"Hola {quotation.apu.cliente_nombre}, te compartimos la cotización "
                f"{quotation.numero_cotizacion} de p8 Construcción: {url_publica}"
            )
            whatsapp_url = f"https://wa.me/{telefono}?text={quote(mensaje)}"
        ctx['whatsapp_url'] = whatsapp_url
        return ctx


@method_decorator(xframe_options_sameorigin, name='dispatch')
class QuotationPdfView(RoleRequiredMixin, View):
    """GET — el PDF de la cotización para el panel: en línea (lo muestra el
    visor de la cotización dentro de un <iframe>, por eso SAMEORIGIN en vez
    del DENY global) o como descarga con `?descargar=1`. Los archivos de
    /media/ no sirven para el visor: llevan el X-Frame-Options: DENY."""

    def get(self, request, pk):
        quotation = get_object_or_404(Quotation, pk=pk)
        if not quotation.pdf_file:
            raise Http404()
        response = FileResponse(
            quotation.pdf_file.open('rb'),
            content_type='application/pdf',
            as_attachment=request.GET.get('descargar') == '1',
            filename=f"{quotation.numero_cotizacion}.pdf",
        )
        # Al regenerarla (tras volver a editar el APU) la URL es la misma.
        response['Cache-Control'] = 'private, no-cache'
        return response


class QuotationVolverEditarView(RoleRequiredMixin, View):
    """POST — "Volver a editar el APU" desde la vista previa de una cotización
    que todavía no se envió: la retira (queda como rechazada, para que al
    generarla de nuevo conserve su número; ver crear_o_regenerar_cotizacion)
    y reabre el APU en borrador."""

    def post(self, request, pk):
        quotation = get_object_or_404(Quotation, pk=pk)
        if quotation.estado != Quotation.Estado.PENDIENTE_APROBACION:
            messages.error(request, 'Esta cotización ya se aprobó: no se puede volver a editar su APU.')
            return redirect('admin_panel:cotizacion_detalle', pk=pk)

        quotation.estado = Quotation.Estado.RECHAZADA
        quotation.retirada = True  # no es un rechazo del aprobador
        quotation.comentarios_admin = 'Se volvió a editar el APU antes de enviarla al cliente.'
        quotation.save(update_fields=['estado', 'retirada', 'comentarios_admin'])
        registrar_evento(quotation.apu.proyecto_inquiry, EventoSolicitud.Tipo.COTIZACION_RETIRADA,
                         usuario=request.user, detalle=f'{quotation.numero_cotizacion}: se volvió a editar el APU')
        apu = quotation.apu
        apu.estado = APU.Estado.BORRADOR
        apu.save(update_fields=['estado', 'fecha_actualizacion'])

        messages.success(request, f'El APU volvió a borrador. Corrígelo y usa «Enviar cotización» de nuevo: '
                                  f'se genera otra vez con el mismo número ({quotation.numero_cotizacion}).')
        return redirect('admin_panel:apu_detalle', pk=apu.pk)


class QuotationApproveView(RoleRequiredMixin, View):

    def post(self, request, pk):
        quotation = get_object_or_404(Quotation, pk=pk)
        if quotation.estado != Quotation.Estado.PENDIENTE_APROBACION:
            messages.error(request, 'Esta cotización no está pendiente de aprobación.')
            return redirect('admin_panel:cotizacion_detalle', pk=pk)

        aprobar_y_enviar(request, quotation)
        return redirect('admin_panel:cotizacion_detalle', pk=pk)


def aprobar_y_enviar(request, quotation: Quotation) -> None:
    """Aprueba la cotización a nombre de `request.user` y la envía al
    cliente. Lo usan "Aprobar y enviar" (tras revisar el PDF de una
    cotización pendiente) y "Enviar sin revisar" del APU, que genera y envía
    en un solo paso (ver apps/apu/views.APUEnviarCotizacionView). Solo el
    Administrador: se vuelve a comprobar aquí por si otra vista la llama."""
    exigir(request, 'cotizacion_aprobar')
    quotation.estado = Quotation.Estado.APROBADA
    quotation.aprobada_por = request.user
    quotation.fecha_aprobacion = timezone.now()
    quotation.ultimo_error_envio = None
    quotation.save(update_fields=['estado', 'aprobada_por', 'fecha_aprobacion', 'ultimo_error_envio'])
    registrar_evento(quotation.apu.proyecto_inquiry, EventoSolicitud.Tipo.COTIZACION_APROBADA,
                     usuario=request.user, detalle=quotation.numero_cotizacion)
    _intentar_enviar(request, quotation, mensaje_exito='Cotización aprobada y enviada al cliente.')


class QuotationResendView(RoleRequiredMixin, View):
    """Reintenta el envío sin volver a pasar por "aprobar" — para
    recuperarse de un fallo de correo (Quotation.ultimo_error_envio)."""

    def post(self, request, pk):
        quotation = get_object_or_404(Quotation, pk=pk)
        if quotation.estado not in (Quotation.Estado.APROBADA, Quotation.Estado.ENVIADA):
            messages.error(request, 'Esta cotización todavía no está aprobada.')
            return redirect('admin_panel:cotizacion_detalle', pk=pk)

        _intentar_enviar(request, quotation, mensaje_exito='Correo reenviado correctamente.')
        return redirect('admin_panel:cotizacion_detalle', pk=pk)


class QuotationRejectView(RoleRequiredMixin, View):

    def post(self, request, pk):
        quotation = get_object_or_404(Quotation, pk=pk)
        if quotation.estado != Quotation.Estado.PENDIENTE_APROBACION:
            messages.error(request, 'Esta cotización no está pendiente de aprobación.')
            return redirect('admin_panel:cotizacion_detalle', pk=pk)

        form = QuotationRejectForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'El comentario de rechazo es obligatorio.')
            return redirect('admin_panel:cotizacion_detalle', pk=pk)

        quotation.estado = Quotation.Estado.RECHAZADA
        quotation.retirada = False
        quotation.comentarios_admin = form.cleaned_data['comentario']
        quotation.save(update_fields=['estado', 'retirada', 'comentarios_admin'])
        registrar_evento(quotation.apu.proyecto_inquiry, EventoSolicitud.Tipo.COTIZACION_RECHAZADA,
                         usuario=request.user, detalle=f'{quotation.numero_cotizacion}: {quotation.comentarios_admin}')

        # Revierte el APU a borrador para que se pueda corregir — Fase 2d,
        # Paso 4. Es una escritura vía el modelo público de APU (un campo +
        # save()), no una modificación de apps/apu/.
        apu = quotation.apu
        apu.estado = APU.Estado.BORRADOR
        apu.save(update_fields=['estado', 'fecha_actualizacion'])

        messages.success(request, 'Cotización rechazada. El APU volvió a borrador para que se corrija.')
        return redirect('admin_panel:cotizacion_detalle', pk=pk)


def _intentar_enviar(request, quotation: Quotation, *, mensaje_exito: str) -> None:
    try:
        enviar_correo_cotizacion(quotation, usuario=request.user, base=base_de_peticion(request))
    except Exception as exc:
        quotation.ultimo_error_envio = str(exc)
        quotation.save(update_fields=['ultimo_error_envio'])
        # Al reenviar, la cotización puede venir ya Enviada (el cliente ya
        # tiene un correo anterior): el texto refleja su estado real.
        if quotation.estado == Quotation.Estado.ENVIADA:
            messages.warning(request, f'La cotización ya estaba enviada al cliente, pero el reenvío del correo '
                                      f'falló: {exc}')
        else:
            messages.warning(request, f'La cotización quedó aprobada, pero el envío del correo falló: {exc}')
    else:
        reenvio = quotation.estado == Quotation.Estado.ENVIADA
        quotation.estado = Quotation.Estado.ENVIADA
        quotation.fecha_envio_cliente = timezone.now()
        quotation.ultimo_error_envio = None
        quotation.save(update_fields=['estado', 'fecha_envio_cliente', 'ultimo_error_envio'])
        registrar_evento(quotation.apu.proyecto_inquiry, EventoSolicitud.Tipo.COTIZACION_ENVIADA,
                         usuario=request.user,
                         detalle=f'{quotation.numero_cotizacion}{" (reenvío)" if reenvio else ""}')
        _marcar_solicitud_contactada(quotation, usuario=request.user)
        messages.success(request, mensaje_exito)


def _marcar_solicitud_contactada(quotation: Quotation, usuario=None) -> None:
    """Cierre de la brecha CO-12 (Módulo 3, Paso 3): al enviarse una
    cotización con una ProjectInquiry vinculada transitivamente
    (Quotation -> APU -> ProjectInquiry) que sigue en 'pendiente', la
    avanza a 'contactado' — enviar la cotización es evidencia real de
    contacto. No toca una solicitud que el admin ya marcó 'descartado':
    las transiciones de ProjectInquiry.estado son libres (ver
    MODULO_3_COMPORTAMIENTO_REAL.md), este cierre no debe forzar hacia
    adelante una decisión que el equipo ya tomó. Se ejecuta tanto en el
    primer envío (aprobar) como en un reenvío — ambos son "se contactó al
    cliente con la cotización", y es un no-op si ya estaba en
    'contactado' o 'descartado'."""
    inquiry = quotation.apu.proyecto_inquiry
    if inquiry and inquiry.estado == ProjectInquiry.EstadoSolicitud.PENDIENTE:
        inquiry.estado = ProjectInquiry.EstadoSolicitud.CONTACTADO
        inquiry.save(update_fields=['estado', 'fecha_actualizacion'])
        registrar_evento(inquiry, EventoSolicitud.Tipo.CONTACTADA, usuario=usuario,
                         detalle=f'Al enviar la cotización {quotation.numero_cotizacion}')


class QuotationPublicDownloadView(View):
    """Vista PÚBLICA — sin login. Montada fuera de /admin-p8/ directo en
    config/urls.py (ver ahí el comentario). El public_token (UUID) es la
    única credencial: no expone el id numérico ni permite enumerar otras
    cotizaciones. Solo descarga si ya está aprobada/enviada — una
    pendiente o rechazada no se comparte con el cliente por este link."""

    def get(self, request, public_token):
        quotation = get_object_or_404(Quotation, public_token=public_token)
        if quotation.estado not in (Quotation.Estado.APROBADA, Quotation.Estado.ENVIADA):
            raise Http404()
        return FileResponse(
            quotation.pdf_file.open('rb'),
            content_type='application/pdf',
            filename=f"{quotation.numero_cotizacion}.pdf",
        )
