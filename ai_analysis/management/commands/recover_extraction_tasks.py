from django.core.management.base import BaseCommand
from ai_analysis.tasks import auto_recover_stale_tasks
from ai_analysis.models import ExtractionStatus
from papers.models import QuestionPaper

class Command(BaseCommand):
    help = "Safely identifies unextracted, queued, or stale/crashed question papers and re-enqueues them for extraction."

    def add_arguments(self, parser):
        parser.add_argument(
            '--retry-failed',
            action='store_true',
            help='Also retry papers whose extraction previously failed.',
        )
        parser.add_argument(
            '--paper-id',
            type=int,
            help='Re-enqueue a specific question paper by ID.',
        )

    def handle(self, *args, **options):
        from django_q.tasks import async_task

        paper_id = options.get('paper_id')
        retry_failed = options.get('retry_failed')

        if paper_id:
            try:
                paper = QuestionPaper.objects.get(id=paper_id)
                status, _ = ExtractionStatus.objects.get_or_create(question_paper=paper)
                status.status = 'QUEUED'
                status.error_message = ''
                status.save(update_fields=['status', 'error_message'])
                async_task('ai_analysis.tasks.run_extraction_task', paper.id)
                self.stdout.write(self.style.SUCCESS(f"Successfully enqueued QuestionPaper #{paper.id}."))
            except QuestionPaper.DoesNotExist:
                self.stdout.write(self.style.ERROR(f"QuestionPaper #{paper_id} does not exist."))
            return

        if retry_failed:
            failed_statuses = ExtractionStatus.objects.filter(status='FAILED')
            count = failed_statuses.count()
            for s in failed_statuses:
                s.status = 'QUEUED'
                s.error_message = ''
                s.save(update_fields=['status', 'error_message'])
                async_task('ai_analysis.tasks.run_extraction_task', s.question_paper_id)
            self.stdout.write(self.style.SUCCESS(f"Re-enqueued {count} previously FAILED papers."))

        auto_recover_stale_tasks()
        self.stdout.write(self.style.SUCCESS("Automatic task recovery completed successfully."))

