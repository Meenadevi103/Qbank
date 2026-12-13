import os
import re
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from departments.models import Course, Department
from papers.forms import HomePaperSubmissionForm
from papers.models import QuestionPaper
from subjects.models import Semester, Subject
from django.db.models import Q


def score_prefix_match(query, *fields):
    """
    Return match rank (0=exact, 1=starts full string, 2=starts later word)
    or None if query only matches in the middle of a word or not at all.
    """
    q = (query or '').strip().lower()
    if not q:
        return None

    best = None
    for raw in fields:
        if not raw:
            continue
        val = str(raw).strip().lower()
        if not val:
            continue
        if val == q:
            return 0
        if val.startswith(q):
            best = 1 if best is None else min(best, 1)
            continue
        words = re.findall(r'[a-z0-9]+', val)
        if words and words[0].startswith(q):
            best = 1 if best is None else min(best, 1)
        elif any(w.startswith(q) for w in words[1:]):
            best = 2 if best is None else min(best, 2)
    return best


def home(request):
    departments = Department.objects.all().order_by('name')
    courses = Course.objects.select_related('department').order_by('department__name', 'name')

    recent_ids = [int(x) for x in request.session.get('recent_departments', []) if str(x).isdigit()]
    dept_map = Department.objects.in_bulk(recent_ids)
    browse_departments = [dept_map[did] for did in recent_ids if did in dept_map][:5]
    if len(browse_departments) < 5:
        existing_ids = [d.id for d in browse_departments]
        extra = Department.objects.exclude(id__in=existing_ids).order_by('-updated_at', '-id')[:5 - len(browse_departments)]
        browse_departments.extend(extra)

    if request.method == 'POST':
        submission_form = HomePaperSubmissionForm(request.POST, request.FILES)
        if submission_form.is_valid():
            submission_form.save()
            messages.success(request, "Paper submitted for review.")
            return redirect('core:home')
    else:
        submission_form = HomePaperSubmissionForm()

    return render(request, 'home.html', {
        'departments': departments,
        'browse_departments': browse_departments,
        'courses': courses,
        'programme_types': Course.PROGRAMME_TYPE_CHOICES,
        'submission_form': submission_form,
    })

def search(request):
    query = request.GET.get('q', '').strip()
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

    semesters_qs = Semester.objects.filter(course_id=int(course_id)).order_by('number', 'name') if course_id.isdigit() else Semester.objects.filter(course__in=courses_qs).order_by('course__name', 'number')
    if semester_id.isdigit() and not semesters_qs.filter(id=int(semester_id)).exists():
        semester_id = ''

    years_list = QuestionPaper.objects.values_list('academic_year', flat=True).distinct().order_by('-academic_year')

    results_qs = QuestionPaper.objects.select_related(
        'subject', 'semester', 'course', 'course__department'
    ).order_by('-academic_year', 'subject__name')

    if dept_id.isdigit():
        results_qs = results_qs.filter(course__department_id=int(dept_id))
    if ptype:
        results_qs = results_qs.filter(course__programme_type=ptype)
    if course_id.isdigit():
        results_qs = results_qs.filter(course_id=int(course_id))
    if semester_id.isdigit():
        results_qs = results_qs.filter(semester_id=int(semester_id))
    if year:
        results_qs = results_qs.filter(academic_year__iexact=year)

    matching_items = []
    if query:
        scored_papers = []
        for paper in results_qs:
            fname = os.path.basename(paper.pdf_file.name) if paper.pdf_file else ''
            rank = score_prefix_match(
                query,
                paper.subject.name,
                paper.subject.code,
                paper.course.name,
                paper.semester.name,
                paper.academic_year,
                paper.exam_type,
                paper.course.department.name,
                fname,
            )
            if rank is not None:
                scored_papers.append((rank, paper))
        scored_papers.sort(key=lambda pair: (pair[0], pair[1].subject.name.lower()))
        results = [p for _, p in scored_papers]

        # Also find matching Programmes, Semesters, and Subjects in the same filtered scope
        if not year:
            item_candidates = []
            subj_qs = Subject.objects.select_related('course', 'semester', 'course__department')
            if dept_id.isdigit():
                subj_qs = subj_qs.filter(course__department_id=int(dept_id))
            if ptype:
                subj_qs = subj_qs.filter(course__programme_type=ptype)
            if course_id.isdigit():
                subj_qs = subj_qs.filter(course_id=int(course_id))
            if semester_id.isdigit():
                subj_qs = subj_qs.filter(semester_id=int(semester_id))
            for subj in subj_qs:
                rank = score_prefix_match(query, subj.name, subj.code)
                if rank is not None:
                    code_part = f" ({subj.code})" if subj.code else ""
                    item_candidates.append((
                        rank, 0, subj.name.lower(),
                        {
                            'title': f"{subj.name}{code_part}",
                            'subtitle': f"{subj.course.name} · {subj.semester.name}",
                            'category': 'Subject',
                            'url': reverse('papers:subject_detail', args=[subj.id]),
                        }
                    ))

            prog_qs = courses_qs.select_related('department')
            for prog in prog_qs:
                rank = score_prefix_match(query, prog.name)
                if rank is not None:
                    item_candidates.append((
                        rank, 1, prog.name.lower(),
                        {
                            'title': prog.name,
                            'subtitle': prog.department.name,
                            'category': 'Programme',
                            'url': reverse('departments:course_detail', args=[prog.id]),
                        }
                    ))

            sem_qs = semesters_qs.select_related('course')
            for sem in sem_qs:
                rank = score_prefix_match(query, sem.name)
                if rank is not None:
                    item_candidates.append((
                        rank, 2, sem.name.lower(),
                        {
                            'title': sem.name,
                            'subtitle': sem.course.name,
                            'category': 'Semester',
                            'url': reverse('subjects:semester_detail', args=[sem.id]),
                        }
                    ))

            item_candidates.sort(key=lambda row: (row[0], row[1], row[2]))
            matching_items = [row[3] for row in item_candidates]
    else:
        results = list(results_qs)

    has_filters = bool(query or dept_id.isdigit() or ptype or course_id.isdigit() or semester_id.isdigit() or year)
    has_any_papers = QuestionPaper.objects.exists()

    return render(request, 'search_results.html', {
        'results': results,
        'matching_items': matching_items,
        'query': query,
        'has_filters': has_filters,
        'has_any_papers': has_any_papers,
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


def search_suggestions(request):
    query = request.GET.get('q', '').strip()
    dept_id = request.GET.get('department', '').strip()
    scope = request.GET.get('scope', 'all').strip()
    try:
        limit = min(max(int(request.GET.get('limit', 4)), 1), 10)
    except (TypeError, ValueError):
        limit = 4

    if not query:
        return JsonResponse([], safe=False)

    candidates = []

    if scope == 'departments':
        dept_base = reverse('departments:department_list')
        for dept in Department.objects.all().order_by('name'):
            rank = score_prefix_match(query, dept.name)
            if rank is not None:
                candidates.append((
                    rank, 0, dept.name.lower(),
                    {
                        'label': dept.name,
                        'value': dept.name,
                        'category': 'Department',
                        'url': f"{dept_base}?q={dept.name}",
                    }
                ))
        candidates.sort(key=lambda row: (row[0], row[1], row[2]))
        return JsonResponse([row[3] for row in candidates[:limit]], safe=False)

    # 1. Subjects
    subj_qs = Subject.objects.select_related('course', 'semester')
    if dept_id.isdigit():
        subj_qs = subj_qs.filter(course__department_id=int(dept_id))
    for subj in subj_qs:
        rank = score_prefix_match(query, subj.name, subj.code)
        if rank is not None:
            code_part = f" ({subj.code})" if subj.code else ""
            label = f"{subj.name}{code_part} · {subj.course.name} · {subj.semester.name}"
            candidates.append((
                rank, 0, subj.name.lower(),
                {
                    'label': label,
                    'value': subj.name,
                    'category': 'Subject',
                    'url': reverse('papers:subject_detail', args=[subj.id]),
                }
            ))

    # 2. Programmes
    course_qs = Course.objects.select_related('department')
    if dept_id.isdigit():
        course_qs = course_qs.filter(department_id=int(dept_id))
    for course in course_qs:
        rank = score_prefix_match(query, course.name)
        if rank is not None:
            candidates.append((
                rank, 1, course.name.lower(),
                {
                    'label': f"{course.name} · {course.department.name}",
                    'value': course.name,
                    'category': 'Programme',
                    'url': reverse('departments:course_detail', args=[course.id]),
                }
            ))

    # 3. Semesters
    sem_qs = Semester.objects.select_related('course')
    if dept_id.isdigit():
        sem_qs = sem_qs.filter(course__department_id=int(dept_id))
    for sem in sem_qs:
        rank = score_prefix_match(query, sem.name)
        if rank is not None:
            candidates.append((
                rank, 2, sem.name.lower(),
                {
                    'label': f"{sem.name} · {sem.course.name}",
                    'value': sem.name,
                    'category': 'Semester',
                    'url': reverse('subjects:semester_detail', args=[sem.id]),
                }
            ))

    # 4. Question Papers
    paper_qs = QuestionPaper.objects.select_related('subject', 'course', 'semester')
    if dept_id.isdigit():
        paper_qs = paper_qs.filter(course__department_id=int(dept_id))
    for paper in paper_qs:
        fname = os.path.basename(paper.pdf_file.name) if paper.pdf_file else ''
        rank = score_prefix_match(query, paper.subject.name, paper.subject.code, paper.academic_year, fname)
        if rank is not None:
            candidates.append((
                rank, 3, paper.subject.name.lower(),
                {
                    'label': f"{paper.subject.name} ({paper.academic_year}) · {paper.course.name} · {paper.semester.name}",
                    'value': paper.subject.name,
                    'category': 'Question Paper',
                    'url': reverse('papers:subject_detail', args=[paper.subject_id]),
                }
            ))

    candidates.sort(key=lambda row: (row[0], row[1], row[2]))

    seen = set()
    suggestions = []
    for _, _, _, item in candidates:
        key = f"{item['category']}:{item['label'].lower()}"
        if key not in seen:
            seen.add(key)
            suggestions.append(item)
            if len(suggestions) >= limit:
                break

    return JsonResponse(suggestions, safe=False)

