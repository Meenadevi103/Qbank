from django.contrib import admin
from .models import ExtractionStatus, ExtractedQuestion

@admin.register(ExtractionStatus)
class ExtractionStatusAdmin(admin.ModelAdmin):
    list_display = ('question_paper', 'status', 'extraction_method', 'pages_processed', 'questions_extracted', 'updated_at')
    list_filter = ('status', 'extraction_method')
    search_fields = ('question_paper__subject__name',)
    readonly_fields = ('created_at', 'updated_at')

@admin.register(ExtractedQuestion)
class ExtractedQuestionAdmin(admin.ModelAdmin):
    list_display = ('question_paper', 'page_number', 'question_number', 'part', 'topic', 'short_text')
    list_filter = ('question_paper__subject__name', 'topic', 'page_number')
    search_fields = ('question_text', 'question_number')

    def short_text(self, obj):
        return obj.question_text[:100] + '...' if len(obj.question_text) > 100 else obj.question_text
    short_text.short_description = 'Question Text'
    
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "topic":
            if request.resolver_match and request.resolver_match.kwargs.get('object_id'):
                try:
                    question = ExtractedQuestion.objects.get(pk=request.resolver_match.kwargs.get('object_id'))
                    from subjects.models import SyllabusTopic
                    kwargs["queryset"] = SyllabusTopic.objects.filter(subject=question.question_paper.subject)
                except ExtractedQuestion.DoesNotExist:
                    pass
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
