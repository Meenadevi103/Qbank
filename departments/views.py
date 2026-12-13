from django.shortcuts import render, get_object_or_404
from .models import Department, Course


def record_recent_department(request, department_id):
    """Store up to 5 recently visited department IDs in the user's session."""
    recent = [int(x) for x in request.session.get('recent_departments', []) if str(x).isdigit()]
    if department_id in recent:
        recent.remove(department_id)
    recent.insert(0, department_id)
    request.session['recent_departments'] = recent[:5]


def department_list(request):
    q = request.GET.get('q', '').strip()
    departments = Department.objects.all().order_by('name')
    if q:
        departments = departments.filter(name__icontains=q)
    return render(request, 'departments/department_list.html', {
        'departments': departments,
        'q': q,
    })

def department_detail(request, pk):
    department = get_object_or_404(Department, pk=pk)
    record_recent_department(request, department.id)
    courses = department.courses.all().order_by('name')

    grouped = {}
    for c in courses:
        grouped.setdefault(c.programme_type, []).append(c)

    programme_groups = [
        {'code': code, 'label': label, 'courses': grouped[code]}
        for code, label in Course.PROGRAMME_TYPE_CHOICES
        if code in grouped
    ]

    return render(request, 'departments/department_detail.html', {
        'department': department,
        'courses': courses,
        'programme_groups': programme_groups,
    })

def course_detail(request, pk):
    course = get_object_or_404(Course, pk=pk)
    record_recent_department(request, course.department_id)
    semesters = course.semesters.all().order_by('number')
    return render(request, 'departments/course_detail.html', {
        'course': course,
        'semesters': semesters
    })
