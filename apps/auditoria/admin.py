# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/admin.py
# -----------------------------------------------------------------------------
# Admin de solo lectura del registro de accesos y de los accesos denegados.
# N57B: también de los envíos de correo (EnvioCorreo).
# =============================================================================
from django.contrib import admin

from apps.auditoria.models import AccesoDenegado, EnvioCorreo, RegistroAcceso


@admin.register(RegistroAcceso)
class RegistroAccesoAdmin(admin.ModelAdmin):
    """Solo consulta: nadie (ni un superusuario) agrega, edita ni borra
    registros desde aquí. Filtrable por usuario, fecha e IP."""
    list_display = ['fecha', 'username', 'resultado', 'ip', 'origen', 'usuario']
    list_filter = ['exito', 'origen', ('fecha', admin.DateFieldListFilter), 'usuario']
    search_fields = ['username', 'ip']
    search_help_text = 'Busca por nombre de usuario o IP (p. ej. 190.24.).'
    date_hierarchy = 'fecha'
    list_select_related = ['usuario']
    readonly_fields = ['fecha', 'username', 'usuario', 'exito', 'ip', 'origen', 'user_agent']
    actions = None

    @admin.display(description='Resultado', boolean=True, ordering='exito')
    def resultado(self, obj: RegistroAcceso) -> bool:
        return obj.exito

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccesoDenegado)
class AccesoDenegadoAdmin(admin.ModelAdmin):
    """Los 403 del panel (rol sin permiso). Solo consulta, como el log de
    accesos."""
    list_display = ['fecha', 'username', 'rol', 'metodo', 'ruta', 'permiso']
    list_filter = ['rol', ('fecha', admin.DateFieldListFilter), 'usuario']
    search_fields = ['username', 'ruta', 'permiso']
    search_help_text = 'Busca por usuario, ruta o vista.'
    date_hierarchy = 'fecha'
    list_select_related = ['usuario']
    readonly_fields = ['fecha', 'username', 'usuario', 'rol', 'metodo', 'ruta', 'permiso', 'ip']
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(EnvioCorreo)
class EnvioCorreoAdmin(admin.ModelAdmin):
    """N57B: intentos de envío de correo. Solo consulta, sin contenido."""
    list_display = ['fecha', 'tipo', 'estado', 'objeto_tipo', 'objeto_id', 'destino', 'motivo', 'reenvio', 'usuario']
    list_filter = ['estado', 'tipo', 'reenvio', ('fecha', admin.DateFieldListFilter)]
    search_fields = ['tipo', 'motivo']
    date_hierarchy = 'fecha'
    list_select_related = ['usuario']
    readonly_fields = list_display + ['parametros']
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
