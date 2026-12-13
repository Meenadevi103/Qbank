"""
Universal Semantic Topic Matcher for Qbank.

Matches extracted questions to verified SyllabusTopic records using
multi-feature semantic analysis. Never auto-creates topics from
question text. Uses the local SentenceTransformer model.

Distinguishes between:
1. Syllabus topics – academic concepts officially belonging to a subject.
2. Extracted questions – questions obtained from uploaded examination papers.
3. Predicted topics – topics suggested by the semantic analysis engine.

Assignment outcomes:
- AUTO_APPROVED: Strong, validated topic match (confidence >= 0.65)
- NEEDS_REVIEW:  Ambiguous or moderately confident match (0.45 <= confidence < 0.65)
- UNCLASSIFIED:  No sufficiently relevant topic found, or no syllabus topics exist
"""

import re
import logging
import numpy as np
from collections import defaultdict

logger = logging.getLogger(__name__)

# ============================================================================
# 1. Question Concept Extraction (for matching, NOT for topic creation)
# ============================================================================

# Common instructional/question verbs and phrases to strip before matching
_INSTRUCTIONAL_PREFIX_RE = re.compile(
    r"(?i)^(?:"
    r"what\s+do\s+you\s+(?:mean\s+by|understand\s+by)|"
    r"what\s+is\s+(?:meant\s+by|the\s+(?:significance|importance|relevance|role|use|need)\s+of)|"
    r"what\s+(?:is|are)|"
    r"how\s+(?:does|do|is|are|can|will)|"
    r"why\s+(?:is|are|do|does)|"
    r"when\s+(?:is|are|do|does)|"
    r"(?:briefly\s+)?(?:explain|describe|discuss|define|state|elaborate\s+(?:on)?|elucidate(?:\s+on)?|"
    r"illustrate|clarify|outline|detail(?:\s+on)?|deliberate(?:\s+on)?|bring\s+out|write\s+(?:short\s+)?notes?\s+on|"
    r"comment\s+on|differentiate\s+between|distinguish\s+between|compare(?:\s+and\s+contrast)?|"
    r"derive|calculate|compute|solve|evaluate|find|determine|prove|show\s+that|"
    r"list|enumerate|name|mention|give|provide|demonstrate|implement|develop|create|"
    r"design|construct|draw|sketch|analyse|analyze|assess|justify|examine|criticize|critique)"
    r")[\s:,.;?]*",
    re.IGNORECASE
)

_INSTRUCTIONAL_SUFFIX_RE = re.compile(
    r"(?i)[\s,.;]*(?:"
    r"with\s+(?:(?:an?|the)\s+)?(?:(?:suitable|relevant|neat|proper|appropriate)\s+)?(?:examples?|diagrams?|figures?|illustrations?|block\s+diagrams?|architecture)|"
    r"(?:in\s+)?(?:detail|brief(?:ly)?)|"
    r"(?:and\s+)?(?:its|their)\s+(?:applications?|advantages?|disadvantages?|features?|characteristics?|types?|uses?|significance|importance|working|merits?\s+and\s+demerits?)|"
    r"(?:and\s+)?(?:explain|state|discuss|give)\s+(?:its|their|the)\s+\w+|"
    r"(?:using\s+(?:an?|the)?\s*(?:suitable|relevant)?\s*examples?)"
    r")[\s,.;?!]*$",
    re.IGNORECASE
)

# Prepositions, articles, and question fragments that should not appear
# at the start of a clean concept
_LEADING_NOISE_RE = re.compile(
    r"^(?:the|a|an|any|some|about|on|of|in|for|to|with|between|among|by|from|using|"
    r"its|their|your|our|through|upon|into|do|does|is|are|was|were|has|have|had|"
    r"can|could|will|would|shall|should|may|might|must)\s+",
    re.IGNORECASE
)

# Filler words that don't contribute to topic meaning
_FILLER_WORDS = {
    'you', 'mean', 'meant', 'know', 'understand', 'think', 'following',
    'given', 'various', 'different', 'example', 'examples', 'suitable',
    'relevant', 'appropriate', 'detail', 'detailed', 'brief', 'briefly',
    'necessary', 'required', 'needed', 'program', 'programme', 'write',
    'also', 'well', 'along', 'upon', 'across', 'help', 'concept',
    'short', 'notes', 'note', 'respect', 'regard', 'terms',
}


def extract_matching_concept(question_text):
    """
    Extracts the core academic concept from a question for matching purposes.
    This is NOT used to create SyllabusTopic records.

    Returns a cleaned string suitable for embedding comparison against topic names.
    """
    if not question_text:
        return ""

    text = question_text.strip()

    # Strip leading question numbers
    text = re.sub(r'^(?:(?:Question|Q)\.?\s*)?\d{1,3}[.):]\s*', '', text, flags=re.IGNORECASE)
    # Strip leading subpart indicators
    text = re.sub(r'^\(?\s*[a-zA-Z0-9ivxIVX]{1,3}\s*\)\.?\s*', '', text)

    # Strip instructional prefixes
    text = _INSTRUCTIONAL_PREFIX_RE.sub('', text).strip()
    # Strip instructional suffixes
    text = _INSTRUCTIONAL_SUFFIX_RE.sub('', text).strip()

    # Strip leading noise words iteratively (up to 3 rounds)
    for _ in range(3):
        new_text = _LEADING_NOISE_RE.sub('', text).strip()
        if new_text == text:
            break
        text = new_text

    # Remove marks indicators
    text = re.sub(r'\(\s*\d{1,2}\s*(?:marks?|M)?\s*\)', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\[\s*\d{1,2}\s*(?:marks?)?\s*\]', '', text, flags=re.IGNORECASE)
    text = re.sub(r'[-–—:]\s*\d{1,2}\s*(?:marks?|M)\s*$', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\b\d{1,2}\s*(?:marks?|Marks?)\s*$', '', text, flags=re.IGNORECASE)

    # Remove filler words from the beginning
    words = text.split()
    cleaned_words = []
    started = False
    for w in words:
        if not started and w.lower().rstrip('.,;:?!') in _FILLER_WORDS:
            continue
        started = True
        cleaned_words.append(w)

    text = ' '.join(cleaned_words).strip()

    # Final cleanup
    text = re.sub(r'[.?!]+$', '', text).strip()
    text = re.sub(r'\s+', ' ', text)

    return text


def validate_new_topic_name(raw_name, subject=None):
    """
    Validates a topic name to ensure it is an academic concept title,
    preventing:
    - Empty or whitespace entries
    - Excessively short (< 2 chars) or long (> 80 chars) names
    - Full question sentences or instructional phrases (e.g. 'What is...', 'Explain...')
    - Question marks and terminal question punctuation
    - Duplicates against existing topics for this subject

    Returns:
        (is_valid: bool, cleaned_name_or_error: str, matched_existing_topic: SyllabusTopic or None)
    """
    if not raw_name:
        return False, "Topic name cannot be empty. Please enter a valid topic name.", None

    clean = raw_name.strip().strip('"\'`')
    clean = re.sub(r'\s+', ' ', clean)

    if len(clean) < 2:
        return False, "Topic name is too short. Please enter at least 2 characters.", None

    if len(clean) > 80:
        return False, "Topic name is too long (maximum 80 characters). Enter a concise concept title, not a full question or description.", None

    # Check for question mark
    if '?' in clean:
        return False, "Topic name cannot be a question. Enter an academic concept name (e.g., 'Inheritance' instead of 'What is inheritance?').", None

    # Check for question or instructional prefixes
    prefix_match = re.match(
        r"(?i)^(?:what\s+(?:is|are|do|does|can|will)|how\s+(?:does|do|can|will|to)|why\s+(?:is|are|do|does)|"
        r"when\s+(?:is|are|do)|where\s+(?:is|are|do)|"
        r"explain(?:\s+the|\s+about)?|describe(?:\s+the|\s+about)?|discuss(?:\s+the|\s+about)?|"
        r"define(?:\s+the)?|state(?:\s+the|\s+any)?|derive(?:\s+the)?|calculate(?:\s+the)?|"
        r"compute(?:\s+the)?|solve(?:\s+the)?|prove(?:\s+that)?|show\s+that|"
        r"write\s+(?:a\s+)?(?:program|note|algorithm)|illustrate(?:\s+the)?|"
        r"detail(?:\s+on)?|elaborate(?:\s+on)?|comment\s+on|"
        r"differentiate(?:\s+between)?|distinguish(?:\s+between)?|contrast|"
        r"list(?:\s+the|\s+any)?|enumerate(?:\s+the)?|outline(?:\s+the)?)\b",
        clean
    )
    if prefix_match:
        return False, f"'{clean}' appears to be a question or instructional phrase rather than an academic topic. Please enter a concise concept title (e.g., 'Inheritance & Polymorphism').", None

    # Check for exam boilerplate phrases
    if re.search(r'(?i)\b(?:marks?|section\s+[a-z]|part\s+[a-z]|each\s+carries|answer\s+all|attempt\s+any)\b', clean):
        return False, "Topic name contains exam boilerplate. Please enter an academic concept name.", None

    # Acronym preservation dictionary
    acronyms = {'sql', 'er', 'awt', 'jdbc', 'pl/sql', 'jvm', 'api', 'cpu', 'lpp', 'cpm', 'pert', 'bfs', 'dfs', 'acid', 'bst', 'avl', 'bcnf', '1nf', '2nf', '3nf', '4nf', '5nf', 'oop', 'gui'}
    minor_words = {'and', 'or', 'of', 'in', 'for', 'to', 'with', 'by', 'on', 'at', '&'}

    # Normalize capitalization (e.g., lowercase -> Title Case, preserving acronyms and minor prepositions)
    words = clean.split()
    normalized_words = []
    for idx, w in enumerate(words):
        w_lower = w.lower().rstrip(',;:')
        if w_lower in acronyms:
            normalized_words.append('PL/SQL' if w_lower == 'pl/sql' else w_lower.upper())
        elif idx > 0 and w_lower in minor_words:
            normalized_words.append(w_lower)
        elif w.islower():
            normalized_words.append(w.capitalize())
        else:
            normalized_words.append(w)
    normalized_name = ' '.join(normalized_words)

    # Check for duplicate against existing subject topics
    if subject is not None:
        from subjects.models import SyllabusTopic
        existing_topics = SyllabusTopic.objects.filter(subject=subject)
        # 1. Exact case-insensitive match
        exact_match = existing_topics.filter(name__iexact=normalized_name).first()
        if exact_match:
            return True, exact_match.name, exact_match

        # 2. Match without trailing s / punctuation
        norm_key = re.sub(r'[^a-zA-Z0-9]', '', normalized_name.lower().rstrip('s'))
        for t in existing_topics:
            t_key = re.sub(r'[^a-zA-Z0-9]', '', t.name.lower().rstrip('s'))
            if norm_key and norm_key == t_key:
                return True, t.name, t

    return True, normalized_name, None


# ============================================================================
# 2. Multi-Feature Topic Matching
# ============================================================================

def _tokenize_for_overlap(text):
    """Extract meaningful tokens for overlap computation."""
    words = re.findall(r'[a-zA-Z0-9_\-\+]{2,}', text.lower())
    stop = {
        'the', 'and', 'for', 'with', 'from', 'that', 'this', 'are', 'was',
        'were', 'has', 'have', 'had', 'its', 'can', 'will', 'all', 'any',
        'not', 'but', 'how', 'what', 'which', 'when', 'where', 'who', 'whom',
        'they', 'them', 'their', 'our', 'your', 'between', 'about', 'into',
        'through', 'during', 'before', 'after', 'above', 'below', 'other',
        'than', 'then', 'also', 'been', 'being', 'does', 'did', 'some',
    }
    return [w for w in words if w not in stop]


def compute_token_overlap(q_tokens, t_tokens, topic_name=None):
    """
    Compute concept overlap between question tokens and topic tokens.
    Focuses on question coverage: how much of the question's core terminology
    is grounded in the candidate topic. Also awards a bonus for matching the
    topic name directly.
    """
    if not q_tokens or not t_tokens:
        return 0.0

    t_set = set(t_tokens)
    q_set = set(q_tokens)

    # Check how many question concepts are contained in topic
    q_matched = 0.0
    for q_tok in q_set:
        if q_tok in t_set:
            q_matched += 1.0
        elif any(q_tok[:4] == t_t[:4] for t_t in t_set if len(q_tok) >= 4 and len(t_t) >= 4):
            q_matched += 0.80

    question_coverage = q_matched / max(1, len(q_set))

    # Topic name match bonus
    name_bonus = 0.0
    if topic_name:
        name_tokens = _tokenize_for_overlap(topic_name)
        if any(nt in q_set or any(nt[:4] == qt[:4] for qt in q_set if len(nt) >= 4 and len(qt) >= 4) for nt in name_tokens):
            name_bonus = 0.25

    return min(1.0, question_coverage + name_bonus)


def match_question_to_topics(question_text, topic_records, model, topic_embeddings,
                             topic_tokens_cache=None):
    """
    Matches a single question to the best syllabus topic using multi-feature scoring.

    Args:
        question_text: Raw extracted question text
        topic_records: List of SyllabusTopic model instances
        model: Loaded SentenceTransformer model
        topic_embeddings: Pre-computed normalized numpy array of topic embeddings
        topic_tokens_cache: Optional dict mapping topic.id -> token list

    Returns:
        dict with keys:
        {
            'topic': SyllabusTopic instance or None,
            'confidence': float (0.0 to 1.0),
            'status': 'AUTO_APPROVED' | 'NEEDS_REVIEW' | 'UNCLASSIFIED',
            'reason': str,
            'scores': dict with detailed scores
        }
    """
    if not topic_records or topic_embeddings is None or len(topic_embeddings) == 0:
        return {
            'topic': None,
            'confidence': 0.0,
            'status': 'UNCLASSIFIED',
            'reason': 'No syllabus topics available for this subject. Please add syllabus topics first.',
            'scores': {}
        }

    # 1. Extract core concept from question for matching
    concept_text = extract_matching_concept(question_text)
    if not concept_text or len(concept_text.strip()) < 3:
        concept_text = question_text  # Fallback to full text

    # 2. Compute semantic similarity
    q_embedding = model.encode([concept_text], convert_to_numpy=True, normalize_embeddings=True)[0]
    semantic_scores = np.dot(topic_embeddings, q_embedding)

    # 3. Compute token overlap for each topic
    q_tokens = _tokenize_for_overlap(concept_text)
    overlap_scores = []
    for topic in topic_records:
        if topic_tokens_cache and topic.id in topic_tokens_cache:
            t_tokens = topic_tokens_cache[topic.id]
        else:
            t_text = f"{topic.name} {topic.description or ''}".strip()
            t_tokens = _tokenize_for_overlap(t_text)
            if topic_tokens_cache is not None:
                topic_tokens_cache[topic.id] = t_tokens
        overlap_scores.append(compute_token_overlap(q_tokens, t_tokens, topic_name=topic.name))

    overlap_scores = np.array(overlap_scores)

    # 4. Compute combined score
    # Balanced weighting: semantic similarity + grounded token overlap
    combined_scores = 0.60 * np.clip(semantic_scores, 0, 1) + 0.40 * overlap_scores

    # 5. Find best and second-best matches
    sorted_indices = np.argsort(combined_scores)[::-1]
    best_idx = sorted_indices[0]
    best_combined = float(combined_scores[best_idx])
    best_semantic = float(semantic_scores[best_idx])
    best_overlap = float(overlap_scores[best_idx])

    second_best_combined = float(combined_scores[sorted_indices[1]]) if len(sorted_indices) > 1 else 0.0
    margin = best_combined - second_best_combined

    best_topic = topic_records[best_idx]

    # 6. Calibrate confidence
    raw_confidence = (
        0.45 * best_combined +
        0.25 * min(1.0, max(0.0, margin) * 3.5) +  # Reward separation
        0.30 * max(0.0, best_semantic)
    )

    confidence = round(min(0.98, max(0.10, raw_confidence)), 2)

    # 7. Decision thresholds
    # Strong matches (Auto-approved):
    # Only unambiguously confident assignments:
    # - High combined score (>= 0.42) with good semantic similarity (>= 0.30) and confidence >= 0.65
    # - OR direct topic name match (overlap >= 0.45) with semantic similarity >= 0.25 and confidence >= 0.60
    # - OR very strong semantic similarity (>= 0.52) with clear separation (margin >= 0.08)
    is_strong = (
        (best_combined >= 0.42 and best_semantic >= 0.30 and confidence >= 0.65 and margin >= 0.05) or
        (best_overlap >= 0.45 and best_semantic >= 0.25 and confidence >= 0.60 and margin >= 0.04) or
        (best_semantic >= 0.52 and margin >= 0.08 and confidence >= 0.60)
    )

    # Moderate matches (Needs Review):
    # Plausible candidate topic found, but kept under Needs Review for human verification:
    is_moderate = (
        (best_combined >= 0.14 and (best_semantic >= 0.12 or best_overlap >= 0.12) and (margin >= 0.04 or best_overlap >= 0.18)) or
        (best_combined >= 0.22 and margin >= 0.03) or
        (best_semantic >= 0.24 and margin >= 0.03)
    )

    if is_strong:
        status = 'AUTO_APPROVED'
        confidence = max(confidence, 0.65)
        reason = (
            f"Matched syllabus topic '{best_topic.name}' "
            f"(semantic: {best_semantic:.2f}, overlap: {best_overlap:.2f}, "
            f"combined: {best_combined:.2f}, margin: {margin:.2f})"
        )
    elif is_moderate:
        status = 'NEEDS_REVIEW'
        confidence = min(max(confidence, 0.45), 0.64)  # 0.45 to 0.64
        reason = (
            f"Candidate topic '{best_topic.name}' assigned with moderate confidence "
            f"(semantic: {best_semantic:.2f}, overlap: {best_overlap:.2f}, "
            f"combined: {best_combined:.2f}). Please review."
        )
    else:
        status = 'UNCLASSIFIED'
        confidence = min(confidence, 0.30)
        return {
            'topic': None,
            'confidence': confidence,
            'status': 'UNCLASSIFIED',
            'reason': (
                f"No sufficiently relevant syllabus topic found "
                f"(best: '{best_topic.name}' with combined score {best_combined:.2f}). "
                f"Consider adding a relevant syllabus topic."
            ),
            'scores': {
                'best_semantic': round(best_semantic, 3),
                'best_overlap': round(best_overlap, 3),
                'best_combined': round(best_combined, 3),
                'margin': round(margin, 3),
            }
        }

    return {
        'topic': best_topic,
        'confidence': confidence,
        'status': status,
        'reason': reason,
        'scores': {
            'best_semantic': round(best_semantic, 3),
            'best_overlap': round(best_overlap, 3),
            'best_combined': round(best_combined, 3),
            'margin': round(margin, 3),
        }
    }


# ============================================================================
# 3. Batch Topic Assignment
# ============================================================================

def assign_topics_to_questions(question_paper, question_objects=None,
                               skip_manually_reviewed=True):
    """
    Assigns syllabus topics to extracted questions for a given paper.

    Rules:
    1. Only matches against existing SyllabusTopic records for the subject.
    2. NEVER creates new SyllabusTopic records from question text.
    3. If no syllabus topics exist, all questions are marked UNCLASSIFIED.
    4. Respects manually reviewed assignments (skip_manually_reviewed=True).
    5. Safe to run multiple times (idempotent).

    Args:
        question_paper: QuestionPaper instance
        question_objects: Optional list of ExtractedQuestion instances
        skip_manually_reviewed: If True, skip questions where needs_review=False
                               and topic is already set (manually verified)

    Returns:
        dict with counts: {auto_approved, needs_review, unclassified, skipped}
    """
    from ai_analysis.models import ExtractedQuestion
    from subjects.models import SyllabusTopic
    from ai_analysis.analyzer import get_embedding_model
    from django.db.models.signals import post_save, post_delete

    # Import signal handler to temporarily disconnect
    try:
        from ai_analysis.signals import invalidate_analysis_cache
        has_signal = True
    except ImportError:
        has_signal = False

    if question_objects is None:
        question_objects = list(ExtractedQuestion.objects.filter(question_paper=question_paper))

    if not question_objects:
        return {'auto_approved': 0, 'needs_review': 0, 'unclassified': 0, 'skipped': 0}

    subject = question_paper.subject
    existing_topics = list(SyllabusTopic.objects.filter(subject=subject).order_by('id'))

    # Determine which questions to process
    to_process = []
    skipped = 0
    for q in question_objects:
        if skip_manually_reviewed and (getattr(q, 'is_manually_reviewed', False) or (q.topic is not None and not q.needs_review)):
            # This question was already manually reviewed or approved - don't overwrite
            skipped += 1
            continue
        to_process.append(q)

    if not to_process:
        return {'auto_approved': 0, 'needs_review': 0, 'unclassified': 0, 'skipped': skipped}

    # Disconnect cache invalidation signals during bulk updates
    if has_signal:
        post_save.disconnect(invalidate_analysis_cache, sender=ExtractedQuestion)
        post_delete.disconnect(invalidate_analysis_cache, sender=ExtractedQuestion)

    counts = {'auto_approved': 0, 'needs_review': 0, 'unclassified': 0, 'skipped': skipped}

    try:
        if not existing_topics:
            # No syllabus topics - mark everything as UNCLASSIFIED
            logger.info(f"No syllabus topics found for subject '{subject.name}' (ID: {subject.id}). "
                       f"Marking {len(to_process)} questions as UNCLASSIFIED.")
            for q in to_process:
                q.topic = None
                q.confidence = 0.0
                q.reason = (
                    f"No syllabus topics defined for '{subject.name}'. "
                    f"Please add syllabus topics via the admin panel, then re-run topic assignment."
                )
                q.needs_review = True
                q.is_manually_reviewed = False
                q.save(update_fields=['topic', 'confidence', 'reason', 'needs_review', 'is_manually_reviewed'])
                counts['unclassified'] += 1
        else:
            # Encode syllabus topics
            model = get_embedding_model()
            topic_texts = []
            for t in existing_topics:
                # Build a rich text representation of the topic for embedding
                parts = [t.name]
                if t.description:
                    parts.append(t.description)
                topic_texts.append('. '.join(parts))

            topic_embeddings = model.encode(
                topic_texts, convert_to_numpy=True, normalize_embeddings=True
            )

            # Pre-compute topic tokens
            topic_tokens_cache = {}

            for q in to_process:
                result = match_question_to_topics(
                    q.question_text, existing_topics, model, topic_embeddings,
                    topic_tokens_cache=topic_tokens_cache
                )

                q.topic = result['topic']
                q.confidence = result['confidence']
                q.reason = result['reason']
                q.is_manually_reviewed = False

                if result['status'] == 'AUTO_APPROVED':
                    q.needs_review = False
                    counts['auto_approved'] += 1
                elif result['status'] == 'NEEDS_REVIEW':
                    q.needs_review = True
                    counts['needs_review'] += 1
                else:  # UNCLASSIFIED
                    q.needs_review = True
                    counts['unclassified'] += 1

                q.save(update_fields=['topic', 'confidence', 'reason', 'needs_review', 'is_manually_reviewed'])

    finally:
        if has_signal:
            post_save.connect(invalidate_analysis_cache, sender=ExtractedQuestion)
            post_delete.connect(invalidate_analysis_cache, sender=ExtractedQuestion)

    logger.info(
        f"Topic assignment for paper {question_paper.id}: "
        f"auto_approved={counts['auto_approved']}, needs_review={counts['needs_review']}, "
        f"unclassified={counts['unclassified']}, skipped={counts['skipped']}"
    )

    return counts


# ============================================================================
# 4. Reanalysis Across All Papers for a Subject
# ============================================================================

def reanalyse_all_questions(subject_id, skip_manually_reviewed=True):
    """
    Reanalyses topic assignments for ALL extracted questions in a subject.
    Safe to run multiple times. Does not create duplicate topic records.

    Args:
        subject_id: ID of the Subject
        skip_manually_reviewed: If True, preserves manually verified assignments

    Returns:
        dict with aggregate counts across all papers
    """
    from subjects.models import Subject
    from papers.models import QuestionPaper
    from ai_analysis.models import ExtractedQuestion

    subject = Subject.objects.get(id=subject_id)
    papers = QuestionPaper.objects.filter(subject=subject)

    totals = {'auto_approved': 0, 'needs_review': 0, 'unclassified': 0,
              'skipped': 0, 'papers_processed': 0}

    for paper in papers:
        questions = list(ExtractedQuestion.objects.filter(question_paper=paper))
        if not questions:
            continue

        counts = assign_topics_to_questions(
            paper, questions, skip_manually_reviewed=skip_manually_reviewed
        )
        for key in ('auto_approved', 'needs_review', 'unclassified', 'skipped'):
            totals[key] += counts[key]
        totals['papers_processed'] += 1

    logger.info(
        f"Reanalysis complete for subject '{subject.name}' (ID: {subject_id}): {totals}"
    )

    return totals
