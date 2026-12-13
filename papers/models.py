import hashlib
import os
from django.conf import settings
from django.db import models
from departments.models import Course, Semester
from subjects.models import Subject


def compute_file_sha256(file_obj):
    """Compute SHA-256 hex digest for an uploaded or stored file without exhausting its stream."""
    if not file_obj:
        return ''
    hasher = hashlib.sha256()
    pos = None
    try:
        if hasattr(file_obj, 'tell'):
            pos = file_obj.tell()
        if hasattr(file_obj, 'seek'):
            file_obj.seek(0)
        if hasattr(file_obj, 'chunks'):
            for chunk in file_obj.chunks():
                hasher.update(chunk)
        else:
            while True:
                chunk = file_obj.read(65536)
                if not chunk:
                    break
                hasher.update(chunk)
    finally:
        if pos is not None and hasattr(file_obj, 'seek'):
            file_obj.seek(pos)
    return hasher.hexdigest()


def paper_upload_path(instance, filename):
    return f'papers/{instance.course.id}/{instance.semester.id}/{instance.subject.id}/{filename}'


def submission_upload_path(instance, filename):
    return f'submissions/{instance.course.id}/{instance.semester.id}/{filename}'


class QuestionPaper(models.Model):
    EXAM_TYPE_CHOICES = (
        ('Regular', 'Regular'),
        ('Supplementary', 'Supplementary'),
    )
    
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='papers')
    semester = models.ForeignKey(Semester, on_delete=models.CASCADE, related_name='papers')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='papers')
    
    academic_year = models.CharField(max_length=20) # e.g., "2023-2024"
    exam_type = models.CharField(max_length=50, choices=EXAM_TYPE_CHOICES, default='Regular')
    
    pdf_file = models.FileField(upload_to=paper_upload_path)
    file_hash = models.CharField(max_length=64, blank=True, db_index=True)
    upload_date = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-academic_year']
        
    def __str__(self):
        return f"{self.subject.name} - {self.academic_year} ({self.exam_type})"

    def ensure_file_hash(self, save=True):
        """Return stored SHA-256 hash, computing and persisting it if missing."""
        if self.file_hash:
            return self.file_hash
        if not self.pdf_file:
            return ''
        try:
            with self.pdf_file.open('rb') as f:
                digest = compute_file_sha256(f)
        except Exception:
            return ''
        if digest:
            self.file_hash = digest
            if save and self.pk:
                QuestionPaper.objects.filter(pk=self.pk).update(file_hash=digest)
        return digest

    def save(self, *args, **kwargs):
        if self.pdf_file and not self.file_hash:
            try:
                self.file_hash = compute_file_sha256(self.pdf_file)
            except Exception:
                pass
        super().save(*args, **kwargs)


class PaperSubmission(models.Model):
    STATUS_PENDING_REVIEW = 'PENDING_REVIEW'
    STATUS_ACCEPTED = 'ACCEPTED'
    STATUS_REJECTED = 'REJECTED'

    STATUS_CHOICES = (
        (STATUS_PENDING_REVIEW, 'Pending Review'),
        (STATUS_ACCEPTED, 'Accepted'),
        (STATUS_REJECTED, 'Rejected'),
    )

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='paper_submissions')
    semester = models.ForeignKey(Semester, on_delete=models.CASCADE, related_name='paper_submissions')
    subject = models.ForeignKey(
        Subject, on_delete=models.SET_NULL, null=True, blank=True, related_name='paper_submissions'
    )
    requested_subject_name = models.CharField(max_length=255, blank=True)

    academic_year = models.CharField(max_length=20)
    exam_type = models.CharField(max_length=50, choices=QuestionPaper.EXAM_TYPE_CHOICES, default='Regular')
    submitter_email = models.EmailField(blank=True)

    pdf_file = models.FileField(upload_to=submission_upload_path)
    file_hash = models.CharField(max_length=64, blank=True, db_index=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING_REVIEW, db_index=True)
    published_paper = models.ForeignKey(
        QuestionPaper, on_delete=models.SET_NULL, null=True, blank=True, related_name='source_submissions'
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_submissions'
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-submitted_at']

    def __str__(self):
        subj_label = self.subject.name if self.subject else (self.requested_subject_name or 'Unknown Subject')
        return f"{subj_label} - {self.academic_year} ({self.get_status_display()})"

    @property
    def display_subject_name(self):
        if self.subject:
            return self.subject.name
        return self.requested_subject_name or 'Missing Subject'

    def ensure_file_hash(self, save=True):
        if self.file_hash:
            return self.file_hash
        if not self.pdf_file:
            return ''
        try:
            with self.pdf_file.open('rb') as f:
                digest = compute_file_sha256(f)
        except Exception:
            return ''
        if digest:
            self.file_hash = digest
            if save and self.pk:
                PaperSubmission.objects.filter(pk=self.pk).update(file_hash=digest)
        return digest

    def find_duplicate_paper(self, target_subject=None):
        """
        Return an already-published QuestionPaper if the same PDF (by SHA-256 hash)
        is already published for the target subject and exam year, even if filename differs.
        """
        subj = target_subject or self.subject
        if not subj:
            return None
        sub_hash = self.ensure_file_hash()
        if not sub_hash:
            return None

        year_clean = (self.academic_year or '').strip()
        candidates = QuestionPaper.objects.filter(
            subject=subj,
            academic_year__iexact=year_clean,
        )
        for paper in candidates:
            if paper.ensure_file_hash() == sub_hash:
                return paper
        return None

    def save(self, *args, **kwargs):
        if self.pdf_file and not self.file_hash:
            try:
                self.file_hash = compute_file_sha256(self.pdf_file)
            except Exception:
                pass
        super().save(*args, **kwargs)
