import logging
from django.db import transaction
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from .models import ExtractedQuestion, SubjectAnalysisCache, ExtractionStatus
from papers.models import QuestionPaper

logger = logging.getLogger(__name__)

@receiver(post_save, sender=QuestionPaper)
def queue_paper_for_extraction(sender, instance, created, **kwargs):
    """
    Automatically queues a newly uploaded or updated QuestionPaper for AI extraction.
    Works for both Django Admin and custom Dashboard uploads.
    """
    if instance.pdf_file:
        status_obj, status_created = ExtractionStatus.objects.get_or_create(
            question_paper=instance,
            defaults={'status': 'QUEUED'}
        )

        should_queue = created or status_created or status_obj.status in ['PENDING', 'FAILED']

        if should_queue:
            status_obj.status = 'QUEUED'
            status_obj.error_message = ''
            status_obj.save(update_fields=['status', 'error_message'])

            # Mark subject cache as stale
            SubjectAnalysisCache.objects.update_or_create(
                subject=instance.subject,
                defaults={'is_stale': True},
            )

            # Auto-dispatch async extraction after the transaction successfully commits
            paper_id = instance.id
            def dispatch_task():
                try:
                    from django_q.tasks import async_task
                    async_task('ai_analysis.tasks.run_extraction_task', paper_id)
                    logger.info(f"Automatically enqueued extraction task for paper {paper_id}")
                except Exception as e:
                    logger.error(f"Failed to enqueue extraction task for paper {paper_id}: {e}")

            transaction.on_commit(dispatch_task)


@receiver(post_delete, sender=QuestionPaper)
def invalidate_deleted_paper_analysis(sender, instance, **kwargs):
    """Queue a fresh subject report when a question paper is removed."""
    SubjectAnalysisCache.objects.update_or_create(
        subject_id=instance.subject_id,
        defaults={'is_stale': True, 'results_json': None},
    )
    def dispatch_semantic():
        try:
            from django_q.tasks import async_task
            async_task('ai_analysis.tasks.run_semantic_analysis_task', instance.subject_id)
        except Exception as e:
            logger.error(f"Failed to enqueue semantic analysis task for subject {instance.subject_id}: {e}")

    transaction.on_commit(dispatch_semantic)


@receiver(post_save, sender=ExtractedQuestion)
@receiver(post_delete, sender=ExtractedQuestion)
def invalidate_analysis_cache(sender, instance, **kwargs):
    """
    Invalidates the SubjectAnalysisCache when an ExtractedQuestion is added or deleted.
    """
    try:
        subject = instance.question_paper.subject
        SubjectAnalysisCache.objects.update_or_create(
            subject=subject,
            defaults={'is_stale': True},
        )
    except Exception:
        pass
