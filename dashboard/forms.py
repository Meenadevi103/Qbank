from django import forms
from departments.models import Department, Course, Semester
from subjects.models import Subject
from papers.models import PaperSubmission, QuestionPaper

class DashboardBaseForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, (forms.Select, forms.SelectMultiple)):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'

class DepartmentForm(DashboardBaseForm):
    class Meta:
        model = Department
        fields = ['name']

class CourseForm(DashboardBaseForm):
    class Meta:
        model = Course
        fields = ['department', 'programme_type', 'name']
        labels = {
            'programme_type': 'Programme Type',
            'name': 'Programme',
        }


class _ProgrammeFilterMixin(DashboardBaseForm):
    """Adds Department and Programme Type filter dropdowns before Programme (course)."""
    department = forms.ModelChoiceField(
        queryset=Department.objects.order_by('name'),
        required=False,
        empty_label="Select Department",
    )
    programme_type = forms.ChoiceField(
        choices=[('', 'Select Programme Type'), *Course.PROGRAMME_TYPE_CHOICES],
        required=False,
        label='Programme Type',
    )

    def _init_programme_hierarchy(self):
        self.fields['course'].label = 'Programme'
        dept_id = self.data.get('department') if self.data else None
        ptype = self.data.get('programme_type') if self.data else None

        if not self.data and self.instance.pk and getattr(self.instance, 'course_id', None):
            dept_id = self.instance.course.department_id
            ptype = self.instance.course.programme_type
            self.fields['department'].initial = dept_id
            self.fields['programme_type'].initial = ptype

        qs = Course.objects.select_related('department').order_by('name')
        if dept_id:
            try:
                qs = qs.filter(department_id=int(dept_id))
            except (ValueError, TypeError):
                pass
        if ptype:
            qs = qs.filter(programme_type=ptype)
        self.fields['course'].queryset = qs


class SemesterForm(_ProgrammeFilterMixin):
    number_choice = forms.ChoiceField(label='Semester', required=False)
    custom_number = forms.IntegerField(
        label='Custom Semester Number',
        min_value=1,
        required=False,
        help_text='Enter a semester number if not listed in the dropdown.',
    )

    class Meta:
        model = Semester
        fields = ['department', 'programme_type', 'course']

    @staticmethod
    def _max_sem_for_type(ptype):
        if ptype == Course.PROGRAMME_TYPE_PG:
            return 6
        if ptype == Course.PROGRAMME_TYPE_UG:
            return 8
        if ptype == Course.PROGRAMME_TYPE_INTEGRATED:
            return 10
        return 8

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._init_programme_hierarchy()

        ptype = None
        if self.data:
            ptype = self.data.get('programme_type')
            if not ptype and self.data.get('course'):
                try:
                    c = Course.objects.get(pk=int(self.data.get('course')))
                    ptype = c.programme_type
                except (Course.DoesNotExist, ValueError, TypeError):
                    pass
        elif self.instance.pk and getattr(self.instance, 'course_id', None):
            ptype = self.instance.course.programme_type

        max_sem = self._max_sem_for_type(ptype)
        choices = [('', 'Select Semester')] + [(str(i), str(i)) for i in range(1, max_sem + 1)] + [
            ('__OTHER__', 'Other (Add Custom)...')
        ]
        self.fields['number_choice'].choices = choices

        if not self.data and self.instance.pk:
            if 1 <= self.instance.number <= max_sem:
                self.fields['number_choice'].initial = str(self.instance.number)
            else:
                self.fields['number_choice'].initial = '__OTHER__'
                self.fields['custom_number'].initial = self.instance.number

        # Reapply Bootstrap form-select / form-control classes on dynamically added fields
        self.fields['number_choice'].widget.attrs['class'] = 'form-select'
        self.fields['custom_number'].widget.attrs['class'] = 'form-control'

    def clean(self):
        cleaned = super().clean()
        course = cleaned.get('course')
        choice = cleaned.get('number_choice')
        custom = cleaned.get('custom_number')

        if choice == '__OTHER__':
            if custom is None:
                self.add_error('custom_number', 'Please enter a semester number.')
                return cleaned
            num = custom
        elif choice:
            try:
                num = int(choice)
            except (TypeError, ValueError):
                self.add_error('number_choice', 'Please select a valid semester number.')
                return cleaned
        else:
            self.add_error('number_choice', 'Please select a semester number.')
            return cleaned

        if num < 1:
            self.add_error('custom_number', 'Semester number must be at least 1.')
            return cleaned

        if course and Semester.objects.filter(course=course, number=num).exclude(pk=self.instance.pk).exists():
            self.add_error('number_choice', f'Semester {num} already exists for {course.name}.')

        cleaned['resolved_number'] = num
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        num = self.cleaned_data['resolved_number']
        instance.number = num
        instance.name = f'Semester {num}'
        if commit:
            instance.save()
        return instance


class SubjectForm(_ProgrammeFilterMixin):
    class Meta:
        model = Subject
        fields = ['department', 'programme_type', 'course', 'semester', 'name', 'code']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._init_programme_hierarchy()
        self.fields['semester'].queryset = Semester.objects.none()

        if 'course' in self.data:
            try:
                course_id = int(self.data.get('course'))
                self.fields['semester'].queryset = Semester.objects.filter(course_id=course_id).order_by('name')
            except (ValueError, TypeError):
                pass
        elif self.instance.pk and self.instance.course:
            self.fields['semester'].queryset = self.instance.course.semesters.order_by('name')


class QuestionPaperForm(_ProgrammeFilterMixin):
    class Meta:
        model = QuestionPaper
        fields = ['department', 'programme_type', 'course', 'semester', 'subject', 'academic_year', 'exam_type', 'pdf_file']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._init_programme_hierarchy()
        self.fields['semester'].queryset = Semester.objects.none()
        self.fields['subject'].queryset = Subject.objects.none()

        if 'course' in self.data:
            try:
                course_id = int(self.data.get('course'))
                self.fields['semester'].queryset = Semester.objects.filter(course_id=course_id).order_by('name')
            except (ValueError, TypeError):
                pass
        elif self.instance.pk and self.instance.course:
            self.fields['semester'].queryset = self.instance.course.semesters.order_by('name')

        if 'semester' in self.data:
            try:
                semester_id = int(self.data.get('semester'))
                self.fields['subject'].queryset = Subject.objects.filter(semester_id=semester_id).order_by('name')
            except (ValueError, TypeError):
                pass
        elif self.instance.pk and self.instance.semester:
            self.fields['subject'].queryset = self.instance.semester.subjects.order_by('name')


class PaperSubmissionEditForm(_ProgrammeFilterMixin):
    class Meta:
        model = PaperSubmission
        fields = [
            'department', 'programme_type', 'course', 'semester', 'subject',
            'requested_subject_name', 'academic_year', 'exam_type', 'submitter_email',
        ]
        labels = {
            'academic_year': 'Exam Year',
            'requested_subject_name': 'Missing Subject Name (if not listed)',
            'submitter_email': 'Submitter Email (optional)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._init_programme_hierarchy()
        self.fields['subject'].required = False
        self.fields['requested_subject_name'].required = False
        self.fields['submitter_email'].required = False
        self.fields['semester'].queryset = Semester.objects.none()
        self.fields['subject'].queryset = Subject.objects.none()

        if 'course' in self.data:
            try:
                course_id = int(self.data.get('course'))
                self.fields['semester'].queryset = Semester.objects.filter(course_id=course_id).order_by('name')
            except (ValueError, TypeError):
                pass
        elif self.instance.pk and self.instance.course:
            self.fields['semester'].queryset = self.instance.course.semesters.order_by('name')

        if 'semester' in self.data:
            try:
                semester_id = int(self.data.get('semester'))
                self.fields['subject'].queryset = Subject.objects.filter(semester_id=semester_id).order_by('name')
            except (ValueError, TypeError):
                pass
        elif self.instance.pk and self.instance.semester:
            self.fields['subject'].queryset = self.instance.semester.subjects.order_by('name')

    def clean(self):
        cleaned = super().clean()
        course = cleaned.get('course')
        semester = cleaned.get('semester')
        subject = cleaned.get('subject')
        req_name = (cleaned.get('requested_subject_name') or '').strip()

        if course and semester and semester.course_id != course.id:
            self.add_error('semester', "Selected semester does not belong to the selected programme.")
        if subject and semester and subject.semester_id != semester.id:
            self.add_error('subject', "Selected subject does not belong to the selected semester.")
        if not subject and not req_name:
            self.add_error('subject', "Select a subject or enter a Missing Subject Name.")
        if subject:
            cleaned['requested_subject_name'] = ''
        else:
            cleaned['requested_subject_name'] = req_name
        return cleaned
