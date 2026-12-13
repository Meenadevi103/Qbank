import os
import json
import logging
from django.core.management.base import BaseCommand
from django.conf import settings
from subjects.models import Subject, SyllabusTopic
from ai_analysis.models import ExtractedQuestion
from ai_analysis.topic_matcher import assign_topics_to_questions

logger = logging.getLogger(__name__)

# Standard MCA Syllabus Topics with descriptions for the 6 subjects
VERIFIED_SYLLABI = {
    "Java Programming": [
        ("Object-Oriented Programming & Fundamentals",
         "Classes, objects, methods, constructors, garbage collection, packages, bytecode, JVM architecture"),
        ("Inheritance & Polymorphism",
         "Single, multiple, multilevel, hierarchical inheritance, super keyword, method overriding, abstract classes, final keyword"),
        ("Interfaces & Packages",
         "Interface definition, implementation, multiple inheritance using interfaces, interface constants, packages, access protection"),
        ("Exception Handling",
         "Exception hierarchy, try, catch, finally, throw, throws, custom user-defined exceptions"),
        ("Java Collections Framework",
         "ArrayList, LinkedList, HashMap, HashSet, Vector, Stack, Iterators, Collections utility class, Generics"),
        ("Multithreading & Synchronization",
         "Thread class, Runnable interface, thread lifecycle, thread synchronization, inter-thread communication, deadlocks"),
        ("I/O Streams & Serialization",
         "Byte streams, character streams, file handling, Serializable interface, ObjectOutputStream, ObjectInputStream, deserialization"),
        ("AWT & Swing GUI Programming",
         "AWT hierarchy, Frames, Panels, TextField, TextArea, Button, Checkbox, Choice, List, Swing components, JTable, Layout Managers"),
        ("Event Handling",
         "Delegation event model, event sources, event listeners, adapter classes, action events, mouse and keyboard events"),
        ("Java Database Connectivity (JDBC)",
         "JDBC architecture, JDBC-ODBC bridge, DriverManager, Connection, Statement, PreparedStatement, ResultSet, transaction handling"),
        ("Networking in Java",
         "Socket programming, ServerSocket, DatagramSocket, URL, URLConnection class, client-server architecture"),
    ],

    "Database Management System": [
        ("Introduction & DBMS Architecture",
         "Database system concepts, 3-schema architecture, data independence, logical schema, physical schema, database administrator"),
        ("Entity-Relationship (ER) Model",
         "ER diagrams, entities, attributes, relationships, weak entity, strong entity, specialization, generalization, ER-to-relational reduction"),
        ("Relational Model & Relational Algebra",
         "Relational data model, domain constraints, entity integrity, referential integrity, relational algebra operations, select, project, join"),
        ("SQL (Structured Query Language)",
         "DDL, DML, DCL, TCL, SELECT, aggregate functions, date functions, subqueries, joins, commit, rollback, views"),
        ("PL/SQL Programming",
         "PL/SQL block structure, control structures, loops, explicit and implicit cursors, triggers, stored procedures, functions, exceptions"),
        ("Normalization & Functional Dependencies",
         "Functional dependencies, trivial and non-trivial FDs, minimal cover, 1NF, 2NF, 3NF, BCNF, 4NF, 5NF, lossy and lossless decomposition"),
        ("Transaction Management & ACID Properties",
         "Transaction concepts, ACID properties, serializability, conflict serializability, recoverable schedules, cascading aborts"),
        ("Concurrency Control & Recovery",
         "Lock-based concurrency, strict two-phase locking (2PL), deadlock handling, log-based recovery, checkpointing, interleaved execution anomalies"),
    ],

    "Data Structure Using C": [
        ("Dynamic Memory Allocation & Pointers",
         "Pointers in C, malloc, calloc, realloc, free, structures, self-referential structures, abstract data types"),
        ("Stacks & Expression Conversion",
         "Stack ADT, push and pop operations, array and linked representation, infix to postfix conversion, postfix evaluation"),
        ("Queues & Circular Queues",
         "Queue ADT, enqueue and dequeue operations, linear queue, circular queue, priority queue, double-ended queue (deque)"),
        ("Linked Lists",
         "Singly linked list, doubly linked list, circular linked list, dynamic memory, insertion, deletion, polynomial representation using arrays and lists"),
        ("Binary Trees & Tree Traversals",
         "Tree terminology, binary trees, representation, pre-order, in-order, post-order, level-order traversal, leaf nodes, tree height"),
        ("Binary Search Trees & Balanced Trees",
         "BST definition, searching, insertion, deletion, AVL trees, rotations, balanced trees, Red-Black trees, B-trees"),
        ("Graphs & Graph Traversals",
         "Graph representation, adjacency matrix, adjacency list, BFS traversal, DFS traversal, criteria for a graph to become a tree"),
        ("Sorting, Hashing & Disjoint Sets",
         "Heap sort, quick sort, merge sort, bubble sort, insertion sort, hash tables, collision resolution techniques, disjoint set operations"),
    ],

    "Design and Analysis of Algorithms": [
        ("Algorithm Analysis & Asymptotic Complexity",
         "Asymptotic notations, Big-O, Omega, Theta, recurrence relations, Master theorem, analysis of nested loops"),
        ("Divide and Conquer Strategy",
         "Divide and conquer principle, merge sort, quick sort, pivot element selection, binary search, Strassen matrix multiplication, Euclid algorithm for GCD"),
        ("Greedy Strategy",
         "Greedy method characteristics, fractional knapsack, Prim algorithm, Kruskal algorithm, Dijkstra shortest path, Huffman coding, prefix codes"),
        ("Dynamic Programming",
         "Principle of optimality, longest common subsequence (LCS), 0/1 knapsack, all-pairs shortest paths Floyd-Warshall, matrix chain multiplication"),
        ("Backtracking & Branch and Bound",
         "State space tree, N-Queens problem, Hamiltonian path, subset sum problem, graph coloring, 15-puzzle problem"),
        ("Sorting & Searching Analysis",
         "Stable and non-stable sorting algorithms, lower bound for comparison sorting, hashing algorithms analysis, collision handling"),
        ("NP-Completeness & Approximation Algorithms",
         "P, NP, NP-Complete, NP-Hard class problems, reduction, polynomial time verification, vertex cover, traveling salesperson approximation, Miller-Rabin randomized algorithm"),
    ],

    "Operations Research": [
        ("Linear Programming Formulation",
         "Decision variables, objective function, constraints, mathematical model formulation of real-world problems"),
        ("Simplex Method",
         "Standard form of LPP, slack and surplus variables, simplex algorithm, artificial variables, Big-M method, two-phase simplex method"),
        ("Duality & Sensitivity Analysis",
         "Primal and dual relationship, dual problem formulation, dual simplex method, sensitivity analysis, shadow prices"),
        ("Transportation & Assignment Problems",
         "Initial basic feasible solution, NW corner, Vogel approximation (VAM), MODI method, optimal solution, Hungarian method for assignment"),
        ("Game Theory",
         "Two-person zero-sum games, pure and mixed strategies, saddle point, dominance property, graphical solution method for 2xn and mx2 games"),
        ("Network Analysis (CPM & PERT)",
         "Project network construction, critical path method (CPM), total float, free float, independent float, slack, dummy activity, PERT probabilistic time estimates"),
        ("Queuing Theory",
         "Queuing system structure, Kendall notation, single-server M/M/1 model, transient and steady states, balking, reneging, jockeying, mean waiting time, utilization factor"),
        ("Simulation Techniques",
         "Monte Carlo simulation method, random numbers generation, deterministic vs stochastic simulation, inventory and service system simulation"),
    ],

    "Artificial Intellegence": [
        ("Introduction to AI & Intelligent Agents",
         "Definition of AI, Turing test, agent and environment, agent architectures, rationality, PEAS description"),
        ("Problem Solving & Search Strategies",
         "State space representation, uninformed search (BFS, DFS, Uniform Cost Search), informed search, heuristic functions, A* algorithm, AO* algorithm"),
        ("Adversarial Search & Game Playing",
         "Game trees, minimax algorithm, optimal decisions in games, alpha-beta pruning, evaluation functions"),
        ("Knowledge Representation & Logic",
         "Propositional logic, first-order predicate logic, inference rules, resolution, unification, semantic networks, frames, conceptual dependency"),
        ("Uncertainty & Probabilistic Reasoning",
         "Acting under uncertainty, conditional probability, Bayes theorem, Bayesian networks, Dempster-Shafer theory, fuzzy sets and fuzzy logic"),
        ("Machine Learning & Neural Networks",
         "Supervised, unsupervised, reinforcement learning, decision trees, perceptron, multi-layer feedforward networks, backpropagation algorithm"),
        ("Natural Language Processing & Expert Systems",
         "NLP pipeline, tokenization, POS tagging, parsing, semantic analysis, expert system architecture, knowledge base, inference engine"),
    ]
}


class Command(BaseCommand):
    help = "Safely cleans up question-fragment topic records, populates verified syllabus topics, and reanalyses all questions."

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Simulate the cleanup and reanalysis without modifying the database.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']

        self.stdout.write(self.style.NOTICE("=== Qbank: Topic Records Audit, Cleanup & Reanalysis ==="))

        # 1. Audit Existing Records
        total_topics = SyllabusTopic.objects.count()
        total_questions = ExtractedQuestion.objects.count()
        self.stdout.write(f"Total existing SyllabusTopic records: {total_topics}")
        self.stdout.write(f"Total ExtractedQuestion records: {total_questions}")

        # 2. Backup existing records to JSON
        backup_dir = os.path.join(settings.BASE_DIR, 'ai_analysis', 'fixtures')
        os.makedirs(backup_dir, exist_ok=True)
        backup_path = os.path.join(backup_dir, 'legacy_topics_backup.json')

        backup_data = []
        for t in SyllabusTopic.objects.select_related('subject').all():
            assigned_questions = list(
                ExtractedQuestion.objects.filter(topic=t).values_list('id', flat=True)
            )
            backup_data.append({
                'id': t.id,
                'subject_id': t.subject_id,
                'subject_name': t.subject.name,
                'name': t.name,
                'description': t.description,
                'assigned_question_ids': assigned_questions
            })

        with open(backup_path, 'w', encoding='utf-8') as f:
            json.dump(backup_data, f, indent=2)

        self.stdout.write(self.style.SUCCESS(f"Safely backed up {len(backup_data)} topic records to: {backup_path}"))

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run enabled. No changes made."))
            return

        # 3. Clean up the 129 question fragments and populate verified syllabus topics
        # First, detach questions from the legacy topics
        ExtractedQuestion.objects.filter(topic__isnull=False).update(
            topic=None, confidence=0.0, needs_review=True, reason="Pending reanalysis against verified syllabus."
        )

        # Delete the legacy question fragments
        deleted_count, _ = SyllabusTopic.objects.all().delete()
        self.stdout.write(self.style.SUCCESS(f"Safely removed {deleted_count} question-fragment topic records."))

        # 4. Seed verified syllabus topics for all subjects
        seeded_topics_count = 0
        for subject_name, topics in VERIFIED_SYLLABI.items():
            subjects = Subject.objects.filter(name__iexact=subject_name)
            if not subjects.exists():
                # Try partial match (e.g., 'Artificial Intellegence' vs 'Artificial Intelligence')
                subjects = Subject.objects.filter(name__icontains=subject_name[:8])

            for subject in subjects:
                for name, desc in topics:
                    SyllabusTopic.objects.create(
                        subject=subject,
                        name=name,
                        description=desc
                    )
                    seeded_topics_count += 1
                self.stdout.write(f"  + Seeded {len(topics)} syllabus topics for subject: {subject.name} (ID: {subject.id})")

        self.stdout.write(self.style.SUCCESS(f"Total verified syllabus topics created: {seeded_topics_count}"))

        # 5. Reanalyse all questions across all papers
        self.stdout.write(self.style.NOTICE("Reanalysing topic assignments for all questions..."))

        total_auto = 0
        total_review = 0
        total_unclass = 0
        total_papers = 0

        from papers.models import QuestionPaper
        papers = QuestionPaper.objects.all().order_by('id')

        for paper in papers:
            questions = list(ExtractedQuestion.objects.filter(question_paper=paper))
            if not questions:
                continue

            counts = assign_topics_to_questions(paper, questions, skip_manually_reviewed=False)
            total_auto += counts['auto_approved']
            total_review += counts['needs_review']
            total_unclass += counts['unclassified']
            total_papers += 1

            self.stdout.write(
                f"  Paper {paper.id} ({paper.subject.name} {paper.academic_year}): "
                f"Auto-Approved: {counts['auto_approved']} | "
                f"Needs Review: {counts['needs_review']} | "
                f"Unclassified: {counts['unclassified']}"
            )

        # 6. Summary Report
        self.stdout.write(self.style.SUCCESS("\n" + "=" * 60))
        self.stdout.write(self.style.SUCCESS("REANALYSIS COMPLETION SUMMARY"))
        self.stdout.write(self.style.SUCCESS("=" * 60))
        self.stdout.write(f"Total Papers Processed:       {total_papers}")
        self.stdout.write(f"Total Questions Reanalysed:   {total_questions}")
        self.stdout.write(self.style.SUCCESS(f"Auto-Approved (High Conf):    {total_auto} ({total_auto/max(1, total_questions):.1%})"))
        self.stdout.write(self.style.WARNING(f"Needs Review (Moderate Conf): {total_review} ({total_review/max(1, total_questions):.1%})"))
        self.stdout.write(self.style.NOTICE(f"Unclassified (Low/No Topic):  {total_unclass} ({total_unclass/max(1, total_questions):.1%})"))
        self.stdout.write(self.style.SUCCESS("=" * 60))
