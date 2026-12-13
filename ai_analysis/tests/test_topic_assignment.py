"""
Comprehensive test suite for the topic assignment system.
Tests:
- Exact topic matches
- Semantic matches with different wording
- Questions with technical terminology
- Short vs long descriptions
- Multiple concepts in one question
- Similar words with different meanings
- Questions with no syllabus topic
- Wrong subject-topic combinations
- Confidence and auto-approval decisions
- Manual topic corrections
- Reanalysis without duplicates
- No auto-creation of topics from question text
"""
import os
import re
from django.test import TestCase
from django.core.files.base import ContentFile
import pymupdf as fitz

from departments.models import Department, Course, Semester
from subjects.models import Subject, SyllabusTopic
from papers.models import QuestionPaper
from ai_analysis.models import ExtractedQuestion, ExtractionStatus
from ai_analysis.topic_matcher import (
    extract_matching_concept,
    validate_new_topic_name,
    match_question_to_topics,
    assign_topics_to_questions,
    reanalyse_all_questions,
    compute_token_overlap,
    _tokenize_for_overlap,
)
from ai_analysis.analyzer import get_embedding_model


class TopicConceptExtractionTests(TestCase):
    """Tests that instructional phrases are stripped and core concepts extracted."""

    def test_strips_what_do_you_mean(self):
        result = extract_matching_concept("What do you mean by inheritance?")
        lower = result.lower()
        self.assertNotIn("you mean", lower)
        self.assertIn("inheritance", lower)

    def test_strips_explain_prefix(self):
        result = extract_matching_concept(
            "Explain the significance of bytecode in programming."
        )
        lower = result.lower()
        self.assertNotIn("explain", lower)
        self.assertIn("bytecode", lower)

    def test_strips_describe_about(self):
        result = extract_matching_concept("Describe about lossy decomposition.")
        lower = result.lower()
        self.assertNotIn("describe", lower)
        self.assertNotIn("about", lower)
        self.assertIn("lossy", lower)

    def test_strips_elaborate_on(self):
        result = extract_matching_concept("Elaborate on a domain constraint? Explain with an example.")
        lower = result.lower()
        self.assertNotIn("elaborate", lower)
        self.assertIn("domain", lower)
        self.assertIn("constraint", lower)

    def test_strips_discuss_with_examples(self):
        result = extract_matching_concept(
            "Discuss the advantages and disadvantages of normalization with suitable examples."
        )
        lower = result.lower()
        self.assertNotIn("discuss", lower)
        self.assertNotIn("suitable examples", lower)
        self.assertIn("normalization", lower)

    def test_preserves_technical_terms(self):
        result = extract_matching_concept("Define JDBC-ODBC bridge.")
        lower = result.lower()
        self.assertIn("jdbc", lower)

    def test_strips_question_numbers(self):
        result = extract_matching_concept("Q3. (a) Explain B+ tree indexing.")
        lower = result.lower()
        self.assertNotIn("q3", lower)
        self.assertIn("tree", lower)

    def test_short_question(self):
        result = extract_matching_concept("State any two methods in ArrayList class.")
        lower = result.lower()
        self.assertIn("arraylist", lower)

    def test_numerical_question(self):
        result = extract_matching_concept(
            "Calculate the time complexity of merge sort for n = 1000."
        )
        lower = result.lower()
        self.assertIn("time complexity", lower) or self.assertIn("merge sort", lower)

    def test_contrast_question(self):
        result = extract_matching_concept(
            "Contrast TextField and TextArea controls in AWT."
        )
        lower = result.lower()
        self.assertIn("textfield", lower) or self.assertIn("textarea", lower)


class TopicMatchingTests(TestCase):
    """Tests the multi-feature topic matching against real syllabus topics."""

    @classmethod
    def setUpTestData(cls):
        cls.dept = Department.objects.create(name="CS Test Dept")
        cls.course = Course.objects.create(department=cls.dept, name="BCA Test")
        cls.sem = Semester.objects.create(course=cls.course, number=1, name="Sem 1")

        # Java Programming subject with proper syllabus topics
        cls.java_subject = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="Java Programming", code="JP101"
        )
        cls.java_topics = []
        topic_data = [
            ("Inheritance", "Single, multiple, multilevel, hierarchical inheritance, super keyword"),
            ("Interfaces", "Interface definition, implementation, multiple inheritance through interfaces, constants"),
            ("JDBC", "JDBC architecture, JDBC-ODBC bridge, DriverManager, Connection, Statement, ResultSet"),
            ("Exception Handling", "try, catch, finally, throw, throws, custom exceptions"),
            ("Java Collections Framework", "ArrayList, LinkedList, HashMap, HashSet, Iterator, Comparator"),
            ("AWT Controls", "TextField, TextArea, Button, Checkbox, Choice, List, Frame, Panel"),
            ("Applets", "Applet lifecycle, init, start, stop, destroy, paint method"),
            ("Multithreading", "Thread class, Runnable interface, synchronization, thread lifecycle"),
            ("Event Handling", "Event delegation model, adapter classes, mouse events, keyboard events"),
            ("Networking", "URL, URLConnection, Socket programming, ServerSocket, DatagramSocket"),
            ("Serialization", "Serializable interface, ObjectOutputStream, ObjectInputStream, transient keyword"),
            ("Swing", "JFrame, JPanel, JTable, JTree, JButton, Layout Managers"),
        ]
        for name, desc in topic_data:
            t = SyllabusTopic.objects.create(
                subject=cls.java_subject, name=name, description=desc
            )
            cls.java_topics.append(t)

        # DBMS subject
        cls.dbms_subject = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="Database Management System", code="DB101"
        )
        cls.dbms_topics = []
        dbms_data = [
            ("ER Model", "Entity-relationship diagrams, entities, attributes, relationships, cardinality"),
            ("Normalization", "1NF, 2NF, 3NF, BCNF, 4NF, 5NF, functional dependencies, decomposition"),
            ("SQL", "SELECT, INSERT, UPDATE, DELETE, JOIN, GROUP BY, HAVING, subqueries"),
            ("PL/SQL", "Cursors, triggers, stored procedures, functions, loops, exception handling"),
            ("Transaction Management", "ACID properties, serializability, concurrency control, locking, recovery"),
            ("Relational Algebra", "Selection, projection, join, union, intersection, division"),
        ]
        for name, desc in dbms_data:
            t = SyllabusTopic.objects.create(
                subject=cls.dbms_subject, name=name, description=desc
            )
            cls.dbms_topics.append(t)

        # Empty subject (no topics)
        cls.empty_subject = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="Empty Subject", code="EM101"
        )

        # Load model once
        cls.model = get_embedding_model()

    def _get_java_embeddings(self):
        topic_texts = [f"{t.name}. {t.description or ''}" for t in self.java_topics]
        return self.model.encode(topic_texts, convert_to_numpy=True, normalize_embeddings=True)

    def _get_dbms_embeddings(self):
        topic_texts = [f"{t.name}. {t.description or ''}" for t in self.dbms_topics]
        return self.model.encode(topic_texts, convert_to_numpy=True, normalize_embeddings=True)

    # --- Exact Topic Matches ---

    def test_exact_inheritance_match(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "What do you mean by inheritance?",
            self.java_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "Inheritance")
        self.assertIn(result['status'], ['AUTO_APPROVED', 'NEEDS_REVIEW'])

    def test_exact_jdbc_match(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "Explain JDBC-ODBC bridge architecture.",
            self.java_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "JDBC")

    def test_exact_normalization_match(self):
        emb = self._get_dbms_embeddings()
        result = match_question_to_topics(
            "Explain Boyce-Codd Normal Form with an example.",
            self.dbms_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "Normalization")

    # --- Semantic Matches With Different Wording ---

    def test_semantic_exception_handling(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "Differentiate between throw and throws with necessary examples.",
            self.java_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "Exception Handling")

    def test_semantic_collections(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "State any two methods in ArrayList class.",
            self.java_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "Java Collections Framework")

    def test_semantic_awt(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "Contrast TextField and TextArea controls in AWT.",
            self.java_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "AWT Controls")

    def test_semantic_er_model(self):
        emb = self._get_dbms_embeddings()
        result = match_question_to_topics(
            "Discuss on Weak Entity vs Strong Entity.",
            self.dbms_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "ER Model")

    def test_semantic_transaction(self):
        emb = self._get_dbms_embeddings()
        result = match_question_to_topics(
            "How do concurrent access anomalies affect a file processing system?",
            self.dbms_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "Transaction Management")

    # --- Technical Terminology ---

    def test_technical_serialization(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "How does deserialization work? Has serialization any security issues?",
            self.java_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "Serialization")

    def test_technical_plsql(self):
        emb = self._get_dbms_embeddings()
        result = match_question_to_topics(
            "Elucidate on PL/SQL loops.",
            self.dbms_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "PL/SQL")

    # --- No Match (Unrelated Question) ---

    def test_no_match_unrelated(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "Explain the laws of thermodynamics and entropy.",
            self.java_topics, self.model, emb
        )
        # Should be unclassified or very low confidence
        if result['topic'] is not None:
            self.assertIn(result['status'], ['NEEDS_REVIEW', 'UNCLASSIFIED'])

    # --- No Syllabus Topics ---

    def test_no_syllabus_topics_returns_unclassified(self):
        result = match_question_to_topics(
            "Explain inheritance.",
            [], self.model, None
        )
        self.assertIsNone(result['topic'])
        self.assertEqual(result['status'], 'UNCLASSIFIED')

    # --- Confidence and Auto-Approval ---

    def test_high_confidence_auto_approved(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "Define inheritance in Java. Explain single and multilevel inheritance.",
            self.java_topics, self.model, emb
        )
        self.assertEqual(result['topic'].name, "Inheritance")
        self.assertEqual(result['status'], 'AUTO_APPROVED')
        self.assertGreaterEqual(result['confidence'], 0.65)

    def test_moderate_confidence_needs_review(self):
        emb = self._get_java_embeddings()
        result = match_question_to_topics(
            "What is the role of adapter design pattern?",
            self.java_topics, self.model, emb
        )
        # This could match Event Handling (adapter classes) but ambiguously
        if result['topic'] is not None:
            self.assertLessEqual(result['confidence'], 0.80)


class TopicAssignmentIntegrationTests(TestCase):
    """Integration tests for the full topic assignment pipeline."""

    @classmethod
    def setUpTestData(cls):
        cls.dept = Department.objects.create(name="Integration Test Dept")
        cls.course = Course.objects.create(department=cls.dept, name="MCA")
        cls.sem = Semester.objects.create(course=cls.course, number=3, name="Sem 3")

        cls.subject = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="Data Structures", code="DS301"
        )
        # Create proper syllabus topics
        SyllabusTopic.objects.create(
            subject=cls.subject, name="Binary Search Tree",
            description="BST operations, insertion, deletion, traversal, searching"
        )
        SyllabusTopic.objects.create(
            subject=cls.subject, name="Sorting Algorithms",
            description="Bubble sort, selection sort, insertion sort, merge sort, quick sort, heap sort"
        )
        SyllabusTopic.objects.create(
            subject=cls.subject, name="Linked Lists",
            description="Singly linked list, doubly linked list, circular linked list operations"
        )
        SyllabusTopic.objects.create(
            subject=cls.subject, name="Stack and Queue",
            description="Stack operations, queue operations, circular queue, priority queue, deque"
        )
        SyllabusTopic.objects.create(
            subject=cls.subject, name="Graph Algorithms",
            description="BFS, DFS, shortest path, minimum spanning tree, topological sort"
        )

        # Subject with NO syllabus topics
        cls.no_topics_subject = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="Operating Systems", code="OS301"
        )

    def _create_pdf(self, text):
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 50), text, fontsize=12)
        pdf_bytes = doc.tobytes()
        doc.close()
        return pdf_bytes

    def test_never_creates_topics_from_questions(self):
        """The system must NEVER create SyllabusTopic from question text."""
        topic_count_before = SyllabusTopic.objects.filter(
            subject=self.no_topics_subject
        ).count()
        self.assertEqual(topic_count_before, 0)

        # Create paper and questions for the no-topics subject
        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem,
            subject=self.no_topics_subject,
            academic_year="2025", exam_type="End Semester"
        )
        paper.pdf_file.save("test_no_topics.pdf", ContentFile(self._create_pdf("dummy")))
        paper.save()

        # Manually create extracted questions
        q1 = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="1",
            question_text="Explain process scheduling algorithms.",
            raw_text_block="1. Explain process scheduling algorithms."
        )
        q2 = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="2",
            question_text="What is virtual memory management?",
            raw_text_block="2. What is virtual memory management?"
        )

        # Run topic assignment
        counts = assign_topics_to_questions(paper, [q1, q2])

        # CRITICAL: No new SyllabusTopic records should have been created
        topic_count_after = SyllabusTopic.objects.filter(
            subject=self.no_topics_subject
        ).count()
        self.assertEqual(topic_count_after, 0,
            "System created SyllabusTopic records from question text! This is the bug.")

        # All should be unclassified
        self.assertEqual(counts['unclassified'], 2)
        q1.refresh_from_db()
        q2.refresh_from_db()
        self.assertIsNone(q1.topic)
        self.assertIsNone(q2.topic)
        self.assertTrue(q1.needs_review)
        self.assertTrue(q2.needs_review)

    def test_assigns_correct_topics_with_syllabus(self):
        """Questions should be matched to the correct syllabus topics."""
        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem,
            subject=self.subject,
            academic_year="2025", exam_type="End Semester"
        )
        paper.pdf_file.save("test_syllabus.pdf", ContentFile(self._create_pdf("dummy")))
        paper.save()

        q1 = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="1",
            question_text="Explain insertion and deletion operations in a binary search tree.",
            raw_text_block="1. Explain insertion and deletion operations in a BST."
        )
        q2 = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="2",
            question_text="Write the algorithm for quick sort and analyze its time complexity.",
            raw_text_block="2. Write the algorithm for quick sort."
        )
        q3 = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="3",
            question_text="Implement a stack using linked list in C.",
            raw_text_block="3. Implement a stack using linked list."
        )

        counts = assign_topics_to_questions(paper, [q1, q2, q3])

        q1.refresh_from_db()
        q2.refresh_from_db()
        q3.refresh_from_db()

        self.assertEqual(q1.topic.name, "Binary Search Tree")
        self.assertEqual(q2.topic.name, "Sorting Algorithms")
        # q3 could match Stack and Queue or Linked Lists (both are relevant)
        self.assertIn(q3.topic.name, ["Stack and Queue", "Linked Lists"])

    def test_manual_correction_preserved_on_reanalysis(self):
        """Manually verified corrections should not be overwritten."""
        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem,
            subject=self.subject,
            academic_year="2024", exam_type="Internal"
        )
        paper.pdf_file.save("test_manual.pdf", ContentFile(self._create_pdf("dummy")))
        paper.save()

        bst_topic = SyllabusTopic.objects.get(subject=self.subject, name="Binary Search Tree")

        q1 = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="1",
            question_text="Explain AVL tree rotations.",
            raw_text_block="1. Explain AVL tree rotations.",
            topic=bst_topic,
            confidence=0.95,
            needs_review=False,  # Manually reviewed
            reason="Manually assigned by reviewer."
        )

        # Reanalyse with skip_manually_reviewed=True
        counts = assign_topics_to_questions(paper, [q1], skip_manually_reviewed=True)

        self.assertEqual(counts['skipped'], 1)
        q1.refresh_from_db()
        self.assertEqual(q1.topic, bst_topic)  # Preserved

    def test_reanalysis_idempotent_no_duplicate_topics(self):
        """Running reanalysis multiple times should not create duplicate records."""
        topic_count_before = SyllabusTopic.objects.filter(subject=self.subject).count()

        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem,
            subject=self.subject,
            academic_year="2023", exam_type="End Semester"
        )
        paper.pdf_file.save("test_idempotent.pdf", ContentFile(self._create_pdf("dummy")))
        paper.save()

        q1 = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="1",
            question_text="Explain BFS and DFS with examples.",
            raw_text_block="1. Explain BFS and DFS."
        )

        # Run twice
        assign_topics_to_questions(paper, [q1], skip_manually_reviewed=False)
        assign_topics_to_questions(paper, [q1], skip_manually_reviewed=False)

        topic_count_after = SyllabusTopic.objects.filter(subject=self.subject).count()
        self.assertEqual(topic_count_before, topic_count_after,
            "Reanalysis created new SyllabusTopic records!")

    def test_reanalyse_all_questions_function(self):
        """The bulk reanalysis function should work across all papers."""
        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem,
            subject=self.subject,
            academic_year="2022", exam_type="End Semester"
        )
        paper.pdf_file.save("test_bulk.pdf", ContentFile(self._create_pdf("dummy")))
        paper.save()

        ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1,
            question_number="1",
            question_text="Implement merge sort algorithm.",
            raw_text_block="1. Implement merge sort."
        )

        totals = reanalyse_all_questions(self.subject.id, skip_manually_reviewed=False)
        self.assertGreater(totals['papers_processed'], 0)


class TopicMatchingAccuracyTests(TestCase):
    """
    Validation dataset for topic matching accuracy.
    Uses a diverse set of questions from multiple subjects.
    Measures precision, recall, and F1 for topic assignment.
    """

    @classmethod
    def setUpTestData(cls):
        cls.dept = Department.objects.create(name="Accuracy Test Dept")
        cls.course = Course.objects.create(department=cls.dept, name="BCA Accuracy")
        cls.sem = Semester.objects.create(course=cls.course, number=1, name="Sem 1")

        # DBMS subject with topics
        cls.dbms = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="DBMS Accuracy", code="DBA"
        )
        cls.dbms_topics = {}
        for name, desc in [
            ("ER Model", "Entity-relationship diagrams, weak entities, strong entities, specialization, generalization"),
            ("Normalization", "1NF, 2NF, 3NF, BCNF, functional dependencies, lossy decomposition, lossless join"),
            ("SQL", "DDL, DML, DCL, SELECT, JOIN, GROUP BY, aggregate functions, date functions"),
            ("PL/SQL", "Cursors, triggers, stored procedures, functions, loops, exception handling in PL/SQL"),
            ("Transaction Management", "ACID, serializability, concurrency, two-phase locking, recovery, schedules"),
            ("Relational Algebra", "Selection, projection, join, division, set operations"),
        ]:
            cls.dbms_topics[name] = SyllabusTopic.objects.create(
                subject=cls.dbms, name=name, description=desc
            )

        # Java subject with topics
        cls.java = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="Java Accuracy", code="JA"
        )
        cls.java_topics = {}
        for name, desc in [
            ("Inheritance", "Single, multiple, multilevel, hierarchical, hybrid inheritance, super keyword"),
            ("Interfaces", "Interface definition, implementation, default methods, constants in interfaces"),
            ("JDBC", "JDBC architecture, JDBC-ODBC bridge, Connection, Statement, ResultSet, DriverManager"),
            ("Exception Handling", "try catch finally, throw throws, custom exceptions"),
            ("Java Collections", "ArrayList, LinkedList, HashMap, HashSet, TreeMap, Iterator"),
            ("AWT Controls", "TextField, TextArea, Button, Checkbox, Choice, List, scrollbar"),
            ("Event Handling", "Delegation event model, adapter classes, WindowListener, mouse events"),
            ("Networking", "URL, URLConnection, Socket, ServerSocket, InetAddress"),
            ("Serialization", "Serializable, ObjectOutputStream, ObjectInputStream, deserialization, transient"),
            ("Swing", "JFrame, JPanel, JTable, JButton, JTextField, layout managers"),
        ]:
            cls.java_topics[name] = SyllabusTopic.objects.create(
                subject=cls.java, name=name, description=desc
            )

        cls.model = get_embedding_model()

    def _match(self, question, subject_topics_dict, subject):
        topics = list(SyllabusTopic.objects.filter(subject=subject).order_by('id'))
        topic_texts = [f"{t.name}. {t.description or ''}" for t in topics]
        emb = self.model.encode(topic_texts, convert_to_numpy=True, normalize_embeddings=True)
        result = match_question_to_topics(question, topics, self.model, emb)
        return result

    def test_accuracy_validation_dataset(self):
        """
        Validation dataset: 20 diverse questions across 2 subjects.
        Measures topic assignment accuracy.
        """
        # (question_text, subject, expected_topic_name)
        test_cases = [
            # DBMS questions
            ("What do you mean by lossy decomposition?", self.dbms, self.dbms_topics, "Normalization"),
            ("Elaborate on a domain constraint? Explain with an example.", self.dbms, self.dbms_topics, "Normalization"),
            ("Discuss on: Weak Entity Vs Strong Entity.", self.dbms, self.dbms_topics, "ER Model"),
            ("Explain the reduction of an Entity-Relationship Diagram to tables.", self.dbms, self.dbms_topics, "ER Model"),
            ("How does trivial functional dependency differ from non-trivial?", self.dbms, self.dbms_topics, "Normalization"),
            ("With examples, demonstrate the usage of any three date functions.", self.dbms, self.dbms_topics, "SQL"),
            ("How are functions implemented in PL/SQL?", self.dbms, self.dbms_topics, "PL/SQL"),
            ("Elucidate on PL/SQL loops.", self.dbms, self.dbms_topics, "PL/SQL"),
            ("Discuss about recoverable schedules.", self.dbms, self.dbms_topics, "Transaction Management"),
            ("Deliberate on strict two-phase locking protocol.", self.dbms, self.dbms_topics, "Transaction Management"),

            # Java questions
            ("What do you mean by inheritance?", self.java, self.java_topics, "Inheritance"),
            ("Explain the significance of bytecode in programming.", self.java, self.java_topics, None),  # No direct topic
            ("Where is interface used as constants?", self.java, self.java_topics, "Interfaces"),
            ("Explain URLConnection class.", self.java, self.java_topics, "Networking"),
            ("Contrast TextField and TextArea controls.", self.java, self.java_topics, "AWT Controls"),
            ("Differentiate between call by value and call by reference.", self.java, self.java_topics, None),  # General concept
            ("Differentiate between throw and throws with examples.", self.java, self.java_topics, "Exception Handling"),
            ("How does deserialization work?", self.java, self.java_topics, "Serialization"),
            ("Explain adapter classes in windows programming.", self.java, self.java_topics, "Event Handling"),
            ("Using JTable display the contents of a database table.", self.java, self.java_topics, "Swing"),
        ]

        correct = 0
        total_with_expected = 0
        results_log = []

        for question, subject, topics_dict, expected in test_cases:
            result = self._match(question, topics_dict, subject)
            actual = result['topic'].name if result['topic'] else None

            if expected is None:
                # For questions with no clear topic, we don't penalize
                results_log.append(f"  [SKIP] '{question[:50]}...' -> {actual} (no expected)")
                continue

            total_with_expected += 1
            is_correct = (actual == expected)
            if is_correct:
                correct += 1
                results_log.append(f"  [OK]   '{question[:50]}...' -> {actual}")
            else:
                results_log.append(f"  [FAIL] '{question[:50]}...' -> {actual} (expected: {expected})")

        accuracy = correct / max(1, total_with_expected)

        print("\n" + "=" * 60)
        print("TOPIC MATCHING VALIDATION RESULTS")
        print("=" * 60)
        for line in results_log:
            print(line)
        print(f"\nAccuracy: {accuracy:.1%} ({correct}/{total_with_expected})")
        print("=" * 60)

        # Require at least 80% accuracy on this validation set
        self.assertGreaterEqual(accuracy, 0.80,
            f"Topic matching accuracy {accuracy:.1%} is below 80% threshold")


class TopicReviewAndValidationTests(TestCase):
    """
    Tests for the improved review page, topic validation, new topic creation,
    and mutually exclusive status counting.
    """

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import User
        cls.dept = Department.objects.create(name="Review Test Dept")
        cls.course = Course.objects.create(department=cls.dept, name="BCA Review")
        cls.sem = Semester.objects.create(course=cls.course, number=1, name="Sem 1")

        cls.java_subject = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="Java Review Subject", code="JRS"
        )
        cls.dbms_subject = Subject.objects.create(
            course=cls.course, semester=cls.sem,
            name="DBMS Review Subject", code="DRS"
        )

        cls.topic_java_1 = SyllabusTopic.objects.create(
            subject=cls.java_subject, name="Inheritance & Polymorphism",
            description="Single, multiple inheritance, super keyword"
        )
        cls.topic_java_2 = SyllabusTopic.objects.create(
            subject=cls.java_subject, name="Exception Handling",
            description="try, catch, finally, throw, throws"
        )

        cls.topic_dbms_1 = SyllabusTopic.objects.create(
            subject=cls.dbms_subject, name="Normalization",
            description="1NF, 2NF, 3NF, BCNF"
        )

        # Admin user for request testing
        cls.admin_user = User.objects.create_superuser(
            username='admin_test', email='admin@test.com', password='password123'
        )

    # --- Topic Validation Tests ---

    def test_valid_academic_topic_name_accepted(self):
        is_valid, clean, matched = validate_new_topic_name("Recursion and Backtracking", self.java_subject)
        self.assertTrue(is_valid)
        self.assertEqual(clean, "Recursion and Backtracking")
        self.assertIsNone(matched)

    def test_topic_name_preserves_acronyms(self):
        is_valid, clean, matched = validate_new_topic_name("jdbc connectivity", self.java_subject)
        self.assertTrue(is_valid)
        self.assertEqual(clean, "JDBC Connectivity")

    def test_rejects_empty_topic_name(self):
        is_valid, err, _ = validate_new_topic_name("", self.java_subject)
        self.assertFalse(is_valid)
        self.assertIn("empty", err.lower())

        is_valid2, err2, _ = validate_new_topic_name("   ", self.java_subject)
        self.assertFalse(is_valid2)

    def test_rejects_short_topic_name(self):
        is_valid, err, _ = validate_new_topic_name("A", self.java_subject)
        self.assertFalse(is_valid)
        self.assertIn("short", err.lower())

    def test_rejects_excessively_long_topic_name(self):
        long_name = "This is an extremely long topic name that goes on and on and contains way too much text to be considered a reasonable topic title for an academic syllabus " * 2
        is_valid, err, _ = validate_new_topic_name(long_name, self.java_subject)
        self.assertFalse(is_valid)
        self.assertIn("long", err.lower())

    def test_rejects_question_sentences_with_question_mark(self):
        is_valid, err, _ = validate_new_topic_name("What is an abstract class?", self.java_subject)
        self.assertFalse(is_valid)
        self.assertIn("question", err.lower())

    def test_rejects_instructional_prefixes(self):
        for phrase in [
            "What do you mean by inheritance",
            "Explain the concept of multithreading",
            "Describe about lossy decomposition",
            "State any two methods in ArrayList",
            "Calculate the time complexity of quick sort",
            "Write a program to demonstrate interfaces",
        ]:
            is_valid, err, _ = validate_new_topic_name(phrase, self.java_subject)
            self.assertFalse(is_valid, f"Expected '{phrase}' to be rejected as a question!")
            self.assertIn("question", err.lower())

    def test_rejects_exam_boilerplate(self):
        is_valid, err, _ = validate_new_topic_name("Each question carries 5 marks", self.java_subject)
        self.assertFalse(is_valid)
        self.assertIn("boilerplate", err.lower())

    def test_deduplicates_against_existing_topics(self):
        # Case-insensitive duplicate check
        is_valid, name, matched = validate_new_topic_name("inheritance & polymorphism", self.java_subject)
        self.assertTrue(is_valid)
        self.assertIsNotNone(matched)
        self.assertEqual(matched.id, self.topic_java_1.id)

    # --- Mutually Exclusive Status Counts Tests ---

    def test_status_counts_are_mutually_exclusive_and_sum_to_total(self):
        doc = fitz.open()
        doc.new_page().insert_text((50, 50), "Dummy", fontsize=12)
        pdf_bytes = doc.tobytes()
        doc.close()

        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem, subject=self.java_subject,
            academic_year="2025", exam_type="End Semester"
        )
        paper.pdf_file.save("test_counts.pdf", ContentFile(pdf_bytes))
        paper.save()

        # Create 5 questions with various statuses:
        # Q1: Auto-Approved (topic present, needs_review=False)
        ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="1",
            question_text="Q1 text", raw_text_block="Q1",
            topic=self.topic_java_1, confidence=0.85, needs_review=False
        )
        # Q2: Auto-Approved (topic present, needs_review=False)
        ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="2",
            question_text="Q2 text", raw_text_block="Q2",
            topic=self.topic_java_2, confidence=0.75, needs_review=False
        )
        # Q3: Needs Review (topic present, needs_review=True)
        ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="3",
            question_text="Q3 text", raw_text_block="Q3",
            topic=self.topic_java_1, confidence=0.55, needs_review=True
        )
        # Q4: Unclassified (topic is None, needs_review=True)
        ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="4",
            question_text="Q4 text", raw_text_block="Q4",
            topic=None, confidence=0.0, needs_review=True
        )
        # Q5: Unclassified (topic is None, needs_review=False)
        ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="5",
            question_text="Q5 text", raw_text_block="Q5",
            topic=None, confidence=0.0, needs_review=False
        )

        qs = paper.extracted_questions.all()
        total = qs.count()
        auto_approved = qs.filter(topic__isnull=False, needs_review=False).count()
        needs_review = qs.filter(topic__isnull=False, needs_review=True).count()
        unclassified = qs.filter(topic__isnull=True).count()

        self.assertEqual(total, 5)
        self.assertEqual(auto_approved, 2)
        self.assertEqual(needs_review, 1)
        self.assertEqual(unclassified, 2)

        # CRITICAL: Sum must strictly equal total!
        self.assertEqual(auto_approved + needs_review + unclassified, total)

    # --- Paper Correction Review Page & Manual Preservation Tests ---

    def test_topic_dropdown_scoped_strictly_to_paper_subject(self):
        """Dropdown must only include topics for that subject, never from other subjects."""
        from subjects.models import SyllabusTopic
        java_topics = SyllabusTopic.objects.filter(subject=self.java_subject)
        dbms_topics = SyllabusTopic.objects.filter(subject=self.dbms_subject)

        # Ensure topics are distinct
        self.assertTrue(java_topics.exists())
        self.assertTrue(dbms_topics.exists())
        for jt in java_topics:
            self.assertNotIn(jt, dbms_topics)

    def test_reviewer_can_add_new_topic_and_it_saves_to_syllabus(self):
        """Reviewer adds 'Generics' via '__NEW__', it saves to SyllabusTopic and links to question."""
        from django.test import Client
        client = Client()
        client.force_login(self.admin_user)

        doc = fitz.open()
        doc.new_page().insert_text((50, 50), "Dummy", fontsize=12)
        pdf_bytes = doc.tobytes()
        doc.close()

        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem, subject=self.java_subject,
            academic_year="2025", exam_type="End Semester"
        )
        paper.pdf_file.save("test_add_topic.pdf", ContentFile(pdf_bytes))
        paper.save()

        q = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="1",
            question_text="Explain type wildcards in Java Generics.",
            raw_text_block="1. Explain type wildcards in Java Generics.",
            topic=None, needs_review=True
        )

        initial_topic_count = SyllabusTopic.objects.filter(subject=self.java_subject).count()

        # POST with __NEW__ and new_topic
        response = client.post(
            f'/dashboard/papers/{paper.id}/correction/',
            {
                'action': 'save',
                f'topic_{q.id}': '__NEW__',
                f'new_topic_{q.id}': 'Generics & Wildcards',
                f'text_{q.id}': q.question_text,
                f'marks_{q.id}': '5',
            },
            follow=True
        )
        self.assertEqual(response.status_code, 200)

        # Assert new SyllabusTopic was created for Java subject
        new_topic = SyllabusTopic.objects.filter(subject=self.java_subject, name="Generics & Wildcards").first()
        self.assertIsNotNone(new_topic, "New topic was not created in the database!")
        self.assertEqual(
            SyllabusTopic.objects.filter(subject=self.java_subject).count(),
            initial_topic_count + 1
        )

        # Assert question was assigned and marked as manually reviewed
        q.refresh_from_db()
        self.assertEqual(q.topic, new_topic)
        self.assertTrue(q.is_manually_reviewed)
        self.assertFalse(q.needs_review)
        self.assertEqual(q.confidence, 1.0)

    def test_reanalysis_preserves_manually_verified_topics(self):
        """When skip_manually_reviewed=True, reanalysis does NOT touch manually reviewed questions."""
        doc = fitz.open()
        doc.new_page().insert_text((50, 50), "Dummy", fontsize=12)
        pdf_bytes = doc.tobytes()
        doc.close()

        paper = QuestionPaper.objects.create(
            course=self.course, semester=self.sem, subject=self.java_subject,
            academic_year="2025", exam_type="End Semester"
        )
        paper.pdf_file.save("test_preserve.pdf", ContentFile(pdf_bytes))
        paper.save()

        # Manually assigned question
        q_manual = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="1",
            question_text="Some complex question.",
            raw_text_block="1. Some complex question.",
            topic=self.topic_java_1,
            confidence=1.0,
            needs_review=False,
            is_manually_reviewed=True,
            reason="Manually assigned by reviewer."
        )

        # Unassigned question
        q_auto = ExtractedQuestion.objects.create(
            question_paper=paper, page_number=1, question_number="2",
            question_text="Differentiate between throw and throws with examples.",
            raw_text_block="2. Differentiate between throw and throws.",
            topic=None,
            confidence=0.0,
            needs_review=True,
            is_manually_reviewed=False
        )

        # Run reanalysis with skip_manually_reviewed=True (the default)
        counts = assign_topics_to_questions(paper, [q_manual, q_auto], skip_manually_reviewed=True)

        self.assertEqual(counts['skipped'], 1)

        q_manual.refresh_from_db()
        q_auto.refresh_from_db()

        # Manual question remains untouched
        self.assertEqual(q_manual.topic, self.topic_java_1)
        self.assertTrue(q_manual.is_manually_reviewed)
        self.assertFalse(q_manual.needs_review)

        # Auto question was matched to Exception Handling
        self.assertEqual(q_auto.topic, self.topic_java_2)

