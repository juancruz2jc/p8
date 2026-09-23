from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase

from apps.apu.calculo import calcular_totales
from apps.apu.models import APU, APUCostParameter, APUItem
from apps.catalog.models import CatalogItem, CostParameter
from apps.portal.models import ProjectInquiry


class CalcularTotalesTests(TestCase):
    """Mismo ejemplo usado en la verificación manual (ver resumen de la
    tarea) — si estos números cambian acá, avisar para actualizar también
    las instrucciones de verificación manual, deben quedar sincronizados."""

    def setUp(self):
        self.user = User.objects.create_user('u_test_apu', password='x')
        self.apu = APU.objects.create(
            creado_por=self.user, nombre_proyecto='Casa Test', cliente_nombre='Cliente Test',
        )

    def _add_item(self, tipo, cantidad, precio):
        APUItem.objects.create(
            apu=self.apu, descripcion_libre=f'Línea {tipo}',
            cantidad=Decimal(cantidad), precio_unitario_snapshot=Decimal(precio), tipo_snapshot=tipo,
        )

    def _add_parametro(self, aplica_a, tipo, valor, nombre='Param'):
        APUCostParameter.objects.create(
            apu=self.apu, nombre_snapshot=nombre, tipo_snapshot=tipo,
            aplica_a_snapshot=aplica_a, valor_snapshot=Decimal(valor),
        )

    def test_apu_sin_items_ni_parametros_da_todo_en_cero(self):
        totales = calcular_totales(self.apu)
        self.assertEqual(totales['total_final'], Decimal('0.00'))
        self.assertEqual(totales['materiales']['subtotal'], Decimal('0.00'))

    def test_subtotales_por_tipo(self):
        self._add_item(CatalogItem.TipoItem.MATERIAL, '10', '25000')
        self._add_item(CatalogItem.TipoItem.MANO_DE_OBRA, '5', '40000')
        self._add_item(CatalogItem.TipoItem.SERVICIO, '2', '15000')
        totales = calcular_totales(self.apu)
        self.assertEqual(totales['materiales']['subtotal'], Decimal('250000.00'))
        self.assertEqual(totales['mano_obra']['subtotal'], Decimal('200000.00'))
        self.assertEqual(totales['servicios']['subtotal'], Decimal('30000.00'))

    def test_ejemplo_completo_con_recargos_de_cada_categoria(self):
        # Items
        self._add_item(CatalogItem.TipoItem.MATERIAL, '10', '25000')       # 250.000
        self._add_item(CatalogItem.TipoItem.MANO_DE_OBRA, '5', '40000')    # 200.000
        self._add_item(CatalogItem.TipoItem.SERVICIO, '2', '15000')        # 30.000

        # Parámetros — uno por cada subtotal + uno de total general
        self._add_parametro(CostParameter.AplicaA.SUBTOTAL_MATERIALES, CostParameter.TipoParametro.PORCENTAJE, '19', 'IVA materiales')
        self._add_parametro(CostParameter.AplicaA.SUBTOTAL_MANO_OBRA, CostParameter.TipoParametro.VALOR_FIJO, '20000', 'Recargo mano de obra especializada')
        self._add_parametro(CostParameter.AplicaA.SUBTOTAL_SERVICIOS, CostParameter.TipoParametro.PORCENTAJE, '10', 'Recargo servicios')
        self._add_parametro(CostParameter.AplicaA.TOTAL_GENERAL, CostParameter.TipoParametro.PORCENTAJE, '5', 'Recargo administrativo')

        totales = calcular_totales(self.apu)

        self.assertEqual(totales['materiales']['subtotal'], Decimal('250000.00'))
        self.assertEqual(totales['materiales']['total_recargos'], Decimal('47500.00'))
        self.assertEqual(totales['materiales']['con_recargo'], Decimal('297500.00'))

        self.assertEqual(totales['mano_obra']['subtotal'], Decimal('200000.00'))
        self.assertEqual(totales['mano_obra']['total_recargos'], Decimal('20000.00'))
        self.assertEqual(totales['mano_obra']['con_recargo'], Decimal('220000.00'))

        self.assertEqual(totales['servicios']['subtotal'], Decimal('30000.00'))
        self.assertEqual(totales['servicios']['total_recargos'], Decimal('3000.00'))
        self.assertEqual(totales['servicios']['con_recargo'], Decimal('33000.00'))

        self.assertEqual(totales['base_total_general'], Decimal('550500.00'))
        self.assertEqual(totales['total_recargos_total_general'], Decimal('27525.00'))
        self.assertEqual(totales['total_final'], Decimal('578025.00'))

    def test_valor_fijo_no_depende_del_subtotal(self):
        self._add_item(CatalogItem.TipoItem.MATERIAL, '1', '1000')
        self._add_parametro(CostParameter.AplicaA.SUBTOTAL_MATERIALES, CostParameter.TipoParametro.VALOR_FIJO, '500')
        totales = calcular_totales(self.apu)
        self.assertEqual(totales['materiales']['total_recargos'], Decimal('500.00'))
        self.assertEqual(totales['materiales']['con_recargo'], Decimal('1500.00'))

    def test_parametro_de_otra_categoria_no_afecta(self):
        self._add_item(CatalogItem.TipoItem.MATERIAL, '1', '1000')
        self._add_parametro(CostParameter.AplicaA.SUBTOTAL_MANO_OBRA, CostParameter.TipoParametro.PORCENTAJE, '50')
        totales = calcular_totales(self.apu)
        self.assertEqual(totales['materiales']['total_recargos'], Decimal('0.00'))
        self.assertEqual(totales['total_final'], Decimal('1000.00'))


class APUDesdeSolicitudTests(TestCase):
    """Addendum Módulo 3, Paso 3 (vínculo APU <-> Solicitudes): el punto de
    entrada `?solicitud=<pk>` en /admin-p8/apu/nuevo/ (ver apps/portal/admin.py
    para el botón que arma esta URL) y el pre-llenado best-effort de la
    primera línea."""

    def setUp(self):
        self.trabajador = User.objects.create_user('trab_apu_inq', password='pass12345')
        self.trabajador.groups.add(Group.objects.get(name='Trabajador'))
        self.ct = self.client_class()
        self.ct.login(username='trab_apu_inq', password='pass12345')

    def test_crear_apu_desde_solicitud_guarda_el_vinculo_y_precarga_cliente(self):
        inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Ana Torres', cliente_telefono='+573109876543',
            descripcion='Cambio de cerámica sobre repello',
            roles_identificados=['Maestro', 'Ayudante'],
            precio_solo_mano_obra={'min': 25000, 'max': 35000},
            area_o_longitud=20.0,
        )

        r = self.ct.get(f'/admin-p8/apu/nuevo/?solicitud={inquiry.pk}')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Ana Torres')  # precargado en el value del input

        r = self.ct.post(f'/admin-p8/apu/nuevo/?solicitud={inquiry.pk}', {
            'nombre_proyecto': inquiry.descripcion,
            'cliente_nombre': inquiry.cliente_nombre,
            'cliente_telefono': inquiry.cliente_telefono,
            'solicitud': inquiry.pk,
        })
        self.assertEqual(r.status_code, 302)

        apu = APU.objects.get(nombre_proyecto=inquiry.descripcion)
        self.assertEqual(apu.proyecto_inquiry_id, inquiry.pk)

    def test_item_sugerido_se_precarga_editable_con_precio_y_cantidad_de_la_solicitud(self):
        inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Ana Torres', descripcion='Cambio de cerámica sobre repello',
            roles_identificados=['Maestro', 'Ayudante'],
            precio_solo_mano_obra={'min': 25000, 'max': 35000},
            area_o_longitud=20.0,
        )
        r = self.ct.post(f'/admin-p8/apu/nuevo/?solicitud={inquiry.pk}', {
            'nombre_proyecto': inquiry.descripcion, 'cliente_nombre': inquiry.cliente_nombre,
            'cliente_telefono': '', 'solicitud': inquiry.pk,
        })
        self.assertEqual(r.status_code, 302)
        apu = APU.objects.get(proyecto_inquiry=inquiry)

        self.assertEqual(apu.items.count(), 1)
        item = apu.items.first()
        self.assertIn('Cambio de cerámica sobre repello', item.descripcion_libre)
        self.assertIn('Maestro', item.descripcion_libre)
        self.assertIn('Ayudante', item.descripcion_libre)
        self.assertEqual(item.cantidad, Decimal('20.00'))
        self.assertEqual(item.precio_unitario_snapshot, Decimal('30000.00'))  # punto medio 25000-35000
        self.assertEqual(item.tipo_snapshot, CatalogItem.TipoItem.MANO_DE_OBRA)

        # Es una línea libre normal — el admin puede editarla/borrarla como
        # cualquier otra, no es un dato bloqueado (ver APUItemEditRowView).
        r = self.ct.post(f'/admin-p8/apu/items/{item.pk}/editar/', {
            'descripcion_libre': 'Precio corregido tras revisar costos internos',
            'tipo_snapshot': CatalogItem.TipoItem.MANO_DE_OBRA, 'cantidad': '20',
            'precio_unitario_snapshot': '28000',
        })
        self.assertEqual(r.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.descripcion_libre, 'Precio corregido tras revisar costos internos')
        self.assertEqual(item.precio_unitario_snapshot, Decimal('28000.00'))

    def test_sin_precio_ni_area_no_bloquea_creacion_y_marca_para_completar(self):
        inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Cliente Sin Precio', descripcion='Construcción mixta',
            cotizacion_tras_visita=True,
        )
        r = self.ct.post(f'/admin-p8/apu/nuevo/?solicitud={inquiry.pk}', {
            'nombre_proyecto': inquiry.descripcion, 'cliente_nombre': inquiry.cliente_nombre,
            'cliente_telefono': '', 'solicitud': inquiry.pk,
        })
        self.assertEqual(r.status_code, 302)
        apu = APU.objects.get(proyecto_inquiry=inquiry)
        item = apu.items.first()
        self.assertEqual(item.precio_unitario_snapshot, Decimal('0.00'))
        self.assertEqual(item.cantidad, Decimal('1'))
        self.assertIn('completar', item.descripcion_libre)

    def test_apu_sin_solicitud_de_origen_funciona_igual_que_antes(self):
        r = self.ct.post('/admin-p8/apu/nuevo/', {
            'nombre_proyecto': 'Proyecto manual', 'cliente_nombre': 'Cliente Manual', 'cliente_telefono': '',
        })
        self.assertEqual(r.status_code, 302)
        apu = APU.objects.get(nombre_proyecto='Proyecto manual')
        self.assertIsNone(apu.proyecto_inquiry)
        self.assertEqual(apu.items.count(), 0)  # sin solicitud, no hay nada que sugerir

    def test_solicitud_con_varios_servicios_precarga_una_linea_por_servicio(self):
        # Addendum (selección de múltiples servicios): con
        # `servicios_detalle` poblado, se crea UNA línea de APU POR
        # servicio (no una sola línea genérica) — cada una con su propio
        # precio "elegido" (respeta `preferencia_precio` de ESE servicio) y
        # su propia cantidad (su área, o 1 si es por unidad/paquete).
        inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Marcela Ríos',
            descripcion='Levantamiento de cerámica; Instalación de sanitario (inodoro); Closets y muebles a medida',
            servicios_detalle=[
                {
                    'servicio_id': '1', 'nombre': 'Levantamiento de cerámica',
                    'categoria': 'pisos_paredes_pintura', 'unidad_cobro': 'm²',
                    'area_o_longitud': 10.0, 'preferencia_precio': None, 'roles': ['Ayudante'],
                    'incluido_sin_costo': False,
                    'precio_solo_mano_obra': {'min': 8000, 'max': 15000}, 'precio_con_materiales': None,
                    'precio_total_solo_mano_obra': {'min': 80000, 'max': 150000},
                    'precio_total_con_materiales': None, 'cotizacion_tras_visita': False,
                },
                {
                    'servicio_id': '13a', 'nombre': 'Instalación de sanitario (inodoro)',
                    'categoria': 'plomeria_electricidad', 'unidad_cobro': 'unidad',
                    'area_o_longitud': None, 'preferencia_precio': None, 'roles': ['Plomero'],
                    'incluido_sin_costo': False,
                    'precio_solo_mano_obra': {'min': 150000, 'max': 250000}, 'precio_con_materiales': None,
                    'precio_total_solo_mano_obra': None, 'precio_total_con_materiales': None,
                    'cotizacion_tras_visita': False,
                },
                {
                    'servicio_id': '9', 'nombre': 'Construcción mixta (tradicional + liviana)',
                    'categoria': 'construccion_nueva', 'unidad_cobro': 'Paquete combinado',
                    'area_o_longitud': None, 'preferencia_precio': None, 'roles': [],
                    'incluido_sin_costo': False,
                    'precio_solo_mano_obra': None, 'precio_con_materiales': None,
                    'precio_total_solo_mano_obra': None, 'precio_total_con_materiales': None,
                    'cotizacion_tras_visita': True,
                },
            ],
        )
        r = self.ct.post(f'/admin-p8/apu/nuevo/?solicitud={inquiry.pk}', {
            'nombre_proyecto': inquiry.descripcion, 'cliente_nombre': inquiry.cliente_nombre,
            'cliente_telefono': '', 'solicitud': inquiry.pk,
        })
        self.assertEqual(r.status_code, 302)
        apu = APU.objects.get(proyecto_inquiry=inquiry)

        self.assertEqual(apu.items.count(), 3)
        items = list(apu.items.order_by('id'))

        self.assertIn('Levantamiento de cerámica', items[0].descripcion_libre)
        self.assertIn('Ayudante', items[0].descripcion_libre)
        self.assertEqual(items[0].cantidad, Decimal('10.00'))
        self.assertEqual(items[0].precio_unitario_snapshot, Decimal('115000.00'))  # medio de 80.000-150.000

        self.assertIn('Instalación de sanitario', items[1].descripcion_libre)
        self.assertEqual(items[1].cantidad, Decimal('1'))  # sin área -> 1
        self.assertEqual(items[1].precio_unitario_snapshot, Decimal('200000.00'))  # medio de 150.000-250.000

        self.assertIn('Construcción mixta', items[2].descripcion_libre)
        self.assertIn('completar', items[2].descripcion_libre)  # sin precio de referencia
        self.assertEqual(items[2].precio_unitario_snapshot, Decimal('0.00'))
