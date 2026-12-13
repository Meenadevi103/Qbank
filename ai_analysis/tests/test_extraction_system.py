import os
import io
import tempfile
import pymupdf as fitz
import numpy as np
import cv2
from django.test import TestCase, override_settings
from django.core.files.base import ContentFile
from django.utils import timezone
from datetime import timedelta

from departments.models import Department, Course, Semester
from subjects.models import Subject, SyllabusTopic
from papers.models import QuestionPaper
from ai_analysis.models import ExtractionStatus, ExtractedQuestion, QuestionPaperPage
from ai_analysis.parser import parse_document_questions, is_question_start, extract_inline_marks
from ai_analysis.pipeline import (
    validate_pdf_file,
    is_text_usable,
    extract_via_paddleocr,
    process_paper_pipeline,
    assign_topics_locally,
)
from ai_analysis.tasks import run_extraction_task, auto_recover_stale_tasks

class ExtractionSystemTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dept = Department.objects.create(name="Computer Science")
        cls.course = Course.objects.create(department=cls.dept, name="BCA")
        cls.sem = Semester.objects.create(course=cls.course, number=1, name="Semester 1")
        cls.subject = Subject.objects.create(
            course=cls.course, semester=cls.sem, name="Database Management", code="CS101"
        )
        cls.topic_db = SyllabusTopic.objects.create(
            subject=cls.subject, name="Relational Database Design", description="ER diagrams, normalization, schema design"
        )
        cls.topic_sql = SyllabusTopic.objects.create(
            subject=cls.subject, name="SQL Queries and Transactions", description="SELECT, JOIN, ACID properties, concurrency control"
        )

    def _create_simple_pdf(self, pages_text):
        """Helper to create an in-memory PDF with specified text per page."""
        doc = fitz.open()
        for text in pages_text:
            page = doc.new_page()
            page.insert_text((50, 50), text, fontsize=12)
        pdf_bytes = doc.tobytes()
        doc.close()
        return pdf_bytes

    # --- A & I. PDF Validation & Error Handling ---
    def test_pdf_validation_empty_and_corrupt(self):
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            f.write(b"")
            empty_path = f.name
        try:
            with self.assertRaises(ValueError) as ctx:
                validate_pdf_file(empty_path)
            self.assertIn("empty", str(ctx.exception).lower())
        finally:
            if os.path.exists(empty_path):
                try:
                    os.remove(empty_path)
                except OSError:
                    pass

        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            f.write(b"Not a real PDF header")
            corrupt_path = f.name
        try:
            with self.assertRaises(ValueError) as ctx:
                validate_pdf_file(corrupt_path)
            self.assertIn("corrupted", str(ctx.exception).lower())
        finally:
            if os.path.exists(corrupt_path):
                try:
                    os.remove(corrupt_path)
                except OSError:
                    pass

    # --- B. Native PDF Text Extraction ---
    def test_native_pdf_text_extraction(self):
        text = "This is a digital exam paper with readable text for questions."
        self.assertTrue(is_text_usable(text))
        low_text = "page 1"
        self.assertFalse(is_text_usable(low_text))

    # --- C. Real PaddleOCR Test ---
    def test_paddleocr_real_integration(self):
        test_img_path = os.path.join(os.path.dirname(__file__), "..", "..", "test_page.png")
        if os.path.exists(test_img_path):
            with open(test_img_path, "rb") as f:
                img_bytes = f.read()
            text, conf = extract_via_paddleocr(img_bytes)
            self.assertIsInstance(text, str)
            self.assertGreater(len(text), 0)
            self.assertGreater(conf, 0.0)

    # --- F & G. Question & Subquestion Parsing ---
    def test_question_and_subquestion_parsing(self):
        page_text = (
            "1. Explain Relational Database architecture. (5 marks)\n"
            "2. (a) What is 1NF? [5]\n"
            "(b) Explain BCNF with an example. (5 Marks)\n"
            "Q3. Write short notes on indexing. – 2M"
        )
        questions = parse_document_questions([(1, page_text)])
        self.assertEqual(len(questions), 4)

        # Q1
        self.assertEqual(questions[0]['question_number'], '1')
        self.assertEqual(questions[0]['marks'], '5')
        self.assertEqual(questions[0]['marks_source'], 'INLINE')

        # Q2 (a) & (b)
        self.assertEqual(questions[1]['question_number'], '2')
        self.assertEqual(questions[1]['part'], 'a')
        self.assertEqual(questions[1]['marks'], '5')
        self.assertEqual(questions[2]['question_number'], '2')
        self.assertEqual(questions[2]['part'], 'b')
        self.assertEqual(questions[2]['marks'], '5')
        # Subquestion marks dictionary
        self.assertIn('a', questions[1]['subquestion_marks'])
        self.assertIn('b', questions[1]['subquestion_marks'])

        # Q3
        self.assertEqual(questions[3]['question_number'], '3')
        self.assertEqual(questions[3]['marks'], '2')

    # --- Section 17: Marks Extraction from Section Instructions ---
    def test_section_level_marks_instruction(self):
        page_text = (
            "SECTION A\n"
            "10 x 2 = 20 Marks\n"
            "1. Define primary key.\n"
            "2. What is a foreign key?"
        )
        questions = parse_document_questions([(1, page_text)])
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0]['marks'], '2')
        self.assertEqual(questions[0]['marks_source'], 'SECTION')
        self.assertEqual(questions[1]['marks'], '2')
        self.assertEqual(questions[1]['marks_source'], 'SECTION')

    # --- Section 17: Multi-Page Question Continuation ---
    def test_multipage_question_continuation(self):
        p1 = (
            "SECTION B\n"
            "1. Explain the relational data model in detail and discuss the advantages of\n"
        )
        p2 = (
            "normalization in modern database applications. (10 Marks)\n"
            "2. Explain SQL joins with examples. [5]\n"
        )
        questions = parse_document_questions([(1, p1), (2, p2)])
        self.assertEqual(len(questions), 2)

        # Question 1 continued across pages
        q1 = questions[0]
        self.assertEqual(q1['question_number'], '1')
        self.assertTrue(q1['is_continued'])
        self.assertEqual(q1['page_number'], 1)
        self.assertEqual(q1['end_page_number'], 2)
        self.assertEqual(q1['marks'], '10')
        self.assertEqual(q1['marks_source'], 'CONTINUATION')
        self.assertIn("normalization in modern database", q1['question_text'])

    # --- H. Local Topic Classification (Sentence Transformers) ---
    def test_local_topic_classification(self):
        pdf_bytes = self._create_simple_pdf([
            "1. Explain Boyce-Codd Normal Form and functional dependencies. (5 marks)\n"
            "2. What is ACID properties and transaction rollback in SQL? (10 marks)"
        ])
        paper = QuestionPaper(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year="2025",
            exam_type="End Semester"
        )
        paper.pdf_file.save("test_paper_class.pdf", ContentFile(pdf_bytes))
        paper.save()

        # Run pipeline
        process_paper_pipeline(paper)

        qs = paper.extracted_questions.all().order_by('question_number')
        self.assertEqual(qs.count(), 2)

        # First question should match Relational Database Design
        self.assertEqual(qs[0].topic, self.topic_db)
        self.assertGreaterEqual(qs[0].confidence, 0.40)

        # Second question should match SQL Queries and Transactions
        self.assertEqual(qs[1].topic, self.topic_sql)
        self.assertGreaterEqual(qs[1].confidence, 0.40)

        # Status check
        status = paper.extraction_status
        status.refresh_from_db()
        self.assertIn(status.status, ['COMPLETED', 'NEEDS_REVIEW'])
        self.assertEqual(status.questions_extracted, 2)
        self.assertGreater(status.processing_duration, 0)

    # --- L & M & N. Signals and Automatic Dispatch ---
    def test_automatic_task_dispatch_on_save(self):
        pdf_bytes = self._create_simple_pdf(["1. What is an ER diagram? (5 marks)"])
        paper = QuestionPaper(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year="2025",
            exam_type="Internal"
        )
        paper.pdf_file.save("auto_dispatch.pdf", ContentFile(pdf_bytes))
        paper.save()

        # Check ExtractionStatus was created in QUEUED state
        self.assertTrue(hasattr(paper, 'extraction_status'))
        self.assertEqual(paper.extraction_status.status, 'QUEUED')

    # --- S & T. Concurrency and Reprocessing Idempotency ---
    def test_reprocessing_database_consistency(self):
        pdf_bytes = self._create_simple_pdf([
            "1. Explain relational model. (5 marks)\n"
            "2. Explain SQL SELECT. (5 marks)"
        ])
        paper = QuestionPaper.objects.create(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year="2025",
            exam_type="End Semester"
        )
        paper.pdf_file.save("reprocess.pdf", ContentFile(pdf_bytes))
        paper.save()

        # Process first time
        process_paper_pipeline(paper)
        self.assertEqual(paper.extracted_questions.count(), 2)

        # Reprocess second time - should not duplicate questions
        process_paper_pipeline(paper)
        self.assertEqual(paper.extracted_questions.count(), 2)

    # --- P. Auto Recovery of Stale Tasks ---
    def test_auto_recovery_stale_tasks(self):
        # Create a paper stuck in EXTRACTING for 30 minutes
        pdf_bytes = self._create_simple_pdf(["1. Dummy question?"])
        paper = QuestionPaper.objects.create(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year="2024",
            exam_type="Internal"
        )
        paper.pdf_file.save("stale.pdf", ContentFile(pdf_bytes))
        paper.save()

        status = paper.extraction_status
        status.status = 'EXTRACTING'
        status.processing_started_at = timezone.now() - timedelta(minutes=30)
        status.save()

        auto_recover_stale_tasks()
        status.refresh_from_db()
        self.assertEqual(status.status, 'QUEUED')
