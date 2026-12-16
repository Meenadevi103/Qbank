# Deploying Rajagiri PaperVault on PythonAnywhere (Free Demo)

This guide deploys the lightweight hosted web frontend of **Rajagiri PaperVault** on a PythonAnywhere free tier account using SQLite (`demo_bundle/db.sqlite3`) and `requirements-web.txt` — **without** installing PaddleOCR, PyTorch, or SentenceTransformers on the web host.

> **Local OCR & AI Analysis:** PDF extraction, PaddleOCR, and local SentenceTransformer analysis continue to run on your local machine using `requirements.txt` and `python manage.py qcluster`. Precomputed `SubjectAnalysisCache` results stored in the SQLite database are served directly by the hosted site.

---

## 1. Prerequisites & Python Version

* **Python Version:** **Python 3.11** (`python3.11`)
* **Requirements File:** `requirements-web.txt` (`Django`, `django-q2`, `reportlab`, `python-dotenv`)
* **Sanitized Demo Bundle:** `demo_bundle/db.sqlite3` and `demo_bundle/media/` (contains approved sample papers only, with `0` user accounts, `0` pending submissions, and `0` emails/credentials).

---

## 2. PythonAnywhere Bash Console Setup

Open a **Bash console** in PythonAnywhere and run:

```bash
# 1. Clone the repository and switch to the release branch
git clone <your-repo-url> ~/Qbank
cd ~/Qbank
git checkout release/papervault-v1-clean

# 2. Create and activate a Python 3.11 virtual environment
python3.11 -m venv ~/qbank-venv
source ~/qbank-venv/bin/activate

# 3. Install lightweight web-only dependencies
pip install --upgrade pip
pip install -r requirements-web.txt

# 4. Generate a fresh Django SECRET_KEY
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### Create a Private `.env` File (`DEBUG=False`)
Create `~/Qbank/.env` (replace `<your-generated-secret-key>` and `<your-username>`):

```bash
cat << 'EOF' > ~/Qbank/.env
DEBUG=False
SECRET_KEY=<your-generated-secret-key>
ALLOWED_HOSTS=<your-username>.pythonanywhere.com
EOF
chmod 600 ~/Qbank/.env
```

### Place the Sanitized Demo Database & Media Files
Upload `demo_bundle/db.sqlite3` and `demo_bundle/media/` from your local machine into `~/Qbank/db.sqlite3` and `~/Qbank/media/` (for example via PythonAnywhere **Files** or `scp`/`rsync`), then run:

```bash
cd ~/Qbank
source ~/qbank-venv/bin/activate

# Ensure migrations are up to date and collect static files
python manage.py migrate --check
python manage.py collectstatic --noinput
python manage.py check
```

*(Optional: If you want an admin login on the hosted demo, run `python manage.py createsuperuser`.)*

---

## 3. Web Tab Configuration

In the PythonAnywhere **Web** tab:

1. **Source code:** `/home/<your-username>/Qbank`
2. **Working directory:** `/home/<your-username>/Qbank`
3. **Virtualenv:** `/home/<your-username>/qbank-venv`
4. **Static files mapping:**
   * **URL:** `/static/`
   * **Directory:** `/home/<your-username>/Qbank/staticfiles`
   * **Important — Do NOT add a `/media/` static mapping.** When `DEBUG=False`, Django does not expose `MEDIA_URL` directly, so all PDFs are served only through `/papers/<id>/view/` and `/papers/<id>/download/`. Unpublished or pending student submissions in `media/submissions/` remain private.

---

## 4. WSGI Configuration File

Open the **WSGI configuration file** link in the **Web** tab (`/var/www/<your-username>_pythonanywhere_com_wsgi.py`) and replace its contents with:

```python
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

project_home = '/home/<your-username>/Qbank'
if project_home not in sys.path:
    sys.path.insert(0, project_home)

load_dotenv(Path(project_home) / '.env')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'qbank.settings')

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```

Click **Reload `<your-username>.pythonanywhere.com`** in the **Web** tab and visit `https://<your-username>.pythonanywhere.com/`.

