from django.db import models
from departments.models import Course, Semester

class Subject(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='subjects')
    semester = models.ForeignKey(Semester, on_delete=models.CASCADE, related_name='subjects')
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        unique_together = ('semester', 'name')
        
    def __str__(self):
        return f"{self.course.name} - {self.name}"


class SyllabusTopic(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='topics')
    name = models.CharField(max_length=255) # e.g. "Unit 1: Sets and Relations"
    description = models.TextField(blank=True, null=True)
    
    def __str__(self):
        return f"{self.subject.name} - {self.name}"
