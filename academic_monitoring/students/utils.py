from .models import StudentProfile, StudentSemesterSummary, PeriodAttendance, Semester, SubjectMark
from django.db import transaction

def archive_student_attendance(student, target_semester_no=None):
    """
    Archival Logic for a single student:
    1. Aggregates live PeriodAttendance into a Semester Summary.
    2. Updates StudentProfile.overall_attendance (via purge and recalculate).
    3. Purges PeriodAttendance records after archival.
    4. Recalculates other metrics (Backlogs, CGPA) from summaries.
    """
    # A. Target Semester Identification
    # Use provided number, or fallback to profile default
    sem_no = target_semester_no or student.current_semester_no
    
    # B. Calculate Attendance for the CURRENT archival period
    att_qs = PeriodAttendance.objects.filter(student=student)
    total_p = att_qs.count()
    present_p = att_qs.filter(status="PRESENT").count()
    
    if total_p > 0:
        current_att_per = round((present_p / total_p * 100), 2)
        archived_snapshot = current_att_per
    else:
        # If no new records, check existing summary for that sem
        existing_summary = StudentSemesterSummary.objects.filter(student=student, semester_no=sem_no).first()
        archived_snapshot = existing_summary.attendance_percentage if existing_summary else 0.0

    with transaction.atomic():
        # C. Update Active Semester Summary
        # Note: We do this even if 'Semester' record doesn't exist yet for the NLP search to work
        summary, created = StudentSemesterSummary.objects.get_or_create(
            student=student,
            semester_no=sem_no
        )
        if archived_snapshot > 0:
            summary.attendance_percentage = archived_snapshot
            summary.save()

        # D. Sync other summaries (If Semester records exist)
        semesters = Semester.objects.filter(student=student).order_by('semester_no')
        total_points = 0
        total_credits = 0
        
        for sem in semesters:
            # Backlogs for this specific semester
            backlogs = SubjectMark.objects.filter(
                semester=sem,
                grade__in=['F', 'FAIL', 'f', 'fail', 'AB']
            ).count()
            
            # Cumulative CGPA calculation
            if sem.acquired_credits > 0:
                total_points += (sem.cgpa * sem.acquired_credits)
                total_credits += sem.acquired_credits
            
            running_cgpa = round(total_points / total_credits, 2) if total_credits > 0 else sem.cgpa

            StudentSemesterSummary.objects.update_or_create(
                student=student,
                semester_no=sem.semester_no,
                defaults={
                    'sgpa': sem.cgpa,
                    'cgpa': running_cgpa,
                    'backlog_count': backlogs
                }
            )

        # E. Purge raw attendance records after archival
        if total_p > 0:
            att_qs.delete()
        
        # F. Final Profile Sync
        student.recalculate_academic_metrics()
        
    return True, "Success"
