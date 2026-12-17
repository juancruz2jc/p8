# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/roles.py
# -----------------------------------------------------------------------------
# ROLES del panel y MATRIZ DE PERMISOS (vista o acción -> roles permitidos).
# - Dar o quitar acceso: cambia la tupla de esa clave en PERMISOS. No hay
#   que tocar las vistas ni el menú: los dos leen de aquí.
# - Vista nueva del panel: agrega su nombre de URL (el `name=` de
#   apps/admin_panel/urls.py) a PERMISOS. Si falta, solo entra el
#   Administrador (y una prueba de apps/admin_panel/test_roles.py avisa).
# - Asignar el rol a un usuario: python manage.py asignar_rol <usuario> <rol>
#   (o en /admin/ -> Usuarios -> Grupos, dejando un solo rol del panel).
# - Renombrar un grupo exige una migración de datos.
# N57B: correo_reenviar (Administrador y Asesor).
# =============================================================================
"""
Roles del panel administrativo. Desde la v2.4 del SRS hay tres roles (por
pedido del jurado y del coasesor):

- Administrador Principal: acceso total. Es el único que aprueba, rechaza
  y envía cotizaciones, descarta solicitudes y administra el catálogo base
  (categorías, activar/desactivar, importación y parámetros de costo).
- Asesor: atiende al cliente. Solicitudes (revisar, marcar contactada),
  Conversaciones del chatbot, agenda y el inicio del panel.
- Trabajador experto: arma el APU y mantiene los precios del catálogo;
  genera la cotización y la deja "pendiente de aprobación". Ve las
  solicitudes solo en lectura.

La v2.3 había dejado un solo rol y la migración
apps/admin_panel/migrations/0002_retirar_rol_trabajador.py borró el grupo
"Trabajador". Los grupos nuevos tienen nombres distintos a propósito (ver
0003_crear_roles_asesor_y_experto.py) para no confundirlos con ese.
"""
from typing import Optional

ADMIN_GROUP = "Administrador Principal"
ASESOR_GROUP = "Asesor"
EXPERTO_GROUP = "Trabajador experto"

# Del mayor al menor privilegio. Si un usuario quedó en varios grupos del
# panel (p. ej. desde /admin/), vale el primero de esta lista que tenga.
ROLES_PANEL = (ADMIN_GROUP, EXPERTO_GROUP, ASESOR_GROUP)

# Nombre corto que acepta `manage.py asignar_rol`.
ROLES_POR_CLAVE = {
    'administrador': ADMIN_GROUP,
    'asesor': ASESOR_GROUP,
    'experto': EXPERTO_GROUP,
}

_A, _S, _E = ADMIN_GROUP, ASESOR_GROUP, EXPERTO_GROUP
TODOS = (_A, _S, _E)
ADMIN_Y_ASESOR = (_A, _S)
ADMIN_Y_EXPERTO = (_A, _E)
SOLO_ADMIN = (_A,)

# Clave = nombre de la URL del panel (apps/admin_panel/urls.py) o una acción
# dentro de una vista (las que no son URL están marcadas "acción").
PERMISOS = {
    # Inicio (tablero de seguimiento, incluye las sesiones del chatbot por nivel)
    'dashboard': TODOS,

    # Solicitudes: el experto solo lee
    'solicitudes': TODOS,
    'solicitud_detalle': TODOS,
    'solicitud_gestion': ADMIN_Y_ASESOR,          # estado (pendiente/contactado) y notas
    'solicitud_descartar': SOLO_ADMIN,            # acción: estado "descartado" (definitivo)
    'solicitud_marcar_revisada': ADMIN_Y_ASESOR,  # acción: evento "revisada" al abrir la ficha
    'solicitud_agendar': ADMIN_Y_ASESOR,
    'solicitud_perfil': ADMIN_Y_ASESOR,           # corregir a mano el perfil del cliente

    # Conversaciones del chatbot
    'conversaciones': ADMIN_Y_ASESOR,
    'conversacion_detalle': ADMIN_Y_ASESOR,

    # Alertas de conversación (quejas, reclamos, abandono): el experto no entra
    'alertas': ADMIN_Y_ASESOR,
    'alerta_detalle': ADMIN_Y_ASESOR,
    'alerta_gestion': ADMIN_Y_ASESOR,             # cambio de estado y notas

    # Tablero de gestión e informe semanal: el experto no entra
    'tablero': ADMIN_Y_ASESOR,
    'tablero_informe': ADMIN_Y_ASESOR,
    'tablero_quejas_csv': ADMIN_Y_ASESOR,
    'tablero_sugerencia': ADMIN_Y_ASESOR,         # aplicada / descartada con nota
    'tablero_resumen_ia': ADMIN_Y_ASESOR,         # solo con INFORME_RESUMEN_IA=True y nube

    # Encuestas de satisfacción del chat (N50): mismo acceso que el tablero
    'encuestas': ADMIN_Y_ASESOR,
    'encuestas_csv': ADMIN_Y_ASESOR,

    # Agenda
    'agenda': ADMIN_Y_ASESOR,
    'cita_nueva': ADMIN_Y_ASESOR,
    'cita_editar': ADMIN_Y_ASESOR,
    'cita_cancelar': ADMIN_Y_ASESOR,
    'cita_confirmar': ADMIN_Y_ASESOR,
    'cita_avisar_whatsapp': ADMIN_Y_ASESOR,
    'cita_avisar_correo': ADMIN_Y_ASESOR,

    # Catálogo de precios: el experto crea y edita ítems
    'catalogo': ADMIN_Y_EXPERTO,
    'catalogo_item_detalle': ADMIN_Y_EXPERTO,
    'item_nuevo': ADMIN_Y_EXPERTO,
    'item_nuevo_cancelar': ADMIN_Y_EXPERTO,
    'item_row': ADMIN_Y_EXPERTO,
    'item_editar': ADMIN_Y_EXPERTO,
    'categoria_row': ADMIN_Y_EXPERTO,
    # Catálogo base: solo el Administrador
    'item_toggle': SOLO_ADMIN,
    'categoria_nueva': SOLO_ADMIN,
    'categoria_nueva_cancelar': SOLO_ADMIN,
    'categoria_editar': SOLO_ADMIN,
    'categoria_toggle': SOLO_ADMIN,
    'catalogo_importar': SOLO_ADMIN,
    'catalogo_plantilla_csv': SOLO_ADMIN,

    # Parámetros de costo: el experto los consulta; editarlos es del Administrador
    'parametros_costo': ADMIN_Y_EXPERTO,
    'parametro_row': ADMIN_Y_EXPERTO,
    'parametro_nuevo': SOLO_ADMIN,
    'parametro_nuevo_cancelar': SOLO_ADMIN,
    'parametro_editar': SOLO_ADMIN,
    'parametro_toggle': SOLO_ADMIN,

    # APU
    'apu': ADMIN_Y_EXPERTO,
    'apu_nuevo': ADMIN_Y_EXPERTO,
    'apu_detalle': ADMIN_Y_EXPERTO,
    'apu_marcar_completo': ADMIN_Y_EXPERTO,
    'apu_enviar_cotizacion': ADMIN_Y_EXPERTO,  # el experto: "Enviar a aprobación"
    'apu_volver_borrador': ADMIN_Y_EXPERTO,
    'apu_selector': ADMIN_Y_EXPERTO,
    'apu_medida_campos': ADMIN_Y_EXPERTO,
    'apu_medida_agregar': ADMIN_Y_EXPERTO,
    'apu_medida_eliminar': ADMIN_Y_EXPERTO,
    'apu_item_agregar_catalogo': ADMIN_Y_EXPERTO,
    'apu_sugerencia_agregar': ADMIN_Y_EXPERTO,
    'apu_item_agregar_libre': ADMIN_Y_EXPERTO,
    'apu_item_agregar_libre_cancelar': ADMIN_Y_EXPERTO,
    'apu_item_row': ADMIN_Y_EXPERTO,
    'apu_item_editar': ADMIN_Y_EXPERTO,
    'apu_item_eliminar': ADMIN_Y_EXPERTO,
    'apu_parametro_toggle': ADMIN_Y_EXPERTO,

    # Cotizaciones: el experto la genera (queda pendiente de aprobación)
    'cotizaciones': ADMIN_Y_EXPERTO,
    'cotizaciones_nueva': ADMIN_Y_EXPERTO,
    'cotizacion_generar': ADMIN_Y_EXPERTO,
    'cotizacion_detalle': ADMIN_Y_EXPERTO,
    'cotizacion_pdf': ADMIN_Y_EXPERTO,
    'cotizacion_volver_editar': ADMIN_Y_EXPERTO,  # retira una pendiente para corregir el APU
    # Aprobar, rechazar y enviar: solo el Administrador. "Enviar sin
    # revisar" del APU y el envío por WhatsApp usan estas mismas claves.
    'cotizacion_aprobar': SOLO_ADMIN,
    'cotizacion_rechazar': SOLO_ADMIN,
    'cotizacion_reenviar': SOLO_ADMIN,
    # N57B: reenviar un correo fallido (avisos de cita, descarte, alertas)
    'correo_reenviar': ADMIN_Y_ASESOR,
}


def roles_permitidos(permiso: Optional[str]) -> tuple:
    """Roles que pueden usar la vista o acción. Lo que no está en la
    matriz queda solo para el Administrador (cerrado por defecto)."""
    return PERMISOS.get(permiso, SOLO_ADMIN)


_SIN_CALCULAR = object()


def rol_del_usuario(user) -> Optional[str]:
    """El rol del panel del usuario (el de mayor privilegio si tiene varios)
    o None. Se guarda en el objeto `user` para no repetir la consulta en
    cada fila de una tabla que pregunta por permisos."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    rol = getattr(user, '_rol_panel', _SIN_CALCULAR)
    if rol is _SIN_CALCULAR:
        grupos = set(user.groups.filter(name__in=ROLES_PANEL).values_list('name', flat=True))
        rol = next((r for r in ROLES_PANEL if r in grupos), None)
        user._rol_panel = rol
    return rol


def puede(user, permiso: str) -> bool:
    """¿El rol del usuario está permitido para esa vista o acción?"""
    rol = rol_del_usuario(user)
    return rol is not None and rol in roles_permitidos(permiso)
