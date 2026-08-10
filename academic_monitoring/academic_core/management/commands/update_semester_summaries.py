from django.core.management.base import BaseCommand
from students.models import StudentProfile, Semester, StudentSemesterSummary, PeriodAttendance, SubjectMark
from django.db.models import Avg, Count, Q

class Command(BaseCommand):
    help = 'Calculates and updates StudentSemesterSummary for analytical querying'

    def handle(self, *args, **options):
        self.stdout.write("Calculating semester summaries...")
        
        students = StudentProfile.objects.all()
        count = 0
        
        for student in students:
            semesters = Semester.objects.filter(student=student)
            
            for sem in semesters:
                # 1. CGPA & SGPA
                # SGPA is sem.cgpa in the current model (naming is a bit confusing in old model)
                # Let's assume sem.cgpa is the GPA for that specific semester for now.
                
                # 2. Attendance %
                attendance_qs = PeriodAttendance.objects.filter(
                    student=student,
                    date__month__in=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12] # Placeholder for sem date range
                )
                # Actually, the old model doesn't link attendance to semester easily.
                # For now, we'll use a simplified overall percentage or sem-based if possible.
                # Let's just use the period attendance count for simplicity in this demo.
                
                total_periods = attendance_qs.count()
                present_periods = attendance_qs.filter(status="PRESENT").count()
                att_per = (present_periods / total_periods * 100) if total_periods > 0 else 0
                
                # 3. Backlog Count
                backlogs = SubjectMark.objects.filter(
                    semester=sem,
                    grade__iexact="F"
                ).count()
                
                summary, _ = StudentSemesterSummary.objects.update_or_create(
                    student=student,
                    semester_no=sem.semester_no,
                    defaults={
                        'sgpa': sem.cgpa,
                        'cgpa': sem.cgpa, # Logic for CGPA (running avg) would go here
                        'attendance_percentage': att_per,
                        'backlog_count': backlogs
                    }
                )
                count += 1
            
            # 4. Cleanup Phantom Summaries (Delete summaries for semesters that no longer exist)
            valid_sem_nos = semesters.values_list('semester_no', flat=True)
            StudentSemesterSummary.objects.filter(student=student).exclude(semester_no__in=valid_sem_nos).delete()
            
            # 5. Trigger profile-level recalculation (CGPA, Total Backlogs, Overall Attendance)
            student.recalculate_academic_metrics()
        
        self.stdout.write(self.style.SUCCESS(f"Successfully updated summaries and profiles for {students.count()} students."))
