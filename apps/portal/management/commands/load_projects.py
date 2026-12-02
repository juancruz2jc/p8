# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/management/commands/load_projects.py
# -----------------------------------------------------------------------------
# Comando: python manage.py load_projects (carga el portafolio).
# Si agregas un proyecto aquí, vuelve a correrlo; las fotos van en
# static/images/projects/<slug>.webp o se suben desde /admin/.
# =============================================================================
from django.core.management.base import BaseCommand
from apps.portal.models import GalleryProject


PROJECTS_DATA = [
    # Residencial
    {
        'name': 'Conjunto Residencial La Estación',
        'category': 'residencial',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Construcción y remodelación en este conjunto residencial cerrado, cumpliendo reglamentos internos y normas de convivencia.',
        'is_featured': True,
        'order': 1,
    },
    {
        'name': 'Condominio Torres de Milano',
        'category': 'residencial',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Obras en torre residencial con coordinación con administración del edificio y manejo de normas de acceso controlado.',
        'is_featured': True,
        'order': 2,
    },
    {
        'name': 'Condominio Venezia',
        'category': 'residencial',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Remodelación, acabados y pintura de alta calidad según las necesidades específicas del propietario.',
        'is_featured': False,
        'order': 3,
    },
    {
        'name': 'Conjunto Residencial Monte Sol Prodigio',
        'category': 'residencial',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Presencia en diferentes etapas y torres del sector Monte Sol, reflejando la confianza de clientes y administraciones.',
        'is_featured': True,
        'order': 4,
    },
    {
        'name': 'Torre Conjunto Residencial Monte Mayor',
        'category': 'residencial',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Proyecto en torre residencial de gran altura con planificación especial para trabajos en pisos superiores.',
        'is_featured': False,
        'order': 5,
    },
    {
        'name': 'Condominio Río Verde — Constructora Simbra',
        'category': 'residencial',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Obra ejecutada dentro de proyecto urbanístico de Constructora Simbra, cumpliendo especificaciones técnicas exigentes.',
        'is_featured': False,
        'order': 6,
    },
    # Educativo
    {
        'name': 'SENA Cauca — Sede Centro',
        'category': 'educativo',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Trabajo de pintura en la sede centro del SENA, cumpliendo condiciones contractuales y estándares de calidad para entidades públicas.',
        'is_featured': True,
        'order': 7,
    },
    {
        'name': 'SENA Santander de Quilichao',
        'category': 'educativo',
        'city': 'Santander de Quilichao',
        'department': 'Cauca',
        'description': 'Proyecto ejecutado en sede del SENA en municipio del Cauca, demostrando capacidad operativa fuera de Popayán.',
        'is_featured': False,
        'order': 8,
    },
    {
        'name': 'Universidad Autónoma — Nuevas Instalaciones',
        'category': 'educativo',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Acabados de alta precisión en las nuevas instalaciones de Uniautónoma Sede Centro.',
        'is_featured': True,
        'order': 9,
    },
    # Militar
    {
        'name': 'Alojamiento de Oficiales — Batallón Popayán',
        'category': 'militar',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Adecuación del área de alojamiento con coordinación directa con la institución militar y cumplimiento de normas internas.',
        'is_featured': True,
        'order': 10,
    },
    {
        'name': 'Batallón Girardot — Retoques de Pintura',
        'category': 'militar',
        'city': 'Medellín',
        'department': 'Antioquia',
        'description': 'Trabajos de pintura en instalaciones de alta seguridad, demostrando capacidad nacional y disciplina operativa.',
        'is_featured': False,
        'order': 11,
    },
    {
        'name': 'Cárcel de Mujeres — Pintura',
        'category': 'militar',
        'city': 'Bogotá',
        'department': 'Cundinamarca',
        'description': 'Trabajos de pintura con máximo nivel de coordinación con entidades del Estado y protocolos de seguridad penitenciaria.',
        'is_featured': True,
        'order': 12,
    },
    {
        'name': 'Edificio INPEC — Pintura Institucional',
        'category': 'militar',
        'city': 'Bogotá',
        'department': 'Cundinamarca',
        'description': 'Proyecto de pintura en sede institucional del INPEC, reflejando la confianza depositada por el gobierno nacional.',
        'is_featured': False,
        'order': 13,
    },
    # Empresarial
    {
        'name': 'ITC Comfacauca — Sede Norte',
        'category': 'empresarial',
        'city': 'Popayán',
        'department': 'Cauca',
        'description': 'Trabajos en instalaciones de Comfacauca, caja de compensación familiar, con acabados acordes a imagen corporativa.',
        'is_featured': True,
        'order': 14,
    },
]


class Command(BaseCommand):
    help = 'Carga los proyectos del portafolio desde el archivo de información de la empresa'

    def handle(self, *args, **options):
        created = 0
        skipped = 0

        for data in PROJECTS_DATA:
            obj, was_created = GalleryProject.objects.get_or_create(
                name=data['name'],
                defaults=data
            )
            if was_created:
                created += 1
                self.stdout.write(self.style.SUCCESS(f'  OK Creado: {obj.name}'))
            else:
                skipped += 1
                self.stdout.write(f'  -- Ya existe: {obj.name}')

        self.stdout.write(self.style.SUCCESS(
            f'\nProceso completado: {created} proyectos creados, {skipped} ya existian.'
        ))
