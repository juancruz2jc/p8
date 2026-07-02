from django.db import models


class GalleryProject(models.Model):
    CATEGORY_CHOICES = [
        ('residencial', 'Residencial'),
        ('educativo', 'Educativo'),
        ('militar', 'Militar / Seguridad'),
        ('empresarial', 'Empresarial / Institucional'),
    ]

    name = models.CharField(max_length=200, verbose_name='Nombre del proyecto')
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, verbose_name='Categoría', db_index=True)
    city = models.CharField(max_length=100, verbose_name='Ciudad')
    department = models.CharField(max_length=100, verbose_name='Departamento')
    description = models.TextField(verbose_name='Descripción')
    image = models.ImageField(upload_to='projects/', blank=True, null=True, verbose_name='Imagen')
    is_featured = models.BooleanField(default=False, verbose_name='Destacado')
    order = models.PositiveIntegerField(default=0, verbose_name='Orden')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', '-created_at']
        verbose_name = 'Proyecto'
        verbose_name_plural = 'Proyectos'

    def __str__(self):
        return f"{self.name} — {self.city}"

    def get_category_color(self) -> str:
        colors = {
            'residencial': '#2563EB',
            'educativo': '#16A34A',
            'militar': '#7C3AED',
            'empresarial': '#D97706',
        }
        return colors.get(self.category, '#6B7280')

    def get_category_icon(self) -> str:
        icons = {
            'residencial': 'home',
            'educativo': 'graduation-cap',
            'militar': 'shield',
            'empresarial': 'building-2',
        }
        return icons.get(self.category, 'briefcase')
