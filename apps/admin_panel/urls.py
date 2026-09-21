from django.urls import path

from apps.admin_panel import views
from apps.apu import views as apu_views
from apps.agenda import views as agenda_views
from apps.catalog import views as catalog_views
from apps.quotations import views as quotation_views

app_name = 'admin_panel'

urlpatterns = [
    path('login/', views.PanelLoginView.as_view(), name='login'),
    path('logout/', views.PanelLogoutView.as_view(), name='logout'),
    path('', views.DashboardView.as_view(), name='dashboard'),

    # ── Catálogo (Fase 2b) ──────────────────────────────────────────────
    path('catalogo/', catalog_views.CatalogPageView.as_view(), name='catalogo'),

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
    path('catalogo/items/<int:pk>/detalle/registrar-precio/', catalog_views.RegistrarPrecioActualView.as_view(), name='catalogo_item_registrar_precio'),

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
    path('apu/<int:pk>/volver-a-borrador/', apu_views.APUVolverBorradorView.as_view(), name='apu_volver_borrador'),

    path('apu/<int:apu_pk>/items/agregar-catalogo/', apu_views.APUItemAddCatalogoView.as_view(), name='apu_item_agregar_catalogo'),
    path('apu/<int:apu_pk>/items/agregar-libre/', apu_views.APUItemAddLibreView.as_view(), name='apu_item_agregar_libre'),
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

    # ── Agenda (Fase 2e) ─────────────────────────────────────────────────
    path('agenda/', agenda_views.AppointmentListView.as_view(), name='agenda'),
    path('agenda/nueva/', agenda_views.AppointmentCreateView.as_view(), name='cita_nueva'),
    path('agenda/<int:pk>/editar/', agenda_views.AppointmentUpdateView.as_view(), name='cita_editar'),
    path('agenda/<int:pk>/cancelar/', agenda_views.AppointmentCancelView.as_view(), name='cita_cancelar'),
    path('agenda/<int:pk>/confirmar/', agenda_views.AppointmentConfirmView.as_view(), name='cita_confirmar'),
]
