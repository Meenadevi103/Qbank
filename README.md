# Rajagiri PaperVault (Qbank)- https://meenadevi.pythonanywhere.com/

**Rajagiri PaperVault** is a Django-based academic question paper archive and AI-assisted analysis platform built for **Rajagiri College of Social Sciences (RCSS)**. It solves the problem of scattered, unindexed previous-year question papers by giving students a structured, fast-to-browse archive and giving faculty/administrators an automated PDF extraction, topic classification, and multi-year repetition analysis pipeline.

---

## Who Uses It

* **Students:** Browse question papers by Department, Programme Type (`UG`, `PG`, `Integrated Programmes`), Programme, Semester, and Subject; search across subjects, codes, programmes, and years; view or download PDFs; inspect multi-year AI repetition & topic insights; and submit missing question papers for admin review.
* **Faculty / Admins:** Manage the academic catalog (Departments, Programmes, Semesters, Subjects), upload official question papers or review/approve student submissions, monitor background extraction tasks, review and correct extracted questions/marks/topics, and export PDF analysis reports.

---

## Key Features & Workflows

### 1. Student Browsing, Search & Submissions
* **Structured Academic Navigation:**
  * Example path: **Home** (`/`) → **Browse by Department** (or **View All** at `/departments/`) → **Computer Science** (`/departments/<id>/`) → **PG (Postgraduate Programmes)** / **MCA** (`/departments/course/<id>/`) → **Semester 2** (`/subjects/semester/<id>/`) → **Java Programming** (`/papers/subject/<id>/`) → **View PDF** (`/papers/<id>/view/`) or **Download** (`/papers/<id>/download/`).
* **Shared Breadcrumb & Department-Wide Search:**
  * Every page in the Departments hierarchy includes a shared breadcrumb-and-search row (`/departments/` searches all departments; inside any department, programme, semester, or subject page, the search bar searches across all programmes, semesters, subjects, subject codes, and question papers within that department).
  * Typing from the first character triggers ranked prefix/word-start autocomplete suggestions (`/search/suggestions/`), while pressing **Enter** or clicking **Search** opens `/search/` with full matching items and question papers.
* **Recently Used First Ordering (Client-Side):**
  * Implemented in `static/js/student_recent.js` using browser `localStorage` (`rpv_recent_*`) keyed by list and parent selection (e.g., `department`, `programme:<dept_id>`, `semester:<course_id>`, `subject:<semester_id>`).
  * Each browser profile maintains its own recently clicked/selected items at the top of cards and dropdowns without altering admin lists or database ordering.
  * Homepage **Browse by Department** also tracks recently visited departments in `request.session['recent_departments']`, displaying up to 5 recent departments plus **View All**.
* **Student Paper Contributions:**
  * **Homepage (`/`):** Cascading **Department → Programme Type → Programme → Semester → Subject** dropdowns (with a *"My subject isn't listed"* option for missing subjects), Exam Year, optional email, and PDF upload.
  * **Subject Page (`/papers/subject/<id>/`):** Uses the current subject automatically and asks only for Exam Year, optional email, and PDF.
  * All student uploads are saved as `Pending Review` (`PaperSubmission`) and trigger a floating toast confirmation (`"Paper submitted for review."`) without publishing or running extraction until approved.

### 2. Staff / Admin Workflow
* **Admin Interfaces:**
  * Custom Admin Dashboard at `/dashboard/` (requires staff login via `/admin-login/`).
  * Standard Django Admin at `/admin-login/`.
* **Catalog Management:**
  * Manage **Academics** (Departments, Programmes with `UG`/`PG`/`INTEGRATED` types, Semesters, Subjects) and **Question Papers** (`/dashboard/papers/`) with cascading filters and live search suggestions.
* **Student Paper Submissions Review (`/dashboard/submissions/`):**
  * Displays Course/Programme, Semester, Subject (with inline **Create** or **Link Existing** controls if the student reported a missing subject), Exam Year, optional submitter email, **Preview PDF**, **Status**, **Already Exists** (`Yes`/`No` via SHA-256 `file_hash` comparison against published papers for the same subject and year, even if filenames differ), and **Edit / Accept / Reject** actions.
  * **Accept** rechecks for duplicates inside an atomic transaction, publishes the `QuestionPaper`, and enqueues extraction + semantic analysis once. **Reject** keeps the submission unpublished.
* **Question Review & Topic Correction (`/dashboard/papers/<id>/correction/`):**
  * Displays extracted questions alongside rendered page images, marks, mutually exclusive counts (**Auto-Approved**, **Needs Review**, **Unclassified**), syllabus-scoped topic dropdowns, **`+ Other / Add New Topic...`** validation, and manual-review preservation (`is_manually_reviewed=True`).

---

## How PDF Extraction, OCR, Background Jobs & AI Analysis Work

1. **Background Task Queue (`django-q2`):**
   * Configured in `qbank/settings.py` (`Q_CLUSTER`, ORM broker, `qbank_cluster`).
   * Uploading or approving a `QuestionPaper` triggers `ai_analysis/signals.py` (`post_save` + `transaction.on_commit`) to enqueue `ai_analysis.tasks.run_extraction_task` with atomic locking so duplicate workers never process the same paper simultaneously.
2. **Hybrid PDF + OCR Pipeline (`ai_analysis/pipeline.py`, `ai_analysis/extractor.py`):**
   * Validates PDF integrity, page count, and encryption.
   * Uses **PyMuPDF** (`fitz`) to extract native text page-by-page; automatically falls back to **PaddleOCR** (CPU mode, `FLAGS_enable_pir_api=0`, `FLAGS_use_mkldnn=0`) only on scanned or low-text pages while preserving page numbers.
3. **Multi-Page Question & Marks Parsing (`ai_analysis/parser.py`):**
   * Detects question numbering (`1.`, `1)`, `Q1.`, `Question 1`, subquestions `1(a)`, `2(i)`), sections, and marks (`(5 marks)`, `[10]`, `2M`, section instructions), merging questions that span page boundaries.
4. **Local Syllabus Topic Matching & Universal Semantic Analysis (`ai_analysis/topic_matcher.py`, `ai_analysis/semantic_engine.py`, `ai_analysis/analyzer.py`):**
   * Runs 100% locally offline (no external LLM/Gemini APIs) using **SentenceTransformers** (`all-MiniLM-L6-v2`) and **scikit-learn** cosine similarity.
   * Assigns syllabus topics (`SyllabusTopic`) with calibrated confidence thresholds and classifies cross-paper question pairs into **Exact Repeated**, **Very Close**, **Same Broad Area**, and **Unique**, caching results in `SubjectAnalysisCache` and exporting PDF reports via **ReportLab** (`/ai_analysis/download/<subject_id>/`).

---

## Verified Tech Stack

| Technology | Purpose |
| :--- | :--- |
| **Django (`>=5.0,<6.0`)** | Core web framework, ORM, authentication, templates, and admin |
| **SQLite** | Default local database (`db.sqlite3`) |
| **Django-Q2 (`>=1.7.0`)** | Asynchronous background worker queue (`qcluster`) using the Django ORM broker |
| **PyMuPDF (`>=1.22.0`)** | Native PDF text extraction, validation, and page image rendering |
| **PaddlePaddle / PaddleOCR / PaddleX (`>=3.0.0`)** | Local CPU OCR fallback for scanned PDF pages |
| **SentenceTransformers (`>=3.0.0`) & scikit-learn** | Offline `all-MiniLM-L6-v2` embeddings and cosine similarity for topic matching and repetition analysis |
| **ReportLab (`>=4.0.0`)** | Downloadable PDF semantic analysis report generation |
| **Tailwind CSS & Bootstrap 5** | Student portal UI (Tailwind) and Admin Dashboard UI (Bootstrap 5 + Bootstrap Icons) |
| **python-dotenv (`>=1.0.0`)** | Loading `.env` environment configuration |

---

## Local Setup Instructions

### 1. Create & Activate Virtual Environment
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```
*(On macOS/Linux: `source venv/bin/activate`)*

### 2. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 3. Configure Environment Variables
Create a `.env` file in the project root (do not commit `.env`):

```env
DEBUG=True
SECRET_KEY=replace-with-a-long-random-secret-key
ALLOWED_HOSTS=localhost,127.0.0.1
Q_CLUSTER_WORKERS=2
```

* `SECRET_KEY` — Django cryptographic signing key (defaults to an insecure dev key if omitted).
* `DEBUG` — Set `True` for local development, `False` in production.
* `ALLOWED_HOSTS` — Comma-separated allowed hostnames (e.g., `localhost,127.0.0.1`).
* `Q_CLUSTER_WORKERS` — Number of concurrent Django-Q2 worker processes (default `2`).

### 4. Run Database Migrations & Create Admin Account
```powershell
python manage.py migrate
python manage.py createsuperuser
```

### 5. Start the Web Server & Background Worker
Open two terminals with `venv` activated:

* **Terminal 1 — Django Web Server:**
  ```powershell
  python manage.py runserver 8000
  ```
* **Terminal 2 — Django-Q2 Background Worker (for PDF extraction & AI analysis):**
  ```powershell
  python manage.py qcluster
  ```

### 6. Run Automated Checks & Tests
```powershell
python manage.py check
python manage.py test core papers departments subjects
python manage.py test ai_analysis.tests
```

---

## Hosted Demo Deployment (PythonAnywhere)

For lightweight hosting without installing PaddleOCR, PyTorch, or embedding models, use `requirements-web.txt` and the sanitized `demo_bundle/` database & media. See [`PYTHONANYWHERE_DEPLOY.md`](PYTHONANYWHERE_DEPLOY.md) for the exact Python 3.11 setup, `DEBUG=False` `.env` configuration, WSGI file, and static/private media rules.

---

## Quick Evaluator Demo Walkthrough

1. **Browse & Download (Student):**
   * Open `http://127.0.0.1:8000/`.
   * Click **Computer Science** (or **View All** → `/departments/`), filter by **PG** or click **MCA** → **Semester 2** → **Java Programming**, then click **View PDF** or **Download**.
   * Click **AI Analysis** on a subject with 2+ processed papers to view **Exact Repeated**, **Very Close**, **Same Broad Area**, **Unique**, and **Multi-Year Topic Frequency Insights**, or click **Download Analysis Report**.
2. **Department-Wide Search & Recently Used First:**
   * From any page inside **Computer Science** (such as a BCA programme page), type `op` or `MCA401` in the breadcrumb-row search bar to see ranked word-start/code suggestions, and press **Enter** to view all matching items within Computer Science.
   * Return to the previous list or refresh the page: your most recently clicked Department, Programme, Semester, and Subject appear first (stored per browser profile in `localStorage`).
3. **Student Submission & Admin Approval:**
   * Submit a sample PDF from the homepage (**Department → Programme Type → Programme → Semester → Subject**) or a subject page. Confirm the `"Paper submitted for review."` toast appears and the paper is not yet public.
   * Log in at `http://127.0.0.1:8000/admin-login/` with your superuser account, open **Paper Submissions** (`/dashboard/submissions/`), preview the PDF, verify **Already Exists** (`Yes`/`No`), edit details if needed, and click **Accept** to publish and trigger background extraction/analysis.
