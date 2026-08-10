from django.shortcuts import render, redirect, get_object_or_404
import json
import logging
from django.http import HttpResponse, JsonResponse

logger = logging.getLogger(__name__)
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Max, Avg, Sum
import pandas as pd
import pickle
from academic_monitoring.nlp_service import translate_query_to_filters

from accounts.decorators import role_required
from students.models import StudentProfile, AcademicRecord, StudentSemesterSummary, Semester, SubjectMark, StudentSkill, MidMark, Subject
from faculty.models import FacultyProfile, CounsellingRemark, CounsellingAssignment
from hod.models import HODProfile, FacultyAssignment, QueryInterpretation
from alumni.models import AlumniProfile, AlumniRequest
from ml_engine.models import PredictionResult
from students.models import PeriodAttendance
from django.utils import timezone
from students.services.whatsapp_service import send_whatsapp_message


MODEL_PATH = 'ml_engine/student_model.pkl'

from students.services.xai_messages import generate_risk_message
from students.models import StudentAcademicRisk
from students.services.sms_service import send_sms
from django.contrib import messages
from students.signals import update_student_risk

# =========================
# HOD DASHBOARD
# =========================

@login_required
@role_required(['HOD'])
def refresh_department_risks(request):
    """
    Manually triggers risk update for all students in the HOD's department.
    """
    hod = get_object_or_404(HODProfile, user=request.user)
    
    # Get students in HOD's department
    students = StudentProfile.objects.filter(
        department__iexact=hod.department.strip()
    )
    
    count = 0
    for student in students:
        try:
            update_student_risk(student)
            count += 1
        except Exception as e:
            print(f"Error updating {student.roll_no}: {e}")
            
    messages.success(request, f"Successfully refreshed risk analysis for {count} students.")
    return redirect('hod_dashboard')

@login_required
@role_required(['HOD'])
def hod_refresh_metrics(request):
    """
    Archival Flow:
    1. Aggregates live PeriodAttendance into current Semester Summary.
    2. Updates StudentProfile.overall_attendance with the latest archived percentage.
    3. Purges PeriodAttendance records after archival.
    4. Recalculates other metrics (Backlogs, CGPA) from summaries.
    """
    from students.utils import archive_student_attendance
    
    hod = get_object_or_404(HODProfile, user=request.user)
    dept = hod.department.strip()
    students = StudentProfile.objects.filter(department__iexact=dept)
    
    count = 0
    for student in students:
        success, message = archive_student_attendance(student)
        if success:
            count += 1
        
    # F. Clear AI Cache
    QueryInterpretation.objects.all().delete()
    
    messages.success(request, f"Successfully archived metrics and reset attendance for {count} students.")
    return redirect('hod_dashboard')

# =========================
# HOD DASHBOARD
# =========================
@login_required
@role_required(['HOD'])
def hod_dashboard(request):
    hod = HODProfile.objects.get(user=request.user)

    students = StudentProfile.objects.filter(
        department__iexact=hod.department.strip()
    )

    return render(
        request,
        "hod/dashboard.html",
        {
            "hod": hod,
            "students": students
        }
    )


@login_required
@role_required(['HOD'])
def hod_profile_update(request):
    hod = HODProfile.objects.get(user=request.user)

    if request.method == "POST":
        hod.user.first_name = request.POST.get("first_name")
        hod.user.last_name = request.POST.get("last_name")
        hod.user.email = request.POST.get("email")
        hod.user.save()

        hod.department = request.POST.get("department")
        hod.save()

        return redirect("hod_dashboard")

    return render(request, "hod/update_profile.html", {"hod": hod})


# =========================
# HOD CSV UPLOAD (PREDICTION)
# =========================
@login_required
@role_required(['HOD'])
def hod_csv_upload(request):

    low_risk, medium_risk, high_risk = [], [], []

    if request.method == 'POST' and request.FILES.get('csv_file'):
        data = pd.read_csv(request.FILES['csv_file'])

        with open(MODEL_PATH, 'rb') as f:
            model = pickle.load(f)

        for _, row in data.iterrows():
            roll_no = str(row['Roll No']).strip()
            name = row['Name']

            # 1. Map Sem Result from Credits
            # PASS (1) if Acquired >= Total, else FAIL (0)
            total_credits = float(row['Total Credits']) if pd.notnull(row['Total Credits']) else 0
            acquired_credits = float(row['Acquired Credits']) if pd.notnull(row['Acquired Credits']) else 0
            sem_result_val = 1 if acquired_credits >= total_credits and total_credits > 0 else 0

            # 2. Handle Mid Marks (Fetch from DB for registered students, else 0)
            student = StudentProfile.objects.filter(roll_no=roll_no).first()
            mid_avg = 0.0
            if student:
                from students.models import MidMark
                mid_data = MidMark.objects.filter(student=student).aggregate(avg=Avg('gained_marks'))
                mid_avg = mid_data['avg'] if mid_data['avg'] is not None else 0.0

            # 3. Model Features (6 features)
            # Order: [Mid Marks, Backlogs, Attendance, Semester Result, Previous SGPA, CGPA]
            features = [[
                mid_avg,
                row['Backlogs'],
                row['Attendance'],
                sem_result_val,
                row.get('Previous_SGPA') or row.get('Previous SGPA') or 0.0,
                row['CGPA']
            ]]

            score = model.predict(features)[0]

            if score >= 75:
                risk, bucket = 'Low', low_risk
            elif score >= 50:
                risk, bucket = 'Medium', medium_risk
            else:
                risk, bucket = 'High', high_risk

            status = "Registered" if student else "Not Registered"

            if student:
                AcademicRecord.objects.update_or_create(
                    student=student,
                    defaults={
                        'mid_sem_marks': mid_avg,
                        'backlogs': row['Backlogs'],
                        'attendance_percentage': row['Attendance'],
                        'latest_result': sem_result_val,
                        'previous_sgpa': row.get('Previous_SGPA') or row.get('Previous SGPA') or 0.0,
                        'cgpa': row['CGPA'],
                        'total_subjects': row['Total Subjects'],
                        'total_credits': total_credits,
                        'acquired_credits': acquired_credits,
                    }
                )

                PredictionResult.objects.update_or_create(
                    student=student,
                    defaults={
                        'prediction_score': score,
                        'risk_level': risk
                    }
                )

            bucket.append({
                'roll_no': roll_no,
                'name': name,
                'score': score,
                'status': status
            })

    return render(request, 'hod/upload.html', {
        'low_risk': low_risk,
        'medium_risk': medium_risk,
        'high_risk': high_risk
    })


# =========================
# COUNSELLING – FACULTY LIST
# =========================
@login_required
@role_required(['HOD'])
def hod_counselling_faculty(request):
    hod = HODProfile.objects.get(user=request.user)

    faculties = FacultyProfile.objects.filter(
        department=hod.department
    )

    return render(
        request,
        'hod/counselling_faculty.html',
        {
            'faculties': faculties
        }
    )



# =========================
# COUNSELLING – STUDENTS UNDER FACULTY (AUTO SYNC)
# =========================
@login_required
@role_required(['HOD'])
def hod_counselling_students(request, faculty_id):
    faculty = get_object_or_404(FacultyProfile, id=faculty_id)

    assignments = FacultyAssignment.objects.filter(faculty=faculty)

    students = []
    for assign in assignments:
        # 🔥 AUTO CREATE COUNSELLING ASSIGNMENT
        CounsellingAssignment.objects.get_or_create(
            faculty=faculty,
            student=assign.student
        )
        students.append(assign.student)

    return render(request, 'hod/counselling_students.html', {
        'faculty': faculty,
        'students': students
    })


# =========================
# COUNSELLING – STUDENT REMARKS
# =========================
@login_required
@role_required(['HOD'])
def hod_counselling_remarks(request, student_id):
    student = get_object_or_404(StudentProfile, id=student_id)
    remarks = CounsellingRemark.objects.filter(student=student).order_by('-date')

    return render(request, 'hod/counselling_remarks.html', {
        'student': student,
        'remarks': remarks
    })


# =========================
# HOD – STUDENT LIST
# =========================
@login_required
@role_required(['HOD'])
def hod_students_list(request):
    hod = HODProfile.objects.get(user=request.user)
    query = request.GET.get("q", "").strip()
    year_filter = request.GET.get("year", "").strip()
    risk_filter = request.GET.get("risk", "").strip()  # LOW, MEDIUM, HIGH
    section_filter = request.GET.get("section", "").strip()

    students = StudentProfile.objects.filter(
        department__iexact=hod.department.strip()
    ).select_related("user", "academic_risk").order_by("section", "roll_no")

    if year_filter and year_filter.isdigit():
        y = int(year_filter)
        min_sem = (y - 1) * 2 + 1
        max_sem = y * 2
        students = students.annotate(
            latest_sem_no=Max('semester__semester_no')
        ).filter(
            latest_sem_no__gte=min_sem,
            latest_sem_no__lte=max_sem
        )

    if query:
        students = students.filter(
            Q(roll_no__icontains=query) |
            Q(user__first_name__icontains=query)
        )

    if risk_filter in ["LOW", "MEDIUM", "HIGH"]:
        students = students.filter(academic_risk__risk_level=risk_filter)

    if section_filter:
        students = students.filter(section__iexact=section_filter)

    # CSV Export Logic
    if request.GET.get("download") == "1":
        import csv
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="students_{hod.department}_{timezone.now().date()}.csv"'
        writer = csv.writer(response)

        writer.writerow([
            "Roll No", "Name", "Department", "Section", "Academic Status", "Risk Level"
        ])

        for s in students:
            risk_level = "Unknown"
            if hasattr(s, 'academic_risk') and s.academic_risk:
                risk_level = s.academic_risk.risk_level
            
            writer.writerow([
                s.roll_no,
                s.user.first_name,
                s.department,
                s.section,
                s.academic_status,
                risk_level
            ])
        return response

    return render(
        request,
        "hod/students_list.html",
        {
            "hod": hod,
            "students": students,
            "query": query,
            "year_filter": year_filter,
            "risk_filter": risk_filter,
            "section_filter": section_filter,
        }
    )

from students.models import Semester

@login_required
@role_required(['HOD'])
def hod_student_detail(request, student_id):
    hod = HODProfile.objects.get(user=request.user)

    student = get_object_or_404(
        StudentProfile,
        id=student_id,
        department__iexact=hod.department.strip()
    )

    # 🔹 Fetch semester-wise marks
    semesters = Semester.objects.filter(student=student).order_by("semester_no")

    # 🔹 Compute summary per semester
    for sem in semesters:
        subjects = sem.subjectmark_set.all()
        sem.total_subjects = subjects.count()
        sem.fail_count = subjects.filter(grade="F").count()
        sem.pass_count = sem.total_subjects - sem.fail_count
        
        # 🔥 Fetch archived attendance for this semester
        summary = StudentSemesterSummary.objects.filter(
            student=student, 
            semester_no=sem.semester_no
        ).first()
        sem.attendance_percentage = summary.attendance_percentage if summary else 0.0

    # 🔹 Fetch Risk Info
    risk = StudentAcademicRisk.objects.filter(student=student).first()
    risk_message = None
    if risk:
        risk_message = generate_risk_message(risk.risk_level, risk.explanation)

    # 🔹 Calculate Overall Attendance
    attendance_qs = PeriodAttendance.objects.filter(student=student)
    total_periods = attendance_qs.count()
    present_periods = attendance_qs.filter(status="PRESENT").count()
    attendance_percentage = (present_periods / total_periods * 100) if total_periods > 0 else 0
    absent_periods = total_periods - present_periods

    return render(
        request,
        "hod/student_detail.html",
        {
            "hod": hod,
            "student": student,
            "semesters": semesters,
            "risk": risk,
            "risk_message": risk_message,
            "attendance_percentage": round(attendance_percentage, 1),
            "total_periods": total_periods,
            "present_periods": present_periods,
            "absent_periods": absent_periods,
        }
    )



# =========================
# AJAX SEARCH
# =========================
@login_required
@role_required(['HOD'])
def hod_students_search(request):
    hod = HODProfile.objects.get(user=request.user)
    query = request.GET.get("q", "").strip()
    year = request.GET.get("year", "").strip()  # 1, 2, 3, 4
    risk = request.GET.get("risk", "").strip()  # LOW, MEDIUM, HIGH
    section = request.GET.get("section", "").strip()

    students = StudentProfile.objects.filter(
        department__iexact=hod.department.strip()
    ).select_related("user", "academic_risk")

    # Filter by Year
    if year and year.isdigit():
        y = int(year)
        # 1st Year: Sem 1-2
        # 2nd Year: Sem 3-4
        # 3rd Year: Sem 5-6
        # 4th Year: Sem 7-8
        min_sem = (y - 1) * 2 + 1
        max_sem = y * 2

        # Filter: latest semester number is within this range
        students = students.annotate(
            latest_sem_no=Max('semester__semester_no')
        ).filter(
            latest_sem_no__gte=min_sem,
            latest_sem_no__lte=max_sem
        )

    if query:
        students = students.filter(
            Q(roll_no__icontains=query) |
            Q(user__first_name__icontains=query)
        )
    
    if risk in ["LOW", "MEDIUM", "HIGH"]:
        students = students.filter(academic_risk__risk_level=risk)

    if section:
        students = students.filter(section__iexact=section)

    data = []
    for s in students:
        risk_level = "Unknown"
        try:
            # Safe access if select_related worked or if accessed directly
            if s.academic_risk:
                risk_level = s.academic_risk.risk_level
        except Exception: 
            # Handles RelatedObjectDoesNotExist or other errors
            risk_level = "Unknown"
        
        data.append({
            "id": s.id,
            "roll_no": s.roll_no,
            "name": s.user.first_name,
            "department": s.department,
            "section": s.section,
            "year": s.pursuing_year,
            "risk_level": risk_level
        })

    return JsonResponse({"students": data})

from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from students.models import StudentProfile, Attendance
from django.utils import timezone

# Monthly Attendance
import csv
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from students.models import StudentProfile, PeriodAttendance

@login_required
@role_required(["HOD"])
def monthly_attendance_report(request):
    students = []
    department = section = month = year = ""

    if request.GET:
        department = request.GET.get("department")
        section = request.GET.get("section")
        month = request.GET.get("month")
        year = request.GET.get("year")

        if department and section and month and year:
            students = StudentProfile.objects.filter(
                department__iexact=department,
                section__iexact=section
            )

            for s in students:
                total = PeriodAttendance.objects.filter(
                    student=s,
                    date__month=int(month),
                    date__year=int(year)
                ).count()

                present = PeriodAttendance.objects.filter(
                    student=s,
                    date__month=int(month),
                    date__year=int(year),
                    status="PRESENT"
                ).count()

                s.total_periods = total
                s.present_periods = present
                s.percentage = round((present / total) * 100, 2) if total > 0 else 0

    if request.GET.get("download") == "1":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="monthly_attendance_report.csv"'
        writer = csv.writer(response)

        writer.writerow([
            "Roll No", "Name", "Department", "Section",
            "Total Periods", "Present Periods", "Percentage"
        ])

        for s in students:
            writer.writerow([
                s.roll_no,
                s.user.first_name,
                s.department,
                s.section,
                s.total_periods,
                s.present_periods,
                s.percentage
            ])

        return response

    return render(
        request,
        "hod/monthly_attendance_report.html",
        {
            "students": students,
            "department": department,
            "section": section,
            "month": month,
            "year": year,
        }
    )


@login_required
@role_required(["HOD"])
def low_attendance_csv(request):
    department = request.GET.get("department")
    section = request.GET.get("section")
    month = request.GET.get("month")
    year = request.GET.get("year")
    threshold = int(request.GET.get("threshold", 75))

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="low_attendance_students.csv"'
    writer = csv.writer(response)

    writer.writerow([
        "Roll No", "Name", "Department", "Section",
        "Total Periods", "Present Periods", "Percentage"
    ])

    students = StudentProfile.objects.filter(
        department__iexact=department,
        section__iexact=section
    )

    for s in students:
        total = PeriodAttendance.objects.filter(
            student=s,
            date__month=int(month),
            date__year=int(year)
        ).count()

        present = PeriodAttendance.objects.filter(
            student=s,
            date__month=int(month),
            date__year=int(year),
            status="PRESENT"
        ).count()

        percentage = round((present / total) * 100, 2) if total > 0 else 0

        if percentage < threshold:
            writer.writerow([
                s.roll_no,
                s.user.first_name,
                s.department,
                s.section,
                total,
                present,
                percentage
            ])

    return response

import csv
from io import TextIOWrapper
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from students.models import StudentProfile, Semester, SubjectMark


@login_required
@role_required(["HOD"])
def upload_marks_csv(request):
    if request.method == "POST" and request.FILES.get("csv_file"):
        try:
            csv_file = TextIOWrapper(
                request.FILES["csv_file"].file,
                encoding="utf-8-sig",
                newline=""
            )
            reader = csv.reader(csv_file)
            header = [h.strip() for h in next(reader)]

            semester_idx = header.index("Semester")
            roll_idx = header.index("RollNO")
            cgpa_idx = header.index("CGPA")
            actual_credits_idx = header.index("ActualCredits")
            acquired_credits_idx = header.index("AcquiredCredits")
            result_idx = header.index("Result")

            subject_columns = header[3:actual_credits_idx]
            missing_mids_flag = False

            for row_no, row in enumerate(reader, start=2):
                try:
                    semester_no = int(row[semester_idx].strip())
                    roll_no = row[roll_idx].strip()
                    cgpa = float(row[cgpa_idx].strip())
                    actual_credits = float(row[actual_credits_idx].strip())
                    acquired_credits = float(row[acquired_credits_idx].strip())
                    result = row[result_idx].strip()

                    try:
                        student = StudentProfile.objects.get(roll_no=roll_no)
                    except StudentProfile.DoesNotExist:
                        messages.warning(request, f"Row {row_no}: Student {roll_no} not found. Skipped.")
                        continue

                    # ✅ Validation: Check for Mid 1 and Mid 2
                    from students.models import MidMark
                    has_mid1 = MidMark.objects.filter(student=student, semester=semester_no, mid_no=1).exists()
                    has_mid2 = MidMark.objects.filter(student=student, semester=semester_no, mid_no=2).exists()

                    if not has_mid1 or not has_mid2:
                        missing_mids_flag = True
                        continue

                    semester, _ = Semester.objects.update_or_create(
                        student=student,
                        semester_no=semester_no,
                        defaults={
                            "cgpa": cgpa,
                            "actual_credits": actual_credits,
                            "acquired_credits": acquired_credits,
                            "result": result,
                        }
                    )

                    # Clear old subjects
                    SubjectMark.objects.filter(semester=semester).delete()

                    for i, subject in enumerate(subject_columns):
                        grade = row[3 + i].strip()
                        SubjectMark.objects.create(
                            semester=semester,
                            subject_name=subject.strip(),
                            grade=grade
                        )

                    # ✅ AUTO-GRADUATE CHECK
                    # If student has completed 8 semesters, mark as graduated
                    sem_count = Semester.objects.filter(student=student).count()
                    if sem_count >= 8:
                        student.is_graduated = True
                        student.save()

                        # 🔥 AUTO-CREATE ALUMNI PROFILE
                        if not AlumniProfile.objects.filter(user=student.user).exists():
                            # 1. Create Approved Request
                            alumni_req = AlumniRequest.objects.create(
                                full_name=student.user.first_name,
                                roll_no=student.roll_no,
                                department=student.department,
                                graduation_year=timezone.now().year,
                                status="APPROVED"
                            )
                            # 2. Create Profile
                            AlumniProfile.objects.create(
                                user=student.user,
                                alumni_request=alumni_req
                            )



                except (ValueError, IndexError) as e:
                    messages.error(
                        request,
                        f"Row {row_no} skipped due to invalid data."
                    )
                    continue

            if missing_mids_flag:
                messages.error(request, "Upload MID 1 and MID 2 Marks first to upload Semester Results.")
            else:
                messages.success(request, "Marks CSV uploaded successfully.")
            return redirect("upload_marks_csv")

        except Exception as e:
            messages.error(request, f"Upload failed: {e}")

    return render(request, "hod/upload_marks_csv.html")
import csv
from django.http import HttpResponse
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from students.models import StudentProfile, PeriodAttendance


@login_required
@role_required(["HOD"])
def overall_attendance_report(request):
    students = []
    department = section = ""

    if request.GET:
        department = request.GET.get("department")
        section = request.GET.get("section")

        if department and section:
            students = StudentProfile.objects.filter(
                department__iexact=department,
                section__iexact=section
            )

            for s in students:
                total = PeriodAttendance.objects.filter(student=s).count()
                present = PeriodAttendance.objects.filter(
                    student=s, status="PRESENT"
                ).count()

                s.total_periods = total
                s.present_periods = present
                s.percentage = round((present / total) * 100, 2) if total > 0 else 0

    # CSV DOWNLOAD
    if request.GET.get("download") == "1":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="overall_attendance_report.csv"'
        writer = csv.writer(response)

        writer.writerow([
            "Roll No", "Name", "Department", "Section",
            "Total Periods", "Present Periods", "Percentage"
        ])

        for s in students:
            writer.writerow([
                s.roll_no,
                s.user.first_name,
                s.department,
                s.section,
                s.total_periods,
                s.present_periods,
                s.percentage
            ])

        return response

    return render(
        request,
        "hod/overall_attendance_report.html",
        {
            "students": students,
            "department": department,
            "section": section,
        }
    )
#Counsellor Assignment
import csv
from django.shortcuts import render, redirect
from django.contrib import messages
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required

from students.models import StudentProfile
from faculty.models import FacultyProfile
from hod.models import FacultyAssignment


@login_required
@role_required(["HOD"])
def assign_counsellor(request):
    hod = HODProfile.objects.get(user=request.user)

    faculties = FacultyProfile.objects.filter(
        department__iexact=hod.department.strip()
    )

    students = StudentProfile.objects.filter(
        department__iexact=hod.department.strip()
    )

    if request.method == "POST":
        faculty_id = request.POST.get("faculty")
        student_id = request.POST.get("student")

        faculty = FacultyProfile.objects.get(id=faculty_id)
        student = StudentProfile.objects.get(id=student_id)

        FacultyAssignment.objects.update_or_create(
            student=student,
            defaults={"faculty": faculty}
        )

        messages.success(request, "Counselling faculty assigned successfully.")
        return redirect("assign_counsellor")

    return render(
        request,
        "hod/assign_counsellor.html",
        {
            "faculties": faculties,
            "students": students
        }
    )


@login_required
@role_required(["HOD"])
def assign_counsellor_csv(request):
    hod = HODProfile.objects.get(user=request.user)

    if request.method == "POST" and request.FILES.get("csv_file"):
        csv_file = request.FILES["csv_file"]

        decoded = csv_file.read().decode("utf-8-sig").splitlines()
        reader = csv.DictReader(decoded)

        success = 0
        failed = 0

        for row in reader:
            # Normalize headers
            row = {k.strip().lower(): v.strip() for k, v in row.items()}

            faculty_username = row.get("faculty name")
            roll_no = row.get("student rollno")

            if not faculty_username or not roll_no:
                failed += 1
                continue

            try:
                faculty = FacultyProfile.objects.get(
                    user__username__iexact=faculty_username,
                    department__iexact=hod.department.strip()
                )

                student = StudentProfile.objects.get(
                    roll_no__iexact=roll_no,
                    department__iexact=hod.department.strip()
                )

                FacultyAssignment.objects.update_or_create(
                    student=student,
                    defaults={"faculty": faculty}
                )

                success += 1

            except (FacultyProfile.DoesNotExist, StudentProfile.DoesNotExist):
                failed += 1
                continue

        messages.success(
            request,
            f"CSV upload completed. Assigned: {success}, Failed: {failed}"
        )

    return redirect("assign_counsellor")

from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.contrib import messages
from django.shortcuts import redirect
from django.conf import settings


from django.conf import settings
from django.core.mail import send_mail
from django.contrib import messages
from django.shortcuts import redirect
from django.db.models import Count, Q

from students.models import StudentProfile, PeriodAttendance
from hod.models import HODProfile


@login_required
@role_required(["HOD"])
def send_attendance_alerts(request):
    if request.method != "POST":
        return redirect("hod_dashboard")

    hod = HODProfile.objects.get(user=request.user)

    sent = 0

    students = StudentProfile.objects.filter(
        department__iexact=hod.department.strip(),
        user__email__isnull=False
    ).exclude(user__email="")

    for student in students:
        attendance = (
            PeriodAttendance.objects
            .filter(student=student)
            .aggregate(
                total=Count("id"),
                present=Count("id", filter=Q(status="PRESENT"))
            )
        )

        total = attendance["total"]
        present = attendance["present"]

        if total == 0:
            continue

        percentage = (present / total) * 100

        # Determine Status
        if percentage < 75:
            status = "CRITICAL"
            subject_line = "⚠️ Attendance Alert: Action Required"
            title = "Attendance Warning Notice"
            message_body = "Your attendance has dropped below the minimum required academic threshold."
            color = "#dc2626"  # Red
            bg_color = "#fee2e2"
            border_color = "#ef4444"
            
        elif 75 <= percentage < 85:
            status = "MODERATE"
            subject_line = "⚠️ Attendance Update: Improvement Needed"
            title = "Attendance Status: Moderate"
            message_body = "Your attendance is within the moderate range. Please strive to improve it to ensure academic safety."
            color = "#d97706"  # Amber
            bg_color = "#fef3c7"
            border_color = "#f59e0b"

        else:  # >= 85
            status = "EXCELLENT"
            subject_line = "🌟 Attendance Appreciation: Excellent"
            title = "Attendance Status: Excellent"
            message_body = "Great job! Your attendance record is excellent. Keep up the consistent performance!"
            color = "#16a34a"  # Green
            bg_color = "#dcfce7"
            border_color = "#22c55e"

        # Prepare HTML content
        html_message = render_to_string('emails/attendance_alert.html', {
            'student': student,
            'percentage': percentage,
            'status': status,
            'title': title,
            'message_body': message_body,
            'color': color,
            'bg_color': bg_color,
            'border_color': border_color,
            'year': timezone.now().year
        })
        plain_message = strip_tags(html_message)

        try:
            send_mail(
                subject=subject_line,
                message=plain_message,
                from_email=settings.EMAIL_HOST_USER,
                recipient_list=[student.user.email],
                html_message=html_message,
                fail_silently=False
            )
            sent += 1
        except Exception as e:
            print(f"Error sending email to {student.user.email}: {e}")

    messages.success(request, f"Attendance status emails sent to {sent} students successfully.")
    return redirect("hod_dashboard")


@login_required
@role_required(["HOD"])
def send_academic_risk_sms(request):
    if request.method != "POST":
        return redirect("hod_dashboard")

    hod = HODProfile.objects.get(user=request.user)
    sent_count = 0
    failed_count = 0

    # 1. Get high/medium risk students in this department
    risky_students = StudentAcademicRisk.objects.filter(
        student__department__iexact=hod.department.strip(),
        risk_level__in=["HIGH", "MEDIUM"]
    ).select_related("student", "student__user")

    for risk_record in risky_students:
        student = risk_record.student
        
        if not student.mobile_no:
            continue

        # 2. Prepare Message
        risk_level = risk_record.risk_level
        message = (
            f"Academic Alert: Dear {student.user.first_name}, your recent performance indicates a {risk_level} "
            f"risk level. Please consult your Faculty Counselor immediately for guidance. - Academic Admin"
        )

        # 3. Send SMS
        if send_sms(student.mobile_no, message):
            sent_count += 1
        else:
            failed_count += 1

    if sent_count > 0:
        messages.success(request, f"Risk SMS sent to {sent_count} students.")
    elif failed_count > 0:
        messages.warning(request, f"Failed to send some SMS. Sent: {sent_count}, Failed: {failed_count}")
    else:
        messages.info(request, "No students found with High/Medium risk or valid mobile numbers.")

    return redirect("hod_dashboard")



from students.models import StudentAcademicRisk
from students.services.xai_messages import generate_risk_message

@login_required
@role_required(["HOD"])
def send_risk_alerts(request):
    if request.method != "POST":
        return redirect("hod_dashboard")

    from django.conf import settings
    from django.core.mail import send_mail
    from students.models import StudentAcademicRisk
    from students.services.xai_messages import generate_risk_message

    sent = 0

    for risk in StudentAcademicRisk.objects.select_related("student"):
        if risk.risk_level not in ["HIGH", "MEDIUM"]:
            continue

        student = risk.student
        email = student.user.email
        if not email:
            continue

        message_text = generate_risk_message(risk.risk_level, risk.explanation)

        html_message = render_to_string('emails/risk_alert.html', {
            'student': student,
            'risk': risk,
            'message': message_text
        })
        plain_message = strip_tags(html_message)

        try:
            send_mail(
                subject=f"⚠️ Academic Risk Alert: {risk.risk_level}",
                message=plain_message,
                from_email=settings.EMAIL_HOST_USER,
                recipient_list=[email],
                html_message=html_message,
                fail_silently=False
            )
            sent += 1
        except Exception as e:
            print(f"Error sending risk alert to {email}: {e}")

    if sent == 0:
        messages.info(request, "No high/medium risk students found to alert.")
    else:
        messages.success(request, f"Risk alerts sent to {sent} students successfully.")

    return redirect("hod_dashboard")



@login_required
@role_required(["HOD"])
def send_apology_email(request):
    if request.method == "POST":
        from django.core.mail import send_mail
        from django.conf import settings
        from django.template.loader import render_to_string
        from django.utils.html import strip_tags
        from students.models import StudentProfile

        students = StudentProfile.objects.select_related("user").all()
        sent = 0
        
        subject = "Clarification Regarding Previous Academic Alert Email"
        from_email = settings.EMAIL_HOST_USER
        
        # Pre-render template since content is static
        html_message = render_to_string("emails/apology.html", {})
        plain_message = strip_tags(html_message)

        for student in students:
            email = student.user.email
            if not email:
                continue

            try:
                # We send individually to personalize if needed or just iterate
                send_mail(
                    subject=subject,
                    message=plain_message,
                    from_email=from_email,
                    recipient_list=[email],
                    html_message=html_message,
                    fail_silently=False
                )
                sent += 1
            except Exception as e:
                print(f"Error sending apology to {email}: {e}")
        
        messages.success(request, f"Apology emails sent to {sent} students.")
    
    return redirect("hod_dashboard")


@login_required
@role_required(["HOD"])
def hod_marks_list(request):
    # Get filter options
    departments = StudentProfile.objects.values_list('department', flat=True).distinct()
    sections = StudentProfile.objects.values_list('section', flat=True).distinct()
    
    selected_dept = request.GET.get('department')
    selected_sec = request.GET.get('section')
    selected_sem = request.GET.get('semester')
    selected_year = request.GET.get('year')
    
    students_data = []
    subjects = []
    
    if selected_dept and selected_sec and selected_sem:
        from students.models import Semester, SubjectMark
        
        # Fetch relevant semester records
        sem_records = Semester.objects.filter(
            student__department=selected_dept,
            student__section=selected_sec,
            semester_no=selected_sem
        ).select_related('student', 'student__user').prefetch_related('subjectmark_set')

        # Filter by Pursuing Year
        if selected_year:
            year_map = {
                "1st Year": [1, 2],
                "2nd Year": [3, 4],
                "3rd Year": [5, 6],
                "4th Year": [7, 8],
            }
            target_sems = year_map.get(selected_year)
            if target_sems:
                # Find students currently in this year
                students_in_year = StudentProfile.objects.annotate(
                    max_sem=Max('semester__semester_no')
                ).filter(max_sem__in=target_sems)
                
                sem_records = sem_records.filter(student__in=students_in_year)
        
        if sem_records.exists():
            # Collect all unique subjects for header
            # We filter marks only for these semesters to avoid fetching all marks in DB
            all_marks = SubjectMark.objects.filter(semester__in=sem_records)
            subjects = list(all_marks.values_list('subject_name', flat=True).distinct().order_by('subject_name'))
            
            for sem in sem_records:
                marks_list = []
                student_marks = sem.subjectmark_set.all()
                
                # Create a simple list/dict for template to consume
                for mark in student_marks:
                    marks_list.append({
                        'subject': mark.subject_name,
                        'grade': mark.grade
                    })
                
                failed_count = sum(1 for m in marks_list if m['grade'] == 'F')
                
                students_data.append({
                    'student': sem.student,
                    'semester': sem,
                    'marks': marks_list,
                    'failed_count': failed_count
                })

        # ==========================
        # CSV EXPORT LOGIC
        # ==========================
        if request.GET.get('download') == 'csv':
            import csv
            from django.http import HttpResponse

            response = HttpResponse(content_type='text/csv')
            filename = f"Marks_{selected_dept}_{selected_sec}_Sem{selected_sem}.csv"
            response['Content-Disposition'] = f'attachment; filename="{filename}"'

            writer = csv.writer(response)
            
            # 1. Header Row
            header = ['Roll No', 'Name'] + subjects + ['Failed Count', 'SGPA', 'Result']
            writer.writerow(header)

            # 2. Data Rows
            for row in students_data:
                student = row['student']
                sem = row['semester']
                marks = row['marks'] # List of dicts {'subject':..., 'grade':...}
                failed_count = row['failed_count']
                
                # Create a map for quick lookup
                grade_map = {m['subject']: m['grade'] for m in marks}
                
                # Fill subject columns
                subject_grades = []
                for subj in subjects:
                    subject_grades.append(grade_map.get(subj, '-')) # '-' if no mark found
                
                # Full Row
                data_row = [
                    student.roll_no,
                    student.user.first_name,
                ] + subject_grades + [
                    failed_count,
                    sem.cgpa,
                    sem.result
                ]
                writer.writerow(data_row)
            
            return response

    return render(request, 'hod/marks_list.html', {
        'departments': departments,
        'sections': sections,
        'selected_dept': selected_dept,
        'selected_sec': selected_sec,
        'selected_sem': selected_sem,
        'selected_year': selected_year,
        'students_data': students_data,
        'subjects': subjects
    })
from students.services.sms_service import send_sms
from django.db.models import Count, Q
from students.models import StudentProfile, PeriodAttendance
from django.contrib import messages
from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from hod.models import HODProfile


from students.services.sms_service import send_sms
from django.db.models import Count, Q
from students.models import StudentProfile, PeriodAttendance
from django.contrib import messages
from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from hod.models import HODProfile


@login_required
@role_required(["HOD"])
def send_attendance_sms_alerts(request):

    print("--- START SMS SENDING PROCESS ---")

    if request.method != "POST":
        print("Error: Request method is not POST")
        return redirect("hod_dashboard")

    hod = HODProfile.objects.get(user=request.user)
    print(f"HOD Department: {hod.department}")

    sent = 0

    # IMPORTANT: correct field name mobile_no
    students = StudentProfile.objects.filter(
        department__iexact=hod.department.strip()
    ).exclude(mobile_no="").exclude(mobile_no__isnull=True)
    
    print(f"Found {students.count()} potential students for SMS.")

    for student in students:

        attendance = (
            PeriodAttendance.objects
            .filter(student=student)
            .aggregate(
                total=Count("id"),
                present=Count("id", filter=Q(status="PRESENT"))
            )
        )

        total = attendance["total"]
        present = attendance["present"]

        if total == 0:
            print(f"Skipping {student.roll_no}: Total periods is 0")
            continue

        percentage = (present / total) * 100
        print(f"Processing {student.roll_no}: {percentage:.2f}% attendance")

        # -------- STATUS LOGIC --------
        if percentage < 75:
            sms_message = (
                f"Attendance Critical: Dear {student.user.first_name}, your attendance is {round(percentage,1)}%. "
                f"This is below the mandatory 75%. Immediate action is required. - Academic Admin"
            )

        elif 75 <= percentage < 85:
            sms_message = (
                f"Attendance Update: Dear {student.user.first_name}, your attendance is {round(percentage,1)}%. "
                f"Please maintain consistency to avoid falling below the threshold. - Academic Admin"
            )

        else:
            # Do not send SMS to good attendance students
            print(f"Skipping {student.roll_no}: Attendance is good.")
            continue

        # SEND SMS
        success = send_sms(student.mobile_no, sms_message)

        if success:
            sent += 1
        else:
            print("SMS failed for:", student.mobile_no)

    messages.success(request, f"Attendance SMS alerts sent to {sent} students.")
    return redirect("hod_dashboard")
@login_required
@role_required(['HOD'])
@login_required
@role_required(['HOD'])
def hod_nlp_search(request):
    """
    Entry point for AI search. Redirects to interpretation.
    """
    query = request.GET.get('q', '').strip()
    if not query:
        return render(request, 'hod/nlp_search.html', {'results': None})
    
    return redirect(f"/hod/search/ai/interpret/?q={query}")

@login_required
@role_required(['HOD'])
def hod_ai_interpret(request):
    """
    PHASE 1: AI Interpreter (Understand the sentence ONCE).
    """
    query = request.GET.get('q', '').strip()
    if not query:
        return redirect('hod_nlp_search')

    # Rate Limiter (Optional but recommended)
    last_call = request.session.get('last_ai_call_time')
    import time
    current_time = time.time()
    if last_call and (current_time - last_call < 10):
        # Allow if same query (might be a retry/refresh)
        if request.session.get('last_ai_query') != query:
            messages.warning(request, "Please wait 10 seconds between new AI searches.")
            return redirect('hod_nlp_search')

    # Step 1: Check Database Cache (QueryInterpretation model)
    interpretation = QueryInterpretation.objects.filter(query_text__iexact=query).first()
    
    if interpretation:
        ai_data = interpretation.interpreted_json
        logger.info(f"DB Cache Hit for: {query}")
    else:
        # Step 2: Call Gemini (The Brain Step - ONCE)
        ai_data = translate_query_to_filters(query)
        # Save to DB Cache
        QueryInterpretation.objects.get_or_create(
            query_text=query,
            defaults={'interpreted_json': ai_data}
        )
        request.session['last_ai_call_time'] = current_time
        request.session['last_ai_query'] = query

    # Step 3: Save to Session for Results/Export Phases
    request.session['ai_search_filters'] = ai_data
    request.session['ai_search_query'] = query
    
    return redirect('hod_ai_results')

@login_required
@role_required(['HOD'])
def hod_ai_results(request):
    """
    PHASE 2: Results Route (Fetch records from SQLite).
    ❌ ZERO Gemini calls allowed.
    """
    from students.models import StudentSkill, StudentProfile, StudentSemesterSummary, Semester, SubjectMark
    
    ai_data = request.session.get('ai_search_filters')
    query = request.session.get('ai_search_query', '')
    
    if not ai_data:
        return redirect('hod_nlp_search')

    intent = ai_data.get('intent', 'unknown')
    results = []

    hod = get_object_or_404(HODProfile, user=request.user)
    dept_name = hod.department.strip()

    try:
        def get_val(data, keys):
            for k in keys:
                if data.get(k): return data[k]
            return None

        branch = get_val(ai_data, ['branch', 'department', 'branch/department'])
        section = get_val(ai_data, ['section', 'class_section'])
        gender = ai_data.get('gender')
        roll_no = get_val(ai_data, ['hallticket', 'roll_no', 'id'])
        sem = get_val(ai_data, ['semester', 'sem'])
        skill = ai_data.get('skill')

        logger.info(f"AI Search - Intent: {intent}, Data: {ai_data}")
        logger.info(f"HOD Dept: {dept_name}")

        # Robust Parsing for Section (Remove "Section" or "Sec" from input)
        if section:
            section = str(section).replace("Section", "").replace("section", "").replace("Sec", "").replace("sec", "").strip()

        if intent == 'attendance_search':
            op = ai_data.get('attendance_operator', '>')
            val = ai_data.get('attendance_value', 0)
            
            if sem:
                filters = Q(semester_no=sem)
                # Enforce HOD department
                if branch: 
                    filters &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                else:
                    filters &= (Q(student__department_fk__name__iexact=dept_name) | Q(student__department__iexact=dept_name))
                
                if section: filters &= (Q(student__section_fk__name__iexact=section) | Q(student__section__iexact=section))
                
                if str(op) == '<': filters &= Q(attendance_percentage__lt=val)
                elif str(op) == '=': filters &= Q(attendance_percentage=val)
                else: filters &= Q(attendance_percentage__gt=val)
                results = StudentSemesterSummary.objects.filter(filters).select_related('student').order_by('-attendance_percentage')
            else:
                filters = Q()
                # Enforce HOD department
                if branch: 
                    filters &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                else:
                    filters &= (Q(department_fk__name__iexact=dept_name) | Q(department__iexact=dept_name))
                
                if section: filters &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                
                results = StudentProfile.objects.filter(filters)
                if str(op) == '<': results = results.filter(overall_attendance__lt=val)
                elif str(op) == '=': results = results.filter(overall_attendance=val)
                else: results = results.filter(overall_attendance__gt=val)
                results = results.order_by('-overall_attendance')

        elif intent == 'result_lookup':
            if roll_no:
                student = StudentProfile.objects.filter(roll_no__iexact=roll_no, department__iexact=dept_name).first() # Enforce HOD department
                if student:
                    if sem:
                        semester_obj = Semester.objects.filter(student=student, semester_no=sem).first()
                        if semester_obj:
                            subjects = SubjectMark.objects.filter(semester=semester_obj)
                            summary = StudentSemesterSummary.objects.filter(student=student, semester_no=sem).first()
                            results = {'semester': semester_obj, 'subjects': subjects, 'summary': summary, 'student': student}
                        else: results = None
                    else:
                        results = StudentSemesterSummary.objects.filter(student=student).order_by('semester_no')
                else: results = []
            else:
                # GPA Filtering
                try:
                    gpa_val = float(ai_data.get('gpa_value', 0)) if ai_data.get('gpa_value') else None
                except (ValueError, TypeError):
                    gpa_val = None
                gpa_op = ai_data.get('gpa_operator', '>')
                
                if sem:
                    f = Q(semester_no=sem)
                    # Enforce HOD department
                    if branch: f &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                    else: f &= (Q(student__department_fk__name__iexact=dept_name) | Q(student__department__iexact=dept_name))
                    
                    if section: f &= (Q(student__section_fk__name__iexact=section) | Q(student__section__iexact=section))
                    
                    results = StudentSemesterSummary.objects.filter(f).select_related('student')
                    if gpa_val:
                        if str(gpa_op) == '<': results = results.filter(sgpa__lt=gpa_val)
                        elif str(gpa_op) == '=': results = results.filter(sgpa=gpa_val)
                        else: results = results.filter(sgpa__gt=gpa_val)
                    results = results.order_by('-sgpa')
                else:
                    f = Q()
                    # Enforce HOD department
                    if branch: f &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                    else: f &= (Q(department_fk__name__iexact=dept_name) | Q(department__iexact=dept_name))
                    
                    if section: f &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                    
                    results = StudentProfile.objects.filter(f)
                    if gpa_val:
                        if str(gpa_op) == '<': results = results.filter(cumulative_gpa__lt=gpa_val)
                        elif str(gpa_op) == '=': results = results.filter(cumulative_gpa=gpa_val)
                        else: results = results.filter(cumulative_gpa__gt=gpa_val)
                    results = results.order_by('-cumulative_gpa')

        elif intent == 'skill_search':
            if skill:
                filters = Q(skills__icontains=skill)
                # Enforce HOD department
                if branch: 
                    filters &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                else:
                    filters &= (Q(student__department_fk__name__iexact=dept_name) | Q(student__department__iexact=dept_name))
                results = StudentSkill.objects.filter(filters).select_related('student')
            else: results = []

        elif intent == 'student_lookup':
            if roll_no:
                results = StudentProfile.objects.filter(roll_no__iexact=roll_no, department__iexact=dept_name) # Enforce HOD department
            else:
                filters = Q()
                # Enforce HOD department
                if branch: 
                    filters &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                else:
                    filters &= (Q(department_fk__name__iexact=dept_name) | Q(department__iexact=dept_name))
                
                if section: 
                    filters &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                if gender: 
                    filters &= Q(gender__iexact=gender)
                results = StudentProfile.objects.filter(filters)

        elif intent == 'failed_subject_lookup':
            subject_name = ai_data.get('subject')
            if subject_name:
                # Filter student profiles who have failed in this subject
                mark_filters = Q(subject_name__icontains=subject_name) & Q(grade__in=['F', 'FAIL', 'f', 'fail', 'AB'])
                
                # Enforce Branch
                if branch: 
                    mark_filters &= (Q(semester__student__department_fk__name__iexact=branch) | Q(semester__student__department__iexact=branch))
                else:
                    mark_filters &= (Q(semester__student__department_fk__name__iexact=dept_name) | Q(semester__student__department__iexact=dept_name))
                
                # Enforce Section
                if section:
                    mark_filters &= (Q(semester__student__section_fk__name__iexact=section) | Q(semester__student__section__iexact=section))

                student_ids = SubjectMark.objects.filter(mark_filters).values_list('semester__student_id', flat=True)
                results = StudentProfile.objects.filter(id__in=student_ids).distinct()
            else: results = []

        elif intent == 'backlog_query':
            op = ai_data.get('backlog_operator', '=')
            cnt = ai_data.get('backlog_count', 0)

            if sem:
                filters = Q(semester_no=sem)
                # Enforce HOD department
                if branch: filters &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                else: filters &= (Q(student__department_fk__name__iexact=dept_name) | Q(student__department__iexact=dept_name))
                if section: filters &= (Q(student__section_fk__name__iexact=section) | Q(student__section__iexact=section))
                
                if str(op) == '<': filters &= Q(backlog_count__lt=cnt)
                elif str(op) == '=': filters &= Q(backlog_count=cnt)
                else: filters &= Q(backlog_count__gt=cnt)
                results = StudentSemesterSummary.objects.filter(filters).select_related('student').order_by('-backlog_count')
            else:
                filters = Q()
                # Enforce HOD department
                if branch: filters &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                else: filters &= (Q(department_fk__name__iexact=dept_name) | Q(department__iexact=dept_name))
                if section: filters &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                
                results = StudentProfile.objects.filter(filters)
                if str(op) == '<': results = results.filter(cumulative_backlogs__lt=cnt)
                elif str(op) == '=': results = results.filter(cumulative_backlogs=cnt)
                else: results = results.filter(cumulative_backlogs__gt=cnt)
                results = results.order_by('-cumulative_backlogs')
            
            logger.info(f"Backlog Search Results Count: {results.count()}")
            if results.count() == 0:
                logger.info(f"DEBUG: op={op}, cnt={cnt}, filters={filters}")

    except Exception as e:
        logger.error(f"HOD AI Result Error: {e}")
        results = []

    is_detailed = False
    detailed_data = None
    
    if intent == 'result_lookup' and isinstance(results, dict):
        is_detailed = True
        detailed_data = results
        results = [] # Clear results to prevent accidental iteration

    return render(request, 'hod/nlp_search.html', {
        'query': query,
        'results': results,
        'detailed_result': detailed_data,
        'is_detailed_view': is_detailed,
        'intent': intent,
        'ai_data': json.dumps(ai_data, indent=2)
    })

@login_required
@role_required(['HOD'])
def hod_ai_export(request):
    """
    PHASE 3: CSV Download Route (Export Report).
    ❌ ZERO Gemini calls allowed.
    """
    from students.models import StudentSkill, StudentProfile, StudentSemesterSummary
    
    ai_data = request.session.get('ai_search_filters')
    if not ai_data:
        return redirect('hod_nlp_search')

    intent = ai_data.get('intent', 'unknown')
    
    # Re-fetch results for export (same logic as results view)
    results = []
    hod = get_object_or_404(HODProfile, user=request.user)
    dept_name = hod.department.strip()

    try:
        def get_val(data, keys):
            for k in keys:
                if data.get(k): return data[k]
            return None

        branch = get_val(ai_data, ['branch', 'department', 'branch/department'])
        section = ai_data.get('section')
        gender = ai_data.get('gender')
        roll_no = get_val(ai_data, ['hallticket', 'roll_no', 'id'])
        sem = get_val(ai_data, ['semester', 'sem'])
        skill = ai_data.get('skill')

        if intent == 'attendance_search':
            op = ai_data.get('attendance_operator', '>')
            val = ai_data.get('attendance_value', 0)
            if sem:
                filters = Q(semester_no=sem)
                # Enforce HOD department
                if branch: filters &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                else: filters &= (Q(student__department_fk__name__iexact=dept_name) | Q(student__department__iexact=dept_name))
                if section: filters &= (Q(student__section_fk__name__iexact=section) | Q(student__section__iexact=section))
                
                if str(op) == '<': filters &= Q(attendance_percentage__lt=val)
                elif str(op) == '=': filters &= Q(attendance_percentage=val)
                else: filters &= Q(attendance_percentage__gt=val)
                results = StudentSemesterSummary.objects.filter(filters).select_related('student')
            else:
                filters = Q()
                # Enforce HOD department
                if branch: filters &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                else: filters &= (Q(department_fk__name__iexact=dept_name) | Q(department__iexact=dept_name))
                if section: filters &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                
                results = StudentProfile.objects.filter(filters)
                if str(op) == '<': results = results.filter(overall_attendance__lt=val)
                elif str(op) == '=': results = results.filter(overall_attendance=val)
                else: results = results.filter(overall_attendance__gt=val)

        elif intent == 'skill_search':
            if skill:
                filters = Q(skills__icontains=skill)
                # Enforce HOD department
                if branch: filters &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                else: filters &= (Q(student__department_fk__name__iexact=dept_name) | Q(student__department__iexact=dept_name))
                results = StudentSkill.objects.filter(filters).select_related('student')
            else: results = []

        elif intent == 'result_lookup':
            # GPA Filtering in Export
            try:
                gpa_val = float(ai_data.get('gpa_value', 0)) if ai_data.get('gpa_value') else None
            except (ValueError, TypeError):
                gpa_val = None
            gpa_op = ai_data.get('gpa_operator', '>')
            
            if sem:
                f = Q(semester_no=sem)
                # Enforce HOD department
                if branch: f &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                else: f &= (Q(student__department_fk__name__iexact=dept_name) | Q(student__department__iexact=dept_name))
                
                if section: f &= (Q(student__section_fk__name__iexact=section) | Q(student__section__iexact=section))
                
                results = StudentSemesterSummary.objects.filter(f).select_related('student')
                if gpa_val:
                    if str(gpa_op) == '<': results = results.filter(sgpa__lt=gpa_val)
                    elif str(gpa_op) == '=': results = results.filter(sgpa=gpa_val)
                    else: results = results.filter(sgpa__gt=gpa_val)
            else:
                f = Q()
                # Enforce HOD department
                if branch: f &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                else: f &= (Q(department_fk__name__iexact=dept_name) | Q(department__iexact=dept_name))
                
                if section: f &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                
                results = StudentProfile.objects.filter(f)
                if gpa_val:
                    if str(gpa_op) == '<': results = results.filter(cumulative_gpa__lt=gpa_val)
                    elif str(gpa_op) == '=': results = results.filter(cumulative_gpa=gpa_val)
                    else: results = results.filter(cumulative_gpa__gt=gpa_val)

        elif intent == 'failed_subject_lookup':
            subject_name = ai_data.get('subject')
            if subject_name:
                mark_filters = Q(subject_name__icontains=subject_name) & Q(grade__in=['F', 'FAIL', 'f', 'fail', 'AB'])
                
                # Enforce Branch
                if branch: 
                    mark_filters &= (Q(semester__student__department_fk__name__iexact=branch) | Q(semester__student__department__iexact=branch))
                else:
                    mark_filters &= (Q(semester__student__department_fk__name__iexact=dept_name) | Q(semester__student__department__iexact=dept_name))
                
                # Enforce Section
                if section:
                    mark_filters &= (Q(semester__student__section_fk__name__iexact=section) | Q(semester__student__section__iexact=section))

                student_ids = SubjectMark.objects.filter(mark_filters).values_list('semester__student_id', flat=True)
                results = StudentProfile.objects.filter(id__in=student_ids).distinct()

        elif intent == 'student_lookup':
            if roll_no: results = StudentProfile.objects.filter(roll_no__iexact=roll_no, department__iexact=dept_name) # Enforce HOD department
            else:
                filters = Q()
                # Enforce HOD department
                if branch: filters &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                else: filters &= (Q(department_fk__name__iexact=dept_name) | Q(department__iexact=dept_name))
                if section: filters &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                results = StudentProfile.objects.filter(filters)
        
        elif intent == 'backlog_query':
            op = ai_data.get('backlog_operator', '>')
            cnt = ai_data.get('backlog_count', 0)
            if sem:
                filters = Q(semester_no=sem)
                if branch: filters &= (Q(student__department_fk__name__iexact=branch) | Q(student__department__iexact=branch))
                if section: filters &= (Q(student__section_fk__name__iexact=section) | Q(student__section__iexact=section))
                
                if str(op) == '<': filters &= Q(backlog_count__lt=cnt)
                elif str(op) == '=': filters &= Q(backlog_count=cnt)
                else: filters &= Q(backlog_count__gt=cnt)
                results = StudentSemesterSummary.objects.filter(filters).select_related('student')
            else:
                filters = Q()
                if branch: filters &= (Q(department_fk__name__iexact=branch) | Q(department__iexact=branch))
                if section: filters &= (Q(section_fk__name__iexact=section) | Q(section__iexact=section))
                
                results = StudentProfile.objects.filter(filters)
                if str(op) == '<': results = results.filter(cumulative_backlogs__lt=cnt)
                elif str(op) == '=': results = results.filter(cumulative_backlogs=cnt)
                else: results = results.filter(cumulative_backlogs__gt=cnt)
            
    except Exception as e:
        logger.error(f"HOD AI Export Error: {e}")
        return redirect('hod_ai_results')

    import csv
    from django.http import HttpResponse
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="ai_report_{intent}.csv"'
    writer = csv.writer(response)

    if intent == 'attendance_search':
        writer.writerow(['Roll No', 'Name', 'Semester', 'Attendance %'])
        for r in results:
            is_prof = hasattr(r, 'cumulative_gpa')
            roll = r.roll_no if is_prof else r.student.roll_no
            name = (r.user.first_name + " " + r.user.last_name) if is_prof else r.student.user.get_full_name()
            sem_val = "Overall" if is_prof else f"Sem {r.semester_no}"
            att = r.overall_attendance if is_prof else r.attendance_percentage
            writer.writerow([roll, name, sem_val, f"{att}%"])
    elif intent == 'skill_search':
        writer.writerow(['Roll No', 'Name', 'Department', 'Skills'])
        for r in results: writer.writerow([r.student.roll_no, r.student.user.get_full_name(), r.student.department, r.skills])
    elif intent == 'student_lookup':
        writer.writerow(['Roll No', 'Name', 'Dept', 'Section', 'Email'])
        for r in results: writer.writerow([r.roll_no, r.user.get_full_name(), r.department, r.section, r.user.email])
    elif intent == 'backlog_query':
        writer.writerow(['Roll No', 'Name', 'Semester', 'Backlogs'])
        for r in results:
            is_prof = hasattr(r, 'cumulative_gpa')
            roll = r.roll_no if is_prof else r.student.roll_no
            name = (r.user.first_name + " " + r.user.last_name) if is_prof else r.student.user.get_full_name()
            sem_val = "Overall" if is_prof else f"Sem {r.semester_no}"
            bl = r.cumulative_backlogs if is_prof else r.backlog_count
            writer.writerow([roll, name, sem_val, bl])
    elif intent == 'result_lookup':
        writer.writerow(['Roll No', 'Name', 'Semester', 'GPA'])
        for r in results:
            is_prof = hasattr(r, 'cumulative_gpa')
            roll = r.roll_no if is_prof else r.student.roll_no
            name = (r.user.first_name + " " + r.user.last_name) if is_prof else r.student.user.get_full_name()
            sem_val = "Overall" if is_prof else f"Sem {r.semester_no}"
            gpa = r.cumulative_gpa if is_prof else r.cgpa
            writer.writerow([roll, name, sem_val, gpa])
    elif intent == 'failed_subject_lookup':
        writer.writerow(['Roll No', 'Name', 'Status'])
        for r in results: writer.writerow([r.roll_no, r.user.get_full_name(), 'FAILED'])

    return response

@login_required
@role_required(['HOD'])
def send_whatsapp_results(request):
    """
    Broadcasts Semester Results to students' WhatsApp based on Year and Semester.
    """
    if request.method == "POST":
        year = request.POST.get('year')
        sem_no = request.POST.get('semester_no')
        
        hod = get_object_or_404(HODProfile, user=request.user)
        dept = hod.department.strip()
        
        # Mapping year to semesters for filtering
        year_sem_map = {
            "1st Year": [1, 2],
            "2nd Year": [3, 4],
            "3rd Year": [5, 6],
            "4th Year": [7, 8]
        }
        sem_range = year_sem_map.get(year, [])
        
        # Filter students by department and year (indirectly via semester)
        students = StudentProfile.objects.filter(department__iexact=dept)
        if sem_range:
            students = students.filter(semester__semester_no__in=sem_range).distinct()

        sent_count = 0
        for student in students:
            semester_obj = Semester.objects.filter(student=student, semester_no=sem_no).first()
            if not semester_obj:
                continue
                
            marks = SubjectMark.objects.filter(semester=semester_obj)
            if not marks.exists():
                continue
                
            # Construct message with styling
            msg = f"*Hello {student.user.first_name},* 👋\n\n"
            msg += f"*Your Results for Semester {sem_no}:*\n"
            msg += "--------------------\n"
            for m in marks:
                msg += f"📚 *{m.subject_name}*: {m.grade}\n"
            msg += "--------------------\n"
            msg += f"📊 *SGPA*: {semester_obj.cgpa}\n"
            msg += "✅ *Result: PASS*" if semester_obj.result.upper() == "PASS" else "❌ *Result: FAIL*"
            msg += "\n\n_Keep up the good work!_"
            
            # Send via WhatsApp service
            if student.mobile_no:
                if send_whatsapp_message(student.mobile_no, msg):
                    sent_count += 1
        
        messages.success(request, f"Successfully sent WhatsApp results to {sent_count} students.")
        return redirect('hod_dashboard')
    return redirect('hod_dashboard')

@login_required
@role_required(['HOD'])
def send_whatsapp_mid_marks(request):
    """
    Broadcasts Mid-term marks to students' WhatsApp.
    """
    if request.method == "POST":
        year = request.POST.get('year')
        sem_no = request.POST.get('semester_no')
        mid_no = request.POST.get('mid_no')
        
        hod = get_object_or_404(HODProfile, user=request.user)
        dept = hod.department.strip()
        
        year_sem_map = {
            "1st Year": [1, 2],
            "2nd Year": [3, 4],
            "3rd Year": [5, 6],
            "4th Year": [7, 8]
        }
        sem_range = year_sem_map.get(year, [])
        
        students = StudentProfile.objects.filter(department__iexact=dept)
        if sem_range:
            students = students.filter(semester__semester_no__in=sem_range).distinct()

        sent_count = 0
        for student in students:
            mid_marks = MidMark.objects.filter(student=student, semester=sem_no, mid_no=mid_no)
            if not mid_marks.exists():
                continue
                
            # Construct message with styling
            msg = f"*Hello {student.user.first_name},* 👋\n\n"
            msg += f"*Your Mid-{mid_no} Marks for Semester {sem_no}:*\n"
            msg += "--------------------\n"
            for m in mid_marks:
                subject_name = m.subject.name
                msg += f"📖 *{subject_name}*\n"
                msg += f"  - Marks: {m.gained_marks}/{m.actual_marks}\n"
                msg += f"  - Assignment: {m.assignment_marks}/{m.actual_assignment}\n"
                msg += f"  - Quiz: {m.online_quiz}/{m.actual_online}\n"
                msg += f"  - Internal: {m.overall_internal}/{m.actual_internal}\n\n"
            msg += "--------------------\n"
            msg += "_Keep working hard!_"
            
            if student.mobile_no:
                if send_whatsapp_message(student.mobile_no, msg):
                    sent_count += 1
                    
        messages.success(request, f"Successfully sent WhatsApp Mid-{mid_no} marks to {sent_count} students.")
        return redirect('hod_dashboard')
    return redirect('hod_dashboard')
