import logging
from datetime import timedelta
from django.utils import timezone
from django.db import transaction
from ai_analysis.models import ExtractionStatus

logger = logging.getLogger(__name__)

def run_extraction_task(paper_id):
    """
    Django-Q2 task to process a QuestionPaper asynchronously.
    Uses atomic select_for_update to guarantee that the paper is processed by at most one worker.
    """
    try:
        from papers.models import QuestionPaper
        from ai_analysis.pipeline import process_paper_pipeline

        # Atomically check and lock the paper status
        with transaction.atomic():
            paper = QuestionPaper.objects.select_related('extraction_status').get(id=paper_id)
            status, _ = ExtractionStatus.objects.select_for_update().get_or_create(question_paper=paper)

            if status.status in ['EXTRACTING', 'PARSING', 'CLASSIFYING', 'COMPLETED']:
                # If already processing or completed, skip duplicate run
                logger.info(f"Paper {paper_id} status is '{status.status}'. Skipping duplicate execution.")
                return

            status.status = 'EXTRACTING'
            status.processing_started_at = timezone.now()
            status.error_message = ''
            status.save(update_fields=['status', 'processing_started_at', 'error_message'])

        # Run pipeline outside transaction lock
        process_paper_pipeline(paper)

        # Trigger semantic analysis after extraction finishes
        from django_q.tasks import async_task
        async_task('ai_analysis.tasks.run_semantic_analysis_task', paper.subject_id)

    except Exception as e:
        logger.exception(f"Error in run_extraction_task for paper {paper_id}: {e}")
        try:
            from papers.models import QuestionPaper
            paper = QuestionPaper.objects.get(id=paper_id)
            if hasattr(paper, 'extraction_status'):
                paper.extraction_status.status = 'FAILED'
                paper.extraction_status.error_message = str(e)
                paper.extraction_status.processing_completed_at = timezone.now()
                paper.extraction_status.retry_count = paper.extraction_status.retry_count + 1
                paper.extraction_status.save()
        except Exception:
            pass

def run_semantic_analysis_task(subject_id):
    """
    Django-Q2 task to perform semantic analysis for a subject.
    Only runs if there are no pending extractions for the subject.
    """
    try:
        from ai_analysis.models import SubjectAnalysisCache, ExtractionStatus
        from ai_analysis.analyzer import perform_semantic_analysis

        has_pending = ExtractionStatus.objects.filter(
            question_paper__subject_id=subject_id,
            status__in=['PENDING', 'QUEUED', 'EXTRACTING', 'PARSING', 'CLASSIFYING', 'ANALYZING']
        ).exists()

        if has_pending:
            logger.info(f"Skipping semantic analysis for subject {subject_id} as extractions are pending.")
            return

        perform_semantic_analysis(subject_id)

    except Exception as e:
        logger.exception(f"Error in run_semantic_analysis_task for subject {subject_id}: {e}")
        try:
            from ai_analysis.models import SubjectAnalysisCache
            cache = SubjectAnalysisCache.objects.filter(subject_id=subject_id).first()
            if cache:
                cache.is_stale = False
                cache.save(update_fields=['is_stale'])
        except Exception:
            pass

def auto_recover_stale_tasks():
    """
    Periodic or startup recovery task:
    1. Identifies papers uploaded without an ExtractionStatus.
    2. Identifies papers stuck in QUEUED or PENDING without an active queue entry.
    3. Identifies papers stuck in EXTRACTING / PARSING for more than 15 minutes (worker crash).
    Safely re-dispatches them for processing.
    """
    try:
        from papers.models import QuestionPaper
        from django_q.models import OrmQ
        from django_q.tasks import async_task

        logger.info("Running automatic task recovery check...")
        stale_threshold = timezone.now() - timedelta(minutes=15)

        # 1. Papers missing ExtractionStatus
        missing_status_papers = QuestionPaper.objects.filter(pdf_file__isnull=False, extraction_status__isnull=True)
        for p in missing_status_papers:
            status, _ = ExtractionStatus.objects.get_or_create(question_paper=p, defaults={'status': 'QUEUED'})
            async_task('ai_analysis.tasks.run_extraction_task', p.id)
            logger.info(f"Recovered paper {p.id} with missing status.")

        # 2. Papers stuck in processing longer than threshold (crashed worker)
        crashed_statuses = ExtractionStatus.objects.filter(
            status__in=['EXTRACTING', 'PARSING', 'CLASSIFYING'],
            processing_started_at__lt=stale_threshold
        )
        for s in crashed_statuses:
            logger.warning(f"Paper {s.question_paper_id} was stuck in {s.status} since {s.processing_started_at}. Resetting to QUEUED.")
            s.status = 'QUEUED'
            s.error_message = 'Reset after worker timeout / crash'
            s.save(update_fields=['status', 'error_message'])
            async_task('ai_analysis.tasks.run_extraction_task', s.question_paper_id)

        # 3. Papers in QUEUED or PENDING with 0 active OrmQ entries
        if OrmQ.objects.count() == 0:
            unprocessed = ExtractionStatus.objects.filter(status__in=['QUEUED', 'PENDING'])
            for s in unprocessed:
                s.status = 'QUEUED'
                s.save(update_fields=['status'])
                async_task('ai_analysis.tasks.run_extraction_task', s.question_paper_id)
                logger.info(f"Re-dispatched idle queued paper {s.question_paper_id}.")

    except Exception as e:
        logger.exception(f"Error during auto_recover_stale_tasks: {e}")
