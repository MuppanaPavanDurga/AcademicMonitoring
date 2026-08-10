from django.contrib import admin
from .models import Department, Batch, Section

@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code")
    search_fields = ("name", "code")

@admin.register(Batch)
class BatchAdmin(admin.ModelAdmin):
    list_display = ("display_name", "start_year", "end_year", "is_active")
    list_filter = ("is_active",)
    search_fields = ("display_name",)

@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ("name", "department", "batch")
    list_filter = ("department", "batch")
    search_fields = ("name",)
