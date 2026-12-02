# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: APU: cálculo, líneas, medidas y envío.
# Correr: python manage.py test apps.apu.tests
# (las marcadas pytest: python -m pytest apps/apu/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from apps.apu.calculo import calcular_totales
from apps.apu.models import APU, APUCostParameter, APUItem, APUMedicion
from apps.catalog.models import CatalogItem, CostParameter
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation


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
        self.usuario = User.objects.create_user('usuario_apu_inq', password='pass12345')
        self.usuario.groups.add(Group.objects.get(name='Administrador Principal'))
        self.ct = self.client_class()
        self.ct.login(username='usuario_apu_inq', password='pass12345')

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

        # El APU nace vacío: la referencia del chatbot se muestra aparte.
        self.assertEqual(apu.items.count(), 0)
        r = self.ct.get(f'/admin-p8/apu/{apu.pk}/')
        self.assertContains(r, 'Referencia del chatbot')
        self.assertContains(r, 'Agregar al APU')

        agregar = f'/admin-p8/apu/{apu.pk}/items/agregar-sugerencia/'
        r = self.ct.post(agregar, {'indice': '0'})
        self.assertContains(r, 'Agregada al APU')
        self.ct.post(agregar, {'indice': '0'})  # un segundo clic no la duplica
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
        self.assertEqual(apu.items.count(), 0)
        self.ct.post(f'/admin-p8/apu/{apu.pk}/items/agregar-sugerencia/', {'indice': '0'})
        item = apu.items.first()
        self.assertEqual(item.precio_unitario_snapshot, Decimal('0.00'))
        self.assertEqual(item.cantidad, Decimal('1'))
        self.assertIn('completar', item.descripcion_libre)

    def test_la_cantidad_sugerida_usa_lo_medido_en_la_visita(self):
        inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Luis', descripcion='Pintura',
            servicios_detalle=[{
                'nombre': 'Pintura de paredes', 'unidad_cobro': 'm² (pared)', 'area_o_longitud': 30.0,
                'precio_solo_mano_obra': {'min': 10000, 'max': 20000}, 'precio_con_materiales': None,
            }],
        )
        self.ct.post(f'/admin-p8/apu/nuevo/?solicitud={inquiry.pk}', {
            'nombre_proyecto': 'Pintura', 'cliente_nombre': 'Luis', 'cliente_telefono': '', 'solicitud': inquiry.pk,
        })
        apu = APU.objects.get(proyecto_inquiry=inquiry)
        APUMedicion.objects.create(apu=apu, servicio='Pintura de paredes', tipo='superficie', valores={},
                                   resultado=Decimal('42.50'), unidad='m2')
        self.ct.post(f'/admin-p8/apu/{apu.pk}/items/agregar-sugerencia/', {'indice': '0'})
        item = apu.items.get()
        self.assertEqual(item.cantidad, Decimal('42.50'))
        self.assertEqual(item.precio_unitario_snapshot, Decimal('15000.00'))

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
        self.assertEqual(apu.items.count(), 0)
        for indice in range(3):
            self.ct.post(f'/admin-p8/apu/{apu.pk}/items/agregar-sugerencia/', {'indice': str(indice)})

        self.assertEqual(apu.items.count(), 3)
        items = list(apu.items.order_by('id'))

        self.assertIn('Levantamiento de cerámica', items[0].descripcion_libre)
        self.assertIn('Ayudante', items[0].descripcion_libre)
        self.assertEqual(items[0].cantidad, Decimal('10.00'))
        # Tarifa POR m² (medio de 8.000-15.000) × 10 m²; el total del
        # chatbot (80.000-150.000) ya viene multiplicado y no es precio unitario.
        self.assertEqual(items[0].precio_unitario_snapshot, Decimal('11500.00'))
        self.assertEqual(items[0].servicio, 'Levantamiento de cerámica')

        self.assertIn('Instalación de sanitario', items[1].descripcion_libre)
        self.assertEqual(items[1].cantidad, Decimal('1'))  # sin área -> 1
        self.assertEqual(items[1].precio_unitario_snapshot, Decimal('200000.00'))  # medio de 150.000-250.000

        self.assertIn('Construcción mixta', items[2].descripcion_libre)
        self.assertIn('completar', items[2].descripcion_libre)  # sin precio de referencia
        self.assertEqual(items[2].precio_unitario_snapshot, Decimal('0.00'))


class LineasEnLaTablaTests(TestCase):
    """Agregar/eliminar líneas reemplaza el <tbody> completo (envuelto en
    <template>, ver apu/views._render_items_tbody): antes la fila nueva
    viajaba suelta y el navegador la mostraba como texto debajo del
    formulario, fuera de la tabla."""

    def setUp(self):
        from apps.catalog.models import CategoriaItem
        self.user = User.objects.create_user('u_lineas', password='pass12345')
        self.user.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='u_lineas', password='pass12345')
        self.apu = APU.objects.create(creado_por=self.user, nombre_proyecto='Baño', cliente_nombre='Ana')
        categoria = CategoriaItem.objects.create(nombre='Pisos')
        self.item = CatalogItem.objects.create(
            nombre='Porcelanato', unidad_medida='m2', tipo='material', categoria=categoria,
            precio_base=Decimal('12000'),
        )

    def _agregar(self, cantidad):
        return self.client.post(f'/admin-p8/apu/{self.apu.pk}/items/agregar-catalogo/',
                                {'catalog_item': self.item.pk, 'cantidad': cantidad})

    def test_la_respuesta_trae_la_tabla_completa_dentro_de_template(self):
        r = self._agregar('12')
        html = r.content.decode()
        inicio = html.index('<template>')
        self.assertLess(inicio, html.index('<tbody id="apu-items-tbody" hx-swap-oob="true">'))
        self.assertIn('Porcelanato', html)
        self.assertNotIn('Sin líneas todavía', html)

    def test_el_mismo_item_suma_la_cantidad_en_vez_de_repetir_la_linea(self):
        self._agregar('12')
        self._agregar('3')
        self.assertEqual(self.apu.items.count(), 1)
        self.assertEqual(self.apu.items.get().cantidad, Decimal('15'))

    def test_si_el_precio_del_catalogo_cambio_va_en_otra_linea(self):
        self._agregar('12')
        self.item.precio_base = Decimal('15000')
        self.item.save()
        self._agregar('3')
        self.assertEqual(self.apu.items.count(), 2)

    def test_al_borrar_la_ultima_linea_vuelve_el_mensaje_de_tabla_vacia(self):
        self._agregar('5')
        linea = self.apu.items.get()
        r = self.client.post(f'/admin-p8/apu/items/{linea.pk}/eliminar/')
        self.assertIn('Sin líneas todavía', r.content.decode())


class ListadoAPUTests(TestCase):
    """Búsqueda, orden y botón "Ver" (ícono de ojo) del listado de APU."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_lista_apu', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_lista_apu', password='pass12345')
        self.bano = APU.objects.create(creado_por=self.admin, nombre_proyecto='Baño principal', cliente_nombre='Zoila')
        self.cocina = APU.objects.create(creado_por=self.admin, nombre_proyecto='Cocina integral', cliente_nombre='Andrés')

    def _proyectos(self, url):
        return [a.nombre_proyecto for a in self.client.get(url).context['apus']]

    def test_busca_por_proyecto_o_cliente(self):
        self.assertEqual(self._proyectos('/admin-p8/apu/?q=cocina'), ['Cocina integral'])
        self.assertEqual(self._proyectos('/admin-p8/apu/?q=zoila'), ['Baño principal'])

    def test_ordena_por_proyecto_y_cliente(self):
        self.assertEqual(self._proyectos('/admin-p8/apu/?orden=proyecto'), ['Baño principal', 'Cocina integral'])
        self.assertEqual(self._proyectos('/admin-p8/apu/?orden=cliente'), ['Cocina integral', 'Baño principal'])

    def test_cada_fila_tiene_boton_ver(self):
        r = self.client.get('/admin-p8/apu/')
        self.assertContains(r, 'data-lucide="eye"', count=2)
        self.assertContains(r, f'href="/admin-p8/apu/{self.bano.pk}/"')


class RecomendacionesTests(TestCase):
    """apps/apu/recomendaciones.py: qué ítems del catálogo se sugieren para
    un servicio, y por qué."""

    def setUp(self):
        from apps.catalog.models import CategoriaItem
        self.user = User.objects.create_user('u_reco', password='x')
        pinturas = CategoriaItem.objects.create(nombre='Pinturas')
        pisos = CategoriaItem.objects.create(nombre='Pisos')

        def crear(nombre, cat, **kw):
            return CatalogItem.objects.create(nombre=nombre, categoria=cat, tipo='material',
                                              unidad_medida='unidad', precio_base=Decimal('1000'), **kw)
        self.vinilo = crear('Pinturas Viniltex tipo 1', pinturas)
        self.rodillo = crear('Rodillo felpa 9 pulgadas', pinturas)
        self.lija = crear('Lija de agua 150', pinturas)
        self.porcelanato = crear('Porcelanato 60x60', pisos)
        self.pegante = crear('Pegante para cerámica', pisos)
        self.cinta = crear('Cinta de enmascarar', pinturas, palabras_clave='pintura, paredes')
        self.inactivo = crear('Pintura vieja', pinturas, activo=False)

    def _nombres(self, servicio, **kw):
        from apps.apu.recomendaciones import recomendar
        return [r.item.nombre for r in recomendar(servicio, **kw)]

    def test_pintura_trae_pinturas_aunque_este_en_plural_y_sus_herramientas(self):
        nombres = self._nombres('Pintura — 2ª mano (acumulado)')
        self.assertIn(nombres[0], ('Pinturas Viniltex tipo 1', 'Cinta de enmascarar'))  # coincidencia directa
        for esperado in ('Pinturas Viniltex tipo 1', 'Rodillo felpa 9 pulgadas', 'Lija de agua 150',
                         'Cinta de enmascarar'):
            self.assertIn(esperado, nombres)
        self.assertNotIn('Porcelanato 60x60', nombres)
        self.assertNotIn('Pintura vieja', nombres)  # inactivo

    def test_ceramica_trae_porcelanato_y_pegante_no_pintura(self):
        nombres = self._nombres('Cambio de cerámica sobre repello en buen estado')
        self.assertIn('Porcelanato 60x60', nombres)
        self.assertIn('Pegante para cerámica', nombres)
        self.assertNotIn('Rodillo felpa 9 pulgadas', nombres)

    def test_palabras_clave_del_catalogo_cuentan(self):
        # Nada en el nombre relaciona un tapete con una fachada: solo su palabra clave.
        from apps.catalog.models import CategoriaItem
        varios = CategoriaItem.objects.create(nombre='Varios')
        tapete = CatalogItem.objects.create(nombre='Tapete protector', categoria=varios,
                                            tipo='material', unidad_medida='unidad', precio_base=Decimal('1000'))
        self.assertNotIn('Tapete protector', self._nombres('Remodelación de fachadas'))
        tapete.palabras_clave = 'fachada, andamio'
        tapete.save()
        self.assertIn('Tapete protector', self._nombres('Remodelación de fachadas'))

    def test_el_historial_pesa_mas_que_las_palabras(self):
        servicio = 'Pintura — 2ª mano (acumulado)'
        for i in range(3):
            apu = APU.objects.create(creado_por=self.user, nombre_proyecto=f'P{i}', cliente_nombre='C')
            APUItem.objects.create(apu=apu, catalog_item=self.lija, cantidad=1, precio_unitario_snapshot=1000,
                                   tipo_snapshot='material', servicio=servicio)
        from apps.apu.recomendaciones import recomendar
        primera = recomendar(servicio)[0]
        self.assertEqual(primera.item, self.lija)
        self.assertIn('Usado en 3 APU de este servicio', primera.motivos)

    def test_servicio_sin_relacion_no_inventa_recomendaciones(self):
        self.assertEqual(self._nombres('Instalación de calentador de agua'), [])
        self.assertEqual(self._nombres(''), [])

    def test_marca_los_que_ya_estan_en_el_apu(self):
        from apps.apu.recomendaciones import recomendar
        recs = {r.item.pk: r for r in recomendar('Pintura', ya_en_el_apu={self.rodillo.pk})}
        self.assertTrue(recs[self.rodillo.pk].ya_en_el_apu)
        self.assertFalse(recs[self.vinilo.pk].ya_en_el_apu)


class SelectorPorServicioTests(TestCase):
    """Agregar líneas paso a paso: servicio -> recomendados / buscar."""

    def setUp(self):
        from apps.catalog.models import CategoriaItem
        self.admin = User.objects.create_user('admin_sel', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_sel', password='pass12345')
        self.pintura = 'Pintura — 2ª mano (acumulado)'
        self.ceramica = 'Cambio de cerámica sobre repello en buen estado'
        inquiry = ProjectInquiry.objects.create(cliente_nombre='Ana', servicios_detalle=[
            {'nombre': self.pintura}, {'nombre': self.ceramica},
        ])
        self.apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=inquiry,
                                      nombre_proyecto='Casa Ana', cliente_nombre='Ana')
        pinturas = CategoriaItem.objects.create(nombre='Pinturas')
        pisos = CategoriaItem.objects.create(nombre='Pisos')
        self.vinilo = CatalogItem.objects.create(nombre='Vinilo blanco', categoria=pinturas, tipo='material',
                                                 unidad_medida='unidad', precio_base=Decimal('50000'))
        self.porcelanato = CatalogItem.objects.create(nombre='Porcelanato 60x60', categoria=pisos, tipo='material',
                                                      unidad_medida='m2', precio_base=Decimal('40000'))

    def test_la_pagina_muestra_los_servicios_y_las_recomendaciones_del_primero(self):
        r = self.client.get(f'/admin-p8/apu/{self.apu.pk}/')
        self.assertContains(r, '¿Para qué servicio es?')
        self.assertContains(r, 'Cambio de cerámica sobre repello')
        self.assertEqual([x.item for x in r.context['recomendaciones']], [self.vinilo])

    def test_cambiar_de_servicio_cambia_las_recomendaciones(self):
        r = self.client.get(f'/admin-p8/apu/{self.apu.pk}/selector/', {'servicio': self.ceramica})
        self.assertEqual([x.item for x in r.context['recomendaciones']], [self.porcelanato])

    def test_buscar_por_categoria_y_texto(self):
        url = f'/admin-p8/apu/{self.apu.pk}/selector/'
        r = self.client.get(url, {'solo': 'resultados', 'categoria': self.porcelanato.categoria_id})
        self.assertEqual(list(r.context['resultados']), [self.porcelanato])
        r = self.client.get(url, {'solo': 'resultados', 'q': 'vinil'})
        self.assertEqual(list(r.context['resultados']), [self.vinilo])

    def test_la_linea_queda_en_su_servicio_y_la_tabla_se_agrupa(self):
        url = f'/admin-p8/apu/{self.apu.pk}/items/agregar-catalogo/'
        self.client.post(url, {'catalog_item': self.vinilo.pk, 'cantidad': '2', 'servicio': self.pintura})
        r = self.client.post(url, {'catalog_item': self.porcelanato.pk, 'cantidad': '20', 'servicio': self.ceramica})
        self.assertEqual(self.apu.items.get(catalog_item=self.vinilo).servicio, self.pintura)
        self.assertEqual(self.apu.items.get(catalog_item=self.porcelanato).servicio, self.ceramica)
        html = r.content.decode()
        self.assertIn('scope="rowgroup"', html)  # subtítulo por servicio en la tabla
        self.assertIn('Agregado', html)

    def test_cantidad_invalida_muestra_el_error_junto_al_item(self):
        r = self.client.post(f'/admin-p8/apu/{self.apu.pk}/items/agregar-catalogo/',
                             {'catalog_item': self.vinilo.pk, 'cantidad': '0', 'servicio': self.pintura})
        self.assertContains(r, 'aria-invalid="true"')
        self.assertFalse(self.apu.items.exists())

    def test_servicio_manipulado_cae_en_el_primero(self):
        self.client.post(f'/admin-p8/apu/{self.apu.pk}/items/agregar-catalogo/',
                         {'catalog_item': self.vinilo.pk, 'cantidad': '1', 'servicio': 'otro inventado'})
        self.assertEqual(self.apu.items.get().servicio, self.pintura)


class PaginacionYUnidadesTests(TestCase):
    """Recomendados de a 4, buscador de a 6, y cantidades enteras para los
    ítems que se cuentan por unidades."""

    def setUp(self):
        from apps.catalog.models import CategoriaItem
        self.admin = User.objects.create_user('admin_pag', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_pag', password='pass12345')
        self.apu = APU.objects.create(creado_por=self.admin, nombre_proyecto='Pintura de fachada',
                                      cliente_nombre='Ana')
        self.cat = CategoriaItem.objects.create(nombre='Pinturas')
        self.items = [
            CatalogItem.objects.create(nombre=f'Pintura tipo {i:02d}', categoria=self.cat, tipo='material',
                                       unidad_medida='unidad', precio_base=Decimal('1000'))
            for i in range(1, 11)
        ]
        self.malla = CatalogItem.objects.create(nombre='Malla', categoria=self.cat, tipo='material',
                                                unidad_medida='m2', precio_base=Decimal('500'))
        self.url = f'/admin-p8/apu/{self.apu.pk}/selector/'

    def test_recomendados_de_a_4_con_paginas(self):
        r = self.client.get(f'/admin-p8/apu/{self.apu.pk}/')
        pagina = r.context['recomendaciones']
        self.assertEqual(len(pagina.object_list), 4)
        self.assertEqual(pagina.paginator.count, 11)  # todo lo de la categoría «Pinturas» coincide
        r = self.client.get(self.url, {'solo': 'recomendados', 'pag_rec': 3})
        self.assertEqual(len(r.context['recomendaciones'].object_list), 3)
        self.assertContains(r, '9–11 de 11 recomendados')

    def test_buscador_de_a_6_con_paginas(self):
        r = self.client.get(self.url, {'solo': 'resultados', 'categoria': self.cat.pk})
        self.assertEqual(len(r.context['resultados'].object_list), 6)
        self.assertContains(r, 'Página 1 de 2 · 11 ítems')
        r = self.client.get(self.url, {'solo': 'resultados', 'categoria': self.cat.pk, 'pag': 2})
        self.assertEqual(len(r.context['resultados'].object_list), 5)
        r = self.client.get(self.url, {'solo': 'resultados', 'categoria': self.cat.pk, 'pag': 'x'})
        self.assertEqual(r.context['resultados'].number, 1)  # página inválida: la primera

    def test_campo_cantidad_entero_para_unidades_y_decimal_para_m2(self):
        r = self.client.get(self.url, {'solo': 'resultados', 'q': 'pintura tipo 01'})
        self.assertContains(r, 'min="1" step="1"')
        r = self.client.get(self.url, {'solo': 'resultados', 'q': 'malla'})
        self.assertContains(r, 'min="0.01" step="0.01"')

    def test_no_acepta_media_unidad(self):
        agregar = f'/admin-p8/apu/{self.apu.pk}/items/agregar-catalogo/'
        r = self.client.post(agregar, {'catalog_item': self.items[0].pk, 'cantidad': '2.5'})
        self.assertContains(r, 'usa un número entero')
        self.assertFalse(self.apu.items.exists())
        self.client.post(agregar, {'catalog_item': self.items[0].pk, 'cantidad': '3'})
        self.client.post(agregar, {'catalog_item': self.malla.pk, 'cantidad': '12.5'})
        self.assertEqual(self.apu.items.count(), 2)

    def test_editar_una_linea_por_unidades_tampoco_acepta_decimales(self):
        linea = APUItem.objects.create(apu=self.apu, catalog_item=self.items[0], cantidad=2,
                                       precio_unitario_snapshot=1000, tipo_snapshot='material')
        r = self.client.get(f'/admin-p8/apu/items/{linea.pk}/editar/')
        self.assertContains(r, 'step="1"')
        r = self.client.post(f'/admin-p8/apu/items/{linea.pk}/editar/', {'cantidad': '1.5'})
        self.assertContains(r, 'usa un número entero')
        linea.refresh_from_db()
        self.assertEqual(linea.cantidad, 2)


class MedicionesCalculoTests(TestCase):
    """apps/apu/mediciones.py: fórmulas, validación y tipo sugerido."""

    def _calc(self, tipo, **datos):
        from apps.apu.mediciones import calcular
        return calcular(tipo, {k: str(v) for k, v in datos.items()})

    def test_formulas(self):
        self.assertEqual(self._calc('superficie', largo='4', ancho='3')[1], Decimal('12.00'))
        self.assertEqual(self._calc('paredes', largo='14', alto='2.4', descontar='3.6')[1], Decimal('30.00'))
        self.assertEqual(self._calc('paredes', largo='10', alto='2,5')[1], Decimal('25.00'))  # coma decimal, sin vanos
        self.assertEqual(self._calc('lineal', longitud='18.5')[1:3], (Decimal('18.50'), 'ml'))
        self.assertEqual(self._calc('vanos', ancho='1.2', alto='1', cantidad='3')[1], Decimal('3.60'))
        self.assertEqual(self._calc('volumen', largo='2', ancho='1', profundidad='0.5')[1:3], (Decimal('1.00'), 'm3'))
        self.assertEqual(self._calc('conteo', cantidad='2')[1:3], (Decimal('2.00'), 'unidad'))

    def test_errores(self):
        self.assertIn('ancho', self._calc('superficie', largo='4')[3])
        self.assertIn('largo', self._calc('superficie', largo='abc', ancho='2')[3])
        self.assertIn('cantidad', self._calc('vanos', ancho='1', alto='1', cantidad='1.5')[3])
        self.assertIn('descontar', self._calc('paredes', largo='2', alto='2', descontar='9')[3])
        errores = self._calc('libre', valor='3')[3]
        self.assertIn('nombre', errores)
        self.assertIn('unidad', errores)

    def test_tipo_sugerido_por_servicio(self):
        from apps.apu.mediciones import tipo_sugerido
        self.assertEqual(tipo_sugerido('Pintura — 2ª mano', {'categoria': 'pisos_paredes_pintura', 'servicio_id': '8b'}), 'paredes')
        self.assertEqual(tipo_sugerido('Cambio de tubería', {'categoria': 'plomeria_electricidad', 'servicio_id': '11'}), 'lineal')
        self.assertEqual(tipo_sugerido('Inodoro', {'categoria': 'plomeria_electricidad', 'servicio_id': '13a',
                                                   'unidad_cobro': 'unidad'}), 'conteo')
        self.assertEqual(tipo_sugerido('Porcelanato en la sala'), 'superficie')    # escrito a mano
        self.assertEqual(tipo_sugerido('Cimentación de la casa'), 'volumen')
        self.assertIsNone(tipo_sugerido('Asesoría general'))


class MedidasEnElAPUTests(TestCase):

    def setUp(self):
        from apps.catalog.models import CategoriaItem
        self.admin = User.objects.create_user('admin_med', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_med', password='pass12345')
        self.pintura = 'Pintura — 2ª mano (acumulado)'
        inquiry = ProjectInquiry.objects.create(cliente_nombre='Ana', servicios_detalle=[
            {'nombre': self.pintura, 'categoria': 'pisos_paredes_pintura', 'servicio_id': '8b',
             'unidad_cobro': 'm²', 'area_o_longitud': 30},
        ])
        self.apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=inquiry,
                                      nombre_proyecto='Casa Ana', cliente_nombre='Ana')
        cat = CategoriaItem.objects.create(nombre='Pinturas')
        self.vinilo = CatalogItem.objects.create(nombre='Pintura vinilo por m2', categoria=cat, tipo='material',
                                                 unidad_medida='m2', precio_base=Decimal('3000'))
        self.brocha = CatalogItem.objects.create(nombre='Brocha para pintura', categoria=cat, tipo='material',
                                                 unidad_medida='unidad', precio_base=Decimal('12000'))
        self.agregar = f'/admin-p8/apu/{self.apu.pk}/medidas/agregar/'

    def test_la_pagina_propone_el_tipo_del_servicio_y_muestra_lo_que_estimo_el_cliente(self):
        r = self.client.get(f'/admin-p8/apu/{self.apu.pk}/')
        self.assertContains(r, 'Medidas de la visita')
        self.assertEqual(r.context['bloques_medidas'][0]['form']['tipo'], 'paredes')
        self.assertContains(r, 'El cliente estimó ≈ 30 m²')

    def test_guardar_medidas_suma_y_rellena_la_cantidad_de_los_items_en_m2(self):
        self.client.post(self.agregar, {'servicio': self.pintura, 'tipo': 'paredes', 'espacio': 'Habitación 1',
                                        'largo': '14', 'alto': '2.4', 'descontar': '3.6'})
        r = self.client.post(self.agregar, {'servicio': self.pintura, 'tipo': 'superficie', 'espacio': 'Techo sala',
                                            'largo': '4', 'ancho': '3'})
        self.assertEqual(self.apu.mediciones.count(), 2)
        html = r.content.decode()
        self.assertIn('Total medido: 42', html)
        self.assertIn('Habitación 1', html)
        self.assertIn('hx-swap-oob="true"', html)  # el panel "Agregar línea" se refresca
        recs = {x.item.pk: x.item for x in r.context['recomendaciones']}
        self.assertEqual(recs[self.vinilo.pk].cantidad_sugerida, Decimal('42.00'))  # m²: se rellena
        self.assertIsNone(recs[self.brocha.pk].cantidad_sugerida)                  # unidad: no
        self.assertIn('value="42.00"', html)

    def test_errores_se_muestran_sin_guardar(self):
        r = self.client.post(self.agregar, {'servicio': self.pintura, 'tipo': 'paredes', 'largo': '14'})
        self.assertContains(r, 'Falta este dato.')
        self.assertFalse(self.apu.mediciones.exists())

    def test_cambiar_el_tipo_trae_sus_campos(self):
        r = self.client.get(f'/admin-p8/apu/{self.apu.pk}/medidas/campos/', {'tipo': 'vanos', 'indice': 0})
        self.assertContains(r, 'Cuántos iguales')
        self.assertContains(r, 'id="medida-campos-0"')

    def test_borrar_una_medida(self):
        self.client.post(self.agregar, {'servicio': self.pintura, 'tipo': 'lineal', 'longitud': '5'})
        medida = self.apu.mediciones.get()
        self.client.post(f'/admin-p8/apu/medidas/{medida.pk}/eliminar/')
        self.assertFalse(self.apu.mediciones.exists())

    def test_apu_completo_muestra_las_medidas_sin_editarlas(self):
        self.client.post(self.agregar, {'servicio': self.pintura, 'tipo': 'lineal', 'longitud': '5'})
        self.apu.estado = 'completo'
        self.apu.save()
        r = self.client.get(f'/admin-p8/apu/{self.apu.pk}/')
        self.assertContains(r, 'Total medido: 5')
        self.assertNotContains(r, 'Guardar medida')
        r = self.client.post(self.agregar, {'servicio': self.pintura, 'tipo': 'lineal', 'longitud': '5'})
        self.assertEqual(r.status_code, 403)


class VolverABorradorTests(TestCase):
    """«Volver a borrador» se valida en el servidor: con la cotización
    Aprobada o Enviada, un POST directo no reabre el APU."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_volver_apu', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_volver_apu', password='pass12345')
        self.apu = APU.objects.create(creado_por=self.admin, nombre_proyecto='Cocina', cliente_nombre='Cliente',
                                      estado=APU.Estado.COMPLETO)
        self.url = f'/admin-p8/apu/{self.apu.pk}/volver-a-borrador/'

    def _cotizacion(self, estado):
        return Quotation.objects.create(numero_cotizacion='COT-V-1', apu=self.apu, cliente_email='x@correo.com',
                                        pdf_file='x.pdf', estado=estado)

    def test_cotizacion_enviada_no_se_reabre(self):
        self._cotizacion(Quotation.Estado.ENVIADA)
        r = self.client.post(self.url)
        self.assertEqual(r.status_code, 403)
        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, APU.Estado.COMPLETO)

    def test_cotizacion_aprobada_no_se_reabre(self):
        self._cotizacion(Quotation.Estado.APROBADA)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, APU.Estado.COMPLETO)

    def test_sin_cotizacion_o_rechazada_si_se_reabre(self):
        r = self.client.post(self.url)
        self.assertRedirects(r, f'/admin-p8/apu/{self.apu.pk}/', fetch_redirect_response=False)
        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, APU.Estado.BORRADOR)

        self.apu.estado = APU.Estado.COMPLETO
        self.apu.save()
        self._cotizacion(Quotation.Estado.RECHAZADA)
        self.client.post(self.url)
        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, APU.Estado.BORRADOR)


class ParametroInactivoTests(TestCase):
    """Un parámetro inactivo no se agrega con un POST directo, pero el que ya
    estaba marcado en el APU se puede quitar."""

    def setUp(self):
        self.user = User.objects.create_user('admin_parametros', password='x')
        self.user.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.force_login(self.user)
        self.apu = APU.objects.create(creado_por=self.user, nombre_proyecto='Baño', cliente_nombre='Ana')
        self.parametro = CostParameter.objects.create(
            nombre='Zona rural', tipo='porcentaje', aplica_a='total_general', valor=Decimal('10'), activo=False,
        )
        self.url = reverse('admin_panel:apu_parametro_toggle', args=[self.apu.pk, self.parametro.pk])

    def test_no_se_puede_agregar_un_parametro_inactivo(self):
        self.assertEqual(self.client.post(self.url).status_code, 404)
        self.assertFalse(APUCostParameter.objects.filter(apu=self.apu).exists())

    def test_si_se_puede_quitar_uno_que_ya_estaba_en_el_apu(self):
        APUCostParameter.objects.create(
            apu=self.apu, cost_parameter=self.parametro, nombre_snapshot='Zona rural', tipo_snapshot='porcentaje',
            aplica_a_snapshot='total_general', valor_snapshot=Decimal('10'),
        )
        self.assertEqual(self.client.post(self.url).status_code, 200)
        self.assertFalse(APUCostParameter.objects.filter(apu=self.apu).exists())

    def test_un_parametro_activo_se_sigue_agregando(self):
        CostParameter.objects.filter(pk=self.parametro.pk).update(activo=True)
        self.assertEqual(self.client.post(self.url).status_code, 200)
        self.assertTrue(APUCostParameter.objects.filter(apu=self.apu).exists())
