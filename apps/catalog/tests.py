# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/catalog/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: catálogo, historial de precios e importación CSV.
# Correr: python manage.py test apps.catalog.tests
# (las marcadas pytest: python -m pytest apps/catalog/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""Catálogo: fecha de la última actualización de precio (también en las
líneas del APU), historial automático de cambios de precio e importación
masiva desde CSV."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.apu.models import APU
from apps.catalog.importacion import parsear_precio
from apps.catalog.models import CatalogItem, CategoriaItem


class FechaActualizacionPrecioTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_precio', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.force_login(self.admin)
        self.categoria = CategoriaItem.objects.create(nombre='Pinturas')
        self.item = CatalogItem.objects.create(
            nombre='Vinilo blanco', categoria=self.categoria, tipo='material',
            unidad_medida='unidad', precio_base=Decimal('50000'),
        )

    def _editar(self, **cambios):
        datos = {
            'nombre': self.item.nombre, 'categoria': self.categoria.pk, 'tipo': 'material',
            'unidad_medida': 'unidad', 'precio_base': '50000', 'palabras_clave': '', 'activo': 'on',
        }
        datos.update(cambios)
        return self.client.post(reverse('admin_panel:item_editar', args=[self.item.pk]), datos)

    def test_item_nuevo_usa_la_fecha_de_creacion(self):
        self.assertIsNone(self.item.fecha_actualizacion_precio)
        self.assertEqual(self.item.fecha_precio, self.item.fecha_creacion)

    def test_cambiar_el_precio_registra_la_fecha(self):
        antes = timezone.now()
        self._editar(precio_base='55000')
        self.item.refresh_from_db()
        self.assertEqual(self.item.precio_base, Decimal('55000'))
        self.assertGreaterEqual(self.item.fecha_actualizacion_precio, antes)
        self.assertEqual(self.item.fecha_precio, self.item.fecha_actualizacion_precio)

    def test_editar_otro_campo_no_toca_la_fecha_del_precio(self):
        self._editar(nombre='Vinilo blanco tipo 1')
        self.item.refresh_from_db()
        self.assertIsNone(self.item.fecha_actualizacion_precio)

    def test_save_con_update_fields_tambien_la_registra(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.precio_base = Decimal('60000')
        item.save(update_fields=['precio_base'])
        item.refresh_from_db()
        self.assertIsNotNone(item.fecha_actualizacion_precio)

    def test_el_detalle_muestra_la_fecha(self):
        r = self.client.get(reverse('admin_panel:catalogo_item_detalle', args=[self.item.pk]))
        self.assertContains(r, 'Última actualización de precio')
        self.assertContains(r, 'se muestra la fecha de creación')
        self._editar(precio_base='55000')
        r = self.client.get(reverse('admin_panel:catalogo_item_detalle', args=[self.item.pk]))
        self.assertNotContains(r, 'se muestra la fecha de creación')

    def test_el_listado_muestra_la_fecha_y_marca_los_precios_viejos(self):
        hoy = timezone.localtime().strftime('%d/%m/%Y')
        r = self.client.get(reverse('admin_panel:catalogo'))
        self.assertContains(r, f'Precio del {hoy}')
        CatalogItem.objects.filter(pk=self.item.pk).update(
            fecha_actualizacion_precio=timezone.now() - timedelta(days=120))
        r = self.client.get(reverse('admin_panel:catalogo'))
        self.assertContains(r, 'revisar vigencia')

    def test_la_linea_del_apu_guarda_la_fecha_del_precio_usado(self):
        hace_un_mes = timezone.now() - timedelta(days=30)
        CatalogItem.objects.filter(pk=self.item.pk).update(fecha_actualizacion_precio=hace_un_mes)
        apu = APU.objects.create(creado_por=self.admin, nombre_proyecto='Casa', cliente_nombre='Ana')
        r = self.client.post(reverse('admin_panel:apu_item_agregar_catalogo', args=[apu.pk]),
                             {'catalog_item': self.item.pk, 'cantidad': '2'})
        linea = apu.items.get()
        self.assertEqual(linea.fecha_precio_snapshot, hace_un_mes)
        self.assertContains(r, f'Precio del {timezone.localtime(hace_un_mes).strftime("%d/%m/%Y")}')

        # Cambiar luego el precio del catálogo no altera la fecha de la línea.
        self._editar(precio_base='70000')
        linea.refresh_from_db()
        self.assertEqual(linea.fecha_precio_snapshot, hace_un_mes)


class HistorialPreciosTests(TestCase):
    """Historial de cambios de precio: anterior → nuevo, automático."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_hist', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.force_login(self.admin)
        self.item = CatalogItem.objects.create(
            nombre='Cemento gris', categoria=CategoriaItem.objects.create(nombre='Obra gris'),
            tipo='material', unidad_medida='paquete', precio_base=Decimal('32000'),
        )

    def _cambiar_precio(self, precio):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.precio_base = Decimal(precio)
        item.save()

    def test_item_sin_cambios_muestra_solo_el_precio_inicial(self):
        entrada = self.item.historial_precios.get()
        self.assertIsNone(entrada.precio_anterior)
        self.assertEqual(entrada.precio, Decimal('32000'))
        r = self.client.get(reverse('admin_panel:catalogo_item_detalle', args=[self.item.pk]))
        self.assertContains(r, 'Precio inicial')

    def test_cada_cambio_guarda_precio_anterior_y_nuevo(self):
        self._cambiar_precio('35000')
        self._cambiar_precio('34000')
        cambios = list(self.item.historial_precios.all())  # más reciente primero
        self.assertEqual([(c.precio_anterior, c.precio) for c in cambios], [
            (Decimal('35000'), Decimal('34000')),
            (Decimal('32000'), Decimal('35000')),
            (None, Decimal('32000')),
        ])

    def test_guardar_sin_cambiar_el_precio_no_agrega_registros(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.nombre = 'Cemento gris 50 kg'
        item.save()
        self.assertEqual(self.item.historial_precios.count(), 1)

    def test_el_detalle_muestra_los_ultimos_10_y_pagina_el_resto(self):
        for i in range(12):
            self._cambiar_precio(str(33000 + i * 100))
        r = self.client.get(reverse('admin_panel:catalogo_item_detalle', args=[self.item.pk]))
        self.assertEqual(len(r.context['historial']), 10)
        self.assertEqual(r.context['historial'][0].precio, Decimal('34100'))  # el último cambio va primero
        self.assertContains(r, 'Página 1 de 2')


CSV_VALIDO = (
    'nombre;categoria;tipo;unidad_medida;precio_base;palabras_clave;activo\n'
    'Vinilo blanco;Pinturas;material;unidad;$ 85.000;pintura, paredes;sí\n'
    'Enchape cerámica;Pisos;Mano de obra;m²;28.000,50;;\n'
)


class ImportarCSVTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_csv', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.force_login(self.admin)
        self.url = reverse('admin_panel:catalogo_importar')

    def _subir(self, contenido: str, nombre='catalogo.csv'):
        archivo = SimpleUploadedFile(nombre, contenido.encode('utf-8'), content_type='text/csv')
        return self.client.post(self.url, {'accion': 'analizar', 'archivo': archivo})

    def test_el_catalogo_tiene_la_opcion_de_importar(self):
        r = self.client.get(reverse('admin_panel:catalogo'))
        self.assertContains(r, self.url)
        self.assertContains(self.client.get(self.url), 'Descargar plantilla')

    def test_solo_el_administrador_puede_importar(self):
        # Sin rol, Asesor y Trabajador experto: 403 (importar es catálogo base).
        for nombre, grupo in (('sin_rol_csv', None), ('asesor_csv', 'Asesor'), ('experto_csv', 'Trabajador experto')):
            with self.subTest(grupo or 'sin rol'):
                usuario = User.objects.create_user(nombre, password='pass12345')
                if grupo:
                    usuario.groups.add(Group.objects.get(name=grupo))
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_csv_correcto_importa_al_confirmar(self):
        r = self._subir(CSV_VALIDO)
        self.assertEqual(len(r.context['analisis']['nuevas']), 2)
        self.assertFalse(CatalogItem.objects.exists())  # nada se guarda hasta confirmar
        r = self.client.post(self.url, {'accion': 'confirmar'})
        self.assertEqual(r.context['resumen']['creados'], 2)
        vinilo = CatalogItem.objects.get(nombre='Vinilo blanco')
        self.assertEqual(vinilo.precio_base, Decimal('85000'))
        self.assertEqual(vinilo.categoria.nombre, 'Pinturas')
        enchape = CatalogItem.objects.get(nombre='Enchape cerámica')
        self.assertEqual((enchape.tipo, enchape.unidad_medida, enchape.precio_base),
                         ('mano_de_obra', 'm2', Decimal('28000.50')))
        self.assertEqual(vinilo.historial_precios.count(), 1)  # precio inicial

    def test_filas_con_error_se_reportan_sin_frenar_las_demas(self):
        r = self._subir(
            'nombre,categoria,tipo,unidad_medida,precio_base\n'
            'Bueno,Pinturas,material,unidad,1000\n'
            ',Pinturas,material,unidad,1000\n'
            'Malo tipo,Pinturas,ladrillo,unidad,1000\n'
            'Malo precio,Pinturas,material,unidad,gratis\n'
            'Bueno,Pinturas,material,unidad,2000\n'
        )
        errores = {e['fila']: e['errores'] for e in r.context['analisis']['errores']}
        self.assertEqual(sorted(errores), [3, 4, 5, 6])
        self.assertIn('Falta el nombre.', errores[3])
        self.assertIn('repetido en el archivo', errores[6][0])
        self.assertContains(r, 'Filas con error')
        self.client.post(self.url, {'accion': 'confirmar'})
        self.assertEqual(list(CatalogItem.objects.values_list('nombre', flat=True)), ['Bueno'])

    def test_faltan_columnas(self):
        r = self._subir('nombre,precio\nX,1000\n')
        self.assertContains(r, 'Faltan columnas en el encabezado')

    def test_duplicados_se_actualizan_o_ignoran_segun_la_decision(self):
        categoria = CategoriaItem.objects.create(nombre='Pinturas')
        vinilo = CatalogItem.objects.create(nombre='VINILO  Blanco', categoria=categoria, tipo='material',
                                            unidad_medida='unidad', precio_base=Decimal('80000'))
        otro = CatalogItem.objects.create(nombre='Estuco', categoria=categoria, tipo='material',
                                          unidad_medida='unidad', precio_base=Decimal('20000'))
        r = self._subir(
            'nombre,categoria,tipo,unidad_medida,precio_base\n'
            'Vinilo blanco,Pinturas,material,unidad,90000\n'
            'Estuco,Pinturas,material,unidad,25000\n'
        )
        duplicadas = r.context['analisis']['duplicadas']
        self.assertEqual([d['existente_id'] for d in duplicadas], [vinilo.pk, otro.pk])
        self.assertContains(r, 'Ya existen en el catálogo')
        r = self.client.post(self.url, {'accion': 'confirmar', 'decision-2': 'actualizar', 'decision-3': 'ignorar'})
        self.assertEqual((r.context['resumen']['actualizados'], r.context['resumen']['ignorados']), (1, 1))
        vinilo.refresh_from_db()
        otro.refresh_from_db()
        self.assertEqual(vinilo.precio_base, Decimal('90000'))
        self.assertEqual(otro.precio_base, Decimal('20000'))
        self.assertEqual(vinilo.historial_precios.first().precio_anterior, Decimal('80000'))
        self.assertEqual(CatalogItem.objects.count(), 2)

    def test_confirmar_dos_veces_no_duplica(self):
        self._subir(CSV_VALIDO)
        self.client.post(self.url, {'accion': 'confirmar'})
        r = self.client.post(self.url, {'accion': 'confirmar'})
        self.assertRedirects(r, self.url)
        self.assertEqual(CatalogItem.objects.count(), 2)


class ParsearPrecioTests(SimpleTestCase):
    def test_formatos(self):
        casos = {'45000': '45000', '45.000': '45000', '$ 1.250.000': '1250000', '45.000,50': '45000.50',
                 '45000.5': '45000.50', '45000,5': '45000.50', '1,250,000': '1250000', '1,250,000.75': '1250000.75'}
        for texto, esperado in casos.items():
            self.assertEqual(parsear_precio(texto), Decimal(esperado), texto)
        for malo in ('', 'abc', '12-3'):
            with self.assertRaises(ValueError):
                parsear_precio(malo)
