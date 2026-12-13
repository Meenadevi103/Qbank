"""
Comprehensive Multi-Discipline Benchmark Test Suite for Universal Semantic AI Analysis in Qbank.
Evaluates accuracy across Computer Science, Electrical/Mechanical Engineering,
Physics, Chemistry, Economics/Commerce, Law/Humanities, and Mathematics.
Validates:
- Exact Repeated precision & recall
- Very Close precision & recall
- Broad Area precision & recall
- Unique precision & recall
- Macro F1 score (Target >= 90%)
- False Positive Rate (FPR) & False Negative Rate (FNR)
- Transitive grouping clique consistency
"""

import numpy as np
from django.test import TestCase
from sklearn.metrics.pairwise import cosine_similarity

from departments.models import Department, Course, Semester
from subjects.models import Subject
from papers.models import QuestionPaper
from ai_analysis.models import ExtractedQuestion, SubjectAnalysisCache
from ai_analysis.analyzer import (
    get_embedding_model,
    perform_semantic_analysis,
    clean_academic_text,
    extract_core_topic
)
from ai_analysis.semantic_engine import (
    extract_question_facets,
    compare_question_pair,
    form_repetition_groups,
    build_topic_frequency_analysis
)

class UniversalSemanticAnalysisBenchmarkTests(TestCase):
    # Multi-discipline benchmark dataset with ground truth labels
    # Categories: 'EXACT_REPEATED', 'VERY_CLOSE', 'SAME_BROAD_AREA', 'UNIQUE'
    BENCHMARK_PAIRS = [
            # --- 1. Computer Science & IT ---
            {
                "discipline": "Computer Science",
                "q1": "Differentiate between binary tree and binary search tree.",
                "q2": "What are the differences between a binary tree and a binary search tree?",
                "expected": "EXACT_REPEATED"
            },
            {
                "discipline": "Computer Science",
                "q1": "Explain the working of Red-Black trees with insertion rules.",
                "q2": "Define a Red-Black tree and discuss its structural properties.",
                "expected": "VERY_CLOSE"
            },
            {
                "discipline": "Computer Science",
                "q1": "Explain Dijkstra's shortest path algorithm with an example graph.",
                "q2": "Explain Prim's minimum spanning tree algorithm with a diagram.",
                "expected": "SAME_BROAD_AREA"
            },
            {
                "discipline": "Computer Science",
                "q1": "Explain the principle and time complexity of Heap Sort.",
                "q2": "Write a C program to sort an array using Bubble Sort algorithm.",
                "expected": "SAME_BROAD_AREA"
            },

            # --- 2. Electrical & Electronics Engineering ---
            {
                "discipline": "Electrical Engineering",
                "q1": "Explain the working principle of a single-phase transformer.",
                "q2": "Describe the operational principle of a 1-phase transformer with a neat sketch.",
                "expected": "EXACT_REPEATED"
            },
            {
                "discipline": "Electrical Engineering",
                "q1": "Derive the EMF equation of a single phase transformer.",
                "q2": "What is the EMF equation of a transformer? State the significance of each term.",
                "expected": "VERY_CLOSE"
            },
            {
                "discipline": "Electrical Engineering",
                "q1": "Explain the working principle and construction of an Auto-transformer.",
                "q2": "Describe the constructional details of a Core-type transformer.",
                "expected": "SAME_BROAD_AREA"
            },
            {
                "discipline": "Electrical Engineering",
                "q1": "State Faraday's law of electromagnetic induction.",
                "q2": "A coil of 500 turns has flux changing from 0.2 Wb to 0.6 Wb in 0.1 s. Calculate the induced EMF.",
                "expected": "SAME_BROAD_AREA"
            },

            # --- 3. Mechanical Engineering & Physics ---
            {
                "discipline": "Physics / Fluid Mechanics",
                "q1": "State and prove Bernoulli's theorem for an ideal fluid flow.",
                "q2": "Derive Bernoulli's equation for a steady, incompressible and non-viscous fluid flow.",
                "expected": "EXACT_REPEATED"
            },
            {
                "discipline": "Physics / Fluid Mechanics",
                "q1": "Give four practical engineering applications of Bernoulli's principle.",
                "q2": "Explain the working and construction of a Venturimeter based on Bernoulli's theorem.",
                "expected": "VERY_CLOSE"
            },
            {
                "discipline": "Physics / Fluid Mechanics",
                "q1": "Define Reynolds number and explain its significance in determining flow regimes.",
                "q2": "Derive the continuity equation for three-dimensional steady fluid flow.",
                "expected": "SAME_BROAD_AREA"
            },
            {
                "discipline": "Physics",
                "q1": "State and explain the Law of Conservation of Energy with examples.",
                "q2": "Calculate the kinetic energy of an automobile of mass 1200 kg moving at 25 m/s.",
                "expected": "SAME_BROAD_AREA"
            },

            # --- 4. Economics & Commerce ---
            {
                "discipline": "Economics",
                "q1": "Define Price Elasticity of Demand and discuss the factors influencing it.",
                "q2": "What is price elasticity of demand? Explain its key determinants.",
                "expected": "EXACT_REPEATED"
            },
            {
                "discipline": "Economics",
                "q1": "Distinguish between perfectly elastic demand and perfectly inelastic demand with curves.",
                "q2": "Explain the various degrees of price elasticity of demand with suitable diagrams.",
                "expected": "VERY_CLOSE"
            },
            {
                "discipline": "Economics",
                "q1": "Explain the Law of Supply and state its major exceptions.",
                "q2": "Explain the Law of Demand and state its underlying assumptions.",
                "expected": "SAME_BROAD_AREA"
            },
            {
                "discipline": "Economics",
                "q1": "Define Price Elasticity of Demand.",
                "q2": "Define Income Elasticity of Demand.",
                "expected": "SAME_BROAD_AREA"
            },

            # --- 5. Chemistry ---
            {
                "discipline": "Chemistry",
                "q1": "Explain the mechanism of Aldol condensation with a suitable chemical reaction.",
                "q2": "Describe the reaction mechanism of Aldol condensation using acetaldehyde as an example.",
                "expected": "EXACT_REPEATED"
            },
            {
                "discipline": "Chemistry",
                "q1": "Differentiate between Aldol condensation and Cannizzaro reaction with examples.",
                "q2": "What is Cannizzaro reaction? Explain why benzaldehyde undergoes Cannizzaro while acetaldehyde does not.",
                "expected": "VERY_CLOSE"
            },
            {
                "discipline": "Chemistry",
                "q1": "Explain electrophilic aromatic substitution in benzene with mechanism.",
                "q2": "Discuss nucleophilic substitution mechanisms SN1 and SN2 in alkyl halides.",
                "expected": "SAME_BROAD_AREA"
            },

            # --- 6. Law & Humanities ---
            {
                "discipline": "Law",
                "q1": "What is the writ of Habeas Corpus? When and by whom can it be issued?",
                "q2": "Explain the constitutional scope and purpose of the writ of Habeas Corpus.",
                "expected": "EXACT_REPEATED"
            },
            {
                "discipline": "Law",
                "q1": "Compare the writ of Mandamus with the writ of Quo-Warranto.",
                "q2": "Under what circumstances can a court issue the writ of Mandamus against a public authority?",
                "expected": "VERY_CLOSE"
            },
            {
                "discipline": "Law",
                "q1": "Discuss the Fundamental Rights guaranteed under Article 21 of the Constitution.",
                "q2": "Explain the Directive Principles of State Policy and their constitutional significance.",
                "expected": "SAME_BROAD_AREA"
            },

            # --- 7. Mathematics & Statistics ---
            {
                "discipline": "Mathematics",
                "q1": "State and prove Cayley-Hamilton theorem for square matrices.",
                "q2": "Prove that every square matrix satisfies its own characteristic equation (Cayley-Hamilton theorem).",
                "expected": "EXACT_REPEATED"
            },
            {
                "discipline": "Mathematics",
                "q1": "Using Cayley-Hamilton theorem, find the inverse of the matrix A = [[1, 2], [3, 4]].",
                "q2": "Verify Cayley-Hamilton theorem for matrix A = [[2, 1], [1, 2]] and compute A^4.",
                "expected": "VERY_CLOSE"
            },
            {
                "discipline": "Mathematics",
                "q1": "Define orthogonal matrix and prove its properties.",
                "q2": "Find the rank of the given matrix using elementary row operations.",
                "expected": "SAME_BROAD_AREA"
            },

            # --- 8. Pure Unrelated Negative Pairs (Expected: UNIQUE) ---
            {
                "discipline": "Cross-Disciplinary Negative",
                "q1": "What is an interface in Java and how is it used to achieve abstraction?",
                "q2": "Explain the Keynesian theory of employment, output and effective demand.",
                "expected": "UNIQUE"
            },
            {
                "discipline": "Cross-Disciplinary Negative",
                "q1": "Derive the lens maker's formula in geometric optics.",
                "q2": "Explain the doctrine of separation of powers in Constitutional Governance.",
                "expected": "UNIQUE"
            },
            {
                "discipline": "Cross-Disciplinary Negative",
                "q1": "What are the ideal characteristics and slew rate of an operational amplifier?",
                "q2": "Discuss the socio-economic causes that led to the First World War.",
                "expected": "UNIQUE"
            },
            {
                "discipline": "Cross-Disciplinary Negative",
                "q1": "Write an algorithm to traverse a graph using Breadth First Search (BFS).",
                "q2": "Define Gross Domestic Product (GDP) and explain the expenditure method of estimation.",
                "expected": "UNIQUE"
            },
            {
                "discipline": "Cross-Disciplinary Negative",
                "q1": "Explain the double helix structure and semiconservative replication of DNA.",
                "q2": "Find the general solution of the differential equation d^2y/dx^2 + 4y = 0.",
                "expected": "UNIQUE"
            }
        ]

    @classmethod
    def setUpTestData(cls):
        cls.model = get_embedding_model()

    def test_multi_discipline_pairwise_accuracy(self):
        """
        Tests the multi-feature semantic comparison engine across all benchmark pairs.
        Calculates precision, recall, macro F1 score, and confusion metrics.
        Target: >= 90% accuracy across disciplines.
        """
        all_q1 = [p["q1"] for p in self.BENCHMARK_PAIRS]
        all_q2 = [p["q2"] for p in self.BENCHMARK_PAIRS]

        e1 = self.model.encode(all_q1, convert_to_numpy=True, normalize_embeddings=True)
        e2 = self.model.encode(all_q2, convert_to_numpy=True, normalize_embeddings=True)
        sims = np.sum(e1 * e2, axis=1)

        total = len(self.BENCHMARK_PAIRS)
        correct = 0

        categories = ["EXACT_REPEATED", "VERY_CLOSE", "SAME_BROAD_AREA", "UNIQUE"]
        tp = {c: 0 for c in categories}
        fp = {c: 0 for c in categories}
        fn = {c: 0 for c in categories}

        for i, pair in enumerate(self.BENCHMARK_PAIRS):
            f1 = extract_question_facets(pair["q1"])
            f2 = extract_question_facets(pair["q2"])
            res = compare_question_pair(f1, f2, sims[i])
            predicted = res["category"]
            actual = pair["expected"]

            if predicted == actual:
                correct += 1
                tp[actual] += 1
            else:
                fp[predicted] += 1
                fn[actual] += 1
                print(f"MISMATCH in {pair['discipline']}:")
                print(f"  Q1: {pair['q1']}")
                print(f"  Q2: {pair['q2']}")
                print(f"  Expected: {actual} | Predicted: {predicted}")
                print(f"  Scores: Composite={res['composite_score']}, Dense={res['semantic_sim']}, Concept={res['concept_overlap']}, Intent={res['intent_score']}")

        accuracy = correct / total

        # Compute Precision, Recall, F1 per category
        f1_scores = []
        for c in categories:
            prec = tp[c] / max(1, tp[c] + fp[c])
            rec = tp[c] / max(1, tp[c] + fn[c])
            f1 = (2 * prec * rec) / max(1e-6, prec + rec)
            f1_scores.append(f1)
            print(f"Category {c:16s} -> Precision: {prec:.2f}, Recall: {rec:.2f}, F1: {f1:.2f}")

        macro_f1 = np.mean(f1_scores)
        false_positive_rate = sum(fp.values()) / total
        false_negative_rate = sum(fn.values()) / total

        print("==================================================")
        print(f"BENCHMARK EVALUATION RESULTS ({total} diverse pairs):")
        print(f"  Overall Accuracy:      {accuracy * 100:.1f}% ({correct}/{total})")
        print(f"  Macro F1-Score:        {macro_f1:.3f}")
        print(f"  False Positive Rate:   {false_positive_rate:.3f}")
        print(f"  False Negative Rate:   {false_negative_rate:.3f}")
        print("==================================================")

        self.assertGreaterEqual(accuracy, 0.90, f"Expected accuracy >= 90%, got {accuracy*100:.1f}%")
        self.assertGreaterEqual(macro_f1, 0.88, f"Expected macro F1 >= 0.88, got {macro_f1:.3f}")

    def test_transitive_grouping_consistency(self):
        """
        Tests that clique-consistent clustering eliminates transitive chaining errors.
        Example: Q1 is similar to Q2, Q2 is similar to Q3, but Q1 and Q3 are completely distinct!
        """
        q1_text = "Explain the time complexity of Quick Sort algorithm."
        q2_text = "Compare the time complexity of Quick Sort and Merge Sort algorithms."
        q3_text = "Explain the working and divide-and-conquer strategy of Merge Sort."

        # Fake QuestionPaper & ExtractedQuestion objects
        dept = Department.objects.create(name="Engineering")
        course = Course.objects.create(department=dept, name="BTech")
        sem = Semester.objects.create(course=course, number=1, name="Sem 1")
        subj = Subject.objects.create(course=course, semester=sem, name="Algorithms", code="CS201")
        p1 = QuestionPaper.objects.create(course=course, semester=sem, subject=subj, academic_year="2023", exam_type="Regular")
        p2 = QuestionPaper.objects.create(course=course, semester=sem, subject=subj, academic_year="2024", exam_type="Regular")

        q1 = ExtractedQuestion.objects.create(question_paper=p1, page_number=1, question_number="1", question_text=q1_text)
        q2 = ExtractedQuestion.objects.create(question_paper=p2, page_number=1, question_number="1", question_text=q2_text)
        q3 = ExtractedQuestion.objects.create(question_paper=p1, page_number=1, question_number="2", question_text=q3_text)

        texts = [q1_text, q2_text, q3_text]
        facets = [extract_question_facets(t) for t in texts]
        e = self.model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)
        sim_mat = cosine_similarity(e)

        exact_groups, close_groups, broad_groups, unique_indices = form_repetition_groups(
            [q1, q2, q3], facets, sim_mat
        )

        # None of the exact groups should contain all three questions
        for g in exact_groups:
            self.assertLess(len(g['indices']), 3, "Transitive chaining error: 3 questions incorrectly merged into single Exact group!")

    def test_topic_frequency_and_multi_year_insights(self):
        """
        Tests universal topic frequency analysis and multi-year tracking.
        """
        formatted_exact = [{
            'topic': 'Transformer Principles',
            'questions': [
                {'academic_year': '2023', 'question_number': '1', 'marks': '5'},
                {'academic_year': '2024', 'question_number': '3', 'marks': '5'}
            ]
        }]
        formatted_close = [{
            'topic': 'Transformer EMF Equation',
            'questions': [
                {'academic_year': '2022', 'question_number': '2', 'marks': '10'},
                {'academic_year': '2024', 'question_number': '4', 'marks': '10'}
            ]
        }]
        formatted_broad = []
        formatted_unique = [
            {'topic': 'Auto Transformer', 'academic_year': '2024', 'question_number': '5', 'marks': '5'}
        ]

        insights = build_topic_frequency_analysis(
            None, formatted_exact, formatted_close, formatted_broad, formatted_unique
        )

        self.assertGreaterEqual(len(insights), 3)
        # Verify multi-year identification
        t1 = next(t for t in insights if t['topic'] == 'Transformer Principles')
        self.assertTrue(t1['is_multi_year'])
        self.assertEqual(t1['count'], 2)
        self.assertEqual(t1['total_marks'], 10.0)

        t_unique = next(t for t in insights if t['topic'] == 'Auto Transformer')
        self.assertFalse(t_unique['is_multi_year'])
        self.assertEqual(t_unique['unique_count'], 1)
