import re
import logging

logger = logging.getLogger(__name__)

# Non-question lines to ignore at line start
IGNORE_LINE_STARTS = (
    'time', 'max', 'marks', 'register', 'reg. no', 'roll no', 'college',
    'university', 'b.tech', 'm.tech', 'bca', 'mca', 'bba', 'mba', 'b.com',
    'm.com', 'page', 'duration', 'date', 'code:', 'sub:', 'subject:',
    'semester', 'examination', 'degree', 'regulations'
)

def is_section_header(line):
    """
    Detects if a line is a section or module header.
    Examples:
    - SECTION A
    - PART - B
    - Module 1
    - PART A (10 x 2 = 20 Marks)
    """
    line_clean = line.strip()
    match = re.match(r'(?i)^(?:SECTION|PART|MODULE)\s*[-:]?\s*([A-Z0-9]+)', line_clean)
    if match:
        section_name = match.group(1).upper()
        # Look for section-level marks instruction in same line
        q_marks, total_marks = extract_section_instruction_marks(line_clean)
        return True, section_name, q_marks, total_marks
    return False, None, None, None

def extract_section_instruction_marks(line):
    """
    Extracts marks instructions from section headers or instruction lines.
    Examples:
    - 10 x 2 = 20 marks -> (q_marks='2', total_marks='20')
    - 5 * 10 = 50 -> (q_marks='10', total_marks='50')
    - Each question carries 2 marks -> (q_marks='2', total_marks=None)
    """
    # 1. Pattern: 10 x 2 = 20 marks
    mult_match = re.search(r'(\d+)\s*[xX*×]\s*(\d+)\s*=\s*(\d+)', line)
    if mult_match:
        count, per_q, total = mult_match.groups()
        # Usually format is count x marks_each = total_marks
        return per_q, total

    # 2. Pattern: Each question carries X marks
    each_match = re.search(r'(?i)(?:each\s+(?:question\s+)?carries|carries)\s+(\d+)\s*marks?', line)
    if each_match:
        return each_match.group(1), None

    return None, None

def is_instruction_line(line):
    """
    Checks if a line contains general exam instructions.
    """
    lower = line.strip().lower()
    return bool(re.match(r'(?i)^(?:answer|attempt|note:?)\s+(?:all|any|the following)', lower))

def is_question_start(line):
    """
    Detects if a line looks like the start of a question.
    Matches:
    - Main questions: '1.', '1)', 'Q1.', 'Q.1', 'Question 1', '13 (a)', '13(a)', '1:', '1 '
    - Subquestions on new line: '(a)', 'a)', '1(a)', '2(i)', '(i)', 'i)'
    """
    line_clean = line.strip()
    if not line_clean:
        return False, None, None

    lower_line = line_clean.lower()
    if any(lower_line.startswith(ig) for ig in IGNORE_LINE_STARTS):
        return False, None, None

    # Skip obvious section headers
    if re.match(r'(?i)^(?:SECTION|PART|MODULE)\b', line_clean):
        return False, None, None

    # Exclude arithmetic formulas like "10 x 2 = 20" or "5 * 10 = 50"
    if re.search(r'\d+\s*[xX*×]\s*\d+\s*=', line_clean):
        return False, None, None

    # 1. Main questions with optional sub-part:
    # "1.", "1)", "Q1.", "Q.1", "Question 1:", "13 (a)", "1(b)", "2(i)"
    main_pattern = re.compile(
        r'^(?:(?:Question|Q)\.?\s*)?(\d{1,3})[\.\)\:]?\s*(?:\(\s*([a-zA-Z0-9ivxIVX]{1,3})\s*\)|\b([a-zA-Z])\))?',
        re.IGNORECASE
    )
    match = main_pattern.match(line_clean)
    if match:
        q_num = match.group(1)
        part = match.group(2) or match.group(3)
        # Ensure it's not just a standalone year like 2024 or 2025 unless followed by punctuation
        if len(q_num) >= 4 and not (line_clean.startswith('Q') or line_clean.startswith('Question')):
            return False, None, None
        return True, q_num, part

    # 2. Subparts on their own line: "(a)", "a)", "(i)", "i)", "a."
    sub_pattern = re.compile(
        r'^(?:\(\s*([a-zA-Z0-9ivxIVX]{1,3})\s*\)|([a-zA-Z])[\)\.]|([ivxIVX]{1,4})\))\s+',
        re.IGNORECASE
    )
    sub_match = sub_pattern.match(line_clean)
    if sub_match:
        part = sub_match.group(1) or sub_match.group(2) or sub_match.group(3)
        return True, None, part

    return False, None, None

def extract_inline_marks(text):
    """
    Detects marks associated with a question string.
    Supports formats:
    - (5 marks), (5 Marks), (5M), (5 m)
    - [10], [10 marks], [10 Marks]
    - – 2M, - 2M, - 5 marks
    - 5 marks, 10 Marks (at end of question)
    - Isolated number at end: (10)

    Returns:
    (cleaned_text, extracted_marks, marks_source)
    """
    if not text:
        return text, None, 'NONE'

    cleaned_text = text.strip()
    extracted_marks = None
    marks_source = 'NONE'

    # Pattern 1: Explicit marks with M / Marks in parentheses or brackets
    # e.g. (5 marks), (10 Marks), [2M], (5m)
    p1 = r'(?:\[|\()\s*(\d{1,3})\s*(?:marks?|Marks?|MARKS?|[mM])\s*(?:\]|\))'
    m1 = re.search(p1, cleaned_text)
    if m1:
        extracted_marks = m1.group(1)
        cleaned_text = re.sub(p1, '', cleaned_text).strip()
        marks_source = 'INLINE'
        return cleaned_text, extracted_marks, marks_source

    # Pattern 2: Dash or colon followed by number and marks/M
    # e.g. – 2M, - 5 marks, : 10 Marks
    p2 = r'(?:[-–—:]\s*)(\d{1,2})\s*(?:marks?|Marks?|MARKS?|[mM])\b'
    m2 = re.search(p2, cleaned_text)
    if m2:
        extracted_marks = m2.group(1)
        cleaned_text = re.sub(p2, '', cleaned_text).strip()
        marks_source = 'INLINE'
        return cleaned_text, extracted_marks, marks_source

    # Pattern 3: Square brackets enclosing a 1 or 2 digit number
    # e.g. [10], [5]
    p3 = r'\[\s*(\d{1,2})\s*\]'
    m3 = re.search(p3, cleaned_text)
    if m3:
        extracted_marks = m3.group(1)
        cleaned_text = re.sub(p3, '', cleaned_text).strip()
        marks_source = 'INLINE'
        return cleaned_text, extracted_marks, marks_source

    # Pattern 4: Trailing "X marks" or "X Marks" or "X M" at the end of the question
    p4 = r'\b(\d{1,2})\s*(?:marks?|Marks?|MARKS?|[mM])\s*[\.\)]?\s*$'
    m4 = re.search(p4, cleaned_text)
    if m4:
        extracted_marks = m4.group(1)
        cleaned_text = re.sub(p4, '', cleaned_text).strip()
        marks_source = 'INLINE'
        return cleaned_text, extracted_marks, marks_source

    # Pattern 5: Parentheses with number at the very end of the text
    # e.g. "... explain normalization. (10)"
    p5 = r'\(\s*(\d{1,2})\s*\)\s*$'
    m5 = re.search(p5, cleaned_text)
    if m5:
        extracted_marks = m5.group(1)
        cleaned_text = re.sub(p5, '', cleaned_text).strip()
        marks_source = 'INLINE'
        return cleaned_text, extracted_marks, marks_source

    return cleaned_text, None, 'NONE'

def clean_question_text_boundaries(q_text):
    """
    Strips leading question numbers/parts from the question text itself.
    e.g. "1. (a) Explain deadlock" -> "Explain deadlock"
    """
    clean = q_text.strip()
    # Remove leading Q1., 1., 1), 1:
    clean = re.sub(r'^(?:(?:Question|Q)\.?\s*)?\d{1,3}[\.\)\:]?\s*', '', clean, flags=re.IGNORECASE)
    # Remove leading subpart (a), a), (i), i)
    clean = re.sub(r'^\(\s*[a-zA-Z0-9ivxIVX]{1,3}\s*\)\s*', '', clean)
    clean = re.sub(r'^[a-zA-Z0-9ivxIVX]{1,3}[\)\.]\s*', '', clean)
    return clean.strip()

def looks_like_continuation(prev_text, next_line):
    """
    Checks if next_line is a continuation of the previous question text across pages.
    """
    if not prev_text or not next_line:
        return False

    prev_trimmed = prev_text.strip()
    next_trimmed = next_line.strip()

    # If next_line is a section header or question start, it's definitely NOT continuation
    is_q, _, _ = is_question_start(next_trimmed)
    if is_q:
        return False
    is_sec, _, _, _ = is_section_header(next_trimmed)
    if is_sec:
        return False

    # 1. Next line starts with lowercase letter: almost certainly a sentence continuation
    if next_trimmed and next_trimmed[0].islower():
        return True

    # 2. Previous text ends with incomplete grammar / punctuation:
    # Ends with comma, colon, hyphen, preposition or conjunction
    incomplete_endings = (',', '-', '–', '—', ':', ';', 'and', 'or', 'of', 'the', 'with', 'in', 'to', 'for', 'by', 'a', 'an', 'that', 'which', 'between', 'as', 'into')
    prev_lower = prev_trimmed.lower()
    if any(prev_lower.endswith(end) for end in incomplete_endings):
        return True

    # 3. If previous text does NOT end with a terminal sentence mark (. ? !):
    if prev_trimmed[-1] not in ('.', '?', '!'):
        return True

    return False

def parse_document_questions(pages_data):
    """
    Comprehensive document-level question parser.
    Handles:
    - Multi-page question continuation
    - Accurate marks extraction (inline, section-level, continuation)
    - Subquestions with part tracking and subquestion marks
    - Document section boundaries and instructions

    Arguments:
    pages_data: list of tuples (page_number, page_text)

    Returns:
    list of dicts containing parsed questions with all metadata.
    """
    questions = []
    
    current_section = None
    section_mark = None
    section_total_marks = None

    active_q = None

    for page_num, raw_page_text in pages_data:
        if not raw_page_text or not raw_page_text.strip():
            continue

        # Split text into lines, normalize whitespace
        lines = [line.strip() for line in raw_page_text.split('\n') if line.strip()]

        for line_idx, line in enumerate(lines):
            # 1. Check for Section / Part header
            is_sec, sec_name, sec_q_mark, sec_tot = is_section_header(line)
            if is_sec:
                current_section = sec_name
                if sec_q_mark:
                    section_mark = sec_q_mark
                    section_total_marks = sec_tot
                continue

            # 2. Check for Section instruction lines (e.g. "Answer all questions. Each carries 2 marks.")
            if is_instruction_line(line) or len(line) < 80:
                ins_q_mark, ins_tot = extract_section_instruction_marks(line)
                if ins_q_mark:
                    section_mark = ins_q_mark
                    if ins_tot:
                        section_total_marks = ins_tot
                if is_instruction_line(line):
                    continue

            # 3. Check for OR separator between questions
            if re.match(r'^\[?OR\]?$', line, re.IGNORECASE):
                # Finalize active question before starting alternative
                if active_q:
                    _finalize_question(active_q, questions)
                    # Next question keeps section and question number context if needed
                    active_q = None
                continue

            # 4. Check for Question Start
            is_q, q_num, part = is_question_start(line)

            # Special check for page-boundary continuation:
            # If we are on the first few lines of a new page and active_q exists,
            # verify if this is continuation text rather than a new question.
            if active_q and not is_q:
                prev_text = " ".join(active_q['text_lines'])
                if looks_like_continuation(prev_text, line):
                    active_q['text_lines'].append(line)
                    active_q['end_page_number'] = page_num
                    active_q['is_continued'] = (page_num > active_q['start_page_number'])
                    continue

            if is_q:
                # We reached a genuine new question or subquestion!
                # Finalize previous active question
                if active_q:
                    _finalize_question(active_q, questions)

                # Initialize new active question
                active_q = {
                    'start_page_number': page_num,
                    'end_page_number': page_num,
                    'question_number': q_num or (questions[-1]['question_number'] if questions else "1"),
                    'part': part,
                    'section': current_section,
                    'section_mark': section_mark,
                    'text_lines': [line],
                    'is_continued': False,
                }
            else:
                # It's a body line of the active question
                if active_q:
                    active_q['text_lines'].append(line)
                    active_q['end_page_number'] = page_num
                    if page_num > active_q['start_page_number']:
                        active_q['is_continued'] = True

    # Finalize last question in document
    if active_q:
        _finalize_question(active_q, questions)

    # Post-process: Populate subquestion_marks mapping for parent questions
    _aggregate_subquestion_marks(questions)

    return questions

def _finalize_question(q_data, questions_list):
    """
    Cleans, extracts marks, and saves structured question data.
    """
    raw_text = " ".join(q_data['text_lines']).strip()
    if not raw_text or len(raw_text) < 6:
        return

    # Check right-aligned number mark on the last line (common OCR artifact)
    last_line_mark = None
    if len(q_data['text_lines']) > 1:
        last_line = q_data['text_lines'][-1].strip()
        if re.match(r'^\(?\s*\d{1,2}\s*\)?$', last_line):
            last_line_mark = re.sub(r'[^\d]', '', last_line)
            # Remove that line from question text
            q_data['text_lines'].pop()
            raw_text = " ".join(q_data['text_lines']).strip()

    # Extract inline marks from the text
    cleaned_text, inline_mark, marks_source = extract_inline_marks(raw_text)

    # Remove question numbers/parts from beginning of question text
    final_text = clean_question_text_boundaries(cleaned_text)

    # Determine final marks and source
    final_marks = None
    final_source = 'NONE'

    if inline_mark:
        final_marks = inline_mark
        final_source = 'CONTINUATION' if q_data.get('is_continued') and q_data.get('end_page_number') > q_data.get('start_page_number') else 'INLINE'
    elif last_line_mark:
        final_marks = last_line_mark
        final_source = 'INLINE'
    elif q_data.get('section_mark'):
        final_marks = q_data['section_mark']
        final_source = 'SECTION'

    # Filter out empty or trivially short non-questions
    if len(final_text) < 5:
        return

    questions_list.append({
        'page_number': q_data['start_page_number'],
        'end_page_number': q_data['end_page_number'],
        'question_number': str(q_data['question_number']),
        'part': q_data.get('part'),
        'section': q_data.get('section'),
        'question_text': final_text,
        'raw_text_block': raw_text,
        'marks': final_marks,
        'section_marks': q_data.get('section_mark'),
        'marks_source': final_source,
        'is_continued': q_data.get('is_continued', False),
        'subquestion_marks': None,  # Computed in aggregation step
    })

def _aggregate_subquestion_marks(questions):
    """
    Builds a JSON-compatible dict of subquestion marks for questions with parts.
    e.g. {'a': '5', 'b': '5'}
    """
    by_qnum = {}
    for q in questions:
        qnum = q['question_number']
        part = q.get('part')
        marks = q.get('marks')
        if part and marks:
            by_qnum.setdefault(qnum, {})[part.lower()] = marks

    for q in questions:
        qnum = q['question_number']
        if qnum in by_qnum and len(by_qnum[qnum]) > 1:
            q['subquestion_marks'] = by_qnum[qnum]

def parse_questions_from_text(text, page_number=1, context=None, is_last_page=True):
    """
    Backward-compatible single-page adapter that delegates to parse_document_questions.
    """
    pages_data = [(page_number, text)]
    questions = parse_document_questions(pages_data)
    return questions, (context or {})
