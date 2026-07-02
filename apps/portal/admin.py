from django.contrib import admin
from .models import GalleryProject


@admin.register(GalleryProject)
class GalleryProjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'city', 'is_featured', 'order']
    list_filter = ['category', 'is_featured']
    search_fields = ['name', 'city', 'description']
    list_editable = ['is_featured', 'order']
    ordering = ['order', 'name']
