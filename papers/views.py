from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.http import FileResponse, Http404, JsonResponse
from django.urls import reverse
from departments.models import Course
from departments.views import record_recent_department
from subjects.models import Semester, Subject
from .forms import SubjectPaperSubmissionForm
from .models import QuestionPaper


def subject_detail(request, pk):
    subject = get_object_or_404(Subject, pk=pk)
    record_recent_department(request, subject.course.department_id)

    if request.method == 'POST':
        submission_form = SubjectPaperSubmissionForm(request.POST, request.FILES, subject=subject)
        if submission_form.is_valid():
            submission_form.save(subject)
            messages.success(request, "Paper submitted for review.")
            return redirect('papers:subject_detail', pk=subject.pk)
    else:
        submission_form = SubjectPaperSubmissionForm(subject=subject)

    papers = subject.papers.select_related('extraction_status').order_by('-academic_year')
    has_processed_paper = papers.filter(
        extraction_status__status='COMPLETED'
    ).count() >= 2
    return render(request, 'papers/subject_detail.html', {
        'subject': subject,
        'semester': subject.semester,
        'course': subject.course,
        'department': subject.course.department,
        'papers': papers,
        'has_processed_paper': has_processed_paper,
        'submission_form': submission_form,
    })


def ajax_programme_types(request):
    department_id = request.GET.get('department_id')
    if not department_id:
        return JsonResponse([], safe=False)
    present_types = set(
        Course.objects.filter(department_id=department_id).values_list('programme_type', flat=True)
    )
    items = [
        {'id': code, 'name': label}
        for code, label in Course.PROGRAMME_TYPE_CHOICES
        if code in present_types
    ]
    return JsonResponse(items, safe=False)


def ajax_programmes(request):
    department_id = request.GET.get('department_id')
    programme_type = request.GET.get('programme_type')
    if not department_id:
        return JsonResponse([], safe=False)
    qs = Course.objects.filter(department_id=department_id)
    if programme_type:
        qs = qs.filter(programme_type=programme_type)
    return JsonResponse(list(qs.order_by('name').values('id', 'name')), safe=False)


def ajax_semesters(request):
    course_id = request.GET.get('course_id')
    if not course_id:
        return JsonResponse([], safe=False)
    semesters = Semester.objects.filter(course_id=course_id).order_by('number', 'name')
    return JsonResponse(list(semesters.values('id', 'name')), safe=False)


def ajax_subjects(request):
    semester_id = request.GET.get('semester_id')
    if not semester_id:
        return JsonResponse([], safe=False)
    subjects = Subject.objects.filter(semester_id=semester_id).order_by('name')
    return JsonResponse(list(subjects.values('id', 'name')), safe=False)


def ajax_check_exists(request):
    course_id = (request.GET.get('course_id') or '').strip()
    subject_id = (request.GET.get('subject_id') or '').strip()
    academic_year = (request.GET.get('academic_year') or '').strip()
    if not (course_id.isdigit() and subject_id.isdigit() and academic_year):
        return JsonResponse({'exists': False})

    existing = QuestionPaper.objects.filter(
        course_id=int(course_id),
        subject_id=int(subject_id),
        academic_year__iexact=academic_year,
    ).first()
    if existing:
        return JsonResponse({
            'exists': True,
            'paper_id': existing.id,
            'view_url': reverse('papers:view_paper', args=[existing.id]),
        })
    return JsonResponse({'exists': False})

def view_paper(request, pk):
    paper = get_object_or_404(QuestionPaper, pk=pk)
    if not paper.pdf_file:
        raise Http404("PDF not found")
    
    response = FileResponse(paper.pdf_file.open('rb'), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{paper.subject.name}_{paper.academic_year}.pdf"'
    return response

def download_paper(request, pk):
    paper = get_object_or_404(QuestionPaper, pk=pk)
    if not paper.pdf_file:
        raise Http404("PDF not found")
        
    response = FileResponse(paper.pdf_file.open('rb'), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{paper.subject.name}_{paper.academic_year}.pdf"'
    return response
