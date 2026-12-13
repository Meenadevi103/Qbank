"""
Management command to reset papers with 0 extracted questions and requeue them.
"""
from django.core.management.base import BaseCommand
from papers.models import QuestionPaper
from ai_analysis.models import ExtractionStatus, ExtractedQuestion, QuestionPaperPage


class Command(BaseCommand):
    help = 'Resets papers with 0 extracted questions and requeues them for processing.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be done without making changes.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']

        papers = QuestionPaper.objects.all()
        to_requeue = []

        for paper in papers:
            q_count = ExtractedQuestion.objects.filter(question_paper=paper).count()
            if q_count == 0:
                to_requeue.append(paper)

        if not to_requeue:
            self.stdout.write(self.style.SUCCESS("All papers have extracted questions. Nothing to do."))
            return

        self.stdout.write(f"Found {len(to_requeue)} papers with 0 extracted questions:")
        for p in to_requeue:
            self.stdout.write(f"  Paper #{p.id}: {p.subject.name} ({p.academic_year})")

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run - no changes made."))
            return

        from django_q.tasks import async_task

        for paper in to_requeue:
            # Clear old page data so the pipeline starts fresh
            QuestionPaperPage.objects.filter(question_paper=paper).delete()

            # Reset extraction status
            status, _ = ExtractionStatus.objects.get_or_create(question_paper=paper)
            status.status = 'QUEUED'
            status.pages_processed = 0
            status.questions_extracted = 0
            status.character_count = 0
            status.extraction_method = 'UNKNOWN'
            status.error_message = ''
            status.save()

            # Queue the task
            async_task('ai_analysis.tasks.run_extraction_task', paper.id)
            self.stdout.write(self.style.SUCCESS(f"  Queued paper #{paper.id} for reprocessing."))

        self.stdout.write(self.style.SUCCESS(
            f"\nDone! {len(to_requeue)} papers queued for extraction via qcluster."
        ))