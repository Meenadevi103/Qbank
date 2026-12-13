from django.db import models
from papers.models import QuestionPaper
from subjects.models import Subject

class ExtractionStatus(models.Model):
    STATUS_CHOICES = (
        ('PENDING', 'Pending'),
        ('QUEUED', 'Queued'),
        ('PROCESSING', 'Processing'),
        ('EXTRACTING', 'Extracting'),
        ('PARSING', 'Parsing'),
        ('CLASSIFYING', 'Classifying'),
        ('ANALYZING', 'Analyzing'),
        ('NEEDS_REVIEW', 'Needs Review'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
    )
    METHOD_CHOICES = (
        ('NATIVE', 'Native Text (PyMuPDF)'),
        ('OCR', 'OCR (Tesseract / PaddleOCR fallback)'),
        ('MIXED', 'Mixed (Native + OCR)'),
        ('UNKNOWN', 'Unknown'),
    )
    
    question_paper = models.OneToOneField(QuestionPaper, on_delete=models.CASCADE, related_name='extraction_status')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    extraction_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='UNKNOWN')
    pages_processed = models.IntegerField(default=0)
    total_pages = models.IntegerField(default=0)
    questions_extracted = models.IntegerField(default=0)
    character_count = models.IntegerField(default=0)
    error_message = models.TextField(blank=True, null=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    processing_completed_at = models.DateTimeField(null=True, blank=True)
    processing_duration = models.FloatField(null=True, blank=True, help_text="Duration in seconds")
    retry_count = models.IntegerField(default=0)
    failed_pages = models.JSONField(default=list, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.question_paper} - {self.get_status_display()}"


class QuestionPaperPage(models.Model):
    question_paper = models.ForeignKey(QuestionPaper, on_delete=models.CASCADE, related_name='pages')
    page_number = models.IntegerField()
    page_image = models.ImageField(upload_to='paper_pages/', blank=True, null=True)
    extracted_text = models.TextField(blank=True, null=True)
    ocr_confidence = models.FloatField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['page_number']

    def __str__(self):
        return f"{self.question_paper} - Page {self.page_number}"


class ExtractedQuestion(models.Model):
    question_paper = models.ForeignKey(QuestionPaper, on_delete=models.CASCADE, related_name='extracted_questions')
    page_number = models.IntegerField(help_text="Page number where this question starts (1-indexed)")
    question_number = models.CharField(max_length=20, help_text="e.g., '1', '13', 'Part A'")
    part = models.CharField(max_length=10, blank=True, null=True, help_text="e.g., 'a', 'b', 'i'")
    section = models.CharField(max_length=50, blank=True, null=True, help_text="Section of the paper (e.g., 'A', 'B')")
    question_text = models.TextField()
    raw_text_block = models.TextField(help_text="The exact raw text chunk containing this question")
    marks = models.CharField(max_length=50, blank=True, null=True, help_text="Extracted marks (e.g., '10', '5x2=10')")
    
    # New fields for AI improvements
    topic = models.ForeignKey('subjects.SyllabusTopic', on_delete=models.SET_NULL, null=True, blank=True)
    confidence = models.FloatField(blank=True, null=True)
    reason = models.TextField(blank=True, null=True, help_text="Reason for the assigned topic")
    needs_review = models.BooleanField(default=False)
    is_manually_reviewed = models.BooleanField(default=False, help_text="True if topic was manually assigned or approved by a reviewer")
    image_crop = models.ImageField(upload_to='question_crops/', blank=True, null=True)

    # Multi-page and marks-source fields
    end_page_number = models.IntegerField(blank=True, null=True, help_text="Page where this question ends (for multi-page questions)")
    section_marks = models.CharField(max_length=50, blank=True, null=True, help_text="Marks from section-level instruction (e.g. '10×2=20')")
    marks_source = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        choices=[
            ('INLINE', 'Inline'),
            ('SECTION', 'From section'),
            ('CONTINUATION', 'From continuation page'),
            ('INFERRED', 'Inferred'),
            ('NONE', 'Not found'),
        ],
        help_text="How marks were determined",
    )
    is_continued = models.BooleanField(default=False, help_text="True if this question spans multiple pages")
    subquestion_marks = models.JSONField(blank=True, null=True, help_text="JSON dict mapping part letter to marks, e.g. {'a': '5', 'b': '5'}")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['page_number', 'id']

    def __str__(self):
        prefix = f"Q{self.question_number}"
        if self.part:
            prefix += f" ({self.part})"
        return f"{self.question_paper} - {prefix}"


class SubjectAnalysisCache(models.Model):
    subject = models.OneToOneField(Subject, on_delete=models.CASCADE, related_name='ai_analysis')
    results_json = models.JSONField(blank=True, null=True, help_text="Stored semantic analysis results")
    last_computed = models.DateTimeField(auto_now=True)
    is_stale = models.BooleanField(default=False, help_text="True if new questions were added since last analysis")

    def __str__(self):
        return f"Analysis Cache: {self.subject.name}"
