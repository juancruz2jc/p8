# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/urls.py
# -----------------------------------------------------------------------------
# TODAS las rutas del panel (/admin-p8/...). Pantalla nueva: importa la
# vista y agrega path('<ruta>/', Vista.as_view(), name='<nombre>'); en las
# plantillas se usa {% url 'admin_panel:<nombre>' %}.
# N57B: correos/<pk>/reenviar/ (views_correo.py).
# =============================================================================
from django.urls import path

from apps.admin_panel import views
from apps.admin_panel import views_correo
from apps.apu import views as apu_views
from apps.agenda import views as agenda_views
from apps.catalog import views as catalog_views
from apps.chatbot import views_alertas as alerta_views
from apps.chatbot import views_encuesta as encuesta_views
from apps.chatbot import views_panel as conversacion_views
from apps.chatbot import views_tablero as tablero_views
from apps.quotations import views as quotation_views
from apps.requests_mgmt import views as solicitud_views

app_name = 'admin_panel'

urlpatterns = [
    path('login/', views.PanelLoginView.as_view(), name='login'),
    path('logout/', views.PanelLogoutView.as_view(), name='logout'),
    path('', views.DashboardView.as_view(), name='dashboard'),

    # ── Solicitudes del chatbot (bandeja de entrada del flujo) ──────────
    path('solicitudes/', solicitud_views.SolicitudListView.as_view(), name='solicitudes'),
    path('solicitudes/<int:pk>/', solicitud_views.SolicitudDetailView.as_view(), name='solicitud_detalle'),
    path('solicitudes/<int:pk>/gestion/', solicitud_views.SolicitudGestionView.as_view(), name='solicitud_gestion'),
    path('solicitudes/<int:pk>/agendar/', solicitud_views.SolicitudAgendarView.as_view(), name='solicitud_agendar'),
    path('solicitudes/<int:pk>/perfil/', solicitud_views.SolicitudPerfilView.as_view(), name='solicitud_perfil'),

    # ── Conversaciones del chatbot (todas, con o sin solicitud) ─────────
    path('conversaciones/', conversacion_views.ConversacionListView.as_view(), name='conversaciones'),
    path('conversaciones/<int:pk>/', conversacion_views.ConversacionDetailView.as_view(), name='conversacion_detalle'),
    path('alertas/', alerta_views.AlertaListView.as_view(), name='alertas'),
    path('tablero/', tablero_views.TableroView.as_view(), name='tablero'),
    path('tablero/informe/', tablero_views.InformeSemanalView.as_view(), name='tablero_informe'),
    path('tablero/quejas.csv', tablero_views.QuejasCSVView.as_view(), name='tablero_quejas_csv'),
    path('tablero/sugerencias/<int:pk>/', tablero_views.SugerenciaGestionView.as_view(), name='tablero_sugerencia'),
    path('tablero/resumen-ia/', tablero_views.ResumenIAView.as_view(), name='tablero_resumen_ia'),
    path('alertas/<int:pk>/', alerta_views.AlertaDetailView.as_view(), name='alerta_detalle'),
    path('encuestas/', encuesta_views.EncuestaListView.as_view(), name='encuestas'),
    path('encuestas.csv', encuesta_views.EncuestaCSVView.as_view(), name='encuestas_csv'),
    path('alertas/<int:pk>/gestion/', alerta_views.AlertaGestionView.as_view(), name='alerta_gestion'),

    # ── Catálogo (Fase 2b) ──────────────────────────────────────────────
    path('catalogo/', catalog_views.CatalogPageView.as_view(), name='catalogo'),
    path('catalogo/importar/', catalog_views.ImportarCatalogoView.as_view(), name='catalogo_importar'),
    path('catalogo/importar/plantilla.csv', catalog_views.PlantillaCatalogoCSVView.as_view(), name='catalogo_plantilla_csv'),

    path('catalogo/categorias/nueva/', catalog_views.CategoriaCreateRowView.as_view(), name='categoria_nueva'),
    path('catalogo/categorias/nueva/cancelar/', catalog_views.CategoriaNewTriggerView.as_view(), name='categoria_nueva_cancelar'),
    path('catalogo/categorias/<int:pk>/', catalog_views.CategoriaDetailRowView.as_view(), name='categoria_row'),
    path('catalogo/categorias/<int:pk>/editar/', catalog_views.CategoriaEditRowView.as_view(), name='categoria_editar'),
    path('catalogo/categorias/<int:pk>/toggle/', catalog_views.CategoriaToggleActiveView.as_view(), name='categoria_toggle'),

    path('catalogo/items/nuevo/', catalog_views.ItemCreateRowView.as_view(), name='item_nuevo'),
    path('catalogo/items/nuevo/cancelar/', catalog_views.ItemNewTriggerView.as_view(), name='item_nuevo_cancelar'),
    path('catalogo/items/<int:pk>/', catalog_views.ItemDetailRowView.as_view(), name='item_row'),
    path('catalogo/items/<int:pk>/editar/', catalog_views.ItemEditRowView.as_view(), name='item_editar'),
    path('catalogo/items/<int:pk>/toggle/', catalog_views.ItemToggleActiveView.as_view(), name='item_toggle'),
    path('catalogo/items/<int:pk>/detalle/', catalog_views.CatalogItemDetailView.as_view(), name='catalogo_item_detalle'),

    # ── Parámetros de Costo (Fase 2b) ───────────────────────────────────
    path('parametros-costo/', catalog_views.ParametrosCostoPageView.as_view(), name='parametros_costo'),

    path('parametros-costo/nuevo/', catalog_views.ParametroCreateRowView.as_view(), name='parametro_nuevo'),
    path('parametros-costo/nuevo/cancelar/', catalog_views.ParametroNewTriggerView.as_view(), name='parametro_nuevo_cancelar'),
    path('parametros-costo/<int:pk>/', catalog_views.ParametroDetailRowView.as_view(), name='parametro_row'),
    path('parametros-costo/<int:pk>/editar/', catalog_views.ParametroEditRowView.as_view(), name='parametro_editar'),
    path('parametros-costo/<int:pk>/toggle/', catalog_views.ParametroToggleActiveView.as_view(), name='parametro_toggle'),

    # ── APU (Fase 2c) ────────────────────────────────────────────────────
    path('apu/', apu_views.APUListView.as_view(), name='apu'),
    path('apu/nuevo/', apu_views.APUCreateView.as_view(), name='apu_nuevo'),
    path('apu/<int:pk>/', apu_views.APUBuildView.as_view(), name='apu_detalle'),
    path('apu/<int:pk>/marcar-completo/', apu_views.APUMarcarCompletoView.as_view(), name='apu_marcar_completo'),
    path('apu/<int:pk>/enviar-cotizacion/', apu_views.APUEnviarCotizacionView.as_view(), name='apu_enviar_cotizacion'),
    path('apu/<int:pk>/volver-a-borrador/', apu_views.APUVolverBorradorView.as_view(), name='apu_volver_borrador'),

    path('apu/<int:apu_pk>/selector/', apu_views.APUSelectorView.as_view(), name='apu_selector'),
    path('apu/<int:apu_pk>/medidas/campos/', apu_views.APUMedidaFormView.as_view(), name='apu_medida_campos'),
    path('apu/<int:apu_pk>/medidas/agregar/', apu_views.APUMedidaAgregarView.as_view(), name='apu_medida_agregar'),
    path('apu/medidas/<int:pk>/eliminar/', apu_views.APUMedidaEliminarView.as_view(), name='apu_medida_eliminar'),
    path('apu/<int:apu_pk>/items/agregar-catalogo/', apu_views.APUItemAddCatalogoView.as_view(), name='apu_item_agregar_catalogo'),
    path('apu/<int:apu_pk>/items/agregar-sugerencia/', apu_views.APUSugerenciaAgregarView.as_view(), name='apu_sugerencia_agregar'),
    path('apu/<int:apu_pk>/items/agregar-libre/',apu_views.APUItemAddLibreView.as_view(), name='apu_item_agregar_libre'),
    path('apu/<int:apu_pk>/items/agregar-libre/cancelar/', apu_views.APUItemLibreTriggerView.as_view(), name='apu_item_agregar_libre_cancelar'),
    path('apu/items/<int:pk>/', apu_views.APUItemRowView.as_view(), name='apu_item_row'),
    path('apu/items/<int:pk>/editar/', apu_views.APUItemEditRowView.as_view(), name='apu_item_editar'),
    path('apu/items/<int:pk>/eliminar/', apu_views.APUItemDeleteView.as_view(), name='apu_item_eliminar'),

    path('apu/<int:apu_pk>/parametros/<int:parametro_pk>/toggle/', apu_views.APUParametroToggleView.as_view(), name='apu_parametro_toggle'),

    # ── Cotizaciones (Fase 2d) ───────────────────────────────────────────
    path('cotizaciones/', quotation_views.QuotationListView.as_view(), name='cotizaciones'),
    path('cotizaciones/nueva/', quotation_views.QuotationApuSelectView.as_view(), name='cotizaciones_nueva'),
    path('cotizaciones/generar/<int:apu_pk>/', quotation_views.QuotationCreateView.as_view(), name='cotizacion_generar'),
    path('cotizaciones/<int:pk>/', quotation_views.QuotationDetailView.as_view(), name='cotizacion_detalle'),
    path('cotizaciones/<int:pk>/aprobar/', quotation_views.QuotationApproveView.as_view(), name='cotizacion_aprobar'),
    path('cotizaciones/<int:pk>/rechazar/', quotation_views.QuotationRejectView.as_view(), name='cotizacion_rechazar'),
    path('cotizaciones/<int:pk>/reenviar/', quotation_views.QuotationResendView.as_view(), name='cotizacion_reenviar'),

    # N57B: reenviar un correo que falló (avisos al equipo y al cliente)
    path('correos/<int:pk>/reenviar/', views_correo.CorreoReenviarView.as_view(), name='correo_reenviar'),
    path('cotizaciones/<int:pk>/pdf/', quotation_views.QuotationPdfView.as_view(), name='cotizacion_pdf'),
    path('cotizaciones/<int:pk>/volver-a-editar/', quotation_views.QuotationVolverEditarView.as_view(), name='cotizacion_volver_editar'),

    # ── Agenda (Fase 2e) ─────────────────────────────────────────────────
    path('agenda/', agenda_views.AppointmentListView.as_view(), name='agenda'),
    path('agenda/nueva/', agenda_views.AppointmentCreateView.as_view(), name='cita_nueva'),
    path('agenda/<int:pk>/editar/', agenda_views.AppointmentUpdateView.as_view(), name='cita_editar'),
    path('agenda/<int:pk>/cancelar/', agenda_views.AppointmentCancelView.as_view(), name='cita_cancelar'),
    path('agenda/<int:pk>/confirmar/', agenda_views.AppointmentConfirmView.as_view(), name='cita_confirmar'),
    path('agenda/<int:pk>/avisar-whatsapp/', agenda_views.AppointmentAvisoWhatsAppView.as_view(), name='cita_avisar_whatsapp'),
    path('agenda/<int:pk>/avisar-correo/', agenda_views.AppointmentAvisoCorreoView.as_view(), name='cita_avisar_correo'),
]
