import os
from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.urls import reverse
from django.http import FileResponse, Http404, JsonResponse
from django.utils import timezone

from departments.models import Department, Course, Semester
from subjects.models import Subject
from papers.models import PaperSubmission, QuestionPaper
from ai_analysis.models import ExtractionStatus

from .forms import DepartmentForm, CourseForm, SemesterForm, SubjectForm, QuestionPaperForm, PaperSubmissionEditForm

@staff_member_required(login_url='/admin-login/')
def home(request):
    from ai_analysis.models import ExtractedQuestion
    total_extracted = ExtractionStatus.objects.filter(status='COMPLETED').count()
    total_failed = ExtractionStatus.objects.filter(status='FAILED').count()
    total_queued = ExtractionStatus.objects.filter(status__in=['QUEUED', 'PENDING']).count()
    total_processing = ExtractionStatus.objects.filter(status__in=['EXTRACTING', 'PARSING', 'CLASSIFYING', 'ANALYZING', 'PROCESSING']).count()
    total_questions = ExtractedQuestion.objects.count()
    
    context = {
        'total_departments': Department.objects.count(),
        'total_semesters': Semester.objects.count(),
        'total_subjects': Subject.objects.count(),
        'total_papers': QuestionPaper.objects.count(),
        'total_extracted': total_extracted,
        'total_failed': total_failed,
        'total_queued': total_queued,
        'total_processing': total_processing,
        'total_questions': total_questions,
        'recent_papers': QuestionPaper.objects.select_related(
            'subject', 'extraction_status', 'subject__ai_analysis'
        ).order_by('-upload_date')[:5],
    }
    return render(request, 'dashboard/home.html', context)

from django.core.paginator import Paginator
from django.db.models import Q

# --- DEPARTMENTS ---

@staff_member_required(login_url='/admin-login/')
def departments(request):
    q = request.GET.get('q', '')
    deps = Department.objects.all().order_by('name')
    if q:
        deps = deps.filter(name__icontains=q)
        
    paginator = Paginator(deps, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {'departments': page_obj, 'q': q, 'page_obj': page_obj}
    return render(request, 'dashboard/departments.html', context)

@staff_member_required(login_url='/admin-login/')
def department_create(request):
    if request.method == 'POST':
        form = DepartmentForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Department created successfully.")
            return redirect('dashboard:departments')
    else:
        form = DepartmentForm()
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Add', 'entity_name': 'Department', 'cancel_url': reverse('dashboard:departments')
    })

@staff_member_required(login_url='/admin-login/')
def department_update(request, pk):
    department = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        form = DepartmentForm(request.POST, instance=department)
        if form.is_valid():
            form.save()
            messages.success(request, "Department updated successfully.")
            return redirect('dashboard:departments')
    else:
        form = DepartmentForm(instance=department)
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Edit', 'entity_name': 'Department', 'cancel_url': reverse('dashboard:departments')
    })

@staff_member_required(login_url='/admin-login/')
def department_delete(request, pk):
    department = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        department.delete()
        messages.success(request, "Department deleted successfully.")
    return redirect('dashboard:departments')

# --- COURSES ---

@staff_member_required(login_url='/admin-login/')
def courses(request):
    q = request.GET.get('q', '').strip()
    dept_id = request.GET.get('department', '').strip()
    ptype = request.GET.get('programme_type', '').strip()

    departments_list = Department.objects.order_by('name')
    ptype_qs = Course.objects.all()
    if dept_id.isdigit():
        ptype_qs = ptype_qs.filter(department_id=int(dept_id))
    present_types = set(ptype_qs.values_list('programme_type', flat=True))
    programme_types_list = [(c, l) for c, l in Course.PROGRAMME_TYPE_CHOICES if c in present_types]
    if ptype and ptype not in present_types:
        ptype = ''

    course_list = Course.objects.all().select_related('department').order_by('department__name', 'name')
    if dept_id.isdigit():
        course_list = course_list.filter(department_id=int(dept_id))
    if ptype:
        course_list = course_list.filter(programme_type=ptype)
    if q:
        course_list = course_list.filter(Q(name__icontains=q) | Q(department__name__icontains=q))
        
    paginator = Paginator(course_list, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'courses': page_obj,
        'q': q,
        'page_obj': page_obj,
        'departments_list': departments_list,
        'programme_types_list': programme_types_list,
        'selected_department': dept_id,
        'selected_programme_type': ptype,
    }
    return render(request, 'dashboard/courses.html', context)

@staff_member_required(login_url='/admin-login/')
def course_create(request):
    if request.method == 'POST':
        form = CourseForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Programme created successfully.")
            return redirect('dashboard:courses')
    else:
        form = CourseForm()
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Add', 'entity_name': 'Programme', 'cancel_url': reverse('dashboard:courses')
    })

@staff_member_required(login_url='/admin-login/')
def course_update(request, pk):
    course = get_object_or_404(Course, pk=pk)
    if request.method == 'POST':
        form = CourseForm(request.POST, instance=course)
        if form.is_valid():
            form.save()
            messages.success(request, "Programme updated successfully.")
            return redirect('dashboard:courses')
    else:
        form = CourseForm(instance=course)
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Edit', 'entity_name': 'Programme', 'cancel_url': reverse('dashboard:courses')
    })

@staff_member_required(login_url='/admin-login/')
def course_delete(request, pk):
    course = get_object_or_404(Course, pk=pk)
    if request.method == 'POST':
        course.delete()
        messages.success(request, "Programme deleted successfully.")
    return redirect('dashboard:courses')

# --- SEMESTERS ---

@staff_member_required(login_url='/admin-login/')
def semesters(request):
    q = request.GET.get('q', '').strip()
    dept_id = request.GET.get('department', '').strip()
    course_id = request.GET.get('course', '').strip()

    departments_list = Department.objects.order_by('name')
    courses_qs = Course.objects.order_by('name')
    if dept_id.isdigit():
        courses_qs = courses_qs.filter(department_id=int(dept_id))
    if course_id.isdigit() and not courses_qs.filter(id=int(course_id)).exists():
        course_id = ''

    sem_list = Semester.objects.all().select_related('course', 'course__department').order_by('course__name', 'number')
    if dept_id.isdigit():
        sem_list = sem_list.filter(course__department_id=int(dept_id))
    if course_id.isdigit():
        sem_list = sem_list.filter(course_id=int(course_id))
    if q:
        sem_list = sem_list.filter(Q(name__icontains=q) | Q(course__name__icontains=q) | Q(course__department__name__icontains=q))
        
    paginator = Paginator(sem_list, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'semesters': page_obj,
        'q': q,
        'page_obj': page_obj,
        'departments_list': departments_list,
        'courses_list': courses_qs,
        'selected_department': dept_id,
        'selected_course': course_id,
    }
    return render(request, 'dashboard/semesters.html', context)

@staff_member_required(login_url='/admin-login/')
def semester_create(request):
    if request.method == 'POST':
        form = SemesterForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Semester created successfully.")
            return redirect('dashboard:semesters')
    else:
        form = SemesterForm()
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Add', 'entity_name': 'Semester', 'cancel_url': reverse('dashboard:semesters')
    })

@staff_member_required(login_url='/admin-login/')
def semester_update(request, pk):
    semester = get_object_or_404(Semester, pk=pk)
    if request.method == 'POST':
        form = SemesterForm(request.POST, instance=semester)
        if form.is_valid():
            form.save()
            messages.success(request, "Semester updated successfully.")
            return redirect('dashboard:semesters')
    else:
        form = SemesterForm(instance=semester)
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Edit', 'entity_name': 'Semester', 'cancel_url': reverse('dashboard:semesters')
    })

@staff_member_required(login_url='/admin-login/')
def semester_delete(request, pk):
    semester = get_object_or_404(Semester, pk=pk)
    if request.method == 'POST':
        semester.delete()
        messages.success(request, "Semester deleted successfully.")
    return redirect('dashboard:semesters')


# --- SUBJECTS ---

@staff_member_required(login_url='/admin-login/')
def subjects(request):
    q = request.GET.get('q', '').strip()
    dept_id = request.GET.get('department', '').strip()
    course_id = request.GET.get('course', '').strip()
    semester_id = request.GET.get('semester', '').strip()

    departments_list = Department.objects.order_by('name')
    courses_qs = Course.objects.order_by('name')
    if dept_id.isdigit():
        courses_qs = courses_qs.filter(department_id=int(dept_id))
    if course_id.isdigit() and not courses_qs.filter(id=int(course_id)).exists():
        course_id = ''

    semesters_qs = Semester.objects.filter(course_id=int(course_id)).order_by('number', 'name') if course_id.isdigit() else Semester.objects.filter(course__in=courses_qs).order_by('course__name', 'number')
    if semester_id.isdigit() and not semesters_qs.filter(id=int(semester_id)).exists():
        semester_id = ''

    sub_list = Subject.objects.all().select_related('course', 'course__department', 'semester').order_by('name')
    if dept_id.isdigit():
        sub_list = sub_list.filter(course__department_id=int(dept_id))
    if course_id.isdigit():
        sub_list = sub_list.filter(course_id=int(course_id))
    if semester_id.isdigit():
        sub_list = sub_list.filter(semester_id=int(semester_id))
    if q:
        sub_list = sub_list.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(course__name__icontains=q))
        
    paginator = Paginator(sub_list, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'subjects': page_obj,
        'q': q,
        'page_obj': page_obj,
        'departments_list': departments_list,
        'courses_list': courses_qs,
        'semesters_list': semesters_qs,
        'selected_department': dept_id,
        'selected_course': course_id,
        'selected_semester': semester_id,
    }
    return render(request, 'dashboard/subjects.html', context)

@staff_member_required(login_url='/admin-login/')
def subject_create(request):
    if request.method == 'POST':
        form = SubjectForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Subject created successfully.")
            return redirect('dashboard:subjects')
    else:
        form = SubjectForm()
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Add', 'entity_name': 'Subject', 'cancel_url': reverse('dashboard:subjects')
    })

@staff_member_required(login_url='/admin-login/')
def subject_update(request, pk):
    subject = get_object_or_404(Subject, pk=pk)
    if request.method == 'POST':
        form = SubjectForm(request.POST, instance=subject)
        if form.is_valid():
            form.save()
            messages.success(request, "Subject updated successfully.")
            return redirect('dashboard:subjects')
    else:
        form = SubjectForm(instance=subject)
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Edit', 'entity_name': 'Subject', 'cancel_url': reverse('dashboard:subjects')
    })

@staff_member_required(login_url='/admin-login/')
def subject_delete(request, pk):
    subject = get_object_or_404(Subject, pk=pk)
    if request.method == 'POST':
        subject.delete()
        messages.success(request, "Subject deleted successfully.")
    return redirect('dashboard:subjects')

# --- PAPERS ---

@staff_member_required(login_url='/admin-login/')
def papers(request):
    q = request.GET.get('q', '').strip()
    dept_id = request.GET.get('department', '').strip()
    ptype = request.GET.get('programme_type', '').strip()
    course_id = request.GET.get('course', '').strip()
    semester_id = request.GET.get('semester', '').strip()
    year = request.GET.get('year', '').strip()
    status_filter = request.GET.get('status', '').strip()

    # Clear downstream selections if parent selection makes them invalid
    departments_list = Department.objects.order_by('name')
    ptype_qs = Course.objects.all()
    if dept_id.isdigit():
        ptype_qs = ptype_qs.filter(department_id=int(dept_id))
    present_types = set(ptype_qs.values_list('programme_type', flat=True))
    programme_types_list = [(c, l) for c, l in Course.PROGRAMME_TYPE_CHOICES if c in present_types]
    if ptype and ptype not in present_types:
        ptype = ''

    courses_qs = Course.objects.order_by('name')
    if dept_id.isdigit():
        courses_qs = courses_qs.filter(department_id=int(dept_id))
    if ptype:
        courses_qs = courses_qs.filter(programme_type=ptype)
    if course_id.isdigit() and not courses_qs.filter(id=int(course_id)).exists():
        course_id = ''

    semesters_qs = Semester.objects.filter(course_id=int(course_id)).order_by('name') if course_id.isdigit() else Semester.objects.filter(course__in=courses_qs).order_by('name')
    if semester_id.isdigit() and not semesters_qs.filter(id=int(semester_id)).exists():
        semester_id = ''

    paper_list = QuestionPaper.objects.all().select_related(
        'subject', 'course', 'course__department', 'semester', 'extraction_status', 'subject__ai_analysis'
    ).order_by('-upload_date')
    if dept_id.isdigit():
        paper_list = paper_list.filter(course__department_id=int(dept_id))
    if ptype:
        paper_list = paper_list.filter(course__programme_type=ptype)
    if course_id.isdigit():
        paper_list = paper_list.filter(course_id=int(course_id))
    if semester_id.isdigit():
        paper_list = paper_list.filter(semester_id=int(semester_id))
    if year:
        paper_list = paper_list.filter(academic_year__iexact=year)
    if status_filter:
        statuses = [s.strip().upper() for s in status_filter.split(',') if s.strip()]
        if statuses:
            paper_list = paper_list.filter(extraction_status__status__in=statuses)
    if q:
        paper_list = paper_list.filter(
            Q(subject__name__icontains=q)
            | Q(course__name__icontains=q)
            | Q(course__department__name__icontains=q)
            | Q(semester__name__icontains=q)
            | Q(academic_year__icontains=q)
        )
        
    paginator = Paginator(paper_list, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    years_list = QuestionPaper.objects.values_list('academic_year', flat=True).distinct().order_by('-academic_year')
    
    context = {
        'papers': page_obj,
        'q': q,
        'page_obj': page_obj,
        'departments_list': departments_list,
        'programme_types_list': programme_types_list,
        'courses_list': courses_qs,
        'semesters_list': semesters_qs,
        'years_list': years_list,
        'selected_department': dept_id,
        'selected_programme_type': ptype,
        'selected_course': course_id,
        'selected_semester': semester_id,
        'selected_year': year,
        'selected_status': status_filter,
    }
    return render(request, 'dashboard/papers.html', context)


@staff_member_required(login_url='/admin-login/')
def extracted_questions(request):
    from ai_analysis.models import ExtractedQuestion

    q = request.GET.get('q', '').strip()
    questions_qs = ExtractedQuestion.objects.select_related(
        'question_paper',
        'question_paper__subject',
        'question_paper__course',
        'topic',
    ).order_by('-question_paper__upload_date', 'id')

    if q:
        questions_qs = questions_qs.filter(
            Q(question_text__icontains=q)
            | Q(question_paper__subject__name__icontains=q)
            | Q(topic__name__icontains=q)
            | Q(question_paper__academic_year__icontains=q)
        )

    paginator = Paginator(questions_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'dashboard/questions.html', {
        'questions': page_obj,
        'page_obj': page_obj,
        'q': q,
        'total_count': questions_qs.count(),
    })

@staff_member_required(login_url='/admin-login/')
def paper_create(request):
    if request.method == 'POST':
        form = QuestionPaperForm(request.POST, request.FILES)
        if form.is_valid():
            paper = form.save()
            messages.success(request, "Question Paper uploaded successfully. Ready for AI Analysis.")
            return redirect('dashboard:papers')
    else:
        form = QuestionPaperForm()
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Upload', 'entity_name': 'Question Paper', 'cancel_url': reverse('dashboard:papers')
    })

@staff_member_required(login_url='/admin-login/')
def paper_update(request, pk):
    paper = get_object_or_404(QuestionPaper, pk=pk)
    if request.method == 'POST':
        form = QuestionPaperForm(request.POST, request.FILES, instance=paper)
        if form.is_valid():
            form.save()
            messages.success(request, "Question Paper updated successfully.")
            return redirect('dashboard:papers')
    else:
        form = QuestionPaperForm(instance=paper)
    
    return render(request, 'dashboard/form.html', {
        'form': form, 'action': 'Edit', 'entity_name': 'Question Paper', 'cancel_url': reverse('dashboard:papers')
    })

@staff_member_required(login_url='/admin-login/')
def start_ai_analysis(request, pk):
    paper = get_object_or_404(QuestionPaper, pk=pk)
    if request.method == 'POST':
        try:
            from django_q.tasks import async_task
            from ai_analysis.tasks import run_extraction_task
            
            status, _ = ExtractionStatus.objects.get_or_create(question_paper=paper)
            status.status = 'QUEUED'
            status.error_message = ''
            status.save()
            
            async_task(run_extraction_task, paper.id)
            messages.success(request, f"AI Analysis started for {paper.subject.name} ({paper.academic_year}).")
        except Exception as e:
            messages.warning(request, f"Failed to start AI Analysis: {e}")
    return redirect('dashboard:papers')

@staff_member_required(login_url='/admin-login/')
def paper_delete(request, pk):
    paper = get_object_or_404(QuestionPaper, pk=pk)
    if request.method == 'POST':
        paper.delete()
        messages.success(request, "Question Paper deleted successfully.")
    return redirect('dashboard:papers')


@staff_member_required(login_url='/admin-login/')
def settings(request):
    return render(request, 'dashboard/settings.html')

@staff_member_required(login_url='/admin-login/')
def get_programme_types(request):
    department_id = request.GET.get('department_id')
    qs = Course.objects.all()
    if department_id:
        qs = qs.filter(department_id=department_id)
    present = set(qs.values_list('programme_type', flat=True))
    items = [{'id': code, 'name': label} for code, label in Course.PROGRAMME_TYPE_CHOICES if code in present]
    return JsonResponse(items, safe=False)

@staff_member_required(login_url='/admin-login/')
def get_courses(request):
    department_id = request.GET.get('department_id')
    programme_type = request.GET.get('programme_type')
    courses = Course.objects.all()
    if department_id:
        courses = courses.filter(department_id=department_id)
    if programme_type:
        courses = courses.filter(programme_type=programme_type)
    return JsonResponse(list(courses.order_by('name').values('id', 'name', 'programme_type')), safe=False)

@staff_member_required(login_url='/admin-login/')
def get_semesters(request):
    course_id = request.GET.get('course_id')
    semesters = Semester.objects.filter(course_id=course_id).order_by('name')
    return JsonResponse(list(semesters.values('id', 'name')), safe=False)

@staff_member_required(login_url='/admin-login/')
def get_subjects(request):
    semester_id = request.GET.get('semester_id')
    subjects = Subject.objects.filter(semester_id=semester_id).order_by('name')
    return JsonResponse(list(subjects.values('id', 'name')), safe=False)

@staff_member_required(login_url='/admin-login/')
def paper_correction(request, pk):
    from ai_analysis.models import ExtractedQuestion, QuestionPaperPage
    from subjects.models import SyllabusTopic
    from ai_analysis.topic_matcher import validate_new_topic_name, assign_topics_to_questions

    paper = get_object_or_404(QuestionPaper, pk=pk)
    questions = ExtractedQuestion.objects.filter(question_paper=paper).order_by('page_number', 'id')
    topics = SyllabusTopic.objects.filter(subject=paper.subject).exclude(name='').exclude(name__isnull=True).order_by('name')
    pages = QuestionPaperPage.objects.filter(question_paper=paper).order_by('page_number')

    if request.method == 'POST':
        action = request.POST.get('action', 'save')

        if action == 'reassign_topics':
            # Re-run topic assignment for this paper using the semantic matcher
            # Preserves manually reviewed questions unless force_reassign is requested
            force = request.POST.get('force_reassign') == '1'
            try:
                all_qs = list(ExtractedQuestion.objects.filter(question_paper=paper))
                counts = assign_topics_to_questions(
                    paper, all_qs, skip_manually_reviewed=(not force)
                )
                msg = (
                    f"Topic reassignment complete: "
                    f"{counts['auto_approved']} auto-approved, "
                    f"{counts['needs_review']} needs review, "
                    f"{counts['unclassified']} unclassified."
                )
                if counts.get('skipped', 0) > 0:
                    msg += f" ({counts['skipped']} manually verified questions preserved)."
                messages.success(request, msg)
            except Exception as e:
                messages.error(request, f"Topic reassignment failed: {e}")
            return redirect('dashboard:paper_correction', pk=pk)

        # Normal save corrections
        new_topics_count = 0
        for q in questions:
            q_id = str(q.id)
            topic_val = request.POST.get(f'topic_{q_id}', '').strip()
            new_topic_val = request.POST.get(f'new_topic_{q_id}', '').strip()

            # 1. Handle "+ Other / Add New Topic"
            if topic_val == '__NEW__' or (new_topic_val and topic_val == '__NEW__'):
                is_valid, clean_or_err, matched_topic = validate_new_topic_name(
                    new_topic_val, subject=paper.subject
                )
                if is_valid:
                    if matched_topic:
                        q.topic = matched_topic
                        q.reason = f"Assigned to existing syllabus topic '{matched_topic.name}'."
                    else:
                        created_topic = SyllabusTopic.objects.create(
                            subject=paper.subject,
                            name=clean_or_err,
                            description="Topic added by reviewer during paper review."
                        )
                        q.topic = created_topic
                        q.reason = f"Manually added new syllabus topic '{created_topic.name}'."
                        new_topics_count += 1
                    q.confidence = 1.0
                    q.needs_review = False
                    q.is_manually_reviewed = True
                else:
                    messages.warning(request, f"Q{q.question_number}: {clean_or_err}")
            # 2. Handle selection of existing syllabus topic
            elif topic_val:
                try:
                    chosen_topic = SyllabusTopic.objects.get(id=int(topic_val), subject=paper.subject)
                    q.topic = chosen_topic
                    q.confidence = 1.0
                    q.needs_review = False
                    q.is_manually_reviewed = True
                    q.reason = f"Manually verified: {chosen_topic.name}."
                except (ValueError, SyllabusTopic.DoesNotExist):
                    pass
            # 3. Handle explicit Unclassified
            else:
                q.topic = None
                q.confidence = 0.0
                q.needs_review = True
                q.is_manually_reviewed = True
                q.reason = "Manually marked as unclassified (no syllabus topic matches)."

            # Update question text and marks if edited
            if f'text_{q_id}' in request.POST:
                q.question_text = request.POST.get(f'text_{q_id}')

            if f'marks_{q_id}' in request.POST:
                m_val = request.POST.get(f'marks_{q_id}', '').strip()
                q.marks = m_val if m_val else None

            q.save()

        status = paper.extraction_status
        status.status = 'COMPLETED'
        status.save()

        save_msg = "Corrections saved and paper marked as COMPLETED."
        if new_topics_count > 0:
            save_msg += f" Added {new_topics_count} new topic(s) to '{paper.subject.name}' syllabus."
        messages.success(request, save_msg)
        return redirect('dashboard:papers')

    # Compute mutually exclusive status counts
    total_qs = questions.count()
    auto_approved = questions.filter(topic__isnull=False, needs_review=False).count()
    needs_review = questions.filter(topic__isnull=False, needs_review=True).count()
    unclassified = questions.filter(topic__isnull=True).count()
    has_syllabus_topics = topics.exists()

    return render(request, 'dashboard/paper_correction.html', {
        'paper': paper,
        'questions': questions,
        'topics': topics,
        'pages': pages,
        'total_questions': total_qs,
        'auto_approved_count': auto_approved,
        'needs_review_count': needs_review,
        'unclassified_count': unclassified,
        'has_syllabus_topics': has_syllabus_topics,
    })


# --- STUDENT PAPER SUBMISSIONS ---

@staff_member_required(login_url='/admin-login/')
def paper_submissions(request):
    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', 'ALL').strip()
    dept_id = request.GET.get('department', '').strip()
    ptype = request.GET.get('programme_type', '').strip()
    course_id = request.GET.get('course', '').strip()
    semester_id = request.GET.get('semester', '').strip()
    year = request.GET.get('year', '').strip()

    departments_list = Department.objects.order_by('name')
    ptype_qs = Course.objects.all()
    if dept_id.isdigit():
        ptype_qs = ptype_qs.filter(department_id=int(dept_id))
    present_types = set(ptype_qs.values_list('programme_type', flat=True))
    programme_types_list = [(c, l) for c, l in Course.PROGRAMME_TYPE_CHOICES if c in present_types]
    if ptype and ptype not in present_types:
        ptype = ''

    courses_qs = Course.objects.order_by('name')
    if dept_id.isdigit():
        courses_qs = courses_qs.filter(department_id=int(dept_id))
    if ptype:
        courses_qs = courses_qs.filter(programme_type=ptype)
    if course_id.isdigit() and not courses_qs.filter(id=int(course_id)).exists():
        course_id = ''

    semesters_qs = Semester.objects.filter(course_id=int(course_id)).order_by('name') if course_id.isdigit() else Semester.objects.filter(course__in=courses_qs).order_by('name')
    if semester_id.isdigit() and not semesters_qs.filter(id=int(semester_id)).exists():
        semester_id = ''

    qs = PaperSubmission.objects.select_related(
        'course', 'course__department', 'semester', 'subject', 'published_paper', 'reviewed_by'
    ).order_by('-submitted_at')

    if status_filter in (
        PaperSubmission.STATUS_PENDING_REVIEW,
        PaperSubmission.STATUS_ACCEPTED,
        PaperSubmission.STATUS_REJECTED,
    ):
        qs = qs.filter(status=status_filter)

    if dept_id.isdigit():
        qs = qs.filter(course__department_id=int(dept_id))
    if ptype:
        qs = qs.filter(course__programme_type=ptype)
    if course_id.isdigit():
        qs = qs.filter(course_id=int(course_id))
    if semester_id.isdigit():
        qs = qs.filter(semester_id=int(semester_id))
    if year:
        qs = qs.filter(academic_year__iexact=year)

    if q:
        qs = qs.filter(
            Q(course__name__icontains=q)
            | Q(course__department__name__icontains=q)
            | Q(semester__name__icontains=q)
            | Q(subject__name__icontains=q)
            | Q(requested_subject_name__icontains=q)
            | Q(academic_year__icontains=q)
            | Q(submitter_email__icontains=q)
        )

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    # Preload subjects per semester for missing-subject linking
    semester_ids = {sub.semester_id for sub in page_obj if sub.subject_id is None}
    subjects_by_semester = {}
    if semester_ids:
        for subj in Subject.objects.filter(semester_id__in=semester_ids).order_by('name'):
            subjects_by_semester.setdefault(subj.semester_id, []).append(subj)

    for sub in page_obj:
        if sub.status == PaperSubmission.STATUS_ACCEPTED and sub.published_paper:
            sub.duplicate_paper = None
        else:
            sub.duplicate_paper = sub.find_duplicate_paper()
        sub.semester_subjects = subjects_by_semester.get(sub.semester_id, [])

    pending_count = PaperSubmission.objects.filter(
        status=PaperSubmission.STATUS_PENDING_REVIEW
    ).count()

    years_list = PaperSubmission.objects.values_list('academic_year', flat=True).distinct().order_by('-academic_year')

    return render(request, 'dashboard/paper_submissions.html', {
        'submissions': page_obj,
        'page_obj': page_obj,
        'q': q,
        'status_filter': status_filter,
        'pending_count': pending_count,
        'departments_list': departments_list,
        'programme_types_list': programme_types_list,
        'courses_list': courses_qs,
        'semesters_list': semesters_qs,
        'years_list': years_list,
        'selected_department': dept_id,
        'selected_programme_type': ptype,
        'selected_course': course_id,
        'selected_semester': semester_id,
        'selected_year': year,
    })


@staff_member_required(login_url='/admin-login/')
def submission_edit(request, pk):
    submission = get_object_or_404(PaperSubmission, pk=pk)
    if request.method == 'POST':
        form = PaperSubmissionEditForm(request.POST, instance=submission)
        if form.is_valid():
            form.save()
            messages.success(request, f"Submission #{submission.id} updated successfully.")
            return redirect('dashboard:paper_submissions')
    else:
        form = PaperSubmissionEditForm(instance=submission)

    return render(request, 'dashboard/form.html', {
        'form': form,
        'action': 'Edit',
        'entity_name': 'Paper Submission',
        'cancel_url': reverse('dashboard:paper_submissions'),
    })


@staff_member_required(login_url='/admin-login/')
def admin_search_suggestions(request):
    q = request.GET.get('q', '').strip()
    scope = request.GET.get('scope', 'papers').strip()
    if len(q) < 1:
        return JsonResponse([], safe=False)

    seen = set()
    suggestions = []

    def add_item(label, category):
        key = label.lower()
        if key not in seen and len(suggestions) < 8:
            seen.add(key)
            suggestions.append({'label': label, 'category': category})

    for subj in Subject.objects.filter(name__icontains=q).order_by('name')[:5]:
        add_item(subj.name, 'Subject')
    for course in Course.objects.filter(name__icontains=q).order_by('name')[:3]:
        add_item(course.name, 'Programme')

    if scope == 'submissions':
        for name in PaperSubmission.objects.filter(requested_subject_name__icontains=q).values_list('requested_subject_name', flat=True).distinct()[:3]:
            if name:
                add_item(name, 'Missing Subject')
        for yr in PaperSubmission.objects.filter(academic_year__icontains=q).values_list('academic_year', flat=True).distinct()[:3]:
            add_item(yr, 'Year')
    else:
        for yr in QuestionPaper.objects.filter(academic_year__icontains=q).values_list('academic_year', flat=True).distinct()[:3]:
            add_item(yr, 'Year')

    return JsonResponse(suggestions, safe=False)


@staff_member_required(login_url='/admin-login/')
def submission_view_pdf(request, pk):
    submission = get_object_or_404(PaperSubmission, pk=pk)
    if not submission.pdf_file:
        raise Http404("PDF not found")
    filename = os.path.basename(submission.pdf_file.name) or f"submission_{submission.id}.pdf"
    response = FileResponse(submission.pdf_file.open('rb'), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


@staff_member_required(login_url='/admin-login/')
def submission_accept(request, pk):
    if request.method != 'POST':
        return redirect('dashboard:paper_submissions')

    with transaction.atomic():
        submission = get_object_or_404(PaperSubmission.objects.select_for_update(), pk=pk)

        if submission.status != PaperSubmission.STATUS_PENDING_REVIEW:
            messages.warning(request, f"Submission #{submission.id} has already been reviewed ({submission.get_status_display()}).")
            return redirect('dashboard:paper_submissions')

        target_subject = submission.subject
        if target_subject is None:
            subject_action = request.POST.get('subject_action', 'create')
            if subject_action == 'link':
                existing_id = request.POST.get('existing_subject_id')
                if not existing_id:
                    messages.error(request, "Please select an existing subject to link before accepting.")
                    return redirect('dashboard:paper_submissions')
                target_subject = get_object_or_404(Subject, pk=existing_id, semester=submission.semester)
            else:
                new_name = (request.POST.get('new_subject_name') or submission.requested_subject_name or '').strip()
                if not new_name:
                    messages.error(request, "Please enter a subject name before accepting.")
                    return redirect('dashboard:paper_submissions')
                existing = Subject.objects.filter(
                    course=submission.course,
                    semester=submission.semester,
                    name__iexact=new_name,
                ).first()
                target_subject = existing or Subject.objects.create(
                    course=submission.course,
                    semester=submission.semester,
                    name=new_name,
                )

        # Recheck duplicate on approval (file hash + subject + exam year)
        duplicate = submission.find_duplicate_paper(target_subject=target_subject)
        if duplicate:
            messages.error(
                request,
                f"Duplicate blocked: The exact same PDF is already published for {target_subject.name} "
                f"({submission.academic_year}) as Paper #{duplicate.id}."
            )
            return redirect('dashboard:paper_submissions')

        # Copy PDF content into QuestionPaper so post_save signal triggers extraction & analysis once
        sub_hash = submission.ensure_file_hash()
        filename = os.path.basename(submission.pdf_file.name) or f"paper_{submission.id}.pdf"
        with submission.pdf_file.open('rb') as f:
            pdf_bytes = f.read()

        paper = QuestionPaper(
            course=submission.course,
            semester=submission.semester,
            subject=target_subject,
            academic_year=submission.academic_year,
            exam_type=submission.exam_type,
            file_hash=sub_hash,
        )
        paper.pdf_file.save(filename, ContentFile(pdf_bytes), save=False)
        paper.save()

        submission.subject = target_subject
        submission.status = PaperSubmission.STATUS_ACCEPTED
        submission.published_paper = paper
        submission.reviewed_by = request.user
        submission.reviewed_at = timezone.now()
        submission.save()

    messages.success(
        request,
        f"Submission #{submission.id} accepted and published as Paper #{paper.id}. Extraction and AI analysis started."
    )
    return redirect('dashboard:paper_submissions')


@staff_member_required(login_url='/admin-login/')
def submission_reject(request, pk):
    if request.method != 'POST':
        return redirect('dashboard:paper_submissions')

    submission = get_object_or_404(PaperSubmission, pk=pk)
    if submission.status != PaperSubmission.STATUS_PENDING_REVIEW:
        messages.warning(request, f"Submission #{submission.id} has already been reviewed.")
        return redirect('dashboard:paper_submissions')

    submission.status = PaperSubmission.STATUS_REJECTED
    submission.reviewed_by = request.user
    submission.reviewed_at = timezone.now()
    submission.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])

    messages.info(request, f"Submission #{submission.id} rejected and kept unpublished.")
    return redirect('dashboard:paper_submissions')
