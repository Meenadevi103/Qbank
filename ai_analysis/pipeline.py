import os
import io
import re
import time
import logging
import numpy as np
import cv2
import pymupdf as fitz
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from django.core.files.base import ContentFile
from django.db.models.signals import post_save, post_delete

# Ensure Paddle / PaddleX environment variables are set before any paddle imports
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(settings.BASE_DIR / ".paddlex"))
os.environ.setdefault("PADDLE_HOME", str(settings.BASE_DIR / ".paddleocr"))
os.environ.setdefault("FLAGS_enable_pir_api", "0")
os.environ.setdefault("FLAGS_use_mkldnn", "0")
os.environ.setdefault("PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT", "False")
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

from ai_analysis.models import (
    ExtractionStatus,
    ExtractedQuestion,
    QuestionPaperPage,
)
from ai_analysis.parser import parse_document_questions
from ai_analysis.analyzer import (
    clean_ocr_text,
    clean_instructional_phrases,
    extract_core_topic,
    get_embedding_model,
)
from subjects.models import SyllabusTopic

logger = logging.getLogger(__name__)

# Singleton PaddleOCR instance
_paddle_ocr_instance = None

def get_paddle_ocr():
    """
    Returns a cached singleton instance of PaddleOCR configured for CPU inference.
    oneDNN / MKLDNN is disabled to prevent the PIR ArrayAttribute double attribute kernel crash.
    """
    global _paddle_ocr_instance
    if _paddle_ocr_instance is None:
        logger.info("Initializing PaddleOCR engine on CPU...")
        from paddleocr import PaddleOCR
        _paddle_ocr_instance = PaddleOCR(
            lang="en",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
        logger.info("PaddleOCR engine initialized successfully.")
    return _paddle_ocr_instance

def extract_via_paddleocr(temp_img_bytes):
    """
    Runs PaddleOCR on raw image bytes.
    Returns: (extracted_text, average_confidence)
    """
    try:
        ocr = get_paddle_ocr()
        nparr = np.frombuffer(temp_img_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            logger.error("Failed to decode image bytes for PaddleOCR.")
            return "", 0.0

        results = ocr.predict(img)
        if not results or not results[0]:
            return "", 0.0

        first = results[0]
        rec_texts = []
        rec_scores = []

        if hasattr(first, "get"):
            rec_texts = list(first.get("rec_texts", []))
            rec_scores = list(first.get("rec_scores", []))
        elif isinstance(first, list):
            for line in first:
                if isinstance(line, (list, tuple)) and len(line) == 2 and isinstance(line[1], (list, tuple)):
                    rec_texts.append(line[1][0])
                    rec_scores.append(line[1][1])

        avg_conf = float(np.mean(rec_scores)) if rec_scores else 0.0
        text = "\n".join(rec_texts).strip()
        return text, avg_conf
    except Exception as e:
        logger.exception(f"PaddleOCR extraction error: {e}")
        return "", 0.0

def is_text_usable(text):
    """
    Checks if native text extracted from PyMuPDF contains sufficient readable question content.
    """
    if not text:
        return False
    clean = text.strip()
    if len(clean) < 50:
        return False

    # Ratio of printable characters
    printable = sum(1 for char in clean if char.isprintable())
    if (printable / len(clean)) < 0.80:
        return False

    # Check for presence of real words
    words = [w for w in clean.split() if len(w) >= 3 and w.isalpha()]
    if len(words) < 5:
        return False

    return True

def validate_pdf_file(pdf_path):
    """
    Validates PDF file existence, format, corruption, and password protection.
    Raises ValueError or FileNotFoundError if invalid.
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF file does not exist at: {pdf_path}")

    file_size = os.path.getsize(pdf_path)
    if file_size == 0:
        raise ValueError("The uploaded PDF file is empty (0 bytes).")

    try:
        with open(pdf_path, 'rb') as fp:
            data = fp.read()
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:
        raise ValueError(f"Corrupted or invalid PDF format: {e}")

    try:
        if doc.is_encrypted:
            doc.close()
            raise ValueError("PDF is password-protected or encrypted.")

        total_pages = len(doc)
        if total_pages == 0:
            doc.close()
            raise ValueError("PDF has 0 pages.")

        return doc, total_pages
    except Exception:
        doc.close()
        raise

def process_paper_pipeline(question_paper):
    """
    Production-grade hybrid question paper extraction pipeline:
    1. Validates PDF document.
    2. Extracts native text page-by-page via PyMuPDF; falls back to PaddleOCR for scanned pages.
    3. Parses questions across document boundaries (multi-page continuation, marks extraction).
    4. Performs local semantic topic classification using SentenceTransformers.
    5. Saves structured ExtractedQuestion and QuestionPaperPage records atomically.
    """
    start_time = time.time()
    logger.info(f"Starting extraction pipeline for QuestionPaper ID: {question_paper.id} ({question_paper})")

    status, _ = ExtractionStatus.objects.get_or_create(question_paper=question_paper)
    status.status = 'EXTRACTING'
    status.processing_started_at = timezone.now()
    status.error_message = ""
    status.save()

    try:
        pdf_path = question_paper.pdf_file.path
        doc, total_pages = validate_pdf_file(pdf_path)

        status.total_pages = total_pages
        status.pages_processed = 0
        status.save(update_fields=['total_pages', 'pages_processed'])

        extracted_pages_data = [] # List of tuples: (page_num, text)
        methods_used = set()
        failed_pages = []
        total_chars = 0

        # Step 1: Page-by-Page Extraction
        with doc:
            for page_idx in range(total_pages):
                page_num = page_idx + 1

                # Check if paper was deleted during extraction
                if not type(question_paper).objects.filter(id=question_paper.id).exists():
                    logger.warning(f"QuestionPaper {question_paper.id} was deleted during extraction. Aborting.")
                    return

                page = doc.load_page(page_idx)
                native_text = page.get_text("text").strip()

                method = "NATIVE"
                confidence = 1.0
                final_page_text = ""
                img_bytes = None

                if is_text_usable(native_text):
                    final_page_text = clean_ocr_text(native_text)
                    method = "NATIVE"
                else:
                    # Scanned or image-based page: fall back to PaddleOCR
                    method = "OCR"
                    try:
                        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                        img_bytes = pix.tobytes("png")
                        ocr_text, ocr_conf = extract_via_paddleocr(img_bytes)
                        final_page_text = clean_ocr_text(ocr_text)
                        confidence = ocr_conf
                    except Exception as ocr_err:
                        logger.error(f"OCR failed for paper {question_paper.id} page {page_num}: {ocr_err}")
                        failed_pages.append(page_num)
                        final_page_text = ""
                        confidence = 0.0

                methods_used.add(method)
                extracted_pages_data.append((page_num, final_page_text))
                total_chars += len(final_page_text)

                # Persist or update QuestionPaperPage record
                q_page, _ = QuestionPaperPage.objects.update_or_create(
                    question_paper=question_paper,
                    page_number=page_num,
                    defaults={
                        'extracted_text': final_page_text,
                        'ocr_confidence': confidence,
                    }
                )

                # Save page image if rendered
                if img_bytes and not q_page.page_image:
                    img_filename = f"paper_{question_paper.id}_page_{page_num}.png"
                    q_page.page_image.save(img_filename, ContentFile(img_bytes), save=True)

                status.pages_processed = page_num
                status.save(update_fields=['pages_processed'])

        # Update extraction method
        if len(methods_used) > 1:
            status.extraction_method = "MIXED"
        elif "OCR" in methods_used:
            status.extraction_method = "OCR"
        elif "NATIVE" in methods_used:
            status.extraction_method = "NATIVE"
        else:
            status.extraction_method = "UNKNOWN"

        # Step 2: Document-Level Question Parsing
        status.status = 'PARSING'
        status.save(update_fields=['status'])

        parsed_questions = parse_document_questions(extracted_pages_data)
        logger.info(f"Parsed {len(parsed_questions)} questions from paper {question_paper.id}")

        # Step 3: Save Questions to Database Atomically
        # Remove previously extracted unreviewed questions for this paper to avoid duplicates on reprocessing
        with transaction.atomic():
            question_paper.extracted_questions.all().delete()

            created_question_objects = []
            for q_data in parsed_questions:
                q_obj = ExtractedQuestion.objects.create(
                    question_paper=question_paper,
                    page_number=q_data['page_number'],
                    end_page_number=q_data.get('end_page_number'),
                    question_number=q_data['question_number'],
                    part=q_data.get('part'),
                    section=q_data.get('section'),
                    question_text=q_data['question_text'],
                    raw_text_block=q_data['raw_text_block'],
                    marks=q_data.get('marks'),
                    section_marks=q_data.get('section_marks'),
                    marks_source=q_data.get('marks_source', 'NONE'),
                    is_continued=q_data.get('is_continued', False),
                    subquestion_marks=q_data.get('subquestion_marks'),
                )
                created_question_objects.append(q_obj)

        # Step 4: Local Topic Classification (Without Gemini)
        status.status = 'CLASSIFYING'
        status.save(update_fields=['status'])

        assign_topics_locally(question_paper, created_question_objects)

        # Step 5: Finalize Status & Timing
        duration = round(time.time() - start_time, 2)
        needs_review_count = question_paper.extracted_questions.filter(needs_review=True).count()
        total_extracted = len(created_question_objects)

        status.status = "NEEDS_REVIEW" if (needs_review_count > 0 or failed_pages) else "COMPLETED"
        status.questions_extracted = total_extracted
        status.character_count = total_chars
        status.failed_pages = failed_pages
        status.processing_completed_at = timezone.now()
        status.processing_duration = duration
        status.error_message = ""
        status.save()

        logger.info(
            f"Extraction completed for QuestionPaper {question_paper.id} in {duration}s. "
            f"Status: {status.status}, Questions: {total_extracted}, Method: {status.extraction_method}"
        )

    except Exception as e:
        duration = round(time.time() - start_time, 2)
        logger.exception(f"Extraction pipeline failed for QuestionPaper {question_paper.id}: {e}")
        status.status = "FAILED"
        status.error_message = str(e)
        status.processing_completed_at = timezone.now()
        status.processing_duration = duration
        status.retry_count = status.retry_count + 1
        status.save()
        raise

def assign_topics_locally(question_paper, question_objects=None):
    """
    Offline local topic classification using SentenceTransformers.

    Rules:
    1. Matches questions ONLY against existing verified SyllabusTopic records.
    2. NEVER creates new SyllabusTopic records from question text.
    3. If no syllabus topics exist, marks questions as UNCLASSIFIED.
    4. Uses multi-feature scoring: semantic similarity + token overlap + margin.
    5. Three clear outcomes: AUTO_APPROVED, NEEDS_REVIEW, UNCLASSIFIED.
    """
    try:
        from ai_analysis.topic_matcher import assign_topics_to_questions

        if question_objects is None:
            question_objects = list(ExtractedQuestion.objects.filter(question_paper=question_paper))

        if not question_objects:
            return

        # Only process questions that don't have a topic yet
        unassigned = [q for q in question_objects if q.topic is None]
        if not unassigned:
            return

        assign_topics_to_questions(
            question_paper, unassigned, skip_manually_reviewed=False
        )

    except Exception as e:
        logger.exception(f"Error in local topic classification for paper {question_paper.id}: {e}")
        if question_objects:
            for q in question_objects:
                if q.topic is None:
                    q.needs_review = True
                    q.reason = f"Topic classification error: {e}"
                    q.save(update_fields=['needs_review', 'reason'])
