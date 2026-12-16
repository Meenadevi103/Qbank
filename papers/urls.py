from django.urls import path
from . import views

app_name = 'papers'

urlpatterns = [
    path('subject/<int:pk>/', views.subject_detail, name='subject_detail'),
    path('<int:pk>/view/', views.view_paper, name='view_paper'),
    path('<int:pk>/download/', views.download_paper, name='download_paper'),
    path('ajax/programme-types/', views.ajax_programme_types, name='ajax_programme_types'),
    path('ajax/programmes/', views.ajax_programmes, name='ajax_programmes'),
    path('ajax/semesters/', views.ajax_semesters, name='ajax_semesters'),
    path('ajax/subjects/', views.ajax_subjects, name='ajax_subjects'),
    path('ajax/check-exists/', views.ajax_check_exists, name='ajax_check_exists'),
]
