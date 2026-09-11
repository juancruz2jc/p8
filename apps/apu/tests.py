from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from apps.apu.calculo import calcular_totales
from apps.apu.models import APU, APUCostParameter, APUItem
from apps.catalog.models import CatalogItem, CostParameter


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
