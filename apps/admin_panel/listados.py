# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/listados.py
# -----------------------------------------------------------------------------
# BUSCADOR y ORDEN reutilizable para listados del panel (?q= y ?orden=).
# Uso en un ListView: hereda BuscarOrdenarMixin, define campos_busqueda,
# ordenes y placeholder_busqueda, y llama self.buscar_y_ordenar(qs) al final
# de get_queryset; en la plantilla incluye admin_panel/_buscar_ordenar.html.
# =============================================================================
"""Búsqueda (?q=) y orden (?orden=) para los listados del panel (APU,
Cotizaciones). La barra que los pinta es admin_panel/_buscar_ordenar.html."""
from django.db.models import Q


class BuscarOrdenarMixin:
    """Para un ListView. Cada subclase define:
    - `campos_busqueda`: lookups donde buscar el texto (icontains).
    - `ordenes`: {clave: (etiqueta, campos de order_by)}; la primera es la
      de por defecto.
    - `placeholder_busqueda`: texto de ejemplo del buscador."""
    campos_busqueda: tuple = ()
    ordenes: dict = {}
    placeholder_busqueda = 'Buscar…'

    def get_orden(self) -> str:
        orden = self.request.GET.get('orden')
        return orden if orden in self.ordenes else next(iter(self.ordenes))

    def get_busqueda(self) -> str:
        return self.request.GET.get('q', '').strip()

    def buscar_y_ordenar(self, qs):
        """La vista lo llama al final de su get_queryset (que puede tener
        sus propios filtros, p. ej. "solo mis APU")."""
        q = self.get_busqueda()
        if q:
            filtro = Q()
            for campo in self.campos_busqueda:
                filtro |= Q(**{f'{campo}__icontains': q})
            qs = qs.filter(filtro)
        return qs.order_by(*self.ordenes[self.get_orden()][1])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['q'] = self.get_busqueda()
        ctx['orden'] = self.get_orden()
        ctx['ordenes'] = [(clave, etiqueta) for clave, (etiqueta, _) in self.ordenes.items()]
        ctx['placeholder_busqueda'] = self.placeholder_busqueda
        return ctx
