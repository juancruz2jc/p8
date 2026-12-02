# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/management/commands/load_articulos.py
# -----------------------------------------------------------------------------
# Comando: python manage.py load_articulos [--actualizar]. Sin --actualizar no
# pisa ediciones hechas desde /admin/. Contenido en apps/portal/articulos.py.
# =============================================================================
"""
Carga los artículos de la sección educativa "Aprende" desde el archivo
Markdown fuente (docs/contenido_educativo/contenido_educativo_ampliado.md).

    python manage.py load_articulos              # crea los que falten
    python manage.py load_articulos --actualizar # además sobrescribe los existentes
    python manage.py load_articulos --archivo ruta/otro.md

Por defecto NO sobrescribe artículos ya cargados: si alguien corrigió un texto
desde el admin, volver a correr el comando no debe pisar esa edición. Con
`--actualizar` se reemplazan título, resumen, contenido y orden (el `slug` se
conserva siempre: es el identificador estable para enlazar).

Es idempotente: correrlo varias veces no duplica artículos.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.portal.articulos import parsear_articulos
from apps.portal.models import ArticuloEducativo

ARCHIVO_POR_DEFECTO = Path('docs') / 'contenido_educativo' / 'contenido_educativo_ampliado.md'


class Command(BaseCommand):
    help = 'Carga los artículos educativos ("Aprende") desde el archivo Markdown fuente.'

    def add_arguments(self, parser):
        parser.add_argument('--archivo', help='Ruta al .md (por defecto, docs/contenido_educativo/...).')
        parser.add_argument(
            '--actualizar', action='store_true',
            help='Sobrescribe los artículos que ya existen (por slug) en vez de dejarlos como están.',
        )

    def handle(self, *args, **options):
        ruta = Path(options['archivo']) if options['archivo'] else Path(settings.BASE_DIR) / ARCHIVO_POR_DEFECTO
        if not ruta.is_absolute():
            ruta = Path(settings.BASE_DIR) / ruta
        if not ruta.is_file():
            raise CommandError(f'No existe el archivo fuente: {ruta}')

        articulos = parsear_articulos(ruta.read_text(encoding='utf-8'))
        if not articulos:
            raise CommandError('No se encontró ningún artículo ("## N. Título") en el archivo.')
        slugs = [a.slug for a in articulos]
        if len(set(slugs)) != len(slugs):
            raise CommandError(f'Hay títulos que generan el mismo slug: {slugs}')

        creados = actualizados = intactos = 0
        with transaction.atomic():
            for art in articulos:
                datos = {
                    'titulo': art.titulo,
                    'resumen_corto': art.resumen_corto,
                    'contenido': art.contenido,
                    'orden': art.orden,
                }
                existente = ArticuloEducativo.objects.filter(slug=art.slug).first()
                if existente is None:
                    ArticuloEducativo.objects.create(slug=art.slug, **datos)
                    creados += 1
                elif options['actualizar']:
                    for campo, valor in datos.items():
                        setattr(existente, campo, valor)
                    existente.save()
                    actualizados += 1
                else:
                    intactos += 1

        self.stdout.write(self.style.SUCCESS(
            f'{len(articulos)} artículos en el archivo: {creados} creados, '
            f'{actualizados} actualizados, {intactos} ya existentes (sin cambios).'
        ))
        if intactos and not options['actualizar']:
            self.stdout.write('Usa --actualizar para sobrescribir los existentes con el contenido del archivo.')
