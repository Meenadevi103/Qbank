"""
Universal Semantic AI Analysis Engine for Qbank.
Provides domain-agnostic, multi-feature semantic question understanding,
intent classification, entity/concept extraction, pairwise similarity calibration,
and clique-consistent repetition grouping across any academic discipline.
"""

import re
import numpy as np
from collections import defaultdict, Counter

# ============================================================================
# 1. Universal Cognitive Intent Categories (Bloom's Taxonomy-aligned)
# ============================================================================

INTENT_DEFINITION = "DEFINITION"
INTENT_EXPLANATION = "EXPLANATION"
INTENT_COMPARISON = "COMPARISON"
INTENT_DERIVATION = "DERIVATION"
INTENT_NUMERICAL = "NUMERICAL"
INTENT_PROCEDURAL = "PROCEDURAL"
INTENT_ENUMERATION = "ENUMERATION"
INTENT_ANALYSIS = "ANALYSIS"
INTENT_GENERAL = "GENERAL"

# Intent compatibility matrix (0.0 to 1.0)
INTENT_COMPATIBILITY = {
    (INTENT_DEFINITION, INTENT_DEFINITION): 1.00,
    (INTENT_DEFINITION, INTENT_EXPLANATION): 0.80,
    (INTENT_DEFINITION, INTENT_ENUMERATION): 0.70,
    (INTENT_DEFINITION, INTENT_COMPARISON): 0.50,
    (INTENT_DEFINITION, INTENT_ANALYSIS): 0.60,
    (INTENT_DEFINITION, INTENT_DERIVATION): 0.35,
    (INTENT_DEFINITION, INTENT_NUMERICAL): 0.20,
    (INTENT_DEFINITION, INTENT_PROCEDURAL): 0.20,

    (INTENT_EXPLANATION, INTENT_EXPLANATION): 1.00,
    (INTENT_EXPLANATION, INTENT_ANALYSIS): 0.85,
    (INTENT_EXPLANATION, INTENT_ENUMERATION): 0.75,
    (INTENT_EXPLANATION, INTENT_COMPARISON): 0.65,
    (INTENT_EXPLANATION, INTENT_DERIVATION): 0.60,
    (INTENT_EXPLANATION, INTENT_PROCEDURAL): 0.50,
    (INTENT_EXPLANATION, INTENT_NUMERICAL): 0.35,

    (INTENT_COMPARISON, INTENT_COMPARISON): 1.00,
    (INTENT_COMPARISON, INTENT_ANALYSIS): 0.75,
    (INTENT_COMPARISON, INTENT_ENUMERATION): 0.60,
    (INTENT_COMPARISON, INTENT_DERIVATION): 0.30,
    (INTENT_COMPARISON, INTENT_NUMERICAL): 0.25,
    (INTENT_COMPARISON, INTENT_PROCEDURAL): 0.30,

    (INTENT_DERIVATION, INTENT_DERIVATION): 1.00,
    (INTENT_DERIVATION, INTENT_ANALYSIS): 0.70,
    (INTENT_DERIVATION, INTENT_NUMERICAL): 0.40,
    (INTENT_DERIVATION, INTENT_PROCEDURAL): 0.30,
    (INTENT_DERIVATION, INTENT_ENUMERATION): 0.30,

    (INTENT_NUMERICAL, INTENT_NUMERICAL): 1.00,
    (INTENT_NUMERICAL, INTENT_ANALYSIS): 0.55,
    (INTENT_NUMERICAL, INTENT_PROCEDURAL): 0.45,
    (INTENT_NUMERICAL, INTENT_ENUMERATION): 0.20,

    (INTENT_PROCEDURAL, INTENT_PROCEDURAL): 1.00,
    (INTENT_PROCEDURAL, INTENT_ANALYSIS): 0.60,
    (INTENT_PROCEDURAL, INTENT_ENUMERATION): 0.50,

    (INTENT_ENUMERATION, INTENT_ENUMERATION): 1.00,
    (INTENT_ENUMERATION, INTENT_ANALYSIS): 0.65,

    (INTENT_ANALYSIS, INTENT_ANALYSIS): 1.00,
}

def get_intent_compatibility(intent1, intent2):
    """Returns cognitive intent compatibility score between 0.0 and 1.0."""
    if intent1 == intent2:
        return 1.0
    pair = (intent1, intent2)
    rev_pair = (intent2, intent1)
    if pair in INTENT_COMPATIBILITY:
        return INTENT_COMPATIBILITY[pair]
    if rev_pair in INTENT_COMPATIBILITY:
        return INTENT_COMPATIBILITY[rev_pair]
    return 0.50


# ============================================================================
# 2. Universal Text Normalization & Cleaners (Cross-Disciplinary)
# ============================================================================

# Academic stopwords common across sciences, humanities, law, and engineering
UNIVERSAL_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "with",
    "by", "from", "of", "about", "into", "through", "during", "before", "after",
    "above", "below", "between", "under", "again", "further", "then", "once",
    "here", "there", "when", "where", "why", "how", "all", "any", "both", "each",
    "few", "more", "most", "other", "some", "such", "no", "nor", "not", "only",
    "own", "same", "so", "than", "too", "very", "can", "will", "just", "should",
    "now", "is", "are", "was", "were", "be", "been", "being", "have", "has",
    "had", "do", "does", "did", "this", "that", "these", "those", "what", "which",
    "who", "whom", "its", "it", "they", "them", "their", "we", "us", "our",
    "following", "given", "various", "briefly", "short", "detail", "detailed",
    "suitable", "relevant", "respect", "regard", "terms", "notes", "note"
}

# Instructional action patterns
INTENT_PATTERNS = [
    (INTENT_DERIVATION, r"\b(?:derive|derivation|prove|proof|show\s+that|deduce|deduction|obtain\s+the\s+expression)\b"),
    (INTENT_NUMERICAL, r"\b(?:calculate|compute|solve|find\s+the\s+value|evaluate|determine\s+the\s+magnitude|estimate\s+the|find\s+the\s+root)\b"),
    (INTENT_COMPARISON, r"\b(?:differentiate|distinguish|compare|contrast|differences?\s+between|comparison\s+between|versus|vs\.?)\b"),
    (INTENT_DEFINITION, r"\b(?:define|definition|state|what\s+is\s+meant\s+by|what\s+do\s+you\s+understand\s+by|enunciate|formulate|give\s+the\s+statement)\b"),
    (INTENT_PROCEDURAL, r"\b(?:write\s+a\s+program|develop\s+an\s+algorithm|implement|pseudo-?code|design\s+a\s+circuit|construct|draw\s+the\s+flowchart)\b"),
    (INTENT_ENUMERATION, r"\b(?:list|enumerate|name\s+the|mention|state\s+any\s+(?:two|three|four|five)|give\s+any\s+(?:two|three|four))\b"),
    (INTENT_ANALYSIS, r"\b(?:critically\s+evaluate|analyze|analysis|examine|assess|comment\s+on|justify|elaborate)\b"),
    (INTENT_EXPLANATION, r"\b(?:explain|describe|discuss|illustrate|elucidate|clarify|working\s+principle|how\s+does)\b"),
]

def clean_academic_text(text):
    """
    Cleans OCR artifacts and exam boilerplate universally without altering formulas,
    mathematical variables, or discipline-specific terminology.
    """
    if not text:
        return ""

    # 1. Strip section markers, instructions, and exam headers
    text = re.sub(
        r"(?i)(?:SECTION\s+[A-Z]|PART\s*[-–]\s*[A-Z]|ANSWER\s+(?:ALL|ANY)\s+QUESTIONS?|P\.?\s*T\.?\s*O\.?|EACH\s+QUESTION\s+CARRIES.*)",
        " ",
        text
    )

    # 2. Fix hyphenated word breaks at line ends (e.g., "trans- former" -> "transformer")
    text = re.sub(r'([a-zA-Z]{2,})-\s+([a-zA-Z]{2,})', r'\1\2', text)

    # 3. Add space after punctuation where missing (avoiding decimals e.g. 3.14 or pH 7.4)
    text = re.sub(r'([a-zA-Z]{2,})([.,:;?])([a-zA-Z])', r'\1\2 \3', text)

    # 4. Normalize quotes, dashes and excessive horizontal spaces while preserving newlines
    text = re.sub(r'[\u2018\u2019]', "'", text)
    text = re.sub(r'[\u201C\u201D]', '"', text)
    text = re.sub(r'[\u2013\u2014]', '-', text)
    text = re.sub(r'[^\S\r\n]+', ' ', text)
    text = re.sub(r'\n{2,}', '\n', text)

    return text.strip()


# ============================================================================
# 3. Universal Question Facet Extractor
# ============================================================================

def detect_question_intent(text):
    """
    Identifies the primary cognitive intent (Bloom's Taxonomy level) of the question.
    """
    lower = text.lower()
    for intent, pattern in INTENT_PATTERNS:
        if re.search(pattern, lower):
            return intent
    # Default intent if starting with 'what' or 'why'
    if re.search(r"\b(?:what\s+is|what\s+are)\b", lower):
        return INTENT_DEFINITION
    if re.search(r"\b(?:why|how)\b", lower):
        return INTENT_EXPLANATION
    return INTENT_GENERAL

def is_numerical_question(text):
    """
    Detects if the question is an applied numerical computation problem.
    Checks for presence of concrete numerical figures, calculation units, and parameters.
    """
    lower = text.lower()
    # Check for numbers associated with units or variables (e.g. 50 kg, 220 V, 10 ms, 5%, $100, x = 5)
    has_units = bool(re.search(r'\b\d+(?:\.\d+)?\s*(?:kg|g|m|cm|mm|n|kn|j|kj|w|kw|v|kv|a|ma|hz|khz|mhz|ohm|sec|s|ms|min|hours?|%|rs\.?|\$|degrees?|rad)\b', lower))
    has_equations = bool(re.search(r'[a-zA-Z]\s*=\s*[-+]?\d+(?:\.\d+)?', text))
    has_math_ops = bool(re.search(r'\b(?:calculate|compute|find\s+the\s+value|evaluate)\b', lower) and re.search(r'\d+', text))
    return has_units or has_equations or has_math_ops

def extract_academic_concept(text):
    """
    Universally extracts the core academic entity / concept from any question across
    humanities, law, commerce, natural sciences, and engineering.
    """
    cleaned = clean_academic_text(text)
    
    # Strip instructional phrases from beginning
    concept_candidate = re.sub(
        r"(?i)^(?:define|state|explain|describe|discuss|differentiate\s+between|distinguish\s+between|compare|derive|calculate|compute|what\s+is\s+meant\s+by|what\s+is|what\s+are|write\s+a\s+(?:short\s+)?notes?\s+on|illustrate|with\s+(?:a\s+)?suitable\s+example|with\s+diagram)\s+",
        "",
        cleaned
    )
    # Strip trailing instructions
    concept_candidate = re.sub(
        r"(?i)\s+(?:with\s+(?:suitable\s+)?examples?|with\s+(?:a\s+)?neat\s+diagram|with\s+illustrations?|in\s+detail|briefly|and\s+its\s+applications?|and\s+state\s+its\s+assumptions?|and\s+explain\s+its\s+working)\.?$",
        "",
        concept_candidate
    )
    
    # Tokenize words while preserving acronyms and hyphenated technical terms
    words = re.findall(r'[a-zA-Z0-9_\-\+]+', concept_candidate)
    meaningful = [
        w for w in words
        if w.lower() not in UNIVERSAL_STOPWORDS and (len(w) > 2 or w.isupper() or w in ["b+", "c++", "pH"])
    ]

    if not meaningful:
        # Fallback to any non-stopwords
        fallback = [w for w in words if w.lower() not in UNIVERSAL_STOPWORDS]
        meaningful = fallback if fallback else ["General", "Concept"]

    # Select leading 2 to 5 meaningful words as the normalized concept label
    concept_tokens = meaningful[:5]
    core_title = " ".join(concept_tokens).title()
    return core_title, [w.lower() for w in meaningful]

def extract_question_facets(text):
    """
    Extracts all semantic facets of a question for universal comparison.
    """
    cleaned = clean_academic_text(text)
    intent = detect_question_intent(cleaned)
    is_num = is_numerical_question(cleaned)
    concept_label, concept_tokens = extract_academic_concept(cleaned)
    
    return {
        'raw_text': text,
        'cleaned_text': cleaned,
        'intent': intent,
        'is_numerical': is_num,
        'concept_label': concept_label,
        'concept_tokens': concept_tokens,
        'token_count': len(cleaned.split()),
    }


# ============================================================================
# 4. Multi-Feature Semantic Comparator & Calibrator
# ============================================================================

# Domain-agnostic contrasting modifiers that indicate distinct sub-concepts
CONTRASTING_MODIFIERS = [
    ("price", "income"),
    ("price", "cross"),
    ("income", "cross"),
    ("micro", "macro"),
    ("static", "dynamic"),
    ("short", "long"),
    ("monopoly", "oligopoly"),
    ("pnp", "npn"),
    ("ac", "dc"),
    ("auto", "core"),
    ("inward", "outward"),
    ("convex", "concave"),
    ("bfs", "dfs"),
    ("prim", "kruskal"),
    ("dijkstra", "prim"),
    ("heap", "bubble"),
    ("heap", "merge"),
    ("quick", "merge"),
    ("supply", "demand"),
    ("sn1", "sn2"),
    ("mandamus", "quo-warranto"),
    ("mandamus", "habeas"),
]

def has_exclusive_contrasting_modifiers(tokens1, tokens2):
    t1_set = set(tokens1)
    t2_set = set(tokens2)
    for m1, m2 in CONTRASTING_MODIFIERS:
        has_m1_in_1 = any(t == m1 or t.startswith(m1 + "-") or t.startswith(m1) for t in t1_set)
        has_m2_in_1 = any(t == m2 or t.startswith(m2 + "-") or t.startswith(m2) for t in t1_set)
        has_m1_in_2 = any(t == m1 or t.startswith(m1 + "-") or t.startswith(m1) for t in t2_set)
        has_m2_in_2 = any(t == m2 or t.startswith(m2 + "-") or t.startswith(m2) for t in t2_set)

        if has_m1_in_1 and not has_m2_in_1 and has_m2_in_2 and not has_m1_in_2:
            return True
        if has_m2_in_1 and not has_m1_in_1 and has_m1_in_2 and not has_m2_in_2:
            return True
    return False

def compute_concept_overlap(tokens1, tokens2):
    """
    Computes soft concept overlap using exact and 4-character stem matching,
    normalized by the smaller concept set to capture subset containment.
    """
    if not tokens1 or not tokens2:
        return 0.0

    s1 = set(tokens1)
    s2 = set(tokens2)
    
    matched = 0.0
    for t1 in s1:
        if t1 in s2:
            matched += 1.0
        elif any(t1[:4] == t2[:4] for t2 in s2 if len(t1) >= 4 and len(t2) >= 4):
            matched += 0.80

    return min(1.0, matched / max(1, min(len(s1), len(s2))))

def compare_question_pair(facets1, facets2, dense_sim):
    """
    Compares two questions using a calibrated multi-feature semantic approach.
    Combines:
    - Dense embedding similarity (SentenceTransformer)
    - Concept & terminology overlap
    - Cognitive intent & expected answer compatibility
    - Numerical vs Theoretical nature
    - Contrasting modifier checking
    """
    t1 = facets1['concept_tokens']
    t2 = facets2['concept_tokens']
    concept_overlap = compute_concept_overlap(t1, t2)
    intent1 = facets1['intent']
    intent2 = facets2['intent']
    intent_score = get_intent_compatibility(intent1, intent2)
    has_conflict = has_exclusive_contrasting_modifiers(t1, t2)

    num1 = facets1['is_numerical']
    num2 = facets2['is_numerical']

    len1 = max(1, facets1['token_count'])
    len2 = max(1, facets2['token_count'])
    scope_ratio = min(len1, len2) / max(len1, len2)

    # Composite similarity score
    composite = (
        0.50 * float(dense_sim) +
        0.30 * float(concept_overlap) +
        0.15 * float(intent_score) +
        0.05 * float(scope_ratio)
    )

    concept_name = facets1['concept_label']
    explanation = ""
    needs_review = False
    category = "UNIQUE"
    confidence = 0.50

    # Decision Rules
    if has_conflict:
        category = "SAME_BROAD_AREA"
        confidence = 0.85
        explanation = f"Shares the general academic domain of '{concept_name}', but distinguishes between contrasting concepts."
    elif dense_sim < 0.25 and concept_overlap < 0.20:
        category = "UNIQUE"
        confidence = round(1.0 - max(dense_sim, 0.0), 2)
        explanation = "Distinct question with no sufficiently similar counterpart in compared papers."
    elif num1 == num2 and intent_score >= 0.70 and ((dense_sim >= 0.80 and concept_overlap >= 0.25) or dense_sim >= 0.88 or (dense_sim >= 0.63 and concept_overlap >= 0.30 and intent_score >= 0.90)):
        category = "EXACT_REPEATED"
        confidence = round(min(0.99, max(dense_sim, composite) + 0.04), 2)
        explanation = f"Essentially identical question on '{concept_name}' with matching {intent1.lower()} objective."
        needs_review = (composite < 0.75)
    elif (dense_sim >= 0.55 and concept_overlap >= 0.15) or dense_sim >= 0.70:
        if not (num1 != num2 and dense_sim < 0.70):
            category = "VERY_CLOSE"
            confidence = round(min(0.95, max(dense_sim, composite)), 2)
            if intent1 != intent2:
                explanation = f"Tests the same core concept '{concept_name}', with variation in question intent ({intent1.title()} vs {intent2.title()})."
            else:
                explanation = f"Tests the same concept '{concept_name}' with slight variation in wording or required detail."
            needs_review = (composite < 0.68)
        else:
            category = "SAME_BROAD_AREA"
            confidence = 0.75
            explanation = f"Related to '{concept_name}', but one is qualitative theory while the other is an applied numerical problem."
    elif dense_sim >= 0.28 or concept_overlap >= 0.10:
        category = "SAME_BROAD_AREA"
        confidence = round(max(0.60, composite), 2)
        explanation = f"Belongs to the same broad subject area ('{concept_name}'), but tests distinct subtopics or different methods."
    else:
        category = "UNIQUE"
        confidence = round(1.0 - max(dense_sim, 0.0), 2)
        explanation = "Distinct question with no sufficiently similar counterpart in compared papers."

    return {
        'category': category,
        'composite_score': round(float(composite), 3),
        'semantic_sim': round(float(dense_sim), 3),
        'concept_overlap': round(float(concept_overlap), 3),
        'intent_score': round(float(intent_score), 2),
        'confidence': round(float(confidence), 2),
        'explanation': explanation,
        'needs_review': needs_review
    }


# ============================================================================
# 5. Clique-Consistent Repetition Grouping (No Transitive Chaining Errors)
# ============================================================================

def form_repetition_groups(questions, facets_list, sim_matrix):
    """
    Forms Exact Repeated, Very Close, and Broad Area groups using strict clique /
    complete-linkage consistency. Every pair in an Exact Repeated group is verified
    to be mutually Exact Repeated, eliminating transitive grouping bugs.
    
    Returns:
    (exact_groups, close_groups, broad_groups, unique_indices)
    where each group is a dict containing:
    {
        'topic': str,
        'category': str,
        'indices': list of int,
        'avg_score': float,
        'avg_confidence': float,
        'explanation': str,
        'representative_idx': int,
        'needs_review': bool
    }
    """
    n = len(questions)
    if n == 0:
        return [], [], [], []

    # Precompute pairwise relations
    pair_evals = {}
    for i in range(n):
        for j in range(i + 1, n):
            eval_res = compare_question_pair(facets_list[i], facets_list[j], sim_matrix[i, j])
            pair_evals[(i, j)] = eval_res
            pair_evals[(j, i)] = eval_res

    assigned = set()
    exact_groups = []
    close_groups = []
    broad_groups = []

    # Helper: Check if candidate index can join group under given category constraint
    def can_join_clique(candidate_idx, existing_group_indices, target_categories):
        cand_paper = questions[candidate_idx].question_paper_id
        for member_idx in existing_group_indices:
            res = pair_evals[(candidate_idx, member_idx)]
            if res['category'] not in target_categories:
                return False
        return True

    # -------------------------------------------------------------
    # Pass 1: Exact Repeated Groups (Must span at least 2 distinct papers)
    # -------------------------------------------------------------
    for i in range(n):
        if i in assigned:
            continue
        group = [i]
        for j in range(i + 1, n):
            if j in assigned:
                continue
            if can_join_clique(j, group, ["EXACT_REPEATED"]):
                group.append(j)

        papers_in_group = set(questions[idx].question_paper_id for idx in group)
        if len(group) >= 2 and len(papers_in_group) >= 2:
            for idx in group:
                assigned.add(idx)

            # Pick representative question (median length, highest centrality)
            centrality = {idx: sum(pair_evals[(idx, other)]['composite_score'] for other in group if other != idx) for idx in group}
            rep_idx = max(centrality, key=centrality.get)
            
            avg_score = np.mean([pair_evals[(a, b)]['composite_score'] for a in group for b in group if a != b])
            avg_conf = np.mean([pair_evals[(a, b)]['confidence'] for a in group for b in group if a != b])
            any_review = any(pair_evals[(a, b)]['needs_review'] for a in group for b in group if a != b)
            topic_label = facets_list[rep_idx]['concept_label']

            exact_groups.append({
                'topic': topic_label,
                'category': 'EXACT_REPEATED',
                'indices': group,
                'avg_score': round(float(avg_score), 2),
                'avg_confidence': round(float(avg_conf), 2),
                'explanation': f"Identical questions repeated across {len(papers_in_group)} examination years.",
                'representative_idx': rep_idx,
                'needs_review': any_review
            })

    # -------------------------------------------------------------
    # Pass 2: Very Close Groups (Must span at least 2 distinct papers)
    # -------------------------------------------------------------
    for i in range(n):
        if i in assigned:
            continue
        group = [i]
        for j in range(i + 1, n):
            if j in assigned:
                continue
            if can_join_clique(j, group, ["EXACT_REPEATED", "VERY_CLOSE"]):
                group.append(j)

        papers_in_group = set(questions[idx].question_paper_id for idx in group)
        if len(group) >= 2 and len(papers_in_group) >= 2:
            for idx in group:
                assigned.add(idx)

            centrality = {idx: sum(pair_evals[(idx, other)]['composite_score'] for other in group if other != idx) for idx in group}
            rep_idx = max(centrality, key=centrality.get)
            
            avg_score = np.mean([pair_evals[(a, b)]['composite_score'] for a in group for b in group if a != b])
            avg_conf = np.mean([pair_evals[(a, b)]['confidence'] for a in group for b in group if a != b])
            any_review = any(pair_evals[(a, b)]['needs_review'] for a in group for b in group if a != b)
            topic_label = facets_list[rep_idx]['concept_label']

            close_groups.append({
                'topic': topic_label,
                'category': 'VERY_CLOSE',
                'indices': group,
                'avg_score': round(float(avg_score), 2),
                'avg_confidence': round(float(avg_conf), 2),
                'explanation': f"Closely related questions testing '{topic_label}' with variations in question framing.",
                'representative_idx': rep_idx,
                'needs_review': any_review
            })

    # -------------------------------------------------------------
    # Pass 3: Same Broad Area Groups (Must span at least 2 distinct papers)
    # -------------------------------------------------------------
    for i in range(n):
        if i in assigned:
            continue
        group = [i]
        for j in range(i + 1, n):
            if j in assigned:
                continue
            if can_join_clique(j, group, ["EXACT_REPEATED", "VERY_CLOSE", "SAME_BROAD_AREA"]):
                group.append(j)

        papers_in_group = set(questions[idx].question_paper_id for idx in group)
        if len(group) >= 2 and len(papers_in_group) >= 2:
            for idx in group:
                assigned.add(idx)

            centrality = {idx: sum(pair_evals[(idx, other)]['composite_score'] for other in group if other != idx) for idx in group}
            rep_idx = max(centrality, key=centrality.get)
            topic_label = facets_list[rep_idx]['concept_label']

            broad_groups.append({
                'topic': topic_label,
                'category': 'SAME_BROAD_AREA',
                'indices': group,
                'avg_score': round(float(np.mean([pair_evals[(a, b)]['composite_score'] for a in group for b in group if a != b])), 2),
                'avg_confidence': 0.70,
                'explanation': f"Questions sharing the broad academic area of '{topic_label}', but testing different concepts.",
                'representative_idx': rep_idx,
                'needs_review': False
            })

    # -------------------------------------------------------------
    # Pass 4: Unique Questions
    # -------------------------------------------------------------
    unique_indices = [i for i in range(n) if i not in assigned]

    return exact_groups, close_groups, broad_groups, unique_indices


# ============================================================================
# 6. Universal Topic Frequency & Multi-Year Insights
# ============================================================================

def build_topic_frequency_analysis(all_questions, formatted_exact, formatted_close, formatted_broad, formatted_unique):
    """
    Computes universal topic-wise insights:
    - Frequently examined topics
    - Topics appearing in multiple academic years
    - Topics with exact repeated questions vs conceptually similar questions
    - Marks distribution by topic
    - Topics appearing only once
    """
    topic_map = defaultdict(lambda: {
        'topic': '',
        'total_appearances': 0,
        'exact_repeats': 0,
        'close_repeats': 0,
        'broad_appearances': 0,
        'unique_appearances': 0,
        'years': set(),
        'marks_list': [],
        'appearances': []
    })

    def extract_numeric_marks(m_str):
        if not m_str:
            return 0
        match = re.search(r'\b(\d+(?:\.\d+)?)\b', str(m_str))
        return float(match.group(1)) if match else 0

    # 1. Exact Repeated
    for group in formatted_exact:
        t = group['topic']
        rec = topic_map[t]
        rec['topic'] = t
        rec['exact_repeats'] += len(group['questions'])
        rec['total_appearances'] += len(group['questions'])
        for q in group['questions']:
            rec['years'].add(q['academic_year'])
            rec['marks_list'].append(extract_numeric_marks(q.get('marks')))
            rec['appearances'].append({
                'year': q['academic_year'],
                'question_number': f"Q{q['question_number']}" + (f"({q['part']})" if q.get('part') else ""),
                'category': 'Exact'
            })

    # 2. Very Close
    for group in formatted_close:
        t = group['topic']
        rec = topic_map[t]
        rec['topic'] = t
        rec['close_repeats'] += len(group['questions'])
        rec['total_appearances'] += len(group['questions'])
        for q in group['questions']:
            rec['years'].add(q['academic_year'])
            rec['marks_list'].append(extract_numeric_marks(q.get('marks')))
            rec['appearances'].append({
                'year': q['academic_year'],
                'question_number': f"Q{q['question_number']}" + (f"({q['part']})" if q.get('part') else ""),
                'category': 'Similar'
            })

    # 3. Same Broad Area
    for group in formatted_broad:
        t = group.get('broad_area') or group.get('topic')
        rec = topic_map[t]
        rec['topic'] = t
        rec['broad_appearances'] += len(group['questions'])
        rec['total_appearances'] += len(group['questions'])
        for q in group['questions']:
            rec['years'].add(q['academic_year'])
            rec['marks_list'].append(extract_numeric_marks(q.get('marks')))
            rec['appearances'].append({
                'year': q['academic_year'],
                'question_number': f"Q{q['question_number']}" + (f"({q['part']})" if q.get('part') else ""),
                'category': 'Broad Area'
            })

    # 4. Unique Questions
    for q in formatted_unique:
        t = q.get('topic') or "General Concept"
        rec = topic_map[t]
        rec['topic'] = t
        rec['unique_appearances'] += 1
        rec['total_appearances'] += 1
        rec['years'].add(q['academic_year'])
        rec['marks_list'].append(extract_numeric_marks(q.get('marks')))
        rec['appearances'].append({
            'year': q['academic_year'],
            'question_number': f"Q{q['question_number']}" + (f"({q['part']})" if q.get('part') else ""),
            'category': 'Unique'
        })

    # Compile structured summary
    results = []
    for t, rec in topic_map.items():
        total_m = sum(rec['marks_list'])
        results.append({
            'topic': t,
            'count': rec['total_appearances'],
            'exact_count': rec['exact_repeats'],
            'close_count': rec['close_repeats'],
            'broad_count': rec['broad_appearances'],
            'unique_count': rec['unique_appearances'],
            'distinct_years_count': len(rec['years']),
            'years': sorted(list(rec['years']), reverse=True),
            'total_marks': round(total_m, 1),
            'avg_marks': round(total_m / max(1, len(rec['marks_list'])), 1),
            'appearances': rec['appearances'],
            'is_multi_year': len(rec['years']) >= 2,
            'has_repetition': (rec['exact_repeats'] > 0 or rec['close_repeats'] > 0)
        })

    # Sort primarily by frequency, then by distinct years
    results.sort(key=lambda x: (x['exact_count'] + x['close_count'], x['count'], x['distinct_years_count']), reverse=True)
    return results
