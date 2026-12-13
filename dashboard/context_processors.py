from papers.models import PaperSubmission


def admin_sidebar_counts(request):
    """Provide pending student paper submission count for the admin sidebar badge."""
    if getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_staff:
        return {
            'pending_submissions_count': PaperSubmission.objects.filter(
                status=PaperSubmission.STATUS_PENDING_REVIEW
            ).count()
        }
    return {'pending_submissions_count': 0}

