# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/roles.py
# -----------------------------------------------------------------------------
# Nombre del ÚNICO rol con acceso al panel. Se asigna en /admin/ ->
# Usuarios -> Grupos. Si lo renombras, crea una migración de datos.
# =============================================================================
"""
Rol del panel administrativo. Desde la v2.3 del SRS hay un solo rol con
acceso: el Administrador Principal. El rol Trabajador (lectura en Catálogo,
cotizaciones sujetas a aprobación) se retiró — ver la migración
apps/admin_panel/migrations/0002_retirar_rol_trabajador.py. Constante
centralizada acá para no repetir el string literal en el mixin de permisos
y la documentación OpenAPI.
"""

ADMIN_GROUP = "Administrador Principal"
