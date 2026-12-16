# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/management/commands/migrar_desde_sqlite.py
# (N53)
# -----------------------------------------------------------------------------
# Copia una base SQLite de p8 a PostgreSQL y verifica tabla por tabla. La
# lógica está en apps/core/migracion_sqlite.py; aquí solo los parámetros, la
# confirmación y el reporte.
#   python manage.py migrar_desde_sqlite --origen db.mejoras.sqlite3 --destino p8_desarrollo [--seco]
#   --origen      archivo .sqlite3 (se abre en solo lectura; nunca se escribe)
#   --destino     alias de settings.DATABASES o nombre de una base PostgreSQL
#                 (con el usuario y la clave de la conexión por defecto)
#   --seco        hace todo, verifica y deshace (no deja nada en el destino)
#   --reemplazar  borra los datos que ya tenga el destino; pide escribir el
#                 nombre de la base (o --confirmar <nombre>)
#   --reporte     carpeta del reporte (por defecto ..\respaldos\migracion_postgres)
# El destino debe tener el esquema: operacion\postgres\migrar_esquema.ps1.
# El reporte solo tiene cifras y hashes. Documentación: docs/migracion_postgres.md
# Pruebas: apps/core/test_migrar_desde_sqlite.py
# =============================================================================
import json
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core import migracion_sqlite as ms


class Command(BaseCommand):
    help = 'Copia una base SQLite de p8 a PostgreSQL (origen en solo lectura) y verifica tabla por tabla.'

    def add_arguments(self, parser):
        parser.add_argument('--origen', required=True, help='Archivo .sqlite3 de origen (solo lectura).')
        parser.add_argument('--destino', required=True, help='Alias o nombre de la base PostgreSQL de destino.')
        parser.add_argument('--seco', action='store_true', help='Copia y verifica, y al final deshace todo.')
        parser.add_argument('--reemplazar', action='store_true', help='Borra los datos que ya tenga el destino.')
        parser.add_argument('--confirmar', default='', help='Nombre de la base, para --reemplazar sin preguntar.')
        parser.add_argument('--reporte', default='', help='Carpeta del reporte.')
        parser.add_argument('--semilla', type=int, default=None, help='Semilla de la muestra (para repetirla).')

    def handle(self, *args, **opciones):
        origen = Path(opciones['origen'])
        if not origen.is_absolute():
            origen = Path(settings.BASE_DIR) / origen
        carpeta = Path(opciones['reporte'] or Path(settings.BASE_DIR).parent / 'respaldos' / 'migracion_postgres')

        def confirmar(nombre: str) -> bool:
            if not opciones['reemplazar']:
                return False
            if opciones['confirmar']:
                return opciones['confirmar'] == nombre
            respuesta = input(f'Se BORRARÁN los datos de "{nombre}". Escriba el nombre de la base para seguir: ')
            return respuesta.strip() == nombre

        resultado = None
        try:
            resultado = ms.migrar(origen, opciones['destino'], seco=opciones['seco'],
                                  reemplazar=opciones['reemplazar'], confirmar=confirmar,
                                  semilla=opciones['semilla'], avisar=lambda m: self.stdout.write(m))
        except ms.ErrorVerificacion as exc:
            resultado = exc.resultado
            self._reporte(resultado, carpeta, fallo=True)
            raise CommandError(f'{exc}\nSe deshizo todo: el destino quedó como estaba.') from exc
        except ms.ErrorMigracion as exc:
            raise CommandError(str(exc)) from exc
        ruta = self._reporte(resultado, carpeta)
        total = sum(t.filas_destino for t in resultado.tablas)
        self.stdout.write(f'{len(resultado.tablas)} tablas, {total} filas; todas coinciden con el origen.')
        self.stdout.write(f'SHA-256 del origen sin cambios: {resultado.sha256_origen_despues}')
        self.stdout.write(f'Reporte: {ruta}')
        self.stdout.write(self.style.SUCCESS(
            'MODO SECO: verificado y deshecho (el destino quedó como estaba).' if resultado.seco
            else f'Migración confirmada en {resultado.destino}.'))

    def _reporte(self, resultado, carpeta: Path, fallo: bool = False):
        if resultado is None:
            return None
        carpeta.mkdir(parents=True, exist_ok=True)
        sello = datetime.now().strftime('%Y%m%d-%H%M%S')
        base = carpeta / f'migracion_{Path(resultado.origen).stem}_a_{resultado.destino}_{sello}'
        if fallo:
            base = base.with_name(base.name + '_FALLO')
        texto = ms.reporte_markdown(resultado)
        Path(str(base) + '.md').write_text(texto, encoding='utf-8')
        Path(str(base) + '.json').write_text(json.dumps(resultado.como_dict(), ensure_ascii=False, indent=1),
                                             encoding='utf-8')
        self.stdout.write(texto)
        return Path(str(base) + '.md')
