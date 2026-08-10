from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Max, Q
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import JsonResponse
from accounts.decorators import role_required

from students.models import StudentProfile, StudentAcademicRisk, Subject
from students.utils import archive_student_attendance
from faculty.models import (
    FacultyProfile,
    CounsellingAssignment,
    CounsellingRemark,
    MentorshipRequest,
    FacultyTeachingSubject
)
from students.services.xai_messages import generate_risk_message
from alumni.models import AlumniProfile, AlumniFacultyChatMessage
from notifications.utils import send_push_notification, send_group_push_notification



# =========================
# FACULTY DASHBOARD
# =========================

@login_required
def faculty_dashboard(request):
    faculty = FacultyProfile.objects.filter(user=request.user).first()
    return render(request, "faculty/dashboard.html", {"faculty": faculty})


# =========================
# FACULTY STUDENTS
# =========================

@login_required
def faculty_students_list(request):
    faculty = FacultyProfile.objects.get(user=request.user)

    students = StudentProfile.objects.filter(
        department__iexact=faculty.department.strip()
    )

    return render(
        request,
        "faculty/students_list.html",
        {"faculty": faculty, "students": students}
    )


@login_required
def faculty_students_search(request):
    faculty = FacultyProfile.objects.get(user=request.user)
    q = request.GET.get("q", "").strip()
    year = request.GET.get("year", "").strip()

    students = StudentProfile.objects.filter(
        department__iexact=faculty.department.strip()
    )

    if year and year.isdigit():
        y = int(year)
        min_sem = (y - 1) * 2 + 1
        max_sem = y * 2
        students = students.annotate(
            latest_sem_no=Max('semester__semester_no')
        ).filter(
            latest_sem_no__gte=min_sem,
            latest_sem_no__lte=max_sem
        )

    if q:
        students = students.filter(
            Q(roll_no__icontains=q) |
            Q(user__first_name__icontains=q)
        )

    data = [
        {
            "id": s.id,
            "roll_no": s.roll_no,
            "name": s.user.first_name,
            "department": s.department,
            "section": s.section,
            "year": s.pursuing_year,
        }
        for s in students
    ]

    return JsonResponse({"students": data})



# =========================
# FACULTY STUDENT DETAIL
# =========================

@login_required
def faculty_student_detail(request, student_id):
    faculty = get_object_or_404(FacultyProfile, user=request.user)

    # Allow viewing if student is in the same department
    student = get_object_or_404(
        StudentProfile,
        id=student_id,
        department__iexact=faculty.department.strip()
    )

    # Check if this faculty is the assigned counsellor
    is_counselor = CounsellingAssignment.objects.filter(
        student=student,
        faculty=faculty
    ).exists()

    remarks = CounsellingRemark.objects.filter(
        student=student
    ).order_by("-date")

    if request.method == "POST":
        if is_counselor:
            text = request.POST.get("remark")
            if text:
                CounsellingRemark.objects.create(
                    faculty=faculty,
                    student=student,
                    remark=text
                )
        return redirect("faculty_student_detail", student_id=student.id)

    # 🔹 Fetch Risk Info
    risk = StudentAcademicRisk.objects.filter(student=student).first()
    risk_message = None
    if risk:
        risk_message = generate_risk_message(risk.risk_level, risk.explanation)

    return render(
        request,
        "faculty/student_detail.html",
        {
            "faculty": faculty,
            "student": student,
            "remarks": remarks,
            "risk": risk,
            "risk_message": risk_message,
            "is_counselor": is_counselor
        }
    )



# =========================
# COUNSELLING STUDENTS
# =========================

@login_required
def faculty_counselling_students(request):
    students = StudentProfile.objects.filter(
        counsellingassignment__faculty__user=request.user
    ).select_related('academic_risk').distinct()

    return render(
        request,
        "faculty/counselling_students.html",
        {"students": students}
    )


# =========================
# MENTORSHIP (FACULTY SIDE)
# =========================

@login_required
@role_required(["FACULTY"])
def faculty_mentorship_requests(request):
    faculty = FacultyProfile.objects.get(user=request.user)

    requests = MentorshipRequest.objects.filter(
        faculty=faculty,
        status="PENDING"
    )

    return render(
        request,
        "faculty/mentorship_requests.html",
        {"requests": requests}
    )


@login_required
@role_required(["FACULTY"])
def accept_mentorship(request, request_id):
    faculty = FacultyProfile.objects.get(user=request.user)

    req = get_object_or_404(
        MentorshipRequest,
        id=request_id,
        faculty=faculty
    )

    req.status = "ACCEPTED"
    req.save()

    return redirect("faculty_mentorship_requests")


@login_required
@role_required(["FACULTY"])
def reject_mentorship(request, request_id):
    faculty = FacultyProfile.objects.get(user=request.user)

    req = get_object_or_404(
        MentorshipRequest,
        id=request_id,
        faculty=faculty
    )

    req.status = "REJECTED"
    req.save()

    return redirect("faculty_mentorship_requests")
@login_required
@role_required(["FACULTY"])
def faculty_mentees(request):
    faculty = FacultyProfile.objects.get(user=request.user)

    mentees = MentorshipRequest.objects.filter(
        faculty=faculty,
        status="ACCEPTED"
    ).select_related("student", "student__user")

    return render(
        request,
        "faculty/mentees.html",
        {"mentees": mentees}
    )
from django.contrib.auth.models import User
from faculty.models import ChatMessage


@login_required
def mentorship_chat(request, mentorship_id):
    mentorship = get_object_or_404(
        MentorshipRequest,
        id=mentorship_id,
        status="ACCEPTED"
    )

    # Only student or faculty involved can chat
    if request.user not in [mentorship.student.user, mentorship.faculty.user]:
        return redirect("student_dashboard")

    messages_qs = ChatMessage.objects.filter(
        mentorship=mentorship
    ).order_by("timestamp")

    if request.method == "POST":
        text = request.POST.get("message")
        if text:
            ChatMessage.objects.create(
                mentorship=mentorship,
                sender=request.user,
                message=text
            )
        return redirect("mentorship_chat", mentorship_id=mentorship.id)

    return render(
        request,
        "chat/chat.html",
        {
            "mentorship": mentorship,
            "messages": messages_qs
        }
    )
import csv
from django.http import HttpResponse
from students.models import StudentProfile, StudentSkill
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required


import csv
import re
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from students.models import StudentSkill


import csv
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from students.models import StudentSkill


@login_required
@role_required(["FACULTY"])
def search_by_skill(request):
    students = []
    query = ""

    if request.GET.get("skill"):
        query = request.GET.get("skill").strip().lower()

        # Fetch all skills and filter EXACT match at Python level
        all_skills = StudentSkill.objects.select_related(
            "student", "student__user"
        )

        students = [
            s for s in all_skills
            if query in [skill.strip().lower() for skill in s.skills.split(",")]
        ]

    # CSV download
    if request.GET.get("download") == "1" and query:
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            'attachment; filename="students_by_skill.csv"'
        )

        writer = csv.writer(response)
        writer.writerow(["Roll No", "Name", "Department", "Skills"])

        for s in students:
            writer.writerow([
                s.student.roll_no,
                s.student.user.first_name,
                s.student.department,
                s.skills
            ])

        return response

    return render(
        request,
        "faculty/search_by_skill.html",
        {
            "students": students,
            "query": query
        }
    )
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from accounts.decorators import role_required
from students.models import StudentProfile, PeriodAttendance

@login_required
@role_required(["FACULTY"])
def mark_period_attendance(request):
    students = []
    department = section = ""
    period = None

    if request.method == "POST":
        department = request.POST.get("department")
        section = request.POST.get("section")
        period = int(request.POST.get("period"))

        students = StudentProfile.objects.filter(
            department__iexact=department,
            section__iexact=section
        )

        if "save_attendance" in request.POST:
            for s in students:
                status = request.POST.get(f"status_{s.id}")
                if status:
                    PeriodAttendance.objects.update_or_create(
                        student=s,
                        faculty=request.user.facultyprofile,
                        date=timezone.now().date(),
                        period=period,
                        defaults={"status": status}
                    )

            msg = f"Attendance for Period {period} saved successfully!"
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({"status": "success", "message": msg})
            
            messages.success(request, msg)
            # Fall through to render to keep same students/form state for non-AJAX

    return render(
        request,
        "faculty/mark_period_attendance.html",
        {
            "students": students,
            "department": department,
            "section": section,
            "period": period,
        }
    )

import csv
from students.models import StudentProfile, Subject, MidMark
from django.contrib import messages

@login_required
@role_required(["FACULTY"])
def upload_subject_marks(request):
    if request.method == "POST" and request.FILES.get("csv_file"):
        subject_name = request.POST.get("subject_name", "").strip()
        if not subject_name:
            messages.error(request, "Subject name is required.")
            return redirect("upload_subject_marks")

        file = request.FILES["csv_file"]
        decoded = file.read().decode("utf-8").splitlines()
        reader = csv.DictReader(decoded)

        # Clean headers (strip whitespace)
        reader.fieldnames = [field.strip() for field in reader.fieldnames] if reader.fieldnames else []

        # New Default Values
        DEFAULT_ACTUAL_MARKS = 15
        DEFAULT_ACTUAL_ASSIGNMENT = 5
        DEFAULT_ACTUAL_ONLINE = 10
        DEFAULT_ACTUAL_OVERALL = 30

        success_count = 0
        error_count = 0

        for row in reader:
            # Strip whitespace from all values in the row
            row = {k.strip(): v.strip() if v else v for k, v in row.items()}
            
            try:
                semester = int(row["Semester"])
                mid_no = int(row["Mid"])
                roll_no = row["RollNo"]

                student = StudentProfile.objects.filter(roll_no__iexact=roll_no).first()
                if not student:
                    error_count += 1
                    continue

                subject, _ = Subject.objects.get_or_create(
                    name=subject_name,
                    semester=semester
                )

                MidMark.objects.update_or_create(
                    student=student,
                    subject=subject,
                    semester=semester,
                    mid_no=mid_no,
                    defaults={
                        "actual_marks": DEFAULT_ACTUAL_MARKS,
                        "gained_marks": int(row["Marks"]),
                        "actual_assignment": DEFAULT_ACTUAL_ASSIGNMENT,
                        "assignment_marks": int(row["AssignmentMarks"]),
                        "actual_online": DEFAULT_ACTUAL_ONLINE,
                        "online_quiz": int(row["OnlineQuiz"]),
                        "actual_internal": DEFAULT_ACTUAL_OVERALL,
                        "overall_internal": int(row["OverallInternal"]),
                    }
                )

                success_count += 1

                # ✅ Attendance Refresh Trigger
                if mid_no == 2:
                    archive_student_attendance(student, target_semester_no=semester)

                # ✅ Year Upgradation Trigger
                if mid_no == 2 and semester % 2 == 0:
                    if semester >= student.current_semester_no:
                        student.current_semester_no = semester + 1
                        student.save(update_fields=['current_semester_no'])

            except (KeyError, ValueError, Exception) as e:
                error_count += 1
                continue

        if success_count > 0:
            messages.success(request, f"Successfully uploaded marks for {success_count} students.")
        if error_count > 0:
            messages.warning(request, f"Failed to process {error_count} rows. Please check Roll numbers and data format.")
            
        return redirect("upload_subject_marks")

    return render(request, "faculty/upload_subject_marks.html")


# =========================
# FACULTY - ALUMNI CONNECT
# =========================

@login_required
@role_required(["FACULTY"])
def faculty_alumni_list(request):
    query = request.GET.get("q", "").strip()
    alumni = AlumniProfile.objects.select_related("alumni_request")

    if query:
        alumni = alumni.filter(
            Q(alumni_request__full_name__icontains=query) |
            Q(alumni_request__roll_no__icontains=query) |
            Q(company__icontains=query)
        )

    return render(
        request,
        "faculty/alumni_list.html",
        {
            "alumni": alumni,
            "query": query
        }
    )


@login_required
@role_required(["FACULTY"])
def faculty_alumni_chat(request, alumni_id):
    faculty = FacultyProfile.objects.get(user=request.user)
    alumni = get_object_or_404(AlumniProfile, id=alumni_id)

    chat_messages = AlumniFacultyChatMessage.objects.filter(
        faculty=faculty,
        alumni=alumni
    )

    if request.method == "POST":
        text = request.POST.get("message")
        if text:
            AlumniFacultyChatMessage.objects.create(
                faculty=faculty,
                alumni=alumni,
                sender="FACULTY",
                message=text
            )
            
            # Send Push Notification to Alumnus
            send_push_notification(
                alumni.user,
                "New Message from Faculty",
                f"Faculty {faculty.user.username} sent you a message."
            )
            
        return redirect("faculty_alumni_chat", alumni_id=alumni.id)

    return render(
        request,
        "faculty/chat.html",
        {
            "chat_messages": chat_messages,
            "alumni": alumni,
            "is_alumni": False,  # Viewing as Faculty
            "sender_role": "FACULTY"
        }
    )


@login_required
@role_required(["FACULTY"])
def faculty_teaching_subjects(request):
    faculty = FacultyProfile.objects.get(user=request.user)
    
    # Get existing record or None
    teaching_subject, created = FacultyTeachingSubject.objects.get_or_create(faculty=faculty)

    if request.method == "POST":
        subjects_text = request.POST.get("subjects", "").strip()
        
        # Save exact text
        teaching_subject.subjects = subjects_text
        teaching_subject.save()
            
        return redirect("faculty_dashboard")

    return render(
        request,
        "faculty/add_teaching_subjects.html",
        {
            "subjects": teaching_subject.subjects
        }
    )

@login_required
@role_required(["FACULTY"])
def faculty_profile_update(request):
    faculty = FacultyProfile.objects.get(user=request.user)

    if request.method == "POST":
        faculty.user.first_name = request.POST.get("first_name")
        faculty.user.last_name = request.POST.get("last_name")
        faculty.user.email = request.POST.get("email")
        faculty.user.save()

        faculty.department = request.POST.get("department")
        faculty.save()

        return redirect("faculty_dashboard")

    return render(request, "faculty/update_profile.html", {"faculty": faculty})


from alumni.models import AlumniGroupMessage, AlumniRequest

@login_required
@role_required(["FACULTY"])
def faculty_alumni_group_chat(request):
    faculty = FacultyProfile.objects.get(user=request.user)
    
    # Get distinct graduation years for the dropdown
    batches = AlumniRequest.objects.filter(status="APPROVED").values_list('graduation_year', flat=True).distinct().order_by('-graduation_year')
    
    messages_sent = AlumniGroupMessage.objects.filter(sender_faculty=faculty).order_by('-timestamp')

    if request.method == "POST":
        batch = request.POST.get("batch_year")
        message_text = request.POST.get("message")
        
        if message_text:
            AlumniGroupMessage.objects.create(
                sender_faculty=faculty,
                batch_year=int(batch) if batch and batch != "ALL" else None,
                message=message_text
            )
            
            # Send Push Notification to targeted Alumni
            target_alumni_users = User.objects.filter(alumniprofile__isnull=False)
            if batch and batch != "ALL":
                target_alumni_users = target_alumni_users.filter(alumniprofile__alumni_request__graduation_year=int(batch))
            
            send_group_push_notification(
                target_alumni_users,
                "New Department Announcement",
                f"Faculty {faculty.user.username} posted a new group message."
            )
            
            messages.success(request, "Group message sent successfully.")
            return redirect("faculty_alumni_group_chat")

    return render(
        request, 
        "faculty/alumni_group_chat.html", 
        {
            "batches": batches,
            "messages_sent": messages_sent
        }
    )


@login_required
@role_required(["FACULTY"])
def faculty_all_students_mid_marks(request):
    from students.models import MidMark, StudentProfile
    
    # Get filter values
    dept = request.GET.get("department", "").strip()
    year = request.GET.get("year", "").strip()
    section = request.GET.get("section", "").strip()
    mid_no = request.GET.get("mid_no", "").strip()
    semester = request.GET.get("semester", "").strip()
    subject_filter = request.GET.get("subject", "").strip()

    # Base queryset
    marks_qs = MidMark.objects.all().select_related("student", "student__user", "subject").order_by("-student__roll_no", "mid_no")

    # Apply filters
    marks = marks_qs
    if dept:
        marks = marks.filter(student__department__iexact=dept)
    if section:
        marks = marks.filter(student__section__iexact=section)
    if mid_no:
        marks = marks.filter(mid_no=int(mid_no))
    if semester:
        marks = marks.filter(semester=int(semester))
    if subject_filter:
        marks = marks.filter(subject__name__iexact=subject_filter)
        
    if year:
        year_to_sem = {"1": [1, 2], "2": [3, 4], "3": [5, 6], "4": [7, 8]}
        sems = year_to_sem.get(year)
        if sems:
            marks = marks.filter(semester__in=sems)

    # 🔄 Transformation Logic
    grouped_data = {}
    subjects_set = set()

    for m in marks:
        s_roll = m.student.roll_no
        m_no = m.mid_no
        key = (s_roll, m_no)
        
        if key not in grouped_data:
            grouped_data[key] = {
                'roll_no': s_roll,
                'name': m.student.user.get_full_name() or m.student.user.username,
                'mid_no': m_no,
                'subject_results': {}
            }
        
        sub_name = m.subject.name.strip()
        subjects_set.add(sub_name)
        grouped_data[key]['subject_results'][sub_name] = {
            'gained': m.gained_marks,
            'assignment': m.assignment_marks,
            'quiz': m.online_quiz,
            'overall': m.overall_internal
        }

    # Prepare final sorted rows and subject list
    sorted_subjects = sorted(list(subjects_set))
    final_rows = []
    
    # Sort by (roll_no, mid_no)
    sorted_keys = sorted(grouped_data.keys())
    
    for key in sorted_keys:
        row_data = grouped_data[key]
        # Align results with sorted subjects list
        row_data['marks_list'] = [row_data['subject_results'].get(sname) for sname in sorted_subjects]
        final_rows.append(row_data)

    # Get unique values for filters
    departments = StudentProfile.objects.values_list("department", flat=True).distinct().order_by("department")
    sections = StudentProfile.objects.values_list("section", flat=True).distinct().order_by("section")
    all_subjects_list = MidMark.objects.values_list("subject__name", flat=True).distinct().order_by("subject__name")

    return render(request, "faculty/all_students_mid_marks.html", {
        "marks": final_rows,
        "subjects": sorted_subjects,
        "total_cols": len(sorted_subjects) * 4 + 3,
        "departments": departments,
        "sections": sections,
        "all_subjects": all_subjects_list,
        "semesters": range(1, 9),
        "selected_dept": dept,
        "selected_year": year,
        "selected_section": section,
        "selected_mid_no": mid_no,
        "selected_semester": semester,
        "selected_subject": subject_filter,
    })
