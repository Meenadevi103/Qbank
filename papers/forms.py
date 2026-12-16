from django import forms
from departments.models import Course, Department, Semester
from subjects.models import Subject
from .models import PaperSubmission, QuestionPaper


def validate_pdf_upload(pdf_file):
    """Validate that an uploaded file is a non-empty PDF document."""
    if not pdf_file:
        raise forms.ValidationError("Please select a PDF file to upload.")

    name = (getattr(pdf_file, 'name', '') or '').lower()
    if not name.endswith('.pdf'):
        raise forms.ValidationError("Only PDF files (.pdf) are allowed.")

    if getattr(pdf_file, 'size', 0) <= 0:
        raise forms.ValidationError("The uploaded PDF file is empty.")

    pos = None
    try:
        if hasattr(pdf_file, 'tell'):
            pos = pdf_file.tell()
        if hasattr(pdf_file, 'seek'):
            pdf_file.seek(0)
        header = pdf_file.read(5)
        if header != b'%PDF-':
            raise forms.ValidationError("Invalid PDF file. Please upload a valid PDF document.")
    finally:
        if pos is not None and hasattr(pdf_file, 'seek'):
            pdf_file.seek(pos)

    return pdf_file


class HomePaperSubmissionForm(forms.Form):
    department = forms.ModelChoiceField(
        queryset=Department.objects.order_by('name'),
        required=False,
        empty_label="Select Department",
    )
    programme_type = forms.ChoiceField(
        choices=[('', 'Select Programme Type'), *Course.PROGRAMME_TYPE_CHOICES],
        required=False,
    )
    course = forms.ModelChoiceField(
        queryset=Course.objects.select_related('department').order_by('department__name', 'name'),
        label="Programme",
        empty_label="Select Programme",
    )
    semester = forms.ModelChoiceField(
        queryset=Semester.objects.all().order_by('name'),
        empty_label="Select Semester",
    )
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.all().order_by('name'),
        required=False,
        empty_label="Select Subject",
    )
    subject_not_listed = forms.BooleanField(required=False)
    requested_subject_name = forms.CharField(max_length=255, required=False)
    academic_year = forms.CharField(max_length=20)
    submitter_email = forms.EmailField(required=False)
    pdf_file = forms.FileField()

    def clean_academic_year(self):
        year = (self.cleaned_data.get('academic_year') or '').strip()
        if not year:
            raise forms.ValidationError("Exam Year is required.")
        return year

    def clean_pdf_file(self):
        return validate_pdf_upload(self.cleaned_data.get('pdf_file'))

    def clean(self):
        cleaned = super().clean()
        department = cleaned.get('department')
        programme_type = cleaned.get('programme_type')
        course = cleaned.get('course')
        semester = cleaned.get('semester')
        subject = cleaned.get('subject')
        not_listed = cleaned.get('subject_not_listed')
        req_name = (cleaned.get('requested_subject_name') or '').strip()

        if department and course and course.department_id != department.id:
            self.add_error('course', "Selected programme does not belong to the selected department.")

        if programme_type and course and course.programme_type != programme_type:
            self.add_error('course', "Selected programme does not match the selected programme type.")

        if course and semester and semester.course_id != course.id:
            self.add_error('semester', "Selected semester does not belong to the selected programme.")

        if not_listed:
            if not req_name:
                self.add_error('requested_subject_name', "Please enter the subject name.")
            cleaned['subject'] = None
            cleaned['requested_subject_name'] = req_name
        else:
            if not subject:
                self.add_error('subject', "Please select a subject or check 'My subject isn't listed'.")
            elif semester and subject.semester_id != semester.id:
                self.add_error('subject', "Selected subject does not belong to the selected semester.")
            cleaned['requested_subject_name'] = ''

        year = cleaned.get('academic_year')
        if not not_listed and course and subject and year:
            if QuestionPaper.objects.filter(course=course, subject=subject, academic_year__iexact=year).exists():
                raise forms.ValidationError(
                    "Already exists: A question paper for this programme, subject, and exam year is already published."
                )

        return cleaned

    def save(self):
        data = self.cleaned_data
        return PaperSubmission.objects.create(
            course=data['course'],
            semester=data['semester'],
            subject=data.get('subject'),
            requested_subject_name=data.get('requested_subject_name', ''),
            academic_year=data['academic_year'],
            submitter_email=data.get('submitter_email', '') or '',
            pdf_file=data['pdf_file'],
            status=PaperSubmission.STATUS_PENDING_REVIEW,
        )


class SubjectPaperSubmissionForm(forms.Form):
    academic_year = forms.CharField(max_length=20)
    submitter_email = forms.EmailField(required=False)
    pdf_file = forms.FileField()

    def __init__(self, *args, subject=None, **kwargs):
        self.target_subject = subject
        super().__init__(*args, **kwargs)

    def clean_academic_year(self):
        year = (self.cleaned_data.get('academic_year') or '').strip()
        if not year:
            raise forms.ValidationError("Exam Year is required.")
        return year

    def clean_pdf_file(self):
        return validate_pdf_upload(self.cleaned_data.get('pdf_file'))

    def clean(self):
        cleaned = super().clean()
        year = cleaned.get('academic_year')
        if self.target_subject and year:
            if QuestionPaper.objects.filter(
                course=self.target_subject.course,
                subject=self.target_subject,
                academic_year__iexact=year,
            ).exists():
                raise forms.ValidationError(
                    "Already exists: A question paper for this programme, subject, and exam year is already published."
                )
        return cleaned

    def save(self, subject):
        data = self.cleaned_data
        return PaperSubmission.objects.create(
            course=subject.course,
            semester=subject.semester,
            subject=subject,
            requested_subject_name='',
            academic_year=data['academic_year'],
            submitter_email=data.get('submitter_email', '') or '',
            pdf_file=data['pdf_file'],
            status=PaperSubmission.STATUS_PENDING_REVIEW,
        )

