import os
import json
import logging
from collections import defaultdict
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from ai_analysis.models import ExtractedQuestion, SubjectAnalysisCache
from subjects.models import Subject
from ai_analysis.semantic_engine import (
    clean_academic_text,
    extract_academic_concept,
    extract_question_facets,
    form_repetition_groups,
    build_topic_frequency_analysis,
    compare_question_pair,
)

logger = logging.getLogger(__name__)

def clean_ocr_text(text):
    """
    Universal academic text cleaner. Corrects common OCR artifacts without
    altering mathematical formulas, chemical equations, or discipline-specific terminology.
    """
    return clean_academic_text(text)

# Lazy loading of sentence transformer model to avoid memory overhead when not needed
_model = None

def get_embedding_model():
    global _model
    if _model is None:
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        try:
            from sentence_transformers import SentenceTransformer
            # Prefer local cached weights without network lookups
            try:
                _model = SentenceTransformer('all-MiniLM-L6-v2', local_files_only=True)
            except Exception:
                _model = SentenceTransformer('all-MiniLM-L6-v2')
        except ImportError:
            raise ImportError("sentence-transformers is not installed.")
    return _model

def clean_question_text(text):
    """
    Strips out common section headers and exam instructions.
    """
    return clean_academic_text(text)

def clean_instructional_phrases(text):
    """
    Removes common instructional prefixes and suffixes to extract core concept.
    Uses word boundaries to avoid mangling words like 'functional'.
    """
    import re
    text = text.lower()
    
    instructional_phrases = [
        r"\b(?:what|how|why|when|where|who)\b(?:\s+(?:is|are|do|does|did|can|could|would|will|should))?",
        r"\b(?:explain|describe|discuss|define|state|compare|differentiate|illustrate|elaborate|evaluate|analyze|outline|list|give|provide|mention|name|bring out|derive|write|note)\b(?:\s+(?:a|an|the|short|detailed|briefly|notes?|in detail|on|about|between))?",
        r"\b(?:the|a|an|any)?\s*(?:concept|meaning|importance|relevance|role|use|function|feature|characteristic|advantage|disadvantage|merit|demerit|limitation|application|principle|difference|relationship|type|classification)s?\b(?:\s+(?:of|between|among|in))?",
        r"\b(?:with|using|giving)\b\s+(?:the|a|an)?\s*(?:help of|suitable|relevant)?\s*(?:examples?|diagrams?|figures?|sketch(?:es)?|illustrations?|block diagrams?|architectures?)",
        r"\b(?:in detail|briefly|do you mean by)\b",
        r"\b(?:any\s+two|any\s+three|any\s+four)\b"
    ]
    
    cleaned = text
    for p in instructional_phrases:
        cleaned = re.sub(p, " ", cleaned)
    
    # Strip extra punctuation and spaces
    cleaned = re.sub(r"[^\w\s\-]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned

def extract_core_topic(text):
    """
    Extracts a concise, normalized academic concept from a question across any discipline.
    """
    concept_title, _ = extract_academic_concept(text)
    return concept_title

def extract_topic_name(questions_texts):
    """
    Finds a concise, meaningful label for a group of questions.
    """
    if not questions_texts:
        return "General Concept"
    topics = [extract_core_topic(q) for q in questions_texts]
    valid_topics = [t for t in topics if t.lower() != "general concept"]
    if not valid_topics:
        return "General Concept"
    # Choose most frequent or shortest valid topic
    return min(valid_topics, key=lambda x: len(x.split()))

# ============================================================
# Helper functions for the 4-category analysis
# ============================================================

def _empty_analysis(total_papers, all_years):
    """Returns an empty analysis data structure."""
    return {
        'total_papers': total_papers,
        'total_questions': 0,
        'all_years': all_years,
        'exact_repeated': [],
        'very_close': [],
        'same_broad_area': [],
        'unique': [],
        'summary': {
            'total_analyzed': 0,
            'exact_repeated_groups': 0,
            'very_close_groups': 0,
            'broad_area_groups': 0,
            'unique_count': 0,
            'repeated_topics': [],
            'all_topics': [],
            'multi_year_topics_count': 0
        }
    }

def _save_cache(subject, analysis_data):
    """Saves analysis data to the cache."""
    cache, _ = SubjectAnalysisCache.objects.get_or_create(subject=subject)
    cache.results_json = analysis_data
    cache.is_stale = False
    cache.save()

def _format_question(q, text, topic=None, facets=None):
    """Formats an ExtractedQuestion into a structured dict for the UI."""
    result = {
        'id': q.id,
        'text': text,
        'academic_year': str(q.question_paper.academic_year),
        'exam_type': q.question_paper.exam_type,
        'question_number': q.question_number,
        'part': q.part,
        'section': q.section,
        'marks': q.marks if q.marks else "Marks not available",
        'question_paper_id': q.question_paper_id
    }
    if topic:
        result['topic'] = topic
    if facets:
        result['intent'] = facets.get('intent', 'GENERAL')
        result['concept'] = facets.get('concept_label', '')
        result['is_numerical'] = facets.get('is_numerical', False)
    return result

def _get_short_topic(text):
    """Extracts a short topic label from question text."""
    return extract_core_topic(text)

def _format_group_data(groups_struct, questions, texts, facets_list):
    """Formats structured clique groups for Exact/Close categories."""
    result = []
    for g in groups_struct:
        indices = g['indices']
        qs = [_format_question(questions[i], texts[i], facets=facets_list[i]) for i in indices]
        qs.sort(key=lambda x: x['academic_year'], reverse=True)
        years = sorted(set(q['academic_year'] for q in qs), reverse=True)
        rep_idx = g.get('representative_idx', indices[0])
        result.append({
            'topic': g['topic'],
            'questions': qs,
            'years': years,
            'frequency': len(qs),
            'distinct_papers': len(set(q['question_paper_id'] for q in qs)),
            'similarity_score': g.get('avg_score', 0.90),
            'confidence': g.get('avg_confidence', 0.85),
            'explanation': g.get('explanation', ''),
            'needs_review': g.get('needs_review', False),
            'representative_question': texts[rep_idx] if rep_idx < len(texts) else texts[indices[0]]
        })
    result.sort(key=lambda x: x['frequency'], reverse=True)
    return result

# ============================================================
# Main analysis function
# ============================================================

def perform_semantic_analysis(subject_id):
    """
    Performs calibrated semantic analysis on all ExtractedQuestions for a given subject.
    Classifies every question across any academic discipline into exactly one of 4 categories:

    1. EXACT REPEATED   – Essentially identical meaning and expected answer across multiple papers
    2. VERY CLOSE       – Same specific concept/learning objective with difference in wording/scope
    3. SAME BROAD AREA  – Same larger academic discipline area, but different specific concepts
    4. UNIQUE           – No sufficiently similar counterpart in compared papers

    Guarantees:
    - Domain-agnostic support across any department, course, or subject.
    - No transitive chaining errors via strict clique-consistent clustering.
    - Discrimination between theoretical and numerical questions.
    - Explanation and calibrated confidence for every grouping.
    - Full multi-year topic frequency and marks insights.
    """
    subject = Subject.objects.get(id=subject_id)

    # 1. Fetch all successfully extracted questions for this subject
    questions = ExtractedQuestion.objects.filter(
        question_paper__subject=subject
    ).select_related('question_paper')

    if not questions.exists():
        analysis_data = _empty_analysis(0, [])
        _save_cache(subject, analysis_data)
        return analysis_data

    # Gather distinct papers for stats
    papers = set(q.question_paper for q in questions)
    all_years = sorted(list(set(str(p.academic_year) for p in papers)), reverse=True)

    # Clean and deduplicate questions within the same paper
    valid_questions = []
    texts = []
    facets_list = []
    seen_questions = set()

    for q in questions:
        cleaned_text = clean_academic_text(q.question_text)
        if len(cleaned_text) < 5:
            continue

        dedup_key = (q.question_paper_id, cleaned_text.lower())
        if dedup_key not in seen_questions:
            seen_questions.add(dedup_key)
            facets = extract_question_facets(cleaned_text)
            valid_questions.append(q)
            texts.append(cleaned_text)
            facets_list.append(facets)

    questions = valid_questions

    if not questions:
        analysis_data = _empty_analysis(len(papers), all_years)
        _save_cache(subject, analysis_data)
        return analysis_data

    # If only 1 paper exists, all questions are unique (nothing to compare across papers)
    if len(papers) < 2:
        unique_data = []
        for i, q in enumerate(questions):
            q_data = _format_question(q, texts[i], facets=facets_list[i])
            q_data['topic'] = facets_list[i]['concept_label']
            unique_data.append(q_data)

        topic_insights = build_topic_frequency_analysis(
            questions, [], [], [], unique_data
        )

        analysis_data = {
            'total_papers': len(papers),
            'total_questions': len(questions),
            'all_years': all_years,
            'exact_repeated': [],
            'very_close': [],
            'same_broad_area': [],
            'unique': unique_data,
            'summary': {
                'total_analyzed': len(questions),
                'exact_repeated_groups': 0,
                'very_close_groups': 0,
                'broad_area_groups': 0,
                'unique_count': len(unique_data),
                'repeated_topics': [],
                'all_topics': topic_insights,
                'multi_year_topics_count': 0
            }
        }
        _save_cache(subject, analysis_data)
        return analysis_data

    # 2. Generate Sentence Transformer Embeddings
    model = get_embedding_model()
    embeddings = model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)

    # 3. Compute Cosine Similarity Matrix
    sim_matrix = cosine_similarity(embeddings)

    # 4. Form Repetition Groups via Clique Consistency
    exact_groups, close_groups, broad_groups, unique_indices = form_repetition_groups(
        questions, facets_list, sim_matrix
    )

    # 5. Format results for UI & Templates
    exact_repeated_data = _format_group_data(exact_groups, questions, texts, facets_list)
    very_close_data = _format_group_data(close_groups, questions, texts, facets_list)

    # Same Broad Area format
    broad_area_data = []
    for g in broad_groups:
        indices = g['indices']
        qs = []
        for i in indices:
            q_data = _format_question(questions[i], texts[i], facets=facets_list[i])
            q_data['specific_topic'] = facets_list[i]['concept_label']
            qs.append(q_data)
        qs.sort(key=lambda x: x['academic_year'], reverse=True)
        years = sorted(set(q['academic_year'] for q in qs), reverse=True)
        rep_idx = g.get('representative_idx', indices[0])
        broad_area_data.append({
            'broad_area': g['topic'],
            'questions': qs,
            'years': years,
            'frequency': len(qs),
            'similarity_score': g.get('avg_score', 0.60),
            'explanation': g.get('explanation', ''),
            'representative_question': texts[rep_idx] if rep_idx < len(texts) else texts[indices[0]]
        })
    broad_area_data.sort(key=lambda x: x['frequency'], reverse=True)

    # Unique questions format
    unique_data = []
    for i in unique_indices:
        q_data = _format_question(questions[i], texts[i], facets=facets_list[i])
        q_data['topic'] = facets_list[i]['concept_label']
        unique_data.append(q_data)
    unique_data.sort(key=lambda x: x['academic_year'], reverse=True)

    # 6. Universal Topic Frequency & Multi-Year Insights
    topic_insights = build_topic_frequency_analysis(
        questions, exact_repeated_data, very_close_data, broad_area_data, unique_data
    )

    # Summary
    summary = {
        'total_analyzed': len(questions),
        'exact_repeated_groups': len(exact_repeated_data),
        'very_close_groups': len(very_close_data),
        'broad_area_groups': len(broad_area_data),
        'unique_count': len(unique_data),
        'repeated_topics': [t for t in topic_insights if t['has_repetition']],
        'all_topics': topic_insights,
        'multi_year_topics_count': sum(1 for t in topic_insights if t['is_multi_year'])
    }

    analysis_data = {
        'total_papers': len(papers),
        'total_questions': len(questions),
        'all_years': all_years,
        'exact_repeated': exact_repeated_data,
        'very_close': very_close_data,
        'same_broad_area': broad_area_data,
        'unique': unique_data,
        'summary': summary,
    }

    # 7. Cache the results
    _save_cache(subject, analysis_data)

    return analysis_data

def get_cached_analysis(subject_id):
    """
    Retrieves cached analysis. Returns None if no analysis exists.
    """
    subject = Subject.objects.get(id=subject_id)
    cache, created = SubjectAnalysisCache.objects.get_or_create(subject=subject)
    return cache.results_json
