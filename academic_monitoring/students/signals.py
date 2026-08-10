from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.db import models

@receiver([post_save, post_delete], sender='students.Semester')
def update_metrics_on_semester_change(sender, instance, **kwargs):
    """
    Update CGPA and overall academic status when a semester record is modified.
    """
    if instance.student:
        instance.student.recalculate_academic_metrics()

@receiver([post_save, post_delete], sender='students.StudentSemesterSummary')
def update_metrics_on_summary_change(sender, instance, **kwargs):
    """
    Update cumulative backlogs when a semester summary is updated.
    """
    if instance.student:
        instance.student.recalculate_academic_metrics()
        update_student_risk(instance.student)

@receiver([post_save, post_delete], sender='students.PeriodAttendance')
def update_metrics_on_attendance_change(sender, instance, **kwargs):
    """
    Update overall attendance percentage.
    """
    if instance.student:
        instance.student.recalculate_academic_metrics()
        update_student_risk(instance.student)

@receiver([post_save, post_delete], sender='students.AcademicRecord')
def update_risk_on_record_change(sender, instance, **kwargs):
    """
    Update risk when academic records are updated.
    """
    if instance.student:
        update_student_risk(instance.student)

def update_student_risk(student):
    """
    Coordinates Student Risk calculation using refined features:
    Priority: Mid Marks, Backlogs, Attendance, Sem Results, Prev SGPA, CGPA
    """
    from ml_engine.predict import predict_student_risk
    from students.services.risk_engine import calculate_academic_risk
    from students.services.xai_engine import explain_risk_prediction
    from students.models import StudentAcademicRisk, StudentSemesterSummary, AcademicRecord, MidMark, Semester, PeriodAttendance
    from django.db.models import Avg

    # 1. Calculate Refined Features
    # A. Identify Completed Semesters (those with a result recorded)
    completed_sem_nos = student.semester_set.exclude(result__in=["", None]).values_list('semester_no', flat=True)
    
    # B. Mid Marks Average (Normalized to Percentage 0-100)
    from django.db.models import Sum
    mid_filter = MidMark.objects.filter(student=student)
    if completed_sem_nos:
        # Use marks from completed semesters
        mid_filter = mid_filter.filter(semester__in=completed_sem_nos)
    
    mid_data = mid_filter.aggregate(
        gained=Sum('gained_marks'),
        total=Sum('actual_marks')
    )
    
    if mid_data['total'] and mid_data['total'] > 0:
        mid_avg = round((mid_data['gained'] / mid_data['total']) * 100, 2)
    else:
        mid_avg = 0.0
    
    # C. Backlog Count
    backlog_count = student.cumulative_backlogs or 0
    
    # D. Attendance (Weighted 70% Overall/Current, 30% Previous Semesters)
    attendance_overall = student.overall_attendance or 0.0
    
    # 🔹 Conditional Attendance Loop-back (Start of Semester)
    if attendance_overall == 0.0:
        group_filters = {
            'student__department__iexact': student.department,
            'student__section__iexact': student.section,
        }
        if student.batch:
            group_filters['student__batch'] = student.batch
            
        if not PeriodAttendance.objects.filter(**group_filters).exists():
            attendance_overall = 100.0

    # Calculate Weighted attendance using previous summaries
    prev_summaries = student.summaries.exclude(semester_no=student.current_semester_no)
    if prev_summaries.exists():
        prev_attendance_avg = prev_summaries.aggregate(avg=Avg('attendance_percentage'))['avg'] or 0.0
        attendance = round((0.7 * attendance_overall) + (0.3 * prev_attendance_avg), 2)
    else:
        attendance = attendance_overall
    
    # E. Latest Semester Result (from last completed semester)
    latest_sem = student.semester_set.exclude(result__in=["", None]).order_by('-semester_no').first()
    latest_result = 1
    if latest_sem and latest_sem.result in ["FAIL", "DETAINED"]:
        latest_result = 0
    
    # F. Previous SGPA
    prev_sgpa = latest_sem.cgpa if latest_sem else 0.0
    
    # G. CGPA
    cgpa = student.cumulative_gpa or 0.0

    # 🔹 1st Semester Specific Neutralization:
    # If no semesters are completed, use neutral values for academic history features
    if not completed_sem_nos:
        latest_result = 1
        prev_sgpa = 8.0 # Neutral good
        cgpa = 8.0     # Neutral good

    # G. Update AcademicRecord (Source of truth for ML) without triggering signals recursively
    # Use get_or_create with attendance_percentage to satisfy NOT NULL constraint on creation
    record, created = AcademicRecord.objects.get_or_create(
        student=student,
        defaults={'attendance_percentage': attendance}
    )
    
    # Update all fields including ones that might have changed
    AcademicRecord.objects.filter(id=record.id).update(
        attendance_percentage=attendance,
        mid_sem_marks=mid_avg,
        backlogs=backlog_count,
        previous_sgpa=prev_sgpa,
        cgpa=cgpa,
        latest_result=latest_result,
    )

    risk_level = "LOW"
    risk_score = 0.0
    explanation = None

    # 2. ML Prediction
    try:
        ml_result = predict_student_risk(student)
        if ml_result:
            risk_score_raw, risk_level_ml = ml_result
            risk_level = risk_level_ml
            risk_score = risk_score_raw / 100.0 if risk_score_raw > 1 else risk_score_raw
    except Exception as e:
        print(f"ML Prediction failed for {student.roll_no}: {e}")
        # Fallback to Rule-based
        risk_level, risk_score = calculate_academic_risk(mid_avg, backlog_count, attendance, latest_result, prev_sgpa, cgpa)

    # 🔹 High-Performer Safety Override
    # Ensures students with high attendance and high marks are not incorrectly flagged as High Risk
    # even if they have a single backlog or previous poor performance.
    if attendance > 85.0 and mid_avg > 80.0:
        if risk_level.upper() == "HIGH":
            # If everything else is great, even with backlogs, they should be at most MEDIUM risk
            risk_level = "MEDIUM" if backlog_count > 0 else "LOW"
            risk_score = min(risk_score, 0.45) # Force score into Medium/Low range

    # 3. XAI Explanation (updated feature list)
    features = [mid_avg, backlog_count, attendance, latest_result, prev_sgpa, cgpa]
    
    try:
        explanation = explain_risk_prediction(features)
    except Exception as e:
        print(f"XAI Explanation failed for {student.roll_no}: {e}")

    # 4. Save to StudentAcademicRisk
    StudentAcademicRisk.objects.update_or_create(
        student=student,
        defaults={
            'risk_level': risk_level.upper(),
            'risk_score': risk_score,
            'explanation': explanation
        }
    )
