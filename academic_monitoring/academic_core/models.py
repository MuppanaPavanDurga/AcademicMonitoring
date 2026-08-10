from django.db import models

class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True, null=True, blank=True)

    def __str__(self):
        return self.name

class Batch(models.Model):
    display_name = models.CharField(max_length=50, unique=True) # e.g., "2022-2026"
    start_year = models.IntegerField(null=True, blank=True)
    end_year = models.IntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "Batches"

    def __str__(self):
        return self.display_name

class Section(models.Model):
    name = models.CharField(max_length=10) # e.g., "A", "B", "C"
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="sections")
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="sections")

    class Meta:
        unique_together = ("name", "department", "batch")

    def __str__(self):
        return f"{self.department.name} - Section {self.name} ({self.batch.display_name})"
