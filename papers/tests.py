from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from departments.models import Department, Course, Semester
from subjects.models import Subject
from papers.models import PaperSubmission, QuestionPaper

class PapersViewsTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.dept = Department.objects.create(name='Chemistry')
        self.course = Course.objects.create(department=self.dept, name='B.Sc Chem')
        self.sem = Semester.objects.create(course=self.course, number=1, name='Semester 1')
        self.subject = Subject.objects.create(course=self.course, semester=self.sem, name='Organic Chemistry', code='CHEM101')
        
        pdf_content = b'%PDF-1.4 sample content'
        pdf_file = SimpleUploadedFile('test.pdf', pdf_content, content_type='application/pdf')
        
        self.paper = QuestionPaper.objects.create(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year='2023-2024',
            exam_type='End Semester',
            pdf_file=pdf_file
        )

    def test_subject_detail(self):
        response = self.client.get(reverse('papers:subject_detail', args=[self.subject.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '2023-2024')

    def test_view_paper(self):
        response = self.client.get(reverse('papers:view_paper', args=[self.paper.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')

    def test_download_paper(self):
        response = self.client.get(reverse('papers:download_paper', args=[self.paper.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')


class StudentPaperSubmissionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.dept = Department.objects.create(name='Computer Science')
        self.course = Course.objects.create(department=self.dept, name='MCA')
        self.sem = Semester.objects.create(course=self.course, number=1, name='Semester 1')
        self.subject = Subject.objects.create(course=self.course, semester=self.sem, name='Database Systems', code='MCA101')

        User = get_user_model()
        self.admin = User.objects.create_superuser(username='staffadmin', email='admin@test.com', password='password123')

    def _pdf(self, name='paper.pdf', body=b'%PDF-1.4 unique-paper-bytes'):
        return SimpleUploadedFile(name, body, content_type='application/pdf')

    def test_ajax_filtered_dropdowns(self):
        r_sem = self.client.get(reverse('papers:ajax_semesters'), {'course_id': self.course.id})
        self.assertEqual(r_sem.status_code, 200)
        self.assertEqual(len(r_sem.json()), 1)
        self.assertEqual(r_sem.json()[0]['id'], self.sem.id)

        r_sub = self.client.get(reverse('papers:ajax_subjects'), {'semester_id': self.sem.id})
        self.assertEqual(r_sub.status_code, 200)
        self.assertEqual(len(r_sub.json()), 1)
        self.assertEqual(r_sub.json()[0]['id'], self.subject.id)

    def test_homepage_student_upload_existing_subject(self):
        resp = self.client.post(
            reverse('core:home'),
            {
                'course': self.course.id,
                'semester': self.sem.id,
                'subject': self.subject.id,
                'academic_year': '2024',
                'submitter_email': 'student@example.com',
                'pdf_file': self._pdf('home_upload.pdf', b'%PDF-1.4 home-content'),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Paper submitted for review.')
        self.assertEqual(PaperSubmission.objects.count(), 1)
        sub = PaperSubmission.objects.first()
        self.assertEqual(sub.status, PaperSubmission.STATUS_PENDING_REVIEW)
        self.assertEqual(sub.submitter_email, 'student@example.com')
        self.assertEqual(QuestionPaper.objects.count(), 0)

    def test_homepage_student_upload_missing_subject(self):
        resp = self.client.post(
            reverse('core:home'),
            {
                'course': self.course.id,
                'semester': self.sem.id,
                'subject_not_listed': 'on',
                'requested_subject_name': 'Cloud Computing',
                'academic_year': '2024',
                'pdf_file': self._pdf('cloud.pdf', b'%PDF-1.4 cloud-content'),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Paper submitted for review.')
        sub = PaperSubmission.objects.first()
        self.assertIsNone(sub.subject)
        self.assertEqual(sub.requested_subject_name, 'Cloud Computing')

    def test_subject_page_student_upload(self):
        resp = self.client.post(
            reverse('papers:subject_detail', args=[self.subject.id]),
            {
                'academic_year': '2025',
                'pdf_file': self._pdf('subj_page.pdf', b'%PDF-1.4 subj-content'),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Paper submitted for review.')
        sub = PaperSubmission.objects.first()
        self.assertEqual(sub.subject, self.subject)
        self.assertEqual(sub.academic_year, '2025')
        self.assertEqual(sub.status, PaperSubmission.STATUS_PENDING_REVIEW)

    def test_non_pdf_rejected(self):
        resp = self.client.post(
            reverse('papers:subject_detail', args=[self.subject.id]),
            {
                'academic_year': '2025',
                'pdf_file': SimpleUploadedFile('notes.txt', b'not a pdf', content_type='text/plain'),
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(PaperSubmission.objects.count(), 0)

    def test_duplicate_detection_different_filename_and_block_on_accept(self):
        pdf_bytes = b'%PDF-1.4 identical-exam-paper-bytes'
        existing = QuestionPaper.objects.create(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year='2024',
            pdf_file=self._pdf('official_name.pdf', pdf_bytes),
        )
        sub = PaperSubmission.objects.create(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year='2024',
            pdf_file=self._pdf('completely_different_filename.pdf', pdf_bytes),
        )
        self.assertEqual(sub.find_duplicate_paper(), existing)

        self.client.force_login(self.admin)
        list_resp = self.client.get(reverse('dashboard:paper_submissions'))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, 'Yes')
        self.assertContains(list_resp, f'Paper #{existing.id}')

        # Recheck on approval blocks duplicate creation
        accept_resp = self.client.post(reverse('dashboard:submission_accept', args=[sub.id]), follow=True)
        self.assertEqual(accept_resp.status_code, 200)
        self.assertContains(accept_resp, 'Duplicate blocked')
        sub.refresh_from_db()
        self.assertEqual(sub.status, PaperSubmission.STATUS_PENDING_REVIEW)
        self.assertEqual(QuestionPaper.objects.count(), 1)

    def test_accept_publishes_and_starts_extraction_once(self):
        sub = PaperSubmission.objects.create(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year='2024',
            pdf_file=self._pdf('new_exam.pdf', b'%PDF-1.4 brand-new-exam'),
        )
        self.client.force_login(self.admin)

        with patch('django_q.tasks.async_task') as mock_async:
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post(reverse('dashboard:submission_accept', args=[sub.id]), follow=True)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'accepted and published')
            self.assertEqual(mock_async.call_count, 1)
            self.assertEqual(mock_async.call_args[0][0], 'ai_analysis.tasks.run_extraction_task')

        sub.refresh_from_db()
        self.assertEqual(sub.status, PaperSubmission.STATUS_ACCEPTED)
        self.assertIsNotNone(sub.published_paper)
        self.assertEqual(QuestionPaper.objects.count(), 1)

    def test_accept_missing_subject_create_and_link(self):
        self.client.force_login(self.admin)

        # 1) Create new subject
        sub1 = PaperSubmission.objects.create(
            course=self.course,
            semester=self.sem,
            subject=None,
            requested_subject_name='Compiler Design',
            academic_year='2024',
            pdf_file=self._pdf('compiler.pdf', b'%PDF-1.4 compiler-pdf'),
        )
        with patch('django_q.tasks.async_task'):
            resp1 = self.client.post(
                reverse('dashboard:submission_accept', args=[sub1.id]),
                {'subject_action': 'create', 'new_subject_name': 'Compiler Design'},
                follow=True,
            )
        self.assertEqual(resp1.status_code, 200)
        sub1.refresh_from_db()
        self.assertEqual(sub1.status, PaperSubmission.STATUS_ACCEPTED)
        self.assertEqual(sub1.subject.name, 'Compiler Design')

        # 2) Link existing subject
        sub2 = PaperSubmission.objects.create(
            course=self.course,
            semester=self.sem,
            subject=None,
            requested_subject_name='DBMS',
            academic_year='2023',
            pdf_file=self._pdf('dbms.pdf', b'%PDF-1.4 dbms-pdf'),
        )
        with patch('django_q.tasks.async_task'):
            resp2 = self.client.post(
                reverse('dashboard:submission_accept', args=[sub2.id]),
                {'subject_action': 'link', 'existing_subject_id': self.subject.id},
                follow=True,
            )
        self.assertEqual(resp2.status_code, 200)
        sub2.refresh_from_db()
        self.assertEqual(sub2.status, PaperSubmission.STATUS_ACCEPTED)
        self.assertEqual(sub2.subject, self.subject)

    def test_reject_keeps_unpublished(self):
        sub = PaperSubmission.objects.create(
            course=self.course,
            semester=self.sem,
            subject=self.subject,
            academic_year='2024',
            pdf_file=self._pdf('spam.pdf', b'%PDF-1.4 spam-content'),
        )
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('dashboard:submission_reject', args=[sub.id]), follow=True)
        self.assertEqual(resp.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, PaperSubmission.STATUS_REJECTED)
        self.assertIsNone(sub.published_paper)
        self.assertEqual(QuestionPaper.objects.count(), 0)

    def test_toast_rendered_on_submission(self):
        resp = self.client.post(
            reverse('papers:subject_detail', args=[self.subject.id]),
            {
                'academic_year': '2026',
                'pdf_file': self._pdf('toast.pdf', b'%PDF-1.4 toast-content'),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="toast-container"')
        self.assertContains(resp, 'Paper submitted for review.')

    def test_admin_submission_edit_and_filters(self):
        sub = PaperSubmission.objects.create(
            course=self.course,
            semester=self.sem,
            subject=None,
            requested_subject_name='Wrong Name',
            academic_year='2022',
            pdf_file=self._pdf('edit.pdf', b'%PDF-1.4 edit-content'),
        )
        self.client.force_login(self.admin)

        get_resp = self.client.get(reverse('dashboard:submission_edit', args=[sub.id]))
        self.assertEqual(get_resp.status_code, 200)

        post_resp = self.client.post(
            reverse('dashboard:submission_edit', args=[sub.id]),
            {
                'course': self.course.id,
                'semester': self.sem.id,
                'subject': self.subject.id,
                'requested_subject_name': '',
                'academic_year': '2024',
                'exam_type': 'Regular',
                'submitter_email': 'fixed@example.com',
            },
            follow=True,
        )
        self.assertEqual(post_resp.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.subject, self.subject)
        self.assertEqual(sub.academic_year, '2024')
        self.assertEqual(sub.submitter_email, 'fixed@example.com')

        # Filter by course, semester, year
        filt_resp = self.client.get(
            reverse('dashboard:paper_submissions'),
            {'course': self.course.id, 'semester': self.sem.id, 'year': '2024'},
        )
        self.assertEqual(filt_resp.status_code, 200)
        self.assertContains(filt_resp, 'Database Systems')

    def test_search_suggestions_public_and_admin(self):
        # Public user search suggestions
        pub_resp = self.client.get(reverse('core:search_suggestions'), {'q': 'Database'})
        self.assertEqual(pub_resp.status_code, 200)
        pub_data = pub_resp.json()
        self.assertTrue(any('Database Systems' in item['label'] for item in pub_data))

        # Admin search suggestions
        self.client.force_login(self.admin)
        adm_resp = self.client.get(
            reverse('dashboard:admin_search_suggestions'),
            {'scope': 'submissions', 'q': 'Database'},
        )
        self.assertEqual(adm_resp.status_code, 200)
        adm_data = adm_resp.json()
        self.assertTrue(any(item['label'] == 'Database Systems' for item in adm_data))

    def test_dashboard_cards_status_filters_questions_and_sidebar(self):
        from ai_analysis.models import ExtractedQuestion, ExtractionStatus

        p_done = QuestionPaper.objects.create(
            course=self.course, semester=self.sem, subject=self.subject,
            academic_year='2024', pdf_file=self._pdf('done.pdf', b'%PDF-1.4 done'),
        )
        ExtractionStatus.objects.update_or_create(
            question_paper=p_done, defaults={'status': 'COMPLETED'}
        )
        ExtractedQuestion.objects.create(
            question_paper=p_done, question_number='1', page_number=1, question_text='Explain ACID properties.'
        )

        p_fail = QuestionPaper.objects.create(
            course=self.course, semester=self.sem, subject=self.subject,
            academic_year='2023', pdf_file=self._pdf('fail.pdf', b'%PDF-1.4 fail'),
        )
        ExtractionStatus.objects.update_or_create(
            question_paper=p_fail, defaults={'status': 'FAILED'}
        )

        PaperSubmission.objects.create(
            course=self.course, semester=self.sem, subject=self.subject,
            academic_year='2025', pdf_file=self._pdf('pending.pdf', b'%PDF-1.4 pending'),
        )

        self.client.force_login(self.admin)

        # Dashboard home cards & pending badge
        home_resp = self.client.get(reverse('dashboard:home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, 'stat-card-link')
        self.assertContains(home_resp, f"{reverse('dashboard:papers')}?status=COMPLETED")
        self.assertContains(home_resp, f"{reverse('dashboard:papers')}?status=QUEUED,PENDING")
        self.assertContains(home_resp, f"{reverse('dashboard:papers')}?status=FAILED")
        self.assertContains(home_resp, reverse('dashboard:questions'))
        self.assertContains(home_resp, 'id="academicsCollapse"')
        self.assertContains(home_resp, 'bg-warning text-dark">1</span>')

        # Academics group stays open on /dashboard/departments/
        dept_resp = self.client.get(reverse('dashboard:departments'))
        self.assertEqual(dept_resp.status_code, 200)
        self.assertContains(dept_resp, 'class="collapse show" id="academicsCollapse"')

        # Status filter on papers list
        comp_resp = self.client.get(reverse('dashboard:papers'), {'status': 'COMPLETED'})
        self.assertEqual(comp_resp.status_code, 200)
        self.assertContains(comp_resp, '2024')
        self.assertNotContains(comp_resp, f'#{p_fail.id}')

        # Extracted questions list with link to paper review
        q_resp = self.client.get(reverse('dashboard:questions'))
        self.assertEqual(q_resp.status_code, 200)
        self.assertContains(q_resp, 'Explain ACID properties.')
        self.assertContains(q_resp, reverse('dashboard:paper_correction', args=[p_done.id]))

    def test_student_search_filters_and_empty_states(self):
        # Archive has no papers yet
        empty_resp = self.client.get(reverse('core:search'))
        self.assertEqual(empty_resp.status_code, 200)
        self.assertContains(empty_resp, 'No question papers are available yet')

        # Add a paper
        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem, subject=self.subject,
            academic_year='2024', pdf_file=self._pdf('search_test.pdf', b'%PDF-1.4 search-test'),
        )

        # Search with no match -> shows filter empty state & Clear filters link
        nomatch_resp = self.client.get(reverse('core:search'), {'q': 'NoSuchSubject999'})
        self.assertEqual(nomatch_resp.status_code, 200)
        self.assertContains(nomatch_resp, 'No question papers match your search or filters.')
        self.assertContains(nomatch_resp, 'Clear filters')

        # Clear filters (/search/) -> restores all available papers
        all_resp = self.client.get(reverse('core:search'))
        self.assertEqual(all_resp.status_code, 200)
        self.assertContains(all_resp, 'Database Systems')
        self.assertContains(all_resp, reverse('papers:view_paper', args=[paper.id]))
        self.assertContains(all_resp, reverse('papers:download_paper', args=[paper.id]))

    def test_admin_semester_form_pg_ug_and_other(self):
        from dashboard.forms import SemesterForm
        ug_course = Course.objects.create(department=self.dept, programme_type=Course.PROGRAMME_TYPE_UG, name='BCA')

        # PG course has 1..6 + __OTHER__ and no 'name' field
        pg_form = SemesterForm(initial={'course': self.course.id}, data={'department': self.dept.id, 'programme_type': Course.PROGRAMME_TYPE_PG, 'course': self.course.id, 'number_choice': '5'})
        self.assertNotIn('name', pg_form.fields)
        pg_choices = [v for v, _ in pg_form.fields['number_choice'].choices]
        self.assertEqual(pg_choices, ['', '1', '2', '3', '4', '5', '6', '__OTHER__'])
        self.assertTrue(pg_form.is_valid())
        sem5 = pg_form.save()
        self.assertEqual(sem5.number, 5)
        self.assertEqual(sem5.name, 'Semester 5')

        # UG course has 1..8 + __OTHER__ and custom Other option works
        ug_form = SemesterForm(data={'department': self.dept.id, 'programme_type': Course.PROGRAMME_TYPE_UG, 'course': ug_course.id, 'number_choice': '__OTHER__', 'custom_number': '9'})
        ug_choices = [v for v, _ in ug_form.fields['number_choice'].choices]
        self.assertEqual(ug_choices, ['', '1', '2', '3', '4', '5', '6', '7', '8', '__OTHER__'])
        self.assertTrue(ug_form.is_valid())
        sem9 = ug_form.save()
        self.assertEqual(sem9.number, 9)
        self.assertEqual(sem9.name, 'Semester 9')

    def test_student_already_exists_check_and_block(self):
        QuestionPaper.objects.create(
            course=self.course, semester=self.sem, subject=self.subject,
            academic_year='2024', pdf_file=self._pdf('existing2024.pdf', b'%PDF-1.4 existing'),
        )
        # AJAX endpoint detects existing paper
        r_yes = self.client.get(reverse('papers:ajax_check_exists'), {
            'course_id': self.course.id, 'subject_id': self.subject.id, 'academic_year': '2024',
        })
        self.assertTrue(r_yes.json()['exists'])

        r_no = self.client.get(reverse('papers:ajax_check_exists'), {
            'course_id': self.course.id, 'subject_id': self.subject.id, 'academic_year': '2025',
        })
        self.assertFalse(r_no.json()['exists'])

        # Submitting duplicate (course, subject, year) shows Already exists and does not create submission
        post_resp = self.client.post(
            reverse('papers:subject_detail', args=[self.subject.id]),
            {'academic_year': '2024', 'pdf_file': self._pdf('dup.pdf', b'%PDF-1.4 new-dup')},
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertContains(post_resp, 'Already exists')
        self.assertEqual(PaperSubmission.objects.count(), 0)





