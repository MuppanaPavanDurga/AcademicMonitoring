from django.core.management.base import BaseCommand
from academic_core.models import Department, Batch, Section
from hod.models import HODProfile
from faculty.models import FacultyProfile
from students.models import StudentProfile, Semester
from django.utils import timezone

class Command(BaseCommand):
    help = 'Syncs existing string-based department and section data to normalized models'

    def handle(self, *args, **options):
        self.stdout.write("Starting data sync...")

        # 1. Create a Default Batch if none exist
        default_batch, _ = Batch.objects.get_or_create(
            display_name="2022-2026",
            defaults={'start_year': 2022, 'end_year': 2026}
        )

        # 2. Sync Departments from HOD, Faculty, and Students
        departments = set()
        for profile in HODProfile.objects.all():
            departments.add(profile.department.strip().upper())
        for profile in FacultyProfile.objects.all():
            departments.add(profile.department.strip().upper())
        for profile in StudentProfile.objects.all():
            departments.add(profile.department.strip().upper())

        dept_map = {}
        for dept_name in departments:
            if dept_name:
                dept, created = Department.objects.get_or_create(name=dept_name)
                dept_map[dept_name] = dept
                if created:
                    self.stdout.write(f"Created Department: {dept_name}")

        # 3. Update Profiles
        self.stdout.write("Updating HOD Profiles...")
        for profile in HODProfile.objects.all():
            dept_name = profile.department.strip().upper()
            if dept_name in dept_map:
                profile.department_fk = dept_map[dept_name]
                profile.save()

        self.stdout.write("Updating Faculty Profiles...")
        for profile in FacultyProfile.objects.all():
            dept_name = profile.department.strip().upper()
            if dept_name in dept_map:
                profile.department_fk = dept_map[dept_name]
                profile.save()

        self.stdout.write("Updating Student Profiles and Sections...")
        for profile in StudentProfile.objects.all():
            dept_name = profile.department.strip().upper()
            section_name = profile.section.strip().upper()
            
            if dept_name in dept_map:
                profile.department_fk = dept_map[dept_name]
                
                # Create Section if needed
                if section_name:
                    section, created = Section.objects.get_or_create(
                        name=section_name,
                        department=dept_map[dept_name],
                        batch=default_batch
                    )
                    profile.section_fk = section
            
            profile.batch = default_batch
            profile.save()

        self.stdout.write(self.style.SUCCESS("Data sync completed successfully!"))
