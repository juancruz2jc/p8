# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/almacenamiento.py
# -----------------------------------------------------------------------------
# N57: almacenamiento de estáticos de producción (STORAGES['staticfiles'] en
# config/settings/base.py). Es el de WhiteNoise (nombre con hash, .gz y .br)
# con una sola diferencia: NO reescribe el contenido de static/vendor/.
# Por qué: el manifiesto cambia la línea «//# sourceMappingURL=...» de lucide
# y DOMPurify por el nombre con hash del .map; el archivo servido dejaría de
# ser igual al publicado en npm y el navegador lo bloquearía por el integrity
# (SHA-384) de templates/base.html. Con esto el archivo con hash es byte a
# byte el original; el .map se sirve también con su nombre sin hash.
# Probar: python manage.py test apps.core.test_almacenamiento
# =============================================================================
from whitenoise.storage import CompressedManifestStaticFilesStorage

CARPETA_INTACTA = 'vendor/'


class AlmacenamientoEstaticos(CompressedManifestStaticFilesStorage):

    def url_converter(self, name, hashed_files, template=None):
        if name.replace('\\', '/').startswith(CARPETA_INTACTA):
            return lambda coincidencia: coincidencia.group('matched')
        return super().url_converter(name, hashed_files, template)
