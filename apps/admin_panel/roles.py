"""
Nombres de los dos Django Groups que definen los roles del panel administrativo
(Anexo 1 al SRS, Sección 2 — ver docs/ANEXO1_SRS_MODULO_ADMINISTRATIVO.md en la
raíz del monorepo). Constantes centralizadas acá para no repetir los strings
literales en la data migration, el mixin de permisos y las vistas.
"""

ADMIN_GROUP = "Administrador Principal"
WORKER_GROUP = "Trabajador"

ALL_PANEL_GROUPS = (ADMIN_GROUP, WORKER_GROUP)


def is_admin_principal(user) -> bool:
    """
    True si `user` pertenece al grupo Administrador Principal — la distinción
    de "acceso completo" vs. "solo lectura" dentro de un mismo módulo, nueva
    en Fase 2b (Catálogo/Parámetros de Costo). Se centraliza acá porque tanto
    el contexto del shell (PanelContextMixin.can_write) como las vistas de
    fragmento HTMX de apps/catalog/ necesitan la misma verificación.
    """
    return user.is_authenticated and user.groups.filter(name=ADMIN_GROUP).exists()
