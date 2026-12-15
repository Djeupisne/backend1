from flask import Flask, request, jsonify, send_file, redirect, make_response
from flask_cors import CORS
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
import os, hashlib, datetime, uuid, json, re, threading, io, csv, unicodedata, zipfile, time, gc, random, tempfile, mimetypes, traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from werkzeug.utils import secure_filename
from supabase import create_client, Client
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger('pdfminer').setLevel(logging.WARNING)
logging.getLogger('pdfplumber').setLevel(logging.WARNING)
logger = logging.getLogger(__name__)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import pdfplumber
    PDFPLUMBER_AVAILABLE = True
except ImportError:
    PDFPLUMBER_AVAILABLE = False

try:
    import PyPDF2
    PYPDF2_AVAILABLE = True
except ImportError:
    PYPDF2_AVAILABLE = False

try:
    import pytesseract
    from pdf2image import convert_from_bytes
    OCR_AVAILABLE = True
    logger.info("OCR (pytesseract + pdf2image) disponible pour les PDF scannes")
except ImportError:
    OCR_AVAILABLE = False
    logger.warning("OCR non disponible.")

try:
    from docx import Document
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    import chardet
    CHARDET_AVAILABLE = True
except ImportError:
    CHARDET_AVAILABLE = False

try:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, KeepTogether
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm, inch
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib import fonts
    from reportlab.pdfgen import canvas
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

try:
    import openpyxl
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, GradientFill, colors as xl_colors
    from openpyxl.utils import get_column_letter
    from openpyxl.chart import BarChart, Reference, PieChart
    from openpyxl.chart.label import DataLabelList
    from openpyxl.chart.series import DataPoint
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
    logger.info("OpenAI importe avec succes")
except ImportError as e:
    OPENAI_AVAILABLE = False
    logger.error(f"Erreur import OpenAI: {e}")

try:
    from google import genai
    from google.genai import types
    GEMINI_AVAILABLE = True
    logger.info("Google Gemini (genai) importe avec succes")
except ImportError:
    GEMINI_AVAILABLE = False
    logger.warning("Google Gemini non disponible. pip install google-genai")

# =====================================================================
# CONFIGURATION & SECURITE
# =====================================================================
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_REASONING_ENABLED = os.getenv("OPENROUTER_REASONING_ENABLED", "false").lower() == "true"
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
CDOTCHAD_API_KEY = os.getenv("CDOTCHAD_API_KEY", "cle-secrete-cdotchad-2024")
CDOTCHAD_READ_API_KEY = os.getenv("CDOTCHAD_READ_API_KEY", "cle-lecture-cdotchad-2026")
BACKEND_URL = os.getenv("BACKEND_URL", "https://backend1-1-lwnw.onrender.com")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
BREVO_API_KEY = os.getenv('BREVO_API_KEY', '')
SMTP_FROM = os.getenv('SMTP_FROM', 'RecrutBank RH <oualoumidjeupisne@gmail.com>')

logger.info(f"OPENROUTER_API_KEY: {'Presente' if OPENROUTER_API_KEY else 'Manquante'}")
logger.info(f"OPENROUTER_REASONING: {'Active' if OPENROUTER_REASONING_ENABLED else 'Desactive'}")
logger.info(f"DEEPSEEK_API_KEY: {'Presente' if DEEPSEEK_API_KEY else 'Manquante'}")
logger.info(f"CDOTCHAD_API_KEY: {'Presente' if CDOTCHAD_API_KEY else 'Manquante'}")
logger.info(f"CDOTCHAD_READ_API_KEY: {'Presente' if CDOTCHAD_READ_API_KEY else 'Manquante'}")
logger.info(f"OCR Disponible: {'Oui' if OCR_AVAILABLE else 'Non'}")
logger.info(f"GEMINI_API_KEY: {'Presente' if GEMINI_API_KEY else 'Manquante'}")
logger.info(f"GROQ_API_KEY: {'Presente' if GROQ_API_KEY else 'Manquante'}")
logger.info(f"BACKEND_URL (keep-alive): {BACKEND_URL}")

_client = None
_PROVIDER = "None"
_MODEL = None
IA_ANALYSE_ACTIVE = False
ACTIVE_MODELS = []

# =====================================================================
# CONFIGURATION MULTI-PROVIDER
# =====================================================================
GEMINI_MODELS = [{"name": "Gemini 3.5 Flash", "model": "gemini-3.5-flash", "priority": 1, "supports_reasoning": False}]
GROQ_MODELS = [
    {"name": "GPT-OSS 120B (Groq)", "model": os.getenv("GROQ_MODEL_1", "openai/gpt-oss-120b"), "priority": 3, "supports_reasoning": False},
    {"name": "Qwen3 27B (Groq)", "model": os.getenv("GROQ_MODEL_QWEN", "qwen/qwen3-27b"), "priority": 5, "supports_reasoning": False},
    {"name": "GPT-OSS 20B (Groq)", "model": os.getenv("GROQ_MODEL_2", "openai/gpt-oss-20b"), "priority": 8, "supports_reasoning": False},
]
OPENROUTER_MODELS = [
    {"name": "Nemotron 3 Ultra", "model": os.getenv("IA_MODEL_1", "nvidia/nemotron-3-ultra-550b-a55b:free"), "priority": 10, "supports_reasoning": False},
    {"name": "OpenRouter Free Router", "model": os.getenv("IA_MODEL_3", "openrouter/free"), "priority": 11, "supports_reasoning": False},
]
IA_FALLBACK_ENABLED = os.getenv("IA_FALLBACK_ENABLED", "true").lower() == "true"
IA_MAX_RETRIES = int(os.getenv("IA_MAX_RETRIES", "5"))
IA_MODEL_TIMEOUT = int(os.getenv("IA_MODEL_TIMEOUT", "180"))

def initialize_ia_clients():
    global _client, _PROVIDER, _MODEL, IA_ANALYSE_ACTIVE, ACTIVE_MODELS
    ACTIVE_MODELS = []
    if GEMINI_API_KEY and GEMINI_AVAILABLE:
        try:
            client = genai.Client(api_key=GEMINI_API_KEY)
            resp = client.models.generate_content(model="gemini-3.5-flash", contents="Test")
            if resp and resp.text:
                ACTIVE_MODELS.append({"client": client, "model": "gemini-3.5-flash", "name": "Gemini 3.5 Flash", "provider": "Google", "base_url": "google", "priority": 1, "supports_reasoning": False, "is_gemini": True})
                logger.info("Gemini 3.5 Flash initialise avec succes")
        except Exception as e:
            logger.warning(f"Gemini indisponible: {e}")
    if GROQ_API_KEY and OPENAI_AVAILABLE:
        for model_config in GROQ_MODELS:
            try:
                client = OpenAI(api_key=GROQ_API_KEY, base_url=GROQ_BASE_URL, timeout=30)
                test_response = client.chat.completions.create(model=model_config["model"], messages=[{"role": "user", "content": "Test"}], max_tokens=5, temperature=0)
                if test_response and test_response.choices:
                    ACTIVE_MODELS.append({"client": client, "model": model_config["model"], "name": f"Groq - {model_config['name']}", "provider": "Groq", "base_url": GROQ_BASE_URL, "priority": model_config.get("priority", 10), "supports_reasoning": model_config.get("supports_reasoning", False), "is_gemini": False})
                    logger.info(f"Groq - {model_config['name']} initialise avec succes")
            except Exception as e:
                error_str = str(e)
                if "429" in error_str or "rate limit" in error_str.lower():
                    client = OpenAI(api_key=GROQ_API_KEY, base_url=GROQ_BASE_URL, timeout=IA_MODEL_TIMEOUT)
                    ACTIVE_MODELS.append({"client": client, "model": model_config["model"], "name": f"Groq - {model_config['name']}", "provider": "Groq", "base_url": GROQ_BASE_URL, "priority": model_config.get("priority", 10), "supports_reasoning": model_config.get("supports_reasoning", False), "is_gemini": False})
                    logger.warning(f"Groq - {model_config['name']} en rate limit (429) — ajoute quand meme")
                else:
                    logger.warning(f"Groq - {model_config['name']} indisponible: {e}")
    if OPENROUTER_API_KEY:
        for model_config in OPENROUTER_MODELS:
            try:
                client = OpenAI(api_key=OPENROUTER_API_KEY, base_url=OPENROUTER_BASE_URL, timeout=30)
                test_response = client.chat.completions.create(model=model_config["model"], messages=[{"role": "user", "content": "Test"}], max_tokens=5, temperature=0)
                if test_response and test_response.choices:
                    ACTIVE_MODELS.append({"client": client, "model": model_config["model"], "name": f"OpenRouter - {model_config['name']}", "provider": "OpenRouter", "base_url": OPENROUTER_BASE_URL, "priority": model_config.get("priority", 10), "supports_reasoning": model_config.get("supports_reasoning", False), "is_gemini": False})
                    logger.info(f"OpenRouter - {model_config['name']} initialise avec succes")
            except Exception as e:
                error_str = str(e)
                if "429" in error_str or "rate limit" in error_str.lower():
                    client = OpenAI(api_key=OPENROUTER_API_KEY, base_url=OPENROUTER_BASE_URL, timeout=IA_MODEL_TIMEOUT)
                    ACTIVE_MODELS.append({"client": client, "model": model_config["model"], "name": f"OpenRouter - {model_config['name']}", "provider": "OpenRouter", "base_url": OPENROUTER_BASE_URL, "priority": model_config.get("priority", 10), "supports_reasoning": model_config.get("supports_reasoning", False), "is_gemini": False})
                    logger.warning(f"{model_config['name']} en rate limit (429) — ajoute quand meme")
                else:
                    logger.warning(f"{model_config['name']} indisponible: {e}")
    if DEEPSEEK_API_KEY:
        try:
            client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url="https://api.deepseek.com", timeout=30)
            test_response = client.chat.completions.create(model=DEEPSEEK_MODEL, messages=[{"role": "user", "content": "Test"}], max_tokens=5, temperature=0)
            if test_response and test_response.choices:
                ACTIVE_MODELS.append({"client": client, "model": DEEPSEEK_MODEL, "name": "DeepSeek", "provider": "DeepSeek", "base_url": "https://api.deepseek.com", "priority": 99, "supports_reasoning": False, "is_gemini": False})
                logger.info("DeepSeek initialise avec succes")
        except Exception as e:
            logger.warning(f"DeepSeek indisponible: {e}")
    ACTIVE_MODELS.sort(key=lambda x: x.get("priority", 10))
    if ACTIVE_MODELS:
        _client = ACTIVE_MODELS[0]["client"]
        _MODEL = ACTIVE_MODELS[0]["model"]
        _PROVIDER = ACTIVE_MODELS[0]["name"]
        IA_ANALYSE_ACTIVE = True
        logger.info(f"{len(ACTIVE_MODELS)} modele(s) actif(s):")
        for m in ACTIVE_MODELS:
            supports = "[LOGIQUE]" if m.get("supports_reasoning", False) and OPENROUTER_REASONING_ENABLED else "[STANDARD]"
            if m.get("is_gemini"):
                provider_tag = "Google"
            elif m.get("provider") == "Groq":
                provider_tag = "Groq"
            else:
                provider_tag = "OpenRouter"
            logger.info(f"   {supports} {provider_tag} - {m['name']} ({m['model']})")
    else:
        IA_ANALYSE_ACTIVE = False
        logger.warning("AUCUN MODELE DISPONIBLE")

initialize_ia_clients()

# =====================================================================
# KEEP-ALIVE INTERNE
# =====================================================================
def _keep_alive_loop():
    import requests as _rq
    url = (BACKEND_URL or "").rstrip('/') + '/'
    if not url or url == '/':
        logger.warning("Keep-alive désactivé (BACKEND_URL non défini)")
        return
    logger.info(f"Keep-alive démarré -> {url} (toutes les 30s)")
    while True:
        try:
            r = _rq.get(url, timeout=10)
            logger.debug(f"Keep-alive OK ({r.status_code})")
        except Exception as e:
            logger.debug(f"Keep-alive échec: {e}")
        time.sleep(30)

threading.Thread(target=_keep_alive_loop, daemon=True).start()

_ia_semaphore = threading.Semaphore(int(os.getenv("IA_MAX_CONCURRENCY", "1")))

DOWNLOAD_MAX_RETRIES = int(os.getenv("DOWNLOAD_MAX_RETRIES", "3"))
DOWNLOAD_BASE_DELAY = float(os.getenv("DOWNLOAD_BASE_DELAY", "0.5"))
DOWNLOAD_MAX_DELAY = int(os.getenv("DOWNLOAD_MAX_DELAY", "10"))
DOWNLOAD_MAX_CONCURRENT = int(os.getenv("DOWNLOAD_MAX_CONCURRENT", "3"))
_DOWNLOAD_SEMAPHORE = threading.Semaphore(DOWNLOAD_MAX_CONCURRENT)

app = Flask(__name__)

# =====================================================================
# CORS
# =====================================================================
ALLOWED_ORIGINS = [
    "https://recrutment.onrender.com",
    "https://backend1-1-lwnw.onrender.com",
    "https://backend1-fiq5.onrender.com",
    "http://localhost:5000",
    "http://localhost:3000",
]
CORS(app, resources={
    r"/api/*": {
        "origins": ALLOWED_ORIGINS,
        "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        "allow_headers": ["Content-Type", "Authorization", "X-Requested-With", "X-API-KEY"],
        "supports_credentials": True,
        "max_age": 600
    }
})

@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization,X-Requested-With,X-API-KEY')
    response.headers.add('Access-Control-Allow-Methods', 'GET,POST,OPTIONS,PUT,DELETE')
    response.headers.add('Access-Control-Max-Age', '600')
    if request.method == 'OPTIONS':
        response.status_code = 204
    return response

@app.route('/', methods=['GET', 'HEAD'])
def health_check():
    active_models = [{"name": m["name"], "model": m["model"], "provider": m["provider"], "supports_reasoning": m.get("supports_reasoning", False)} for m in ACTIVE_MODELS]
    return jsonify({
        'status': 'ok',
        'message': f'RecrutBank API with {len(ACTIVE_MODELS)} moteur(s) actif(s)',
        'version': 'v15.9-grille-complete',
        'features': {
            'ia_available': IA_ANALYSE_ACTIVE,
            'ia_models': active_models,
            'active_models_count': len(ACTIVE_MODELS),
            'analysis_method': 'Analyse automatique avec Gemini + Groq (ultra-rapide) + OpenRouter fallback + OCR memoire-safe',
            'keep_alive': True,
            'resume_interrupted': True,
            'score_consistency_enforced': True,
            'scoring_max': 14,
            'postes_actifs': POSTES_ACTIFS,
            'postes_clotures': POSTES_CLOTURES,
            'zip_memory_safe': True,
            'zip_dedicated_bucket': SUPABASE_ZIP_BUCKET,
            'zip_multipart': True,
            'zip_chunk_mb': ZIP_CHUNK_BYTES // (1024*1024),
            'zip_watchdog': True,
            'zip_debug_route': True,
            'failfast_rate_limit': True,
            'import_grille': True,
            'grille_sections_b_c': True,
            'seuil_rejet': True,
            'version': 'v15.9-grille-complete'
        }
    }), 200

app.config['JWT_SECRET_KEY'] = os.getenv("JWT_SECRET_KEY", "gestion-candidatures-secret-2024")
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = datetime.timedelta(hours=8)
app.config['JWT_TOKEN_LOCATION'] = ['headers', 'query_string']
app.config['JWT_QUERY_STRING_NAME'] = 'token'
jwt = JWTManager(app)

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "candidatures")
SUPABASE_ZIP_BUCKET = os.getenv("SUPABASE_ZIP_BUCKET", "zip-exports")
ZIP_CHUNK_BYTES = int(os.getenv("ZIP_CHUNK_MB", "40")) * 1024 * 1024
supabase = create_client(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else None

app.config['SMTP_HOST'] = os.getenv('SMTP_HOST', 'smtp.gmail.com')
app.config['SMTP_PORT'] = int(os.getenv('SMTP_PORT', 587))
app.config['SMTP_USER'] = os.getenv('SMTP_USER', '')
app.config['SMTP_PASSWORD'] = os.getenv('SMTP_PASSWORD', '')
app.config['SMTP_USE_TLS'] = os.getenv('SMTP_USE_TLS', 'true').lower() == 'true'

ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'txt'}
app.config['MAX_CONTENT_LENGTH'] = 15 * 1024 * 1024

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# =====================================================================
# UPLOAD SUPABASE AVEC DETECTION MIME
# =====================================================================
def upload_file_to_supabase(file_obj, blob_name, content_type=None):
    if not supabase:
        return None
    try:
        file_bytes = file_obj.read()
        if not content_type or content_type == "application/octet-stream":
            guessed, _ = mimetypes.guess_type(blob_name)
            if guessed:
                content_type = guessed
            else:
                ext = blob_name.rsplit('.', 1)[-1].lower() if '.' in blob_name else ''
                mime_map = {'pdf': 'application/pdf', 'doc': 'application/msword', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'txt': 'text/plain'}
                content_type = mime_map.get(ext, 'application/octet-stream')
        logger.info(f"Upload {blob_name} avec MIME: {content_type}")
        supabase.storage.from_(SUPABASE_STORAGE_BUCKET).upload(blob_name, file_bytes, {"content-type": content_type, "upsert": "false"})
        return blob_name
    except Exception as e:
        logger.error(f"Upload error: {e}")
        return None

def _ensure_zip_bucket():
    if not supabase: return False
    try:
        supabase.storage.get_bucket(SUPABASE_ZIP_BUCKET)
        return True
    except Exception:
        pass
    try:
        supabase.storage.create_bucket(SUPABASE_ZIP_BUCKET, options={
            "public": False, "file_size_limit": 209715200,
            "allowed_mime_types": ["application/zip"]})
        logger.info(f"Bucket ZIP cree : {SUPABASE_ZIP_BUCKET}")
        return True
    except Exception as e:
        logger.warning(f"Creez le bucket '{SUPABASE_ZIP_BUCKET}' dans le dashboard Supabase ({e})")
        return False

def retry_with_backoff(max_retries=DOWNLOAD_MAX_RETRIES, base_delay=DOWNLOAD_BASE_DELAY, max_delay=DOWNLOAD_MAX_DELAY):
    def decorator(func):
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    error_str = str(e).lower()
                    retryable_keywords = ["errno 11", "resource temporarily unavailable", "timeout", "connection", "temporarily unavailable", "rate limit", "too many requests", "503", "502", "504", "connection refused", "connection reset"]
                    if not any(kw in error_str for kw in retryable_keywords):
                        raise
                    if attempt == max_retries - 1:
                        raise
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    jitter = random.uniform(0, delay * 0.3)
                    total_delay = delay + jitter
                    logger.warning(f"Tentative {attempt + 1}/{max_retries} echouee: {e}. Nouvel essai dans {total_delay:.2f}s")
                    time.sleep(total_delay)
            raise last_exception
        return wrapper
    return decorator

@retry_with_backoff(max_retries=DOWNLOAD_MAX_RETRIES)
def download_file_from_supabase_robust(blob_name):
    if not supabase:
        return None
    with _DOWNLOAD_SEMAPHORE:
        try:
            return supabase.storage.from_(SUPABASE_STORAGE_BUCKET).download(blob_name)
        except Exception as e:
            logger.error(f"Erreur telechargement {blob_name}: {e}")
            raise

def download_file_from_supabase(blob_name):
    if not supabase:
        return None
    try:
        return supabase.storage.from_(SUPABASE_STORAGE_BUCKET).download(blob_name)
    except Exception as e:
        error_str = str(e).lower()
        if any(kw in error_str for kw in ["errno 11", "resource temporarily unavailable", "timeout", "connection"]):
            return download_file_from_supabase_robust(blob_name)
        logger.error(f"Download error: {e}")
        return None

def get_signed_url(blob_name, expiration_minutes=60):
    if not supabase:
        return None
    try:
        response = supabase.storage.from_(SUPABASE_STORAGE_BUCKET).create_signed_url(blob_name, expiration_minutes * 60)
        if not response:
            return None
        return response.get('signedURL') or response.get('Signed URL') or response.get('signedUrl')
    except Exception as e:
        logger.error(f"Signed URL error: {e}")
        return None

def send_email(to_email, subject, body):
    import requests
    import re as _re
    if not BREVO_API_KEY:
        return False
    match = _re.search(r'<(.+?)>', SMTP_FROM)
    sender_email = match.group(1) if match else SMTP_FROM
    sender_name = SMTP_FROM.split('<')[0].strip() if '<' in SMTP_FROM else 'RecrutBank RH'
    html_content = f"""<!DOCTYPE html><html><head><meta charset="UTF-8"></head><body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;"><div style="max-width: 600px; margin: 0 auto; padding: 20px;">{body.replace(chr(10), '<br>')}</div></body></html>"""
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {"api-key": BREVO_API_KEY, "Content-Type": "application/json", "Accept": "application/json"}
    payload = {"sender": {"name": sender_name, "email": sender_email}, "to": [{"email": to_email, "name": to_email.split('@')[0]}], "subject": subject, "htmlContent": html_content, "textContent": body}
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=30)
        return response.status_code == 201
    except Exception:
        return False

def hash_pwd(pwd):
    return hashlib.sha256(pwd.encode()).hexdigest()

def normalize_spaces(text):
    if not text: return ""
    return re.sub(r'\s+', ' ', text).strip()

def normalize_unicode(text):
    if not text: return ""
    text = unicodedata.normalize('NFC', text)
    text = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
    text = re.sub(r'[\u00A0\u1680\u2000-\u200B\u2028\u2029\u202F\u205F\u3000]', ' ', text)
    return text.strip()

MAX_PDF_PAGES = 10
MAX_PDF_SIZE_BYTES = 10 * 1024 * 1024
MAX_TEXT_SIZE = 15000

# =====================================================================
# EXTRACTION DE TEXTE MEMOIRE-SAFE
# =====================================================================
def extract_text_from_pdf_robust(file_bytes, filename):
    if len(file_bytes) > MAX_PDF_SIZE_BYTES:
        logger.warning(f"PDF trop volumineux: {filename}")
        return ""
    text = ""
    if PDFPLUMBER_AVAILABLE:
        try:
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                total_pages = min(len(pdf.pages), MAX_PDF_PAGES)
                for i in range(total_pages):
                    try:
                        content = pdf.pages[i].extract_text(x_tolerance=3, y_tolerance=3, keep_blank_chars=True, use_text_flow=True)
                        if content:
                            text += normalize_spaces(content) + "\n"
                        if len(text) > MAX_TEXT_SIZE:
                            text = text[:MAX_TEXT_SIZE]
                            break
                    except Exception as e:
                        logger.warning(f"pdfplumber page {i} erreur: {e}")
                        continue
            if text.strip() and len(text.strip()) > 50:
                return normalize_unicode(text.strip())
        except Exception as e:
            logger.warning(f"pdfplumber erreur: {e}")
    if len(text.strip()) < 50 and OCR_AVAILABLE:
        try:
            logger.info(f"PDF scanne detecte, OCR memoire-safe pour {filename}")
            try:
                import pdf2image
                page_count = pdf2image.pdfinfo_from_bytes(file_bytes)["Pages"]
            except Exception:
                page_count = 1
            total_pages = min(page_count, 3)
            ocr_text = ""
            for i in range(total_pages):
                img = None
                images = None
                try:
                    images = convert_from_bytes(file_bytes, dpi=100, first_page=i + 1, last_page=i + 1)
                    if not images:
                        continue
                    img = images[0]
                    if img.mode != 'L':
                        img = img.convert('L')
                    page_text = pytesseract.image_to_string(img, lang='fra')
                    if page_text and page_text.strip():
                        ocr_text += normalize_spaces(page_text) + "\n"
                    if len(ocr_text) > MAX_TEXT_SIZE:
                        ocr_text = ocr_text[:MAX_TEXT_SIZE]
                        break
                except Exception as e:
                    logger.warning(f"OCR page {i} erreur: {e}")
                    continue
                finally:
                    try:
                        if images is not None: del images
                    except Exception: pass
                    try:
                        if img is not None: del img
                    except Exception: pass
                    gc.collect()
            if ocr_text.strip() and len(ocr_text.strip()) > 50:
                logger.info(f"OCR reussi pour {filename}: {len(ocr_text.strip())} caracteres")
                return normalize_unicode(ocr_text.strip())
        except Exception as e:
            logger.warning(f"Echec de l'OCR pour {filename}: {e}")
        finally:
            gc.collect()
    if len(text.strip()) < 50 and PYPDF2_AVAILABLE:
        try:
            reader = PyPDF2.PdfReader(io.BytesIO(file_bytes))
            total_pages = min(len(reader.pages), MAX_PDF_PAGES)
            for i in range(total_pages):
                try:
                    content = reader.pages[i].extract_text()
                    if content:
                        text += normalize_spaces(content) + "\n"
                    if len(text) > MAX_TEXT_SIZE:
                        text = text[:MAX_TEXT_SIZE]
                        break
                except Exception as e:
                    logger.warning(f"PyPDF2 page {i} erreur: {e}")
                    continue
            if text.strip() and len(text.strip()) > 50:
                return normalize_unicode(text.strip())
        except Exception as e:
            logger.warning(f"PyPDF2 erreur: {e}")
    return text.strip() if text.strip() else ""

def extract_text_from_docx_robust(file_bytes):
    if not DOCX_AVAILABLE: return ""
    try:
        doc = Document(io.BytesIO(file_bytes))
        parts = []
        for para in doc.paragraphs:
            t = normalize_spaces(para.text)
            if t: parts.append(t)
        for table in doc.tables:
            for row in table.rows:
                cells = [normalize_spaces(cell.text) for cell in row.cells if normalize_spaces(cell.text)]
                if cells: parts.append(" | ".join(cells))
        result = "\n".join(parts).strip()
        if len(result) > MAX_TEXT_SIZE: result = result[:MAX_TEXT_SIZE]
        if len(result) > 50: return normalize_unicode(result)
    except Exception as e:
        logger.warning(f"DOCX extraction avec python-docx echouee: {e}")
        try:
            import struct
            text = ""
            for i in range(0, len(file_bytes), 2):
                if i + 1 < len(file_bytes):
                    try:
                        char = struct.unpack('<H', file_bytes[i:i+2])[0]
                        if 32 <= char <= 126 or char in [10, 13]: text += chr(char)
                        else: text += ' '
                    except: text += ' '
            text = re.sub(r'\s+', ' ', text).strip()
            if len(text) > 50: return normalize_unicode(text[:MAX_TEXT_SIZE])
        except: pass
        try:
            for encoding in ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']:
                try:
                    text = file_bytes.decode(encoding, errors='ignore')
                    text = re.sub(r'[^\w\s\.\,\:\;\-\?\!\@\#\%\&\*\(\)\-\+\=\/\'\"]', ' ', text)
                    text = re.sub(r'\s+', ' ', text).strip()
                    if len(text) > 50: return normalize_unicode(text[:MAX_TEXT_SIZE])
                except: continue
        except Exception as e:
            logger.warning(f"Extraction brute echouee: {e}")
    return ""

def extract_text_from_txt(file_bytes):
    if CHARDET_AVAILABLE:
        try:
            detected = chardet.detect(file_bytes[:10000])
            encoding = detected['encoding'] or 'utf-8'
            text = file_bytes.decode(encoding, errors='ignore')
            if len(text) > MAX_TEXT_SIZE: text = text[:MAX_TEXT_SIZE]
            return normalize_unicode(normalize_spaces(text))
        except Exception: pass
    for enc in ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1', 'utf-16']:
        try:
            text = file_bytes.decode(enc, errors='ignore').strip()
            if len(text) > MAX_TEXT_SIZE: text = text[:MAX_TEXT_SIZE]
            return normalize_unicode(normalize_spaces(text))
        except (UnicodeDecodeError, UnicodeError): continue
    return ""

def extract_text_robust_from_bytes(file_bytes, filename):
    if not file_bytes: return ""
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext == 'pdf': return extract_text_from_pdf_robust(file_bytes, filename).strip()
    if ext in ('doc', 'docx'): return extract_text_from_docx_robust(file_bytes).strip()
    if ext == 'txt': return extract_text_from_txt(file_bytes).strip()
    return ""

def init_recruteur():
    try:
        if supabase:
            response = supabase.table('recruteurs').select('*').eq('email', 'sougnabeoualoumibank@gmail.com').execute()
            if not response.data:
                supabase.table('recruteurs').insert({"email": "sougnabeoualoumibank@gmail.com", "password": hash_pwd("AdminLaurent123"), "nom": "Responsable RH"}).execute()
    except Exception as e:
        logger.warning(f"Erreur initialisation recruteur : {e}")

init_recruteur()

# =====================================================================
# LISTE DES POSTES (FILET DE SECURITE)
# =====================================================================
POSTES = [
    "Chef de Division Local Corporate", "Chef de Division MRC (Multinationale et Regionale Corporate)",
    "Chargé de Trade Finance", "Data Analyst Finance", "Responsable Administration de Credit",
    "Analyste Credit CCB", "Archiviste (Administration Credit)", "Senior Finance Officer",
    "Market Risk Officer", "IT Reseau & Infrastructure", "Auditeur interne",
    "Chef service controle des engagements", "Chef service IT (maintenance/support)",
    "Chef service finance", "Chef service risques de marche", "Chef service reporting reglementaire",
    "Chef de Section Compensation", "Charge(e) d'Administration de Credit"
]
POSTES_ACTIFS = ["Chef de Division MRC (Multinationale et Regionale Corporate)", "Chargé de Trade Finance"]
POSTES_CLOTURES = [p for p in POSTES if p not in POSTES_ACTIFS]

# =====================================================================
# GRILLES D'EVALUATION (avec sections B, C et seuil_rejet)
# =====================================================================
GRILLE = {
    "Chef de Division Local Corporate": {
        "eliminatoire": ["Aucune experience dans le secteur bancaire ou financier reglemente", "Niveau de diplome inferieur a Bac +4 (Master ou equivalent requis)", "Moins de 5 ans d'experience professionnelle, dont une partie significative en banque", "Aucune experience en gestion d'un portefeuille de clients SME (PME)/local corporate ou d'entreprises", "Aucune experience manageriale : ni encadrement d'equipe, ni pilotage d'une activite commerciale", "Aucune exposition a la gestion du risque de credit ou au suivi de la qualite d'un portefeuille (NPL, provisions)"],
        "a_verifier": ["A pilote une activite Local Corporate/SME (PME) avec des objectifs chiffres (revenus, volumes, marges)", "A gere un portefeuille de clients Local Corporate/SME (PME) et demontre sa capacite a le developper", "A encadre et evalue une equipe commerciale ou bancaire", "A assure le suivi de la qualite du portefeuille de credit (NPL, CIR, provisions) et rendu compte a la direction", "A developpe des ventes croisees (cross-selling) ou des partenariats interdépartementaux", "A produit ou supervise des rapports de performance commerciale et financiere", "A une exposition a la reglementation bancaire locale (COBAC, BEAC) ou internationale"],
        "signaux_forts": ["Pilotage d'une division ou d'une ligne Local Corporate/SME (PME) avec atteinte des objectifs de revenus et de portefeuille", "Gestion active du ratio NPL (creances douteuses) et du ratio cout/revenu (CIR) - resultats chiffres mentionnes", "Experience averee en cross-selling avec des equipes TSG, Trade Finance ou Cash Management", "Developpement reel du portefeuille Local Corporate : acquisition de clients, fidelisation, nombre de produits par client", "Leadership demontre : constitution d'equipe, developpement des collaborateurs, vivier de talents", "Certification Ecobank / Moody's ou ITB (Institut Technique de Banque) ou equivalent", "Connaissance du marche Local Corporate/SME (PME) tchadien ou de la zone CEMAC/UEMOA", "Exposition aux plateformes numeriques bancaires (OMNI, Cash Management ou equivalent)", "Resultats commerciaux quantifies et verifiables dans son CV (chiffres d'affaires, taux de croissance, NPS)"],
        "points_attention": ["Parcours exclusivement back-office ou risques sans experience commerciale Local Corporate/SME (PME)", "Profil techniquement solide (credit, analyse) mais sans experience manageriale ni pilotage de P&L", "Experiences tres courtes (moins de 2 ans par poste) sans progression hierarchique visible", "CV sans resultats chiffres (missions decrites en responsabilites sans livrables ni indicateurs atteints)", "Mobilite geographique ou sectorielle excessive sans ancrage dans le secteur bancaire Local Corporate", "Trous inexpliques dans le parcours ou incoherences entre les postes declares"],
        "scores_max": {"experience_corporate": 3, "management": 3, "risque_credit": 2, "cross_selling": 2, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1},
        "regles_metier": ["Chef d'agence / Directeur d'agence : valide automatiquement le management, le portefeuille commercial et le risque de credit (NPL/provisions).", "Gestionnaire de portefeuille / Relationship Manager SME/Corporate : valide automatiquement l'exposition au risque de credit et la gestion des impayes.", "Bac+3 compensable par 10+ annees d'experience averee en SME/Local Corporate."],
        "seuils": {"prioritaire": 11, "potentiel": 7}, "score_max_total": 14, "seuil_rejet": 7,
        "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [],
        "description": "Chef de Division Local Corporate - Pilotage d'une activite commerciale SME/Corporate"
    },
    "Chef de Division MRC (Multinationale et Regionale Corporate)": {
        "eliminatoire": ["Aucune experience dans une banque ou dans un etablissement financier reglemente", "Moins de 6 ans d'experience professionnelle au total dans le secteur bancaire", "Aucune experience averee dans la gestion de clients Corporate, d'Entreprises ou de Grandes Entreprises", "Aucune experience en management ou en encadrement d'une equipe commerciale (incompatible avec un poste de chef de division)", "Absence totale de maitrise des produits corporate : trade finance, cash management, credit d'investissement ou financements structures", "Aucune mention de la maitrise de l'anglais (critere obligatoire pour ce poste)", "Profil exclusivement retail, microfinance ou back-office sans exposition au segment corporate"],
        "a_verifier": ["A gere et developpe un portefeuille de clients multinationales ou de grandes entreprises en autonomie", "A manage directement une equipe de charges de clientele corporate (fixation d'objectifs, suivi des performances, entretiens d'evaluation)", "A structure ou instruit des dossiers de financement corporate complexes (lignes de tresorerie, trade finance, credit d'investissement)", "A pilote des indicateurs de performance commerciale : NBI, encours, NPL, taux de cross-selling, wallet share", "A travaille dans une banque sur un segment MRC / Corporate / Grandes Entreprises similaire", "Maitrise des outils CRM et des systemes bancaires (Temenos T24 ou equivalent)", "A produit des reportings de gestion reguliers a destination de la hierarchie ou du Groupe"],
        "signaux_forts": ["Portefeuille MNC/Corporate avec des realisations chiffrees : NBI genere, croissance des encours, taux de NPL maitrise, nombre de clients onboardes", "Experience de management d'une equipe commerciale corporate avec des resultats mesurables (taille de l'equipe, objectifs atteints, turnover reduit)", "Maitrise du cross-selling et du wallet share sur les grands comptes (au moins 5 produits par client ou l'equivalent)", "Structuration de financements complexes : prets syndiques, trade finance, lignes de tresorerie internationales", "Connaissance des reglementations de la COBAC et de la BEAC et des procedures de conformite du Groupe", "Experience dans une banque panafricaine ou internationale (Ecobank, UBA, Orabank, Standard Bank, Societe Generale, etc.)", "Bilinguisme francais-anglais atteste par la formation, l'experience ou une certification"],
        "points_attention": ["Parcours exclusivement PME ou retail, sans exposition au segment des grands comptes", "Role commercial sans dimension manageriale reelle (incompatible avec un poste de chef de division)", "Absence de realisations chiffrees : CV descriptif de fonctions, sans livrables ni resultats mesurables", "Experiences tres courtes (< 1 an par poste) sans progression visible dans la carriere", "Maitrise des outils non mentionnee (ni CRM, ni systeme bancaire, ni plateforme digitale)", "Trous inexpliques dans le parcours professionnel", "Anglais absent ou simplement mentionne comme 'notions' — insuffisant pour ce poste"],
        "scores_max": {"experience_corporate_mrc": 3, "management_equipe_corporate": 3, "produits_corporate": 2, "coherence_parcours": 2, "anglais_atteste": 2, "qualite_cv": 1, "lettre_motivation": 1},
        "regles_metier": ["La maitrise de l'anglais est OBLIGATOIRE et non negociable : 'notions' ou absence = eliminatoire.", "Un profil purement PME/retail sans exposition grands comptes est eliminatoire, meme avec un excellent diplome.", "Une lettre de motivation generique ou copiee/collee constitue un signal negatif fort.", "Bac+4 / Bac+5 minimum en Finance, Banque, Economie, Gestion, Droit des affaires ou equivalent.", "Une experience dans une banque panafricaine/internationale (Ecobank, UBA, Orabank, Standard Bank, SG, etc.) est un signal fort.", "Prestige de l'etablissement de formation sans experience operationnelle correspondante = non determinant.", "Accumulation de diplomes generaux sans exposition au corporate bancaire = non determinant."],
        "seuils": {"prioritaire": 11, "potentiel": 9}, "score_max_total": 14, "seuil_rejet": 9,
        "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [],
        "description": "Chef de Division MRC (Multinationale et Regionale Corporate) - Pilotage du segment MNC/Corporate/Grandes Entreprises"
    },
    "Chargé de Trade Finance": {
        "eliminatoire": ["Aucune experience dans le secteur bancaire ou financier reglemente", "Niveau de diplome inferieur a Bac+3 (Bac+3 minimum requis)", "Moins de 2 ans d'experience professionnelle en Trade Finance ou en operations bancaires", "Aucune connaissance des instruments documentaires (credits documentaires, remises, garanties bancaires)", "Aucune exposition a la reglementation des changes ni aux dispositifs de LCB-FT", "Aucune familiarite avec les outils SWIFT ou les applications bancaires de traitement"],
        "a_verifier": ["A traite des credits documentaires (import/export) de bout en bout : ouverture, notification, realisation, cloture", "A gere des remises documentaires et des encaissements internationaux", "A emis et suivi des garanties bancaires (stand-by LC, bid bond, performance bond)", "A controle des dossiers de domiciliation et assure le suivi des apurements (import/export)", "A verifie la conformite aux exigences LCB-FT et applique la reglementation des changes de la CEMAC/BEAC", "A utilise les outils SWIFT (MT 700, MT 760, MT 103) et des systemes bancaires de trade", "A conseille et accompagne une clientele d'entreprises dans des operations de commerce international"],
        "signaux_forts": ["Traitement autonome de credits documentaires complexes (multi-banques, confirmes, transferables, stand-by)", "Maitrise averee des regles UCP 600, URDG 758, ISP 98 et Incoterms 2020", "Experience confirmee dans le suivi des apurements et dans la conformite reglementaire aupres de la BEAC", "Connaissance des circuits SWIFT et capacite a traiter operationnellement les MT 700, MT 760 et MT 103", "Sensibilisation aux dispositifs LCB-FT/KYC et au signalement d'anomalies dans un environnement CEMAC", "Resultats concrets : volumes traites, delais de traitement, taux de conformite ou reduction des rejets documentaires", "Certification ICC (CDCS, CSDG) ou CGFT, ou formation specialisee en commerce international", "Connaissance du marche tchadien ou de la zone CEMAC : reglementation locale, partenaires bancaires correspondants", "Exposition aux plateformes bancaires numeriques (portails de trading, OMNI ou equivalent)"],
        "points_attention": ["Parcours exclusivement back-office generaliste sans exposition aux operations documentaires", "Profil de gestionnaire de dossiers administratifs, sans maitrise des UCP/URDG ni de l'utilisation de SWIFT", "Experiences tres courtes (< 1 an par poste) ou changements frequents d'etablissements sans progression visible", "CV sans aucun resultat operationnel chiffre : missions decrites sous forme de taches, sans livrables ni indicateurs atteints", "Mobilite sectorielle excessive (hors banque/finance) sans ancrage dans les operations de commerce international", "Trous inexpliques dans le parcours ou incoherences entre les postes declares et les competences revendiquees"],
        "scores_max": {"maitrise_instruments_trade": 3, "connaissance_regles_usances": 2, "conformite_reglementaire": 2, "maitrise_outils_swift": 2, "relation_clientele_entreprises": 2, "coherence_progression_parcours": 2, "qualite_cv_lettre": 1},
        "regles_metier": ["Bac+3 minimum en Banque, Finance, Commerce International, Economie, Gestion ou equivalent.", "Licence professionnelle ou Master en Techniques Bancaires ou Commerce International : atout significatif.", "Certification ICC (CDCS, CSDG) ou CGFT : tres appreciee.", "Formation specialisee en reglementation des changes de la CEMAC ou en LCB-FT : atout.", "Prestige de l'ecole sans lien direct avec la technicite des operations documentaires : a relativiser.", "Diplomes multiples sans progression vers la specialisation en Trade Finance : a relativiser.", "Niveau Bac+3 non bancaire compensable uniquement par 5+ ans d'experience averee en Trade Finance operationnel."],
        "seuils": {"prioritaire": 11, "potentiel": 7}, "score_max_total": 14, "seuil_rejet": 7,
        "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [],
        "description": "Chargé de Trade Finance - Operations de commerce international et instruments documentaires"
    },
    "Data Analyst Finance": {
        "eliminatoire": ["Aucune formation en Finance, Comptabilite, Controle de gestion, Statistiques, Data Analytics ou Informatique decisionnelle", "Niveau de diplome inferieur a Bac +3", "Aucune experience en analyse financiere, reporting financier, controle de gestion, audit ou data analytics", "Aucune maitrise d'Excel (TCD, formules, Power Query) - competence incontournable et non negociable", "Aucune connaissance de la comptabilite ou des etats financiers (P&L, bilan, flux de tresorerie)"],
        "a_verifier": ["A produit des rapports financiers periodiques (mensuels, trimestriels)", "A conçu ou maintenu des tableaux de bord financiers (Power BI, Excel ou autre outil BI)", "A realise des analyses Budget / Realise / N-1 avec identification des ecarts", "A travaille avec SQL pour extraire ou interroger des donnees financieres", "A assure la reconciliation de donnees multi-sources (comptabilite / systemes operationnels)", "A participe a l'elaboration d'un budget ou d'un forecast financier", "A une experience dans le secteur bancaire ou avec un Core Banking (FLEXCUBE, T24, Amplitude)"],
        "signaux_forts": ["Maitrise explicite de Power BI (dashboards, DAX, Power Query) avec exemples de realisations concretes", "Experience averee en automatisation de reportings (Power Query, VBA, Python, outils ETL)", "Analyse d'ecarts Budget / Realise / N-1 avec presentation a la Direction Financiere ou a la DG", "Participation a la construction de modeles de prevision financiere ou d'analyses de scenarios", "Exposition aux donnees bancaires : PNB, NPL, cout du risque, rentabilite par agence ou produit", "Maitrise de SQL pour l'extraction et la manipulation de donnees en base relationnelle", "Connaissance de Python ou R pour des analyses statistiques avancees", "Mise en place de controles qualite sur les donnees et documentation des regles de calcul", "Resultats quantifies dans le CV : gains de productivite, delais reduits, anomalies detectees"],
        "points_attention": ["Profil purement comptable sans exposition aux outils BI ou au reporting de gestion", "Profil exclusivement IT / developpeur sans connaissance financiere", "Experience uniquement academique ou stage sans production de reportings reels en environnement professionnel", "CV sans aucun outil cite nommement", "Missions decrites en termes generiques sans livrables precis ni resultats mesurables", "Trous inexpliques dans le parcours ou experiences tres courtes sans progression visible"],
        "scores_max": {"experience_finance_data": 3, "outils_bi": 3, "sql": 2, "exposition_bancaire": 2, "coherence_parcours": 2, "qualite_cv": 1, "competences_avancees": 1},
        "regles_metier": ["Bac+3 compensable par 4-5 ans d'experience averee en analyse financiere et BI.", "La maitrise d'Excel (TCD, Power Query) est un pre-requis absolu et non negociable."],
        "seuils": {"prioritaire": 11, "potentiel": 7}, "score_max_total": 14, "seuil_rejet": 7,
        "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [],
        "description": "Data Analyst Finance - Analyse de donnees financieres et reporting"
    }
}
GRILLE["Responsable Administration de Credit"] = {"eliminatoire": ["Aucune experience en administration de credit ou dans un service credit", "Niveau de diplome inferieur a Bac +3", "Moins de 3 ans d'experience dans le secteur bancaire", "Aucune connaissance des processus de montage et d'instruction de credit"], "a_verifier": ["A instruit des dossiers de credit en respectant les procedures", "A assure la mise en place et le suivi des garanties", "A travaille avec un Core Banking (FLEXCUBE, T24)", "A participe a l'elaboration des rapports de suivi de portefeuille", "A une connaissance de la reglementation bancaire (COBAC)"], "signaux_forts": ["Experience dans un service Administration de Credit", "Maitrise des outils de gestion de credit", "Connaissance des processus de recouvrement", "Certification en gestion de credit ou analyse financiere"], "points_attention": ["Profil sans experience bancaire", "Experience uniquement en recouvrement sans instruction de credit", "CV sans precision sur le type de credits traites"], "scores_max": {"experience_credit": 3, "management": 1, "risque_credit": 3, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "seuils": {"prioritaire": 10, "potentiel": 7}, "score_max_total": 11, "seuil_rejet": 7, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Responsable Administration de Credit - Gestion des dossiers de credit"}
GRILLE["Analyste Credit CCB"] = {"eliminatoire": ["Aucune experience en analyse de credit ou dans une banque", "Niveau de diplome inferieur a Bac +3", "Aucune connaissance de l'analyse financiere d'entreprises"], "a_verifier": ["A realise des analyses financieres de dossiers de credit", "A produit des rapports d'analyse et des recommandations", "A travaille avec des outils d'analyse de credit", "A une connaissance des normes IFRS et de la reglementation"], "signaux_forts": ["Experience en analyse de risque de credit", "Certification en analyse financiere", "Maitrise des ratios financiers et de l'analyse de bilan", "Connaissance du secteur SME/PME"], "points_attention": ["Profil sans experience en analyse credit", "Experience uniquement en back-office sans analyse", "CV sans mention des methodes d'analyse utilisees"], "scores_max": {"experience_credit": 3, "management": 0, "risque_credit": 3, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "seuils": {"prioritaire": 8, "potentiel": 6}, "score_max_total": 10, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Analyste Credit CCB - Analyse de risque de credit"}
GRILLE["Archiviste (Administration Credit)"] = {"eliminatoire": ["Aucune experience en archivage ou gestion documentaire", "Niveau de diplome inferieur a Bac +2"], "a_verifier": ["A experience en gestion de dossiers physiques et electroniques", "Maitrise des outils de GED (Gestion Electronique de Documents)", "Connaissance des procedures de classification et d'archivage", "Experience dans le secteur bancaire ou financier"], "signaux_forts": ["Certification en archivage ou GED", "Experience dans un service bancaire", "Connaissance des normes d'archivage (ISO)", "Maitrise de l'outil informatique"], "points_attention": ["Experience uniquement en saisie sans gestion d'archives", "CV sans mention des outils utilises", "Parcours sans progression"], "scores_max": {"experience_archivage": 3, "management": 0, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "seuils": {"prioritaire": 6, "potentiel": 4}, "score_max_total": 7, "seuil_rejet": 4, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Archiviste - Gestion documentaire"}
GRILLE["Senior Finance Officer"] = {"eliminatoire": ["Aucune experience en finance d'entreprise ou reporting financier", "Niveau de diplome inferieur a Bac +4", "Moins de 5 ans d'experience en finance"], "a_verifier": ["A produit des rapports financiers periodiques", "A participe a l'elaboration des budgets", "A assure le suivi de la tresorerie", "A travaille avec des outils de gestion financiere (SAP, Oracle)", "A une experience en controle de gestion"], "signaux_forts": ["Certification en finance (CFA, CPA)", "Experience en banque ou institution financiere", "Maitrise des normes IFRS", "Experience en audit ou controle interne"], "points_attention": ["Profil sans experience bancaire", "Experience uniquement en comptabilite sans reporting", "CV sans mention des outils et methodes"], "scores_max": {"experience_finance": 3, "management": 2, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "seuils": {"prioritaire": 8, "potentiel": 6}, "score_max_total": 9, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Senior Finance Officer - Gestion financiere et reporting"}
GRILLE["Market Risk Officer"] = {"eliminatoire": ["Aucune experience en gestion des risques de marche", "Niveau de diplome inferieur a Bac +4", "Aucune connaissance des produits financiers et des risques associes"], "a_verifier": ["A evalue les risques de marche (taux, change, actions)", "A produit des rapports de risque (VaR, stress tests)", "A travaille avec des outils de risque (Murex, RiskMetrics)", "A une connaissance des normes Bâle III"], "signaux_forts": ["Certification PRM (Professional Risk Manager)", "Experience en banque d'investissement", "Maitrise des modeles de risque avances", "Connaissance de la reglementation COBAC"], "points_attention": ["Profil sans experience en risque de marche", "Experience uniquement en risque de credit", "CV sans mention des outils et methodes"], "seuils": {"prioritaire": 7, "potentiel": 5}, "scores_max": {"experience_risque": 3, "management": 1, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 8, "seuil_rejet": 5, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Market Risk Officer - Gestion des risques de marche"}
GRILLE["IT Reseau & Infrastructure"] = {"eliminatoire": ["Aucune experience en administration reseau ou infrastructure IT", "Niveau de diplome inferieur a Bac +3", "Aucune certification IT reconnue"], "a_verifier": ["A administre des reseaux (Cisco, Juniper)", "A gere des infrastructures serveurs (Windows, Linux)", "A assure la securite des reseaux", "A experience en virtualisation (VMware, Hyper-V)", "A travaille dans le secteur bancaire ou financier"], "signaux_forts": ["Certifications Cisco (CCNA, CCNP)", "Certifications Microsoft", "Experience en Cybersecurite", "Connaissance des normes de securite bancaire"], "points_attention": ["Profil sans certification", "Experience uniquement en support sans administration", "CV sans mention des technologies maitrisees"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_it": 3, "management": 2, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 9, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "IT Reseau & Infrastructure - Gestion des infrastructures IT"}
GRILLE["Auditeur interne"] = {"eliminatoire": ["Aucune experience en audit interne ou externe", "Niveau de diplome inferieur a Bac +4", "Aucune certification en audit"], "a_verifier": ["A realise des missions d'audit", "A produit des rapports d'audit avec recommandations", "A une connaissance des normes d'audit", "A travaille dans le secteur bancaire", "A une connaissance de la reglementation"], "signaux_forts": ["Certification CIA (Certified Internal Auditor)", "Experience en banque", "Connaissance des normes internationales d'audit", "Experience en audit des risques operationnels"], "points_attention": ["Profil sans experience en audit", "Experience uniquement en comptabilite sans audit", "CV sans mention des missions d'audit"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_audit": 3, "management": 2, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 9, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Auditeur interne - Audit et controle des risques"}
GRILLE["Chef service controle des engagements"] = {"eliminatoire": ["Aucune experience en controle des engagements ou risque de credit", "Niveau de diplome inferieur a Bac +4", "Moins de 5 ans d'experience dans le secteur bancaire"], "a_verifier": ["A supervise des activites de controle des engagements", "A assure le suivi du portefeuille de credits", "A produit des rapports de controle et de conformite", "A une connaissance de la reglementation bancaire", "A encadre une equipe"], "signaux_forts": ["Experience en management d'equipe", "Connaissance des normes COBAC", "Certification en risque de credit", "Experience dans une banque internationale"], "points_attention": ["Profil sans experience en controle", "Experience uniquement en analyse sans controle", "CV sans mention des indicateurs de suivi"], "seuils": {"prioritaire": 10, "potentiel": 7}, "scores_max": {"experience_credit": 3, "management": 3, "risque_credit": 3, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 13, "seuil_rejet": 7, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Chef service controle des engagements - Supervision du controle credit"}
GRILLE["Chef service IT (maintenance/support)"] = {"eliminatoire": ["Aucune experience en maintenance IT ou support", "Niveau de diplome inferieur a Bac +3", "Aucune experience en management d'equipe"], "a_verifier": ["A supervise une equipe de maintenance IT", "A assure la gestion des incidents et des demandes", "A mis en place des procedures de maintenance", "A travaille avec des outils de ticketing", "A une connaissance des normes ITIL"], "signaux_forts": ["Certification ITIL", "Experience en banque", "Connaissance des systemes bancaires (Core Banking)", "Management d'equipe IT"], "points_attention": ["Profil sans experience en management", "Experience uniquement en developpement sans maintenance", "CV sans mention des outils de gestion"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_it": 3, "management": 3, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 10, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Chef service IT - Supervision des activites IT"}
GRILLE["Chef service finance"] = {"eliminatoire": ["Aucune experience en finance ou comptabilite", "Niveau de diplome inferieur a Bac +4", "Moins de 5 ans d'experience en finance", "Aucune experience en management"], "a_verifier": ["A supervise les activites financieres", "A produit des rapports financiers", "A assure le reporting a la direction", "A participe a l'elaboration des budgets", "A une connaissance de la reglementation bancaire"], "signaux_forts": ["Certification en finance (CFA, CPA)", "Experience en banque", "Maitrise des normes IFRS", "Connaissance des Core Banking", "Management d'equipe financiere"], "points_attention": ["Profil sans experience en management", "Experience uniquement en comptabilite sans reporting", "CV sans mention des outils et methodes"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_finance": 3, "management": 3, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 10, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Chef service finance - Supervision des activites financieres"}
GRILLE["Chef service risques de marche"] = {"eliminatoire": ["Aucune experience en gestion des risques de marche", "Niveau de diplome inferieur a Bac +4", "Moins de 5 ans d'experience dans le secteur bancaire", "Aucune experience en management"], "a_verifier": ["A supervise les activites de gestion des risques de marche", "A produit des rapports de risque (VaR, stress tests)", "A assure le reporting reglementaire", "A une connaissance des normes Bâle III", "A encadre une equipe"], "signaux_forts": ["Certification PRM ou FRM", "Experience en banque d'investissement", "Connaissance de la reglementation COBAC", "Management d'equipe risque", "Experience en modelisation financiere"], "points_attention": ["Profil sans experience en risque de marche", "Experience uniquement en risque de credit", "CV sans mention des methodes de calcul"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_risque": 3, "management": 3, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 10, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Chef service risques de marche - Supervision des risques de marche"}
GRILLE["Chef service reporting reglementaire"] = {"eliminatoire": ["Aucune experience en reporting reglementaire bancaire", "Niveau de diplome inferieur a Bac +4", "Moins de 5 ans d'experience dans le secteur bancaire", "Aucune experience en management"], "a_verifier": ["A supervise la production de reportings reglementaires", "A assure la conformite aux normes COBAC/BEAC", "A produit des rapports pour les autorites de tutelle", "A une connaissance des normes prudentielles", "A encadre une equipe"], "signaux_forts": ["Connaissance approfondie de la reglementation COBAC", "Experience en banque", "Certification en conformite bancaire", "Management d'equipe reporting", "Maitrise des outils de reporting"], "points_attention": ["Profil sans experience en reporting reglementaire", "Experience uniquement en reporting interne", "CV sans mention des normes et reglementations"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_reporting": 3, "management": 3, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 10, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Chef service reporting reglementaire - Supervision du reporting reglementaire"}
GRILLE["Chef de Section Compensation"] = {"eliminatoire": ["Aucune experience en compensation ou operations bancaires", "Niveau de diplome inferieur a Bac +3", "Aucune experience en management"], "a_verifier": ["A supervise les activites de compensation", "A assure la reconciliation des operations", "A travaille avec un Core Banking", "A une connaissance des procedures bancaires", "A encadre une equipe"], "signaux_forts": ["Experience en banque", "Connaissance des systemes de compensation", "Management d'equipe operations", "Maitrise des outils bancaires"], "points_attention": ["Profil sans experience en management", "Experience uniquement en back-office sans supervision", "CV sans mention des systemes utilises"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_operations": 3, "management": 3, "risque_credit": 0, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 10, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Chef de Section Compensation - Supervision des activites de compensation"}
GRILLE["Charge(e) d'Administration de Credit"] = {"eliminatoire": ["Aucune experience en administration de credit", "Niveau de diplome inferieur a Bac +3"], "a_verifier": ["A instruit des dossiers de credit", "A assure le suivi administratif des dossiers", "A travaille avec un Core Banking", "A une connaissance des procedures de credit", "A assure le suivi des garanties"], "signaux_forts": ["Experience dans un service credit bancaire", "Connaissance des processus de credit", "Maitrise des outils de gestion de credit", "Autonomie et rigueur demontrees"], "points_attention": ["Profil sans experience bancaire", "Experience uniquement en recouvrement", "CV sans precision sur les types de credits traites"], "seuils": {"prioritaire": 8, "potentiel": 6}, "scores_max": {"experience_credit": 3, "management": 0, "risque_credit": 2, "cross_selling": 0, "coherence_parcours": 2, "qualite_cv": 1, "certification": 1}, "regles_metier": [], "score_max_total": 9, "seuil_rejet": 6, "lettre_utile": [], "lettre_penalisante": [], "diplomes_cibles": [], "diplomes_relativiser": [], "description": "Charge(e) d'Administration de Credit - Gestion des dossiers de credit"}

# =====================================================================
# GESTION DYNAMIQUE DES POSTES (is_actif par defaut = True)
# =====================================================================
def sync_postes_to_memory():
    global POSTES, POSTES_ACTIFS, POSTES_CLOTURES, GRILLE
    default_postes = list(POSTES)
    default_postes_actifs = list(POSTES_ACTIFS)
    default_grille = dict(GRILLE)
    if not supabase:
        logger.warning("Supabase non configuré - utilisation des listes en dur")
        return False
    try:
        response = supabase.table('postes_config').select('*').order('poste').execute()
        if response.data and len(response.data) > 0:
            POSTES = [row['poste'] for row in response.data]
            POSTES_ACTIFS = [row['poste'] for row in response.data if row.get('is_actif', True) is not False]
            for poste_obligatoire in default_postes_actifs:
                if poste_obligatoire not in POSTES:
                    POSTES.append(poste_obligatoire)
                    logger.warning(f"Poste obligatoire manquant en Supabase, ajouté en mémoire : {poste_obligatoire}")
                if poste_obligatoire not in POSTES_ACTIFS:
                    POSTES_ACTIFS.append(poste_obligatoire)
                    logger.warning(f"Poste obligatoire non actif en Supabase, activé en mémoire : {poste_obligatoire}")
            POSTES_CLOTURES = [p for p in POSTES if p not in POSTES_ACTIFS]
            GRILLE = {}
            for row in response.data:
                GRILLE[row['poste']] = {
                    'eliminatoire': row.get('eliminatoire', []),
                    'a_verifier': row.get('a_verifier', []),
                    'signaux_forts': row.get('signaux_forts', []),
                    'points_attention': row.get('points_attention', []),
                    'scores_max': row.get('scores_max', {}),
                    'regles_metier': row.get('regles_metier', []),
                    'seuils': row.get('seuils', {"prioritaire": 11, "potentiel": 7}),
                    'score_max_total': row.get('score_max_total', 14),
                    'seuil_rejet': row.get('seuil_rejet', row.get('seuils', {}).get('potentiel', 7)),
                    'lettre_utile': row.get('lettre_utile', []),
                    'lettre_penalisante': row.get('lettre_penalisante', []),
                    'diplomes_cibles': row.get('diplomes_cibles', []),
                    'diplomes_relativiser': row.get('diplomes_relativiser', []),
                    'description': row.get('description', '')
                }
            for poste, grille_data in default_grille.items():
                if poste not in GRILLE:
                    GRILLE[poste] = grille_data
                    logger.warning(f"Grille manquante en Supabase pour : {poste}, restauration depuis le code")
            logger.info(f"Postes synchronisés depuis Supabase: {len(POSTES)} total, {len(POSTES_ACTIFS)} actifs")
            logger.info(f"POSTES_ACTIFS finaux : {POSTES_ACTIFS}")
            return True
        else:
            logger.info("Table postes_config vide - utilisation des listes en dur")
            return False
    except Exception as e:
        logger.error(f"Erreur sync_postes_to_memory: {e} - utilisation des listes en dur")
        POSTES = default_postes
        POSTES_ACTIFS = default_postes_actifs
        POSTES_CLOTURES = [p for p in POSTES if p not in POSTES_ACTIFS]
        GRILLE = default_grille
        return False

sync_postes_to_memory()

# =====================================================================
# REPRENDRE LES ANALYSES INTERROMPUES
# =====================================================================
def resume_interrupted_analyses():
    if not supabase or not IA_ANALYSE_ACTIVE:
        return
    try:
        response = supabase.table('candidats').select('*').execute()
        all_candidats = response.data if response.data else []
        now = datetime.datetime.now(datetime.timezone.utc)
        to_resume = []
        for c in all_candidats:
            status = c.get('analyse_status', 'pending')
            poste = c.get('poste')
            cv_fn = c.get('cv_filename')
            if not cv_fn or not poste: continue
            if not is_poste_actif(poste): continue
            if status in ('analyzing', 'reanalyzing'):
                to_resume.append(c)
            elif status == 'pending':
                dc = c.get('date_candidature', '')
                try:
                    dt = datetime.datetime.fromisoformat(dc.replace('Z', '+00:00'))
                    if (now - dt).total_seconds() > 600:
                        to_resume.append(c)
                except Exception: pass
        if not to_resume:
            logger.info("Aucune analyse interrompue à reprendre")
            return
        logger.info(f"Reprise de {len(to_resume)} analyse(s) interrompue(s)...")
        for c in to_resume:
            token = c.get('token')
            poste = c.get('poste')
            cv_fn = c.get('cv_filename')
            lm_fn = c.get('lettre_filename')
            att_raw = c.get('attestation_filenames', '[]')
            try:
                supabase.table('candidats').update({"analyse_status": "reanalyzing", "reanalyze_trigger": datetime.datetime.now().isoformat(), "reanalyze_reason": "Reprise automatique apres restart"}).eq('token', token).execute()
            except Exception: pass
            threading.Thread(target=run_analysis_for_candidat, args=(token, cv_fn, lm_fn, att_raw, poste, True), daemon=True).start()
            time.sleep(1)
        logger.info(f"{len(to_resume)} analyse(s) relancée(s) en arrière-plan")
    except Exception as e:
        logger.error(f"Erreur resume_interrupted_analyses: {e}")

threading.Timer(15, resume_interrupted_analyses).start()

def is_poste_actif(poste):
    return poste in POSTES_ACTIFS

# =====================================================================
# ROUTES ADMIN
# =====================================================================
@app.route('/api/admin/postes', methods=['GET'])
@jwt_required()
def get_all_postes_config():
    if not supabase: return jsonify({'error': 'Supabase non configuré'}), 500
    try:
        response = supabase.table('postes_config').select('*').order('poste').execute()
        rows = response.data or []
        for r in rows:
            if r.get('is_actif') is None:
                r['is_actif'] = True
        return jsonify(rows), 200
    except Exception as e:
        logger.error(f"Erreur get_all_postes_config: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/postes', methods=['POST', 'PUT'])
@jwt_required()
def save_poste_config():
    if not supabase: return jsonify({'error': 'Supabase non configuré'}), 500
    data = request.get_json(silent=True)
    if not data: return jsonify({'error': 'Données JSON manquantes'}), 400
    poste_name = data.get('poste', '').strip()
    if not poste_name: return jsonify({'error': 'Nom du poste requis'}), 400

    def safe_list(val):
        if isinstance(val, list): return [str(v).strip() for v in val if str(v).strip()]
        if isinstance(val, str): return [v.strip() for v in val.split('\n') if v.strip()]
        return []

    def safe_dict(val, default=None):
        if isinstance(val, dict): return val
        if isinstance(val, str):
            try: return json.loads(val)
            except: pass
        return default if default is not None else {}

    payload = {
        'poste': poste_name,
        'description': data.get('description', '').strip(),
        'is_actif': bool(data.get('is_actif', True)),
        'eliminatoire': safe_list(data.get('eliminatoire', [])),
        'a_verifier': safe_list(data.get('a_verifier', [])),
        'signaux_forts': safe_list(data.get('signaux_forts', [])),
        'points_attention': safe_list(data.get('points_attention', [])),
        'scores_max': safe_dict(data.get('scores_max'), {}),
        'regles_metier': safe_list(data.get('regles_metier', [])),
        'seuils': safe_dict(data.get('seuils'), {"prioritaire": 11, "potentiel": 7}),
        'score_max_total': int(data.get('score_max_total', 14)),
        'seuil_rejet': int(data.get('seuil_rejet', data.get('seuils', {}).get('potentiel', 7))),
        'lettre_utile': safe_list(data.get('lettre_utile', [])),
        'lettre_penalisante': safe_list(data.get('lettre_penalisante', [])),
        'diplomes_cibles': safe_list(data.get('diplomes_cibles', [])),
        'diplomes_relativiser': safe_list(data.get('diplomes_relativiser', []))
    }
    try:
        supabase.table('postes_config').upsert(payload).execute()
        sync_postes_to_memory()
        logger.info(f"Poste sauvegardé et synchronisé: {poste_name} (actif={payload['is_actif']})")
        return jsonify({'message': 'Poste sauvegardé avec succès', 'data': payload}), 200
    except Exception as e:
        logger.error(f"Erreur save_poste_config: {e}")
        return jsonify({'error': str(e)}), 500

# =====================================================================
# ✅ SUPPRESSION AVEC OPTION FORCE (poste + candidatures)
# =====================================================================
@app.route('/api/admin/postes/<poste_name>', methods=['DELETE'])
@jwt_required()
def delete_poste_config(poste_name):
    if not supabase: return jsonify({'error': 'Supabase non configuré'}), 500
    force = request.args.get('force', 'false').lower() == 'true'
    try:
        response = supabase.table('candidats').select('token').eq('poste', poste_name).execute()
        cand_count = len(response.data) if response.data else 0

        if cand_count > 0 and not force:
            return jsonify({
                'error': f'Impossible de supprimer : {cand_count} candidature(s) existent pour ce poste. Clôturez-le plutôt, ou forcez la suppression avec ?force=true.',
                'has_candidatures': True,
                'candidature_count': cand_count
            }), 400

        if force and cand_count > 0:
            supabase.table('candidats').delete().eq('poste', poste_name).execute()
            logger.info(f"⚠️ {cand_count} candidature(s) supprimée(s) avec le poste {poste_name}")

        supabase.table('postes_config').delete().eq('poste', poste_name).execute()
        sync_postes_to_memory()
        logger.info(f"Poste supprimé: {poste_name} (force={force})")
        return jsonify({
            'message': 'Poste supprimé avec succès',
            'force': force,
            'candidatures_deleted': cand_count if force else 0
        }), 200
    except Exception as e:
        logger.error(f"Erreur delete_poste_config: {e}")
        return jsonify({'error': str(e)}), 500

# =====================================================================
# ✅ IMPORT AUTOMATIQUE DE GRILLE DEPUIS WORD/PDF (VERSION AMÉLIORÉE)
# =====================================================================
@app.route('/api/admin/postes/import-grille', methods=['POST'])
@jwt_required()
def import_grille_from_file():
    """
    Extrait automatiquement les critères d'une grille depuis un fichier Word ou PDF.
    Reconnaît les sections : éliminatoires, à vérifier, signaux forts, points d'attention,
    scoring (intitulés EXACTS), seuils, lettre (B), diplômes (C), et nom du poste.
    """
    if not supabase:
        return jsonify({'error': 'Supabase non configuré'}), 500
    
    if 'file' not in request.files:
        return jsonify({'error': 'Aucun fichier fourni'}), 400
    
    file = request.files['file']
    if not file or not file.filename:
        return jsonify({'error': 'Nom de fichier manquant'}), 400
    
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in ('docx', 'doc', 'pdf'):
        return jsonify({'error': f'Format non supporté : .{ext}. Utilisez .docx ou .pdf'}), 400
    
    try:
        file_bytes = file.read()
        full_text = extract_text_robust_from_bytes(file_bytes, file.filename)
        
        if not full_text or len(full_text.strip()) < 100:
            return jsonify({'error': 'Impossible d\'extraire le texte du fichier. Le fichier est peut-être scanné ou corrompu.'}), 400
        
        result = parse_grille_from_text(full_text, file.filename)
        
        logger.info(f"Import grille réussi depuis {file.filename}: {result.get('poste', 'inconnu')}")
        return jsonify(result), 200
        
    except Exception as e:
        logger.error(f"Erreur import grille: {e}")
        traceback.print_exc()
        return jsonify({'error': f'Erreur lors de l\'import : {str(e)}'}), 500


def parse_grille_from_text(text, filename):
    """
    Parse intelligent avec 4 phases :
    1. Localisation stricte par emojis
    2. Extraction par pattern (▸, •, -)
    3. Validation sémantique
    4. Réattribution + dédoublonnage
    """
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    full_text = '\n'.join(lines)
    
    result = {
        'poste': '',
        'description': '',
        'eliminatoire': [],
        'a_verifier': [],
        'signaux_forts': [],
        'points_attention': [],
        'scores_max': {},
        'score_max_total': 14,
        'seuil_rejet': 7,
        'seuils': {'prioritaire': 11, 'potentiel': 7},
        'lettre_utile': [],
        'lettre_penalisante': [],
        'diplomes_cibles': [],
        'diplomes_relativiser': []
    }
    
    # =================================================================
    # PHASE 1 : NOM DU POSTE
    # =================================================================
    title_patterns = [
        r'(?:Grille\s+de\s+pr[ée]s[ée]lection\s+(?:des\s+CV)?\s*[-–—]?\s*)(.+?)(?:\s*$)',
        r'(?:Crit[èe]res\s+de\s+pr[ée]s[ée]lection\s*(?:des\s+CV)?)\s*[-–—]?\s*(.+?)(?:\s*$)',
        r'^(.+?Chef(?:fe)?\s*(?:de|d\')?\s*[^|\n]+)',
        r'Assistant.*?Manager.*?Chef.*?Cabinet',
    ]
    for pattern in title_patterns:
        m = re.search(pattern, full_text, re.IGNORECASE)
        if m:
            candidate = m.group(0).strip() if 'Assistant' in pattern else m.group(1).strip()
            if 10 < len(candidate) < 100:
                result['poste'] = candidate
                break
    
    if not result['poste']:
        for line in lines[:20]:
            if any(kw in line for kw in ['Chef', 'Chargé', 'Responsable', 'Analyste', 'Auditeur', 'Archiviste', 'Assistant']):
                result['poste'] = line[:80]
                break
    
    # =================================================================
    # PHASE 2 : LOCALISATION STRICTE DES SECTIONS PAR EMOJIS
    # =================================================================
    emoji_markers = {
        '🔴': 'eliminatoire',
        '🟠': 'a_verifier',
        '🟡': 'signaux_forts',
        '⚠️': 'points_attention',
        '⚠': 'points_attention',
        '✔️': 'lettre_utile',
        '✔': 'lettre_utile',
        '❌': 'lettre_penalisante',
        'ℹ️': 'diplomes_relativiser',
        'ℹ': 'diplomes_relativiser',
    }
    
    # Pour les sections B et C, on cherche par mots-clés de titre
    section_title_markers = {
        'Utile si': 'lettre_utile',
        'Pénalisante si': 'lettre_penalisante',
        'Penalisante si': 'lettre_penalisante',
        'Profil ciblé': 'diplomes_cibles',
        'Profil cible': 'diplomes_cibles',
        'À relativiser': 'diplomes_relativiser',
        'A relativiser': 'diplomes_relativiser',
    }
    
    # Trouver toutes les positions d'emojis dans le texte
    section_positions = []
    for emoji, section_key in emoji_markers.items():
        pos = full_text.find(emoji)
        if pos != -1:
            section_positions.append((pos, section_key, emoji))
    
    # Pour les sections B et C, chercher par titre
    for title_kw, section_key in section_title_markers.items():
        pos = full_text.lower().find(title_kw.lower())
        if pos != -1:
            # Vérifier qu'on n'a pas déjà cette section via emoji
            already_has = any(sk == section_key for (_, sk, _) in section_positions)
            if not already_has:
                section_positions.append((pos, section_key, title_kw))
    
    # Trier par position
    section_positions.sort(key=lambda x: x[0])
    
    # Extraire le texte de chaque section (de son marqueur jusqu'au prochain)
    sections_text = {}
    for i, (pos, section_key, marker) in enumerate(section_positions):
        start = pos + len(marker)
        if i + 1 < len(section_positions):
            end = section_positions[i + 1][0]
        else:
            end = len(full_text)
        sections_text[section_key] = full_text[start:end]
    
    # =================================================================
    # PHASE 3 : EXTRACTION DES ITEMS PAR PATTERN
    # =================================================================
    item_pattern = re.compile(r'^\s*[▸•►▶·\-–—]\s*(.+)$')
    
    def extract_items_from_section(section_text):
        items = []
        for line in section_text.split('\n'):
            line = line.strip()
            if not line:
                continue
            m = item_pattern.match(line)
            if m:
                item = m.group(1).strip()
                if len(item) < 15:
                    continue
                if len(item) > 500:
                    continue
                if '→' in item and 'Absence' in item:
                    continue
                if item.startswith('Absence de ces éléments'):
                    continue
                items.append(item)
        return items
    
    for section_key in ['eliminatoire', 'a_verifier', 'signaux_forts', 'points_attention',
                        'lettre_utile', 'lettre_penalisante', 'diplomes_cibles', 'diplomes_relativiser']:
        if section_key in sections_text:
            result[section_key] = extract_items_from_section(sections_text[section_key])
    
    # =================================================================
    # PHASE 4 : VALIDATION SÉMANTIQUE + RÉATTRIBUTION
    # =================================================================
    semantic_rules = {
        'eliminatoire': {
            'must_have': ['aucune', 'moins de', 'inférieur', 'incomplet', 'absence', 'non', 'pas de', 'niveau de diplôme'],
            'must_not_have': ['a-t-il', 'a-t-elle', 'expérience au sein', 'poste de', 'maîtrise'],
        },
        'a_verifier': {
            'must_have': ['a-t-il', 'a-t-elle', 'géré', 'préparé', 'tenu', 'assuré', 'encadré', 'évolué'],
            'must_not_have': ['aucune', 'rejet', 'éliminatoire'],
        },
        'signaux_forts': {
            'must_have': ['poste de', 'expérience au sein', 'secrétariat de', 'réalisations', 'anglais', 'formation', 'maîtrise', 'connaissance'],
            'must_not_have': ['aucune', 'moins de', 'limité', 'mal rédigé'],
        },
        'points_attention': {
            'must_have': ['limité', 'uniquement', 'courtes', 'mal rédigé', 'fautes', 'trous', 'incohérences', 'généralités'],
            'must_not_have': ['a-t-il', 'poste de chef', 'maîtrise avancée'],
        },
    }
    
    def validate_item_semantics(item, section_key):
        rules = semantic_rules.get(section_key, {})
        item_lower = item.lower()
        for kw in rules.get('must_not_have', []):
            if kw in item_lower:
                return False
        must_have = rules.get('must_have', [])
        if must_have:
            has_any = any(kw in item_lower for kw in must_have)
            if not has_any:
                return None
        return True
    
    all_items_by_section = {k: list(v) for k, v in result.items() 
                           if k in ['eliminatoire', 'a_verifier', 'signaux_forts', 'points_attention']}
    
    for key in ['eliminatoire', 'a_verifier', 'signaux_forts', 'points_attention']:
        result[key] = []
    
    for section_key, items in all_items_by_section.items():
        for item in items:
            validation = validate_item_semantics(item, section_key)
            if validation is False:
                best_section = None
                best_score = -1
                for target_section in ['eliminatoire', 'a_verifier', 'signaux_forts', 'points_attention']:
                    v = validate_item_semantics(item, target_section)
                    if v is True:
                        score = sum(1 for kw in semantic_rules[target_section].get('must_have', []) 
                                   if kw in item.lower())
                        if score > best_score:
                            best_score = score
                            best_section = target_section
                if best_section:
                    result[best_section].append(item)
                else:
                    result[section_key].append(item)
            else:
                result[section_key].append(item)
    
    # =================================================================
    # PHASE 5 : DÉDOUBLONNAGE
    # =================================================================
    for key in ['eliminatoire', 'a_verifier', 'signaux_forts', 'points_attention',
                'lettre_utile', 'lettre_penalisante', 'diplomes_cibles', 'diplomes_relativiser']:
        seen = set()
        unique_items = []
        for item in result[key]:
            normalized = re.sub(r'\s+', ' ', item.lower()).strip()
            if normalized not in seen:
                seen.add(normalized)
                unique_items.append(item)
        result[key] = unique_items
    
    # =================================================================
    # PHASE 6 : FALLBACK PAR MOTS-CLÉS (si emojis non détectés)
    # =================================================================
    if not result['eliminatoire']:
        result['eliminatoire'] = extract_section_by_keywords_v2(
            full_text, 
            ['crit[èe]res?\s+[ée]liminatoires?', 'rejet\s+imm[ée]diat', 'crit[èe]re\s+[ée]liminatoire'],
            ['points?\s+[àa]\s+v[ée]rifier', 'signaux?\s+forts', 'points?\s+d\'?attention']
        )
    if not result['a_verifier']:
        result['a_verifier'] = extract_section_by_keywords_v2(
            full_text,
            ['points?\s+[àa]\s+v[ée]rifier', '[ée]l[ée]ments?\s+que\s+le\s+syst[èe]me'],
            ['signaux?\s+forts', 'points?\s+d\'?attention', 'crit[èe]res?\s+[ée]liminatoires?']
        )
    if not result['signaux_forts']:
        result['signaux_forts'] = extract_section_by_keywords_v2(
            full_text,
            ['signaux?\s+forts', 'candidat\s+prioritaire', 'profil\s+prioritaire'],
            ['points?\s+d\'?attention', 'crit[èe]res?\s+[ée]liminatoires?', 'points?\s+[àa]\s+v[ée]rifier']
        )
    if not result['points_attention']:
        result['points_attention'] = extract_section_by_keywords_v2(
            full_text,
            ['points?\s+d\'?attention', 'points?\s+de\s+vigilance', 'alertes?'],
            ['crit[èe]res?\s+[ée]liminatoires?', 'points?\s+[àa]\s+v[ée]rifier', 'signaux?\s+forts']
        )
    
    # =================================================================
    # PHASE 7 : TABLEAU DE SCORING (intitulés EXACTS conservés)
    # =================================================================
    scoring_patterns = [
        r'^(.+?)\s*\|\s*(?:0\s*[-–—]\s*(\d+))',
        r'^(.+?)\s*\|\s*(?:/?\s*(\d+))',
        r'^(.+?)\s+[:\-–—]\s*(?:0\s*[-–—]\s*)?(\d+)(?:\s*$)',
    ]
    
    for line in lines:
        for pattern in scoring_patterns:
            m = re.match(pattern, line.strip(), re.IGNORECASE)
            if m:
                critere = m.group(1).strip()
                score_str = m.group(2).strip()
                try:
                    score_val = int(score_str)
                except:
                    continue
                
                if 'total' in critere.lower():
                    result['score_max_total'] = score_val
                    continue
                
                critere_clean = re.sub(r'\s+', ' ', critere).strip()
                # ✅ CONSERVATION DU TEXTE EXACT comme clé (pas de snake_case)
                if 10 < len(critere_clean) < 200:
                    # Utiliser le texte exact comme clé (normalisé en minuscules pour unicité)
                    key = critere_clean
                    if key not in result['scores_max']:
                        result['scores_max'][key] = score_val
                break
    
    if not result['scores_max']:
        result['scores_max'] = {
            'Expérience auprès d\'un haut dirigeant': 3,
            'Pratique de la gouvernance et du suivi des décisions': 3,
            'Qualité rédactionnelle du CV et de la lettre de motivation': 2,
            'Secteur d\'expérience': 2,
            'Cohérence et progression du parcours': 2,
            'Langues': 1,
            'Outils numériques et formation complémentaire': 1
        }
        result['score_max_total'] = 14
    
    # =================================================================
    # PHASE 8 : SEUILS D'INTERPRÉTATION (y compris seuil de rejet)
    # =================================================================
    seuil_patterns = [
        (r'(\d+)\s*[-–—]\s*\d+\s*:\s*(?:Entretien\s+)?[Pp]rioritaire', 'prioritaire'),
        (r'(\d+)\s*[-–—]\s*\d+\s*:\s*(?:[ÀA]\s+)?[Cc]onvoqu', 'potentiel'),
        (r'(\d+)\s*[-–—]\s*\d+\s*:\s*(?:Potentiel|Vivier|Reserve)', 'potentiel'),
        (r'<\s*(\d+)\s*:\s*[Rr]ejet', 'rejet'),
    ]
    
    for pattern, key in seuil_patterns:
        m = re.search(pattern, full_text)
        if m:
            try:
                val = int(m.group(1))
                if key == 'rejet':
                    result['seuil_rejet'] = val
                elif key in result['seuils']:
                    result['seuils'][key] = val
            except:
                pass
    
    # =================================================================
    # PHASE 9 : DESCRIPTION
    # =================================================================
    if not result['description']:
        desc_match = re.search(
            r'(?:Pilotage|Gestion|Supervision|Management|Analyse|Administration|Responsabilit[ée]).{20,150}',
            full_text
        )
        if desc_match:
            result['description'] = desc_match.group(0).strip()[:150]
    
    return result


def extract_section_by_keywords_v2(text, start_keywords, end_keywords):
    """
    Version améliorée : extrait une section entre un mot-clé de début 
    et le prochain mot-clé de fin (d'une autre section).
    """
    items = []
    
    for keyword in start_keywords:
        pattern = re.compile(keyword, re.IGNORECASE)
        match = pattern.search(text)
        if not match:
            continue
        
        start = match.end()
        
        end_pos = len(text)
        for end_kw in end_keywords:
            end_pattern = re.compile(end_kw, re.IGNORECASE)
            end_match = end_pattern.search(text[start:])
            if end_match:
                end_pos = min(end_pos, start + end_match.start())
        
        for emoji in ['🔴', '🟠', '🟡', '⚠️', '⚠', '✔️', '✔', '❌', 'ℹ️', 'ℹ']:
            emoji_pos = text.find(emoji, start)
            if emoji_pos != -1 and emoji_pos < end_pos:
                end_pos = emoji_pos
        
        section_text = text[start:end_pos].strip()
        
        item_pattern = re.compile(r'^\s*[▸•►▶·\-–—]\s*(.+)$')
        for line in section_text.split('\n'):
            line = line.strip()
            m = item_pattern.match(line)
            if m:
                item = m.group(1).strip()
                if 15 < len(item) < 500 and item not in items:
                    items.append(item)
        
        if items:
            break
    
    return items

# =====================================================================
# FONCTIONS UTILITAIRES ANALYSE
# =====================================================================
def parse_json_robust(result_text):
    import re as re_json
    if not result_text: return None
    try:
        analyse = json.loads(result_text.strip())
        if isinstance(analyse, list):
            if len(analyse) > 0 and isinstance(analyse[0], dict): analyse = analyse[0]
            else:
                logger.warning("JSON est une liste vide ou invalide")
                return None
        if isinstance(analyse, dict):
            logger.info("JSON parse avec succes")
            return analyse
        logger.warning(f"Format JSON inattendu: {type(analyse)}")
        return None
    except json.JSONDecodeError as e:
        logger.warning(f"Erreur parsing JSON direct: {e}")
        cleaned_text = result_text
        cleaned_text = re_json.sub(r'//.*?$', '', cleaned_text, flags=re_json.MULTILINE)
        cleaned_text = re_json.sub(r',(\s*[}\]])', r'\1', cleaned_text)
        cleaned_text = re_json.sub(r'[\x00-\x1F\x7F]', '', cleaned_text)
        cleaned_text = re_json.sub(r'```json\s*', '', cleaned_text)
        cleaned_text = re_json.sub(r'\s*```', '', cleaned_text)
        cleaned_text = re_json.sub(r'^[^{]*', '', cleaned_text)
        cleaned_text = re_json.sub(r'[^}]*$', '', cleaned_text)
        try:
            analyse = json.loads(cleaned_text)
            if isinstance(analyse, list) and len(analyse) > 0 and isinstance(analyse[0], dict): analyse = analyse[0]
            if isinstance(analyse, dict):
                logger.info("JSON parse apres nettoyage")
                return analyse
        except json.JSONDecodeError as e2:
            logger.warning(f"Erreur parsing JSON apres nettoyage: {e2}")
            json_patterns = [r'(?:```json\s*)?(\{[\s\S]*?\})(?:\s*```)?', r'(\{[\s\S]*\})', r'(\[[\s\S]*\])']
            for pattern in json_patterns:
                matches = re_json.findall(pattern, cleaned_text)
                if matches:
                    for match in matches:
                        try:
                            parsed = json.loads(match.strip())
                            if isinstance(parsed, list) and len(parsed) > 0 and isinstance(parsed[0], dict): parsed = parsed[0]
                            if isinstance(parsed, dict):
                                logger.info("JSON extrait avec regex")
                                return parsed
                        except json.JSONDecodeError: continue
            logger.error("Aucun JSON valide trouve dans la reponse")
            return None

def get_recommandation_from_score(score, flags_elim=None, score_max=14, seuils=None, seuil_rejet=None):
    try: s = float(score) if score is not None else 0
    except (ValueError, TypeError): s = 0
    if flags_elim and len(flags_elim) > 0: return "Rejet - Critere(s) eliminatoire(s) non satisfait(s)"
    if seuils is None: seuils = {"prioritaire": 11, "potentiel": 7}
    if seuil_rejet is None: seuil_rejet = seuils.get("potentiel", 7)
    prioritaire = seuils.get("prioritaire", 11)
    potentiel = seuils.get("potentiel", 7)
    if s >= prioritaire: return "Entretien prioritaire"
    elif s >= potentiel: return "Potentiel a evaluer en entretien"
    else: return "Rejet"

def get_statut_from_decision(decision, flags_elim=None):
    if flags_elim and len(flags_elim) > 0: return "rejete"
    if not decision: return "en_attente"
    if "Entretien prioritaire" in decision or "Shortlist" in decision: return "retenu"
    elif "Potentiel" in decision or "considerer" in decision or "Faible" in decision: return "entretien"
    else: return "rejete"

def sort_candidats(candidats):
    statut_order = {'retenu': 0, 'entretien': 1, 'en_attente': 2, 'rejete': 3}
    def get_score(candidat):
        try: return float(candidat.get('score', 0))
        except (ValueError, TypeError): return 0.0
    return sorted(candidats, key=lambda x: (statut_order.get(x.get('statut', 'en_attente'), 99), -get_score(x)))

# =====================================================================
# FONCTION DE COHERENCE DES SCORES
# =====================================================================
def enforce_score_consistency(sous_scores, points_forts, flags_elim, grille, poste):
    if not points_forts: return sous_scores, False
    total = sum(sous_scores.values())
    if total > 0: return sous_scores, False
    keyword_map = {
        'management': ['management', 'equipe', 'encadrement', 'directeur', 'chef', 'supervision', 'lead', 'diriger', 'interim', 'interimaire', 'coordinateur', 'responsable'],
        'anglais': ['anglais', 'english', 'bilingue', 'trilingue', 'hsk', 'toefl', 'ielts', 'c1', 'c2', 'certification langue'],
        'corporate': ['corporate', 'mnc', 'grandes entreprises', 'multinationale', 'sme', 'pme', 'portefeuille', 'clients', 'business'],
        'produits_corporate': ['trade finance', 'cash management', 'credit', 'financement', 'trade', 'cash', 'syndique', 'ligne de tresorerie'],
        'coherence_parcours': ['parcours', 'experience', 'annees', 'senior', 'international', 'progression', 'carriere'],
        'qualite_cv': ['cv', 'dossier', 'synthese', 'document'],
        'certification': ['certification', 'cfa', 'cpa', 'moody', 'itb', 'frankfurt', 'hsk', 'toefl', 'ielts', 'diplome', 'cdcs', 'csdg', 'cgft', 'icc'],
        'risque_credit': ['risque', 'npl', 'credit', 'conformite', 'cobac', 'beac', 'impaye', 'provision'],
        'cross_selling': ['cross', 'vente croisee', 'wallet', 'partenariat'],
        'experience_corporate': ['corporate', 'sme', 'pme', 'entreprises', 'commerciale'],
        'experience_corporate_mrc': ['mrc', 'mnc', 'corporate', 'grandes entreprises', 'multinationale'],
        'management_equipe_corporate': ['management', 'equipe', 'encadrement', 'directeur', 'chef', 'corporate'],
        'experience_finance_data': ['finance', 'data', 'analyse', 'reporting', 'statistique', 'controle'],
        'outils_bi': ['power bi', 'tableau', 'dashboards', 'dax', 'power query', 'bi'],
        'sql': ['sql', 'base de donnees', 'requetes', 'données'],
        'exposition_bancaire': ['banque', 'bancaire', 'flexcube', 't24', 'amplitude', 'core banking'],
        'competences_avancees': ['python', 'r ', 'vba', 'etl', 'automatisation', 'modele'],
        'experience_credit': ['credit', 'dossier', 'instruction', 'garantie', 'recouvrement'],
        'experience_risque': ['risque', 'var', 'stress', 'marche', 'taux', 'change'],
        'experience_it': ['reseau', 'it', 'infrastructure', 'cisco', 'vmware', 'serveur', 'virtualisation'],
        'experience_audit': ['audit', 'controle', 'mission', 'recommandation'],
        'experience_finance': ['finance', 'bilan', 'tresorerie', 'budget', 'reporting'],
        'experience_archivage': ['archivage', 'document', 'ged', 'classification'],
        'experience_operations': ['compensation', 'operation', 'reconciliation', 'interbancaire'],
        'experience_reporting': ['reporting', 'reglementaire', 'prudentiel', 'cobac', 'beac'],
        'lettre_motivation': ['lettre', 'motivation', 'candidature'],
        'maitrise_instruments_trade': ['trade finance', 'credit documentaire', 'remise', 'garantie', 'instrument documentaire', 'stand-by', 'bid bond', 'performance bond', 'lc', 'letter of credit'],
        'connaissance_regles_usances': ['ucp 600', 'urdg 758', 'isp 98', 'incoterms', 'regles et usances', 'usances'],
        'conformite_reglementaire': ['lcb-ft', 'kyc', 'beac', 'cemac', 'reglementation des changes', 'apurement', 'domiciliation'],
        'maitrise_outils_swift': ['swift', 'mt 700', 'mt 760', 'mt 103', 'systemes bancaires de trade'],
        'relation_clientele_entreprises': ['clientele entreprises', 'conseil', 'accompagnement', 'commerce international', 'domiciliation'],
        'coherence_progression_parcours': ['parcours', 'progression', 'seniorite', 'responsabilites', 'coherence'],
        'qualite_cv_lettre': ['cv', 'lettre', 'motivation', 'resultats chiffres', 'volumes traites', 'delais'],
        'experience_aupres_haut_dirigeant': ['agenda', 'deplacement', 'priorite', 'haut dirigeant', 'dg', 'top manager', 'representant', 'assistant', 'secretaire', 'chef de cabinet', 'charge de mission', 'coordination du cabinet'],
        'pratique_gouvernance_suivi_decisions': ['gouvernance', 'ca', 'codir', 'comite', 'convocation', 'proces-verbal', 'pv', 'suivi decision', 'tableau de bord', 'suivi des decisions'],
        'qualite_redactionnelle_cv_lettre': ['redaction', 'orthographe', 'courrier', 'note', 'synthese', 'correspondance', 'ton institutionnel', 'qualite redactionnelle'],
        'secteur_experience': ['banque', 'finance', 'assurance', 'organisation internationale', 'institution publique', 'secteur'],
        'coherence_et_progression_du_parcours': ['stabilite', 'responsabilites croissantes', 'encadrement', 'progression', 'coherence', 'parcours'],
        'langues_anglais_professionnel_arabe_atout': ['anglais', 'arabe', 'langue', 'diplome', 'test', 'toefl', 'ielts', 'bilingue'],
        'outils_numeriques_et_formation_complementaire': ['ged', 'agenda partage', 'visioconference', 'tableau de bord', 'gestion de projet', 'gouvernance', 'formation', 'outils numeriques'],
        'experience_poste': ['experience', 'poste', 'dirigeant', 'haut dirigeant'],
        'competences_cles': ['competence', 'cle', 'metier', 'technique'],
        'qualite_cv': ['cv', 'qualite', 'redaction', 'structure'],
        'secteur_activite': ['secteur', 'banque', 'finance', 'assurance'],
        'coherence_parcours': ['coherence', 'parcours', 'stabilite'],
        'langues': ['langue', 'anglais', 'arabe'],
        'certifications': ['certification', 'diplome', 'formation'],
    }
    corrections = []
    for key in list(sous_scores.keys()):
        max_val = grille.get('scores_max', {}).get(key, 1)
        if max_val <= 0: continue
        keywords = keyword_map.get(key, [])
        matched = False
        for pf in points_forts:
            pf_lower = pf.lower()
            for kw in keywords:
                if kw in pf_lower:
                    matched = True
                    break
            if matched: break
        if matched:
            floor_value = max(1, int((max_val + 2) // 3))
            sous_scores[key] = floor_value
            corrections.append(f"{key}={floor_value}")
    if corrections:
        logger.warning(f"COHERENCE FORCEE pour {poste}: {', '.join(corrections)}")
        return sous_scores, True
    return sous_scores, False

def build_ia_prompt(poste, cv_text, lettre_text, attestation_texts_list):
    grille = GRILLE.get(poste, {})
    if not grille: return None, None
    regles_interpretation = """
REGLES D'INTERPRETATION DES POSTES (A RESPECTER ABSOLUMENT) :
1. "Acting Branch Manager" ou "Chef d'Agence" = CHEF D'AGENCE : MANAGEMENT VALIDE (3/3)
2. "Profit Center Manager" = MANAGEMENT D'EQUIPE AVEC P&L : MANAGEMENT VALIDE (3/3)
3. "Chef de service" + "Supervision de l'equipe" = MANAGEMENT D'EQUIPE VALIDE (2-3/3)
4. "Supervision des activites commerciales" = MANAGEMENT VALIDE
5. "Encadrer, diriger et motiver les gestionnaires" = MANAGEMENT D'EQUIPE VALIDE
6. "Directeur par interim" ou "Directeur interimaire" = MANAGEMENT VALIDE (2/3)
REGLES D'INTERPRETATION DES CERTIFICATIONS :
1. "Frankfurt School" = CERTIFICATION BANCAIRE VALABLE (+1)
2. "Moody's" = CERTIFICATION RISQUE VALABLE (+1)
3. "ITB" = CERTIFICATION BANCAIRE VALABLE (+1)
4. "Certificat d'Expert en Financement des PME" = CERTIFICATION VALABLE (+1)
5. "HSK 5" ou "HSK 6" = CERTIFICATION LANGUE VALABLE (trilingue)
6. "TOEFL", "IELTS", "Cambridge" = CERTIFICATION ANGLAIS VALABLE
7. "CDCS", "CSDG", "CGFT", "ICC" = CERTIFICATION TRADE FINANCE VALABLE
CAS PARTICULIERS :
1. Chef d'agence (meme interimaire) = EXEMPTE des criteres eliminatoires 4, 5, 6
2. Bac+3 + 10+ ans d'experience = DIPLOME VALIDE (compensation)
3. Les postes de management avec supervision d'equipe sont VALIDES meme sans chiffres
4. Un profil avec 17 ans d'experience bancaire est CONSIDERE comme senior
5. La gestion de portefeuille Local Corporate valide le critere d'experience corporate
6. L'analyse et montage de dossiers de credit valide le critere risque de credit
7. Un profil trilingue (FR/EN/ZH) avec certification HSK = ANGLAIS VALIDE (2/2)
8. Pour le poste Chargé de Trade Finance : les mentions de crédits documentaires, remises, garanties, SWIFT, UCP 600, URDG 758, LCB-FT, BEAC, CEMAC sont des signaux forts
"""
    regles_coherence = """
REGLE DE COHERENCE OBLIGATOIRE (NE JAMAIS VIOLER) :
1. Les SOUS-SCORES doivent être évalués INDEPENDAMMENT des critères éliminatoires.
2. Un critère éliminatoire non satisfait NE DOIT JAMAIS forcer les sous-scores à 0.
3. Si tu détectes un point fort (ex: "management d'équipe", "anglais certifié", "parcours international"),
le sous-score CORRESPONDANT DOIT être > 0, MÊME si un critère éliminatoire est non satisfait.
4. Exemple CORRECT : "Directeur par intérim" + "trilingue" : management=2, anglais=2, MÊME SI "aucune expérience bancaire".
5. Exemple INCORRECT (INTERDIT) : points forts détectés mais TOUS les sous-scores = 0.
6. Les sous-scores reflètent ce que le candidat A, pas ce qu'il n'a pas.
7. Les flags_eliminatoires reflètent ce qu'il LUI MANQUE.
8. Les deux informations sont INDEPENDANTES et doivent être cohérentes entre elles.
"""
    scores_max_str = ', '.join(f'"{k}": 0-{v}' for k, v in grille.get('scores_max', {}).items())
    seuils = grille.get('seuils', {"prioritaire": 11, "potentiel": 7})
    seuil_rejet = grille.get('seuil_rejet', seuils.get('potentiel', 7))
    seuils_str = f"Entretien prioritaire >= {seuils.get('prioritaire', 11)} | Potentiel >= {seuils.get('potentiel', 7)} | Rejet < {seuil_rejet}"
    system_prompt = f"""Tu es un consultant senior en recrutement bancaire avec 20 ans d'experience en Afrique centrale et de l'Ouest (CEMAC/UEMOA).
POSTE ANALYSE : {poste}
DESCRIPTION : {grille.get('description', 'Poste bancaire')}
Tu dois analyser STRICTEMENT selon la grille officielle fournie. Tu es le SEUL moteur d'analyse.
{regles_interpretation}
{regles_coherence}
REGLES ABSOLUES D'ANALYSE :
1. Tu DOIS comprendre le SENS des phrases et le CONTEXTE METIER.
2. Tu ne JAMAIS inventer des faits qui ne sont PAS dans les documents.
3. Si une information n'est PAS mentionnee, elle est ABSENTE.
4. Les STAGES, BENEVOLATS et FORMATIONS ne comptent PAS comme experience pro.
5. Tu JUSTIFIES chaque evaluation avec des CITATIONS du CV/lettre.
6. Tu utilises le contexte CEMAC/UEMOA (COBAC, BEAC, reglementation locale).
7. Une interpretation RAISONNABLE est attendue : un profil avec 17 ans d'experience bancaire est senior.
8. Les postes de management (Acting Branch Manager, Profit Center Manager, Chef de service, Directeur interimaire) sont consideres comme de l'experience manageriale VALIDE.
CRITERES ELIMINATOIRES (rejet immediat si non satisfaits) :
{chr(10).join(f"- {c}" for c in grille.get('eliminatoire', []))}
POINTS A VERIFIER dans le CV :
{chr(10).join(f"- {c}" for c in grille.get('a_verifier', []))}
SIGNAUX FORTS - candidat prioritaire :
{chr(10).join(f"- {c}" for c in grille.get('signaux_forts', []))}
POINTS D'ATTENTION :
{chr(10).join(f"- {c}" for c in grille.get('points_attention', []))}
GRILLE DE SCORING (MAX {grille.get('score_max_total', 14)}) :
{chr(10).join(f"- {k}: {v}/max" for k, v in grille.get('scores_max', {}).items())}
SEUILS D'INTERPRETATION :
{seuils_str}
REGLES METIER SPECIFIQUES :
{chr(10).join(f"- {r}" for r in grille.get('regles_metier', []))}
FORMAT DE SORTIE : UNIQUEMENT du JSON valide.
{{
"flags_eliminatoires": ["liste des criteres eliminatoires non satisfaits"],
"points_forts": ["liste des points forts avec justifications"],
"points_vigilance": ["liste des points de vigilance avec justifications"],
"sous_scores": {{
{scores_max_str}
}},
"synthese_recruteur": "synthese professionnelle pour le recruteur (max 200 mots)",
"checklist": {{
"elim_0": true/false, "elim_1": true/false, "elim_2": true/false, "elim_3": true/false, "elim_4": true/false, "elim_5": true/false, "elim_6": true/false,
"verif_0": true/false, "verif_1": true/false, "verif_2": true/false, "verif_3": true/false, "verif_4": true/false, "verif_5": true/false, "verif_6": true/false
}},
"profils_detectes": {{"chef_agence": false, "gestionnaire_portefeuille": false, "local_corporate": false, "mrc_corporate": false, "cross_selling": false}},
"banking_years": 0,
"diplome_niveau": "Bac+3/Bac+4/Bac+5/Doctorat/Autre",
"anglais_niveau": "aucun/notions/professionnel/bilingue"
}}
IMPORTANT : La somme des sous_scores donne le score total. Les flags_eliminatoires doivent etre remplis si des criteres eliminatoires ne sont pas satisfaits. Sois precis et professionnel."""
    user_message = f"""=== DOCUMENTS A ANALYSER ===
CV DU CANDIDAT :
{cv_text[:12000]}
LETTRE DE MOTIVATION :
{lettre_text[:3000] if lettre_text else '(Aucune)'}
ATTESTATIONS :
{''.join(attestation_texts_list)[:3000] if attestation_texts_list else '(Aucune)'}
=== INSTRUCTIONS ===
Analyse strictement selon la grille. Verifie chaque critere eliminatoire.
Le score_total est la SOMME des sous-scores.
Fournis une checklist complete avec true/false pour chaque critere.
Sois rigoureux et professionnel.
INTERPRETE RAISONNABLEMENT les postes de management et les certifications.
Pour le poste MRC, verifie ATTENTIVEMENT la maitrise de l'anglais et l'exposition Corporate.
Pour le poste Chargé de Trade Finance, verifie ATTENTIVEMENT la maitrise des instruments documentaires, SWIFT, UCP 600, URDG 758, LCB-FT, et la réglementation CEMAC/BEAC.
RAPPEL COHERENCE : Si tu détectes des points forts (management, anglais, international, etc.),
les sous-scores correspondants DOIVENT être > 0, MÊME si un critère éliminatoire est non satisfait.
Ne mets JAMAIS tous les sous-scores à 0 si des points forts sont identifiés."""
    return system_prompt, user_message

# =====================================================================
# FONCTION ANALYSE MULTI-PROVIDER AVEC FAIL-FAST SUR RATE LIMITS
# =====================================================================
def call_ia_model(client, model, system_prompt, user_message, supports_reasoning=False, is_gemini=False):
    for attempt in range(IA_MAX_RETRIES):
        try:
            if is_gemini:
                logger.info(f"   Tentative {attempt + 1}/{IA_MAX_RETRIES} avec Gemini {model}")
                response = client.models.generate_content(model=model, contents=[{"role": "user", "parts": [{"text": system_prompt + "\n" + user_message}]}], config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=4096, response_mime_type="application/json"))
                if response and response.text:
                    content = response.text.strip()
                    if len(content) >= 10:
                        logger.info(f"   Gemini réponse valide: {len(content)} caracteres")
                        return content
                    logger.warning("   Gemini réponse trop courte")
                else:
                    logger.warning("   Gemini réponse vide")
            else:
                payload = {"model": model, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}], "temperature": 0.1, "max_tokens": 4096, "timeout": IA_MODEL_TIMEOUT, "extra_headers": {"HTTP-Referer": "https://recrutment.onrender.com", "X-Title": "RecrutBank CV Analyzer"}, "response_format": {"type": "json_object"}}
                logger.info(f"   Tentative {attempt + 1}/{IA_MAX_RETRIES} avec {model} (timeout: {IA_MODEL_TIMEOUT}s)")
                response = client.chat.completions.create(**payload)
                if response is None:
                    logger.warning(f"   Réponse None (tentative {attempt + 1})")
                    if attempt < IA_MAX_RETRIES - 1:
                        time.sleep(2 ** attempt)
                    continue
                    return None
                if not hasattr(response, 'choices') or response.choices is None or len(response.choices) == 0:
                    logger.warning(f"   Pas de choices (tentative {attempt + 1})")
                    if attempt < IA_MAX_RETRIES - 1:
                        time.sleep(2 ** attempt)
                    continue
                    return None
                if response.choices[0].message is None:
                    logger.warning(f"   Message None (tentative {attempt + 1})")
                    if attempt < IA_MAX_RETRIES - 1:
                        time.sleep(2 ** attempt)
                    continue
                    return None
                content = response.choices[0].message.content
                if not content or len(content.strip()) < 10:
                    logger.warning(f"   Contenu trop court: {len(content) if content else 0} chars (tentative {attempt + 1})")
                    if attempt < IA_MAX_RETRIES - 1:
                        time.sleep(2 ** attempt)
                    continue
                    return None
                logger.info(f"   Réponse valide: {len(content)} caracteres")
                return content
        except Exception as e:
            error_str = str(e).lower()
            logger.warning(f"   Erreur (tentative {attempt + 1}): {e}")
            is_rate_limit = any(kw in error_str for kw in ["429", "rate limit", "too many requests", "quota", "resource_exhausted"])
            if is_rate_limit:
                logger.warning(f"   Rate Limit detecte sur {model}. Abandon immediat, passage au modele suivant.")
                return None
            is_retryable = any(kw in error_str for kw in ["timeout", "timed out", "connection", "503", "502", "504"])
            if is_retryable and attempt < IA_MAX_RETRIES - 1:
                wait_time = min(2 ** attempt * 5, 30)
                logger.info(f"   Erreur reseau/timeout. Retry dans {wait_time}s...")
                time.sleep(wait_time)
                continue
            elif attempt == IA_MAX_RETRIES - 1:
                logger.error(f"   Echec apres {IA_MAX_RETRIES} tentatives")
                return None
            else:
                return None
    return None

def analyze_cv_with_ia_only(cv_text, lettre_text, attestation_texts_list, poste):
    if not IA_ANALYSE_ACTIVE or not ACTIVE_MODELS:
        logger.error("Aucun modele disponible")
        return None
    if not cv_text or len(cv_text.strip()) < 50:
        logger.error("CV trop court")
        return None
    if poste not in GRILLE:
        logger.error(f"Poste non trouve dans la grille: {poste}")
        return None
    grille = GRILLE.get(poste, {})
    system_prompt, user_message = build_ia_prompt(poste, cv_text, lettre_text, attestation_texts_list)
    if not system_prompt or not user_message: return None
    result_text = None
    used_model = None
    for model_config in ACTIVE_MODELS:
        with _ia_semaphore:
            logger.info(f"Tentative avec {model_config['name']}...")
            result_text = call_ia_model(model_config["client"], model_config["model"], system_prompt, user_message, supports_reasoning=model_config.get("supports_reasoning", False), is_gemini=model_config.get("is_gemini", False))
            if result_text and len(result_text.strip()) > 50:
                used_model = model_config["name"]
                logger.info(f"Analyse reussie avec {used_model}")
                break
            logger.warning(f"{model_config['name']} n'a pas retourne de reponse valide")
    if not result_text or len(result_text.strip()) < 50:
        logger.error("Tous les modeles ont echoue")
        return None
    logger.info(f"Analyse terminee: {len(result_text)} caracteres avec {used_model}")
    analyse = parse_json_robust(result_text)
    if analyse is None:
        logger.error("Echec de l'extraction JSON")
        return None
    sous_scores = analyse.get('sous_scores', {})
    max_scores = grille.get('scores_max', {})
    score_max_total = grille.get('score_max_total', 14)
    for key, max_val in max_scores.items():
        val = sous_scores.get(key, 0)
        try: val = int(val)
        except (ValueError, TypeError): val = 0
        if val > max_val: val = max_val
        if val < 0: val = 0
        sous_scores[key] = val
    points_forts_raw = analyse.get('points_forts', [])
    flags_elim_raw = analyse.get('flags_eliminatoires', [])
    sous_scores, coherence_applied = enforce_score_consistency(sous_scores, points_forts_raw, flags_elim_raw, grille, poste)
    score_total = 0
    for key, max_val in max_scores.items():
        score_total += sous_scores.get(key, 0)
    score_total = min(score_max_total, max(0, score_total))
    flags_elim = flags_elim_raw
    if not isinstance(flags_elim, list): flags_elim = []
    veritable_eliminatoire = grille.get('eliminatoire', [])
    flags_elim_corriges = []
    for flag in flags_elim:
        if not isinstance(flag, str): continue
        for critere in veritable_eliminatoire:
            if critere.lower() in flag.lower() or flag.lower() in critere.lower():
                flags_elim_corriges.append(flag)
                break
    flags_elim = flags_elim_corriges
    checklist = analyse.get('checklist', {})
    if not checklist or len(checklist) == 0:
        keys_list = list(max_scores.keys())
        checklist = {}
        for i in range(7): checklist[f"elim_{i}"] = len(flags_elim) == 0
        for i in range(7):
            if i < len(keys_list): checklist[f"verif_{i}"] = sous_scores.get(keys_list[i], 0) >= 1
            else: checklist[f"verif_{i}"] = False
    seuils = grille.get('seuils', {"prioritaire": 11, "potentiel": 7})
    seuil_rejet = grille.get('seuil_rejet', seuils.get('potentiel', 7))
    decision = get_recommandation_from_score(score_total, flags_elim, score_max_total, seuils, seuil_rejet)
    statut = get_statut_from_decision(decision, flags_elim)
    profils = analyse.get('profils_detectes', {})
    banking_years = analyse.get('banking_years', 0)
    anglais_niveau = analyse.get('anglais_niveau', 'non specifie')
    result = {'poste': poste, 'score': score_total, 'score_max': score_max_total, 'decision': decision, 'statut': statut, 'flags_eliminatoires': flags_elim, 'sous_scores': sous_scores, 'checklist': checklist, 'points_forts': analyse.get('points_forts', []), 'points_vigilance': analyse.get('points_vigilance', []), 'synthese': analyse.get('synthese_recruteur', ''), 'score_breakdown': {'score_final': score_total, 'score_max': score_max_total, 'decision': decision, 'statut': statut, 'sous_scores': sous_scores, 'seuils': seuils, 'seuil_rejet': seuil_rejet, 'chef_agence_detecte': profils.get('chef_agence', False), 'gestionnaire_portefeuille_detecte': profils.get('gestionnaire_portefeuille', False), 'local_corporate_detecte': profils.get('local_corporate', False), 'mrc_corporate_detecte': profils.get('mrc_corporate', False), 'cross_selling_detecte': profils.get('cross_selling', False), 'banking_years_detecte': banking_years, 'anglais_niveau': anglais_niveau, 'nb_eliminatoires': len(flags_elim), 'eliminatoires_passes': len(flags_elim) == 0, 'grille_version': 'v15.9-grille-complete', 'moteur': 'Automatique', 'model_used': used_model, 'coherence_applied': coherence_applied}, 'analyse_details': {'moteur': 'Automatique', 'provider': used_model, 'model_used': used_model, 'sous_scores': sous_scores, 'flags_eliminatoires': flags_elim, 'points_forts': analyse.get('points_forts', []), 'points_vigilance': analyse.get('points_vigilance', []), 'synthese_recruteur': analyse.get('synthese_recruteur', ''), 'profils_detectes': profils, 'banking_years': banking_years, 'diplome_niveau': analyse.get('diplome_niveau', 'Non specifie'), 'anglais_niveau': anglais_niveau, 'coherence_applied': coherence_applied}}
    return result

def run_analysis_for_candidat(token, cv_filename, lettre_filename, attestation_filenames, poste, force=False):
    try:
        if not force and not is_poste_actif(poste):
            logger.info(f"Analyse ignoree pour {token} : poste cloture : {poste}")
            if supabase: supabase.table('candidats').update({"analyse_status": "skipped_closed_post", "analyse_auto_date": datetime.datetime.now().isoformat()}).eq('token', token).execute()
            return
        if isinstance(attestation_filenames, str):
            try: attestation_filenames = json.loads(attestation_filenames) if attestation_filenames else []
            except Exception: attestation_filenames = [attestation_filenames] if attestation_filenames else []
        cv_text = ""
        if cv_filename:
            cv_bytes = download_file_from_supabase_robust(cv_filename)
            if cv_bytes:
                cv_text = extract_text_robust_from_bytes(cv_bytes, cv_filename)
                if len(cv_text) > MAX_TEXT_SIZE: cv_text = cv_text[:MAX_TEXT_SIZE]
            logger.info(f"CV extrait pour {token}: {len(cv_text)} caracteres")
        if not cv_text or len(cv_text.strip()) < 30:
            logger.warning(f"CV manquant ou vide pour {token}")
            if supabase: supabase.table('candidats').update({"score": "0", "decision": "Rejet - CV manquant", "statut": "rejete", "analyse_status": "error"}).eq('token', token).execute()
            return
        lm_text = ""
        if lettre_filename:
            lm_bytes = download_file_from_supabase_robust(lettre_filename)
            if lm_bytes:
                lm_text = extract_text_robust_from_bytes(lm_bytes, lettre_filename)
                if len(lm_text) > MAX_TEXT_SIZE: lm_text = lm_text[:MAX_TEXT_SIZE]
            logger.info(f"Lettre extraite pour {token}: {len(lm_text)} caracteres")
        att_texts = []
        for fn in (attestation_filenames or []):
            if fn:
                att_bytes = download_file_from_supabase_robust(fn)
                if att_bytes:
                    t = extract_text_robust_from_bytes(att_bytes, fn)
                    if t and len(t) > MAX_TEXT_SIZE: t = t[:MAX_TEXT_SIZE]
                    if t: att_texts.append(t)
        if not IA_ANALYSE_ACTIVE or not ACTIVE_MODELS:
            logger.error("Aucun modele disponible - impossible d'analyser")
            if supabase: supabase.table('candidats').update({"score": "0", "decision": "Erreur - systeme indisponible", "statut": "rejete", "analyse_status": "error"}).eq('token', token).execute()
            return
        if supabase:
            try:
                supabase.table('candidats').update({"analyse_status": "analyzing", "analyse_auto_date": datetime.datetime.now().isoformat()}).eq('token', token).execute()
                logger.info(f"Statut 'analyzing' sauvegarde pour {token}")
            except Exception as e:
                logger.warning(f"Sauvegarde statut 'analyzing' échouée (non bloquant): {e}")
        result = analyze_cv_with_ia_only(cv_text, lm_text, att_texts, poste)
        if not result:
            logger.error(f"Analyse echouee pour {token} (tous les modeles)")
            if supabase: supabase.table('candidats').update({"analyse_status": "error", "analyse_error": "L'analyse a echoue avec tous les modeles"}).eq('token', token).execute()
            return
        score = result.get('score', 0)
        score_max = result.get('score_max', 14)
        decision = result.get('decision', 'Rejet')
        statut = result.get('statut', 'rejete')
        flags_elim = result.get('flags_eliminatoires', [])
        sous_scores = result.get('sous_scores', {})
        score_breakdown = result.get('score_breakdown', {})
        checklist = result.get('checklist', {})
        points_forts = result.get('points_forts', [])
        points_vigilance = result.get('points_vigilance', [])
        synthese = result.get('synthese', '')
        analyse_details = result.get('analyse_details', {})
        if supabase:
            update_data = {"score": str(score), "decision": decision, "statut": statut, "analyse_status": "completed", "analyse_auto_date": datetime.datetime.now().isoformat(), "flags_eliminatoires": json.dumps(flags_elim, ensure_ascii=False), "score_breakdown": json.dumps(score_breakdown, ensure_ascii=False), "analyse_details": json.dumps(analyse_details, ensure_ascii=False), "checklist": json.dumps(checklist, ensure_ascii=False)}
            supabase.table('candidats').update(update_data).eq('token', token).execute()
            model_used = analyse_details.get('model_used', 'Inconnu')
            coherence_flag = " [COHERENCE FORCEE]" if score_breakdown.get('coherence_applied') else ""
            logger.info(f"[{decision}] Score {token}: {score}/{score_max} : statut: {statut} (modele: {model_used}, flags: {len(flags_elim)}){coherence_flag}")
    except Exception as e:
        traceback.print_exc()
        logger.error(f"Erreur analyse {token}: {str(e)}")
        if supabase:
            try: supabase.table('candidats').update({"analyse_status": "error", "analyse_error": str(e)}).eq('token', token).execute()
            except: pass

# =====================================================================
# GENERATION DE RAPPORTS (Excel, CSV, PDF, Word)
# =====================================================================
def generate_excel_report_enhanced(candidats, poste_filter=""):
    if not OPENPYXL_AVAILABLE:
        return None
    try:
        sorted_candidats = sort_candidats(candidats)
        wb = Workbook()
        ws_exec = wb.active
        ws_exec.title = "Resume Executif"
        ws_exec.sheet_view.showGridLines = False
        primary_blue = "1E3A8A"
        accent_blue = "3B82F6"
        success_green = "10B981"
        warning_orange = "F59E0B"
        danger_red = "EF4444"
        dark_gray = "1E293B"
        light_gray = "F8FAFC"
        ws_exec.merge_cells('A1:H1')
        ws_exec['A1'].value = "RAPPORT DE RECRUTEMENT - TABLEAU DE BORD EXECUTIF"
        ws_exec['A1'].font = Font(bold=True, size=18, color="FFFFFF", name="Calibri")
        ws_exec['A1'].fill = PatternFill(start_color=primary_blue, end_color=primary_blue, fill_type="solid")
        ws_exec['A1'].alignment = Alignment(horizontal="center", vertical="center")
        ws_exec.row_dimensions[1].height = 45
        ws_exec.merge_cells('A2:H2')
        ws_exec['A2'].value = f"Genere le {datetime.datetime.now().strftime('%d/%m/%Y a %H:%M')} | Poste: {poste_filter if poste_filter else 'Tous les postes'}"
        ws_exec['A2'].font = Font(size=11, color="FFFFFF", name="Calibri")
        ws_exec['A2'].fill = PatternFill(start_color=accent_blue, end_color=accent_blue, fill_type="solid")
        ws_exec['A2'].alignment = Alignment(horizontal="center", vertical="center")
        ws_exec.row_dimensions[2].height = 28
        total = len(sorted_candidats)
        retenus = sum(1 for c in sorted_candidats if c.get('statut') == 'retenu')
        entretien = sum(1 for c in sorted_candidats if c.get('statut') == 'entretien')
        rejetes = sum(1 for c in sorted_candidats if c.get('statut') == 'rejete')
        en_attente = sum(1 for c in sorted_candidats if c.get('statut') == 'en_attente')
        ws_exec.merge_cells('A4:B4')
        ws_exec['A4'].value = "INDICATEURS CLES"
        ws_exec['A4'].font = Font(bold=True, size=14, color=primary_blue, name="Calibri")
        kpi_data = [("Total Candidatures", total, primary_blue), ("Retenus (Shortlist)", retenus, success_green), ("En Entretien", entretien, warning_orange), ("Rejetes", rejetes, danger_red), ("En Attente", en_attente, accent_blue)]
        row = 6
        for label, value, color in kpi_data:
            ws_exec.merge_cells(f'A{row}:C{row}')
            ws_exec[f'A{row}'].value = label
            ws_exec[f'A{row}'].font = Font(bold=True, size=12, color=dark_gray, name="Calibri")
            ws_exec[f'A{row}'].fill = PatternFill(start_color=light_gray, end_color=light_gray, fill_type="solid")
            ws_exec.merge_cells(f'D{row}:E{row}')
            ws_exec[f'D{row}'].value = value
            ws_exec[f'D{row}'].font = Font(bold=True, size=16, color=color, name="Calibri")
            ws_exec[f'D{row}'].fill = PatternFill(start_color=light_gray, end_color=light_gray, fill_type="solid")
            ws_exec.row_dimensions[row].height = 32
            row += 1
        row += 1
        ws_exec.merge_cells(f'A{row}:C{row}')
        ws_exec[f'A{row}'].value = "TAUX DE REUSSITE"
        ws_exec[f'A{row}'].font = Font(bold=True, size=14, color=primary_blue, name="Calibri")
        row += 2
        taux_retenu = (retenus / total * 100) if total > 0 else 0
        taux_entretien = (entretien / total * 100) if total > 0 else 0
        taux_rejet = (rejetes / total * 100) if total > 0 else 0
        taux_attente = (en_attente / total * 100) if total > 0 else 0
        taux_data = [("Taux Retenus", taux_retenu, success_green), ("Taux Entretien", taux_entretien, warning_orange), ("Taux Rejet", taux_rejet, danger_red), ("Taux En Attente", taux_attente, accent_blue)]
        for label, value, color in taux_data:
            ws_exec[f'A{row}'].value = label
            ws_exec[f'A{row}'].font = Font(bold=True, size=11, color=dark_gray, name="Calibri")
            ws_exec.merge_cells(f'B{row}:C{row}')
            ws_exec[f'B{row}'].value = f"{value:.1f}%"
            ws_exec[f'B{row}'].font = Font(bold=True, size=14, color=color, name="Calibri")
            ws_exec.row_dimensions[row].height = 28
            row += 1
        for col, w in [('A', 28), ('B', 15), ('C', 15), ('D', 15), ('E', 15)]:
            ws_exec.column_dimensions[col].width = w
        ws = wb.create_sheet("Liste Candidats")
        ws.sheet_view.showGridLines = False
        headers = ["Rang", "N° Dossier", "Candidat", "Email", "Telephone", "Poste", "Statut", "Score", "Decision", "Synthese", "Points Forts", "Points Vigilance"]
        col_widths = [6, 12, 22, 28, 16, 32, 14, 8, 28, 60, 50, 50]
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, size=11, color="FFFFFF", name="Calibri")
            cell.fill = PatternFill(start_color=primary_blue, end_color=primary_blue, fill_type="solid")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(col)].width = col_widths[col - 1]
        ws.row_dimensions[1].height = 35
        row_idx = 2
        for rank, c in enumerate(sorted_candidats, 1):
            analyse_details = c.get('analyse_details_parsed', {})
            score_breakdown = c.get('score_breakdown_parsed', {})
            points_forts = analyse_details.get('points_forts', []) or score_breakdown.get('points_forts', [])
            points_vigilance = analyse_details.get('points_vigilance', []) or score_breakdown.get('points_vigilance', [])
            synthese = analyse_details.get('synthese_recruteur', '') or c.get('synthese', '')
            statut = c.get('statut', 'en_attente')
            statut_visual = "En attente"
            if statut == "retenu": statut_visual = "Retenu"
            elif statut == "entretien": statut_visual = "Entretien"
            elif statut == "rejete": statut_visual = "Rejete"
            try: score = float(c.get('score', 0))
            except: score = 0.0
            def format_liste(items, max_items=4):
                if not items: return "-"
                return "\n".join(f"- {str(i)[:120]}" for i in items[:max_items])
            synthese_clean = synthese[:400] if len(synthese) > 400 else synthese
            pf_clean = format_liste(points_forts)
            pv_clean = format_liste(points_vigilance)
            row_data = [rank, c.get('numero_dossier', ''), f"{c.get('nom', '')} {c.get('prenom', '')}", c.get('email', ''), c.get('telephone', ''), c.get('poste', ''), statut_visual, score, c.get('decision', ''), synthese_clean, pf_clean, pv_clean]
            for col_idx, val in enumerate(row_data, 1):
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.font = Font(color=dark_gray, name="Calibri", size=10)
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if col_idx == 7:
                    if statut_visual == "Retenu":
                        cell.fill = PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid")
                        cell.font = Font(color=success_green, bold=True, name="Calibri")
                    elif statut_visual == "Entretien":
                        cell.fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
                        cell.font = Font(color=warning_orange, bold=True, name="Calibri")
                    elif statut_visual == "Rejete":
                        cell.fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
                        cell.font = Font(color=danger_red, bold=True, name="Calibri")
                    else:
                        cell.fill = PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")
                        cell.font = Font(color=accent_blue, bold=True, name="Calibri")
                if col_idx == 8:
                    if score >= 11: cell.font = Font(color=success_green, bold=True, size=12, name="Calibri")
                    elif score >= 7: cell.font = Font(color=warning_orange, bold=True, size=12, name="Calibri")
                    else: cell.font = Font(color=danger_red, bold=True, size=12, name="Calibri")
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                if col_idx in [1, 2]: cell.alignment = Alignment(horizontal="center", vertical="top")
                if col_idx in [10, 11, 12]: cell.alignment = Alignment(vertical="top", wrap_text=True)
            max_lines = max(len(synthese_clean) // 80 + 1, len(pf_clean) // 50 + 1, len(pv_clean) // 50 + 1, 2)
            ws.row_dimensions[row_idx].height = min(max(max_lines * 15, 45), 300)
            row_idx += 1
        ws.auto_filter.ref = f"A1:L{row_idx - 1}"
        ws.freeze_panes = "A2"
        ws_stats = wb.create_sheet("Statistiques")
        ws_stats.sheet_view.showGridLines = False
        ws_stats.merge_cells('A1:D1')
        ws_stats['A1'].value = "ANALYSE STATISTIQUE"
        ws_stats['A1'].font = Font(bold=True, size=16, color=primary_blue, name="Calibri")
        ws_stats['A1'].alignment = Alignment(horizontal="center", vertical="center")
        ws_stats.row_dimensions[1].height = 35
        r = 3
        ws_stats[f'A{r}'].value = "REPARTITION PAR STATUT"
        ws_stats[f'A{r}'].font = Font(bold=True, size=13, color=dark_gray, name="Calibri")
        r += 1
        ws_stats[f'A{r}'].value = "Statut"
        ws_stats[f'B{r}'].value = "Nombre"
        ws_stats[f'C{r}'].value = "Pourcentage"
        for col in ['A', 'B', 'C']:
            ws_stats[f'{col}{r}'].font = Font(bold=True, color="FFFFFF", name="Calibri")
            ws_stats[f'{col}{r}'].fill = PatternFill(start_color=primary_blue, end_color=primary_blue, fill_type="solid")
        header_stats_row = r
        r += 1
        stats_rows = [("Retenus", retenus, f"{taux_retenu:.1f}%"), ("En Entretien", entretien, f"{taux_entretien:.1f}%"), ("Rejetes", rejetes, f"{taux_rejet:.1f}%"), ("En Attente", en_attente, f"{taux_attente:.1f}%")]
        data_stats_start = r
        for label, val, pct in stats_rows:
            ws_stats[f'A{r}'].value = label
            ws_stats[f'B{r}'].value = val
            ws_stats[f'C{r}'].value = pct
            ws_stats[f'A{r}'].alignment = Alignment(horizontal="left")
            ws_stats[f'B{r}'].alignment = Alignment(horizontal="center")
            ws_stats[f'C{r}'].alignment = Alignment(horizontal="center")
            r += 1
        data_stats_end = r - 1
        ws_stats[f'A{r}'].value = "TOTAL"
        ws_stats[f'B{r}'].value = total
        ws_stats[f'C{r}'].value = "100%"
        for col in ['A', 'B', 'C']:
            ws_stats[f'{col}{r}'].font = Font(bold=True, color=primary_blue, name="Calibri")
            ws_stats[f'{col}{r}'].fill = PatternFill(start_color=light_gray, end_color=light_gray, fill_type="solid")
        pie = PieChart()
        pie.title = "Repartition des candidatures par statut"
        pie.style = 10
        pie.width = 14
        pie.height = 10
        pie_values = Reference(ws_stats, min_col=2, min_row=header_stats_row, max_row=data_stats_end)
        pie_cats = Reference(ws_stats, min_col=1, min_row=data_stats_start, max_row=data_stats_end)
        pie.add_data(pie_values, titles_from_data=True)
        pie.set_categories(pie_cats)
        pie.dataLabels = DataLabelList()
        pie.dataLabels.showPercent = True
        pie.dataLabels.showVal = False
        pie.dataLabels.showCatName = False
        pie.dataLabels.showSerName = False
        pie.dataLabels.showLegendKey = False
        pie.legend = None
        ws_stats.add_chart(pie, "G3")
        r_poste_title = 22
        ws_stats[f'A{r_poste_title}'].value = "REPARTITION PAR POSTE"
        ws_stats[f'A{r_poste_title}'].font = Font(bold=True, size=13, color=dark_gray, name="Calibri")
        r_poste_title += 1
        ws_stats[f'A{r_poste_title}'].value = "Poste"
        ws_stats[f'B{r_poste_title}'].value = "Nombre"
        ws_stats[f'C{r_poste_title}'].value = "Pourcentage"
        for col in ['A', 'B', 'C']:
            ws_stats[f'{col}{r_poste_title}'].font = Font(bold=True, color="FFFFFF", name="Calibri")
            ws_stats[f'{col}{r_poste_title}'].fill = PatternFill(start_color=primary_blue, end_color=primary_blue, fill_type="solid")
        header_poste_row = r_poste_title
        r_poste_title += 1
        poste_counts = {}
        for c in sorted_candidats:
            poste = c.get('poste', 'Inconnu')
            poste_counts[poste] = poste_counts.get(poste, 0) + 1
        sorted_postes = sorted(poste_counts.items(), key=lambda x: -x[1])
        data_poste_start = r_poste_title
        for poste, count in sorted_postes:
            ws_stats[f'A{r_poste_title}'].value = poste
            ws_stats[f'B{r_poste_title}'].value = count
            ws_stats[f'C{r_poste_title}'].value = f"{(count / total * 100):.1f}%" if total > 0 else "0%"
            ws_stats[f'A{r_poste_title}'].alignment = Alignment(horizontal="left", wrap_text=True)
            ws_stats[f'B{r_poste_title}'].alignment = Alignment(horizontal="center")
            ws_stats[f'C{r_poste_title}'].alignment = Alignment(horizontal="center")
            r_poste_title += 1
        data_poste_end = r_poste_title - 1
        bar_postes = BarChart()
        bar_postes.type = "bar"
        bar_postes.title = "Candidatures par poste"
        bar_postes.style = 10
        bar_postes.width = 18
        bar_postes.height = max(10, len(sorted_postes) * 1.2)
        bar_values = Reference(ws_stats, min_col=2, min_row=header_poste_row, max_row=data_poste_end)
        bar_cats = Reference(ws_stats, min_col=1, min_row=data_poste_start, max_row=data_poste_end)
        bar_postes.add_data(bar_values, titles_from_data=True)
        bar_postes.set_categories(bar_cats)
        bar_postes.shape = 4
        bar_postes.legend = None
        s_postes = bar_postes.series[0]
        s_postes.dLbls = DataLabelList()
        s_postes.dLbls.showVal = True
        s_postes.dLbls.showCatName = False
        s_postes.dLbls.showSerName = False
        s_postes.dLbls.dLblPos = 'outEnd'
        ws_stats.add_chart(bar_postes, "G22")
        r_taux_title = 42
        ws_stats[f'A{r_taux_title}'].value = "TAUX DE REUSSITE"
        ws_stats[f'A{r_taux_title}'].font = Font(bold=True, size=13, color=dark_gray, name="Calibri")
        r_taux_title += 1
        ws_stats[f'A{r_taux_title}'].value = "Indicateur"
        ws_stats[f'B{r_taux_title}'].value = "Taux (%)"
        for col in ['A', 'B']:
            ws_stats[f'{col}{r_taux_title}'].font = Font(bold=True, color="FFFFFF", name="Calibri")
            ws_stats[f'{col}{r_taux_title}'].fill = PatternFill(start_color=primary_blue, end_color=primary_blue, fill_type="solid")
        header_taux_row = r_taux_title
        r_taux_title += 1
        taux_items = [("Taux Retenus", taux_retenu), ("Taux Entretien", taux_entretien), ("Taux Rejet", taux_rejet), ("Taux En Attente", taux_attente)]
        data_taux_start = r_taux_title
        for label, value in taux_items:
            ws_stats[f'A{r_taux_title}'].value = label
            ws_stats[f'B{r_taux_title}'].value = round(value, 1)
            ws_stats[f'A{r_taux_title}'].alignment = Alignment(horizontal="left")
            ws_stats[f'B{r_taux_title}'].alignment = Alignment(horizontal="center")
            ws_stats[f'B{r_taux_title}'].font = Font(bold=True, size=11, name="Calibri")
            r_taux_title += 1
        data_taux_end = r_taux_title - 1
        bar_taux = BarChart()
        bar_taux.type = "col"
        bar_taux.title = "Taux de reussite par categorie"
        bar_taux.style = 10
        bar_taux.width = 16
        bar_taux.height = 10
        bar_taux.y_axis.title = "Pourcentage (%)"
        bar_taux.y_axis.scaling.max = 100
        bar_taux_values = Reference(ws_stats, min_col=2, min_row=header_taux_row, max_row=data_taux_end)
        bar_taux_cats = Reference(ws_stats, min_col=1, min_row=data_taux_start, max_row=data_taux_end)
        bar_taux.add_data(bar_taux_values, titles_from_data=True)
        bar_taux.set_categories(bar_taux_cats)
        bar_taux.legend = None
        s_taux = bar_taux.series[0]
        s_taux.dLbls = DataLabelList()
        s_taux.dLbls.showVal = True
        s_taux.dLbls.showCatName = False
        s_taux.dLbls.showSerName = False
        s_taux.dLbls.showPercent = False
        s_taux.dLbls.dLblPos = 'outEnd'
        ws_stats.add_chart(bar_taux, "G42")
        ws_stats.column_dimensions['A'].width = 42
        ws_stats.column_dimensions['B'].width = 14
        ws_stats.column_dimensions['C'].width = 14
        ws_stats.column_dimensions['D'].width = 3
        ws_stats.column_dimensions['E'].width = 3
        ws_stats.column_dimensions['F'].width = 3
        ws_stats.column_dimensions['G'].width = 5
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Erreur generation Excel: {e}")
        traceback.print_exc()
        return None

def generate_csv_report_enhanced(candidats, poste_filter=""):
    sorted_candidats = sort_candidats(candidats)
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';', quoting=csv.QUOTE_MINIMAL)
    writer.writerow(["Rang", "N° Dossier", "Nom", "Prenom", "Email", "Telephone", "Poste", "Statut", "Score", "Decision", "Synthese", "Motifs"])
    for rank, c in enumerate(sorted_candidats, 1):
        analyse_details = c.get('analyse_details_parsed', {})
        points_forts = analyse_details.get('points_forts', [])
        points_vigilance = analyse_details.get('points_vigilance', [])
        synthese = analyse_details.get('synthese_recruteur', '')
        flags_elim = analyse_details.get('flags_eliminatoires', [])
        statut = c.get('statut', 'en_attente')
        statut_visual = "En attente"
        if statut == "retenu": statut_visual = "Retenu"
        elif statut == "entretien": statut_visual = "Entretien"
        elif statut == "rejete": statut_visual = "Rejete"
        motif_parts = []
        if flags_elim: motif_parts.append(f"ELIMINATOIRE: {', '.join(flags_elim[:2])}")
        if points_vigilance: motif_parts.append(f"VIGILANCE: {', '.join(points_vigilance[:2])}")
        if points_forts: motif_parts.append(f"FORTS: {', '.join(points_forts[:2])}")
        motif = " | ".join(motif_parts) if motif_parts else "Analyse en cours..."
        synthese_courte = (synthese[:150] + "...") if len(synthese) > 150 else synthese
        writer.writerow([rank, c.get('numero_dossier', ''), c.get('nom', ''), c.get('prenom', ''), c.get('email', ''), c.get('telephone', ''), c.get('poste', ''), statut_visual, c.get('score', 0), c.get('decision', ''), synthese_courte, motif])
    return output.getvalue()

def generate_pdf_report_enhanced(candidats, poste_filter=""):
    if not REPORTLAB_AVAILABLE: return None
    try:
        sorted_candidats = sort_candidats(candidats)
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4), rightMargin=1.0*cm, leftMargin=1.0*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle('CustomTitle', parent=styles['Title'], fontSize=20, textColor=colors.HexColor('#3B82F6'), alignment=TA_CENTER, spaceAfter=4, fontName='Helvetica-Bold')
        subtitle_style = ParagraphStyle('CustomSubtitle', parent=styles['Normal'], fontSize=10, textColor=colors.HexColor('#64748B'), alignment=TA_CENTER, spaceAfter=15)
        header_style = ParagraphStyle('CustomHeader', parent=styles['Normal'], fontSize=8, textColor=colors.whitesmoke, alignment=TA_CENTER, backColor=colors.HexColor('#1E293B'), fontName='Helvetica-Bold')
        cell_style = ParagraphStyle('CustomCell', parent=styles['Normal'], fontSize=7, alignment=TA_LEFT, leading=9)
        cell_center = ParagraphStyle('CustomCellCenter', parent=styles['Normal'], fontSize=7, alignment=TA_CENTER, leading=9)
        stats_style = ParagraphStyle('StatsStyle', parent=styles['Normal'], fontSize=10, alignment=TA_CENTER, textColor=colors.HexColor('#1E293B'), fontName='Helvetica-Bold')
        story = []
        story.append(Paragraph("RAPPORT DE CANDIDATURES", title_style))
        story.append(Paragraph(f"Poste: {poste_filter if poste_filter else 'Tous les postes'} | Genere le {datetime.datetime.now().strftime('%d/%m/%Y a %H:%M')}", subtitle_style))
        total = len(sorted_candidats)
        retenus = sum(1 for c in sorted_candidats if c.get('statut') == 'retenu')
        entretien = sum(1 for c in sorted_candidats if c.get('statut') == 'entretien')
        rejetes = sum(1 for c in sorted_candidats if c.get('statut') == 'rejete')
        en_attente = sum(1 for c in sorted_candidats if c.get('statut') == 'en_attente')
        story.append(Paragraph(f"<b>Total:</b> {total}   |   <b>Retenus:</b> {retenus}   |   <b>Entretien:</b> {entretien}   |   <b>En attente:</b> {en_attente}   |   <b>Rejetes:</b> {rejetes}", stats_style))
        story.append(Spacer(1, 0.5*cm))
        if not sorted_candidats:
            story.append(Paragraph("Aucun candidat trouve.", styles['Normal']))
        else:
            data = [[Paragraph("<b>Rang</b>", header_style), Paragraph("<b>N°</b>", header_style), Paragraph("<b>Nom</b>", header_style), Paragraph("<b>Prenom</b>", header_style), Paragraph("<b>Poste</b>", header_style), Paragraph("<b>Statut</b>", header_style), Paragraph("<b>Score</b>", header_style), Paragraph("<b>Synthese / Motifs</b>", header_style)]]
            rank = 1
            for c in sorted_candidats[:200]:
                statut = c.get('statut', 'en_attente')
                try: score = float(c.get('score', 0))
                except: score = 0.0
                analyse_details = c.get('analyse_details_parsed', {})
                synthese = analyse_details.get('synthese_recruteur', '')
                flags_elim = analyse_details.get('flags_eliminatoires', [])
                if statut == 'retenu': statut_text = '<font color="#10B981"><b>Retenu</b></font>'
                elif statut == 'entretien': statut_text = '<font color="#F59E0B"><b>Entretien</b></font>'
                elif statut == 'rejete': statut_text = '<font color="#EF4444"><b>Rejete</b></font>'
                else: statut_text = '<font color="#3B82F6">En attente</font>'
                if score >= 11: score_color = "#10B981"
                elif score >= 7: score_color = "#F59E0B"
                else: score_color = "#EF4444"
                motif_court = synthese[:150] + "..." if len(synthese) > 150 else synthese
                if flags_elim: motif_court = "ELIMINATOIRE: " + flags_elim[0] + " | " + motif_court
                data.append([Paragraph(str(rank), cell_center), Paragraph(str(c.get('numero_dossier', '')), cell_center), Paragraph(str(c.get('nom', ''))[:15], cell_style), Paragraph(str(c.get('prenom', ''))[:15], cell_style), Paragraph(str(c.get('poste', ''))[:20], cell_style), Paragraph(statut_text, cell_center), Paragraph(f'<font color="{score_color}"><b>{score:.1f}</b></font>', cell_center), Paragraph(motif_court, cell_style)])
                rank += 1
            col_widths = [1.2*cm, 1.5*cm, 2.8*cm, 2.8*cm, 4.0*cm, 2.5*cm, 1.5*cm, 7.5*cm]
            table = Table(data, colWidths=col_widths, repeatRows=1)
            table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E293B')), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('ALIGN', (0, 0), (-1, 0), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')), ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#FFFFFF'), colors.HexColor('#F8FAFC')]), ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
            story.append(table)
            story.append(Spacer(1, 0.3*cm))
            story.append(Paragraph(f"<b>Total:</b> {len(sorted_candidats)} candidat(s)", styles['Normal']))
        doc.build(story)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Erreur generation PDF: {e}")
        return None

def generate_word_report_enhanced(candidats, poste_filter=""):
    if not DOCX_AVAILABLE: return None
    try:
        from docx.shared import Pt, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        sorted_candidats = sort_candidats(candidats)
        doc = Document()
        style = doc.styles['Normal']; font = style.font; font.name = 'Segoe UI'; font.size = Pt(10)
        title = doc.add_heading('RAPPORT DE CANDIDATURES', 0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in title.runs: run.font.color.rgb = RGBColor(0x3B, 0x82, 0xF6)
        subtitle = doc.add_paragraph(f"Poste: {poste_filter if poste_filter else 'Tous les postes'} | Genere le {datetime.datetime.now().strftime('%d/%m/%Y a %H:%M')}")
        subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
        subtitle.runs[0].font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
        total = len(sorted_candidats)
        retenus = sum(1 for c in sorted_candidats if c.get('statut') == 'retenu')
        entretien = sum(1 for c in sorted_candidats if c.get('statut') == 'entretien')
        rejetes = sum(1 for c in sorted_candidats if c.get('statut') == 'rejete')
        en_attente = sum(1 for c in sorted_candidats if c.get('statut') == 'en_attente')
        stats_para = doc.add_paragraph(); stats_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = stats_para.add_run(f"Total: {total} | Retenus: {retenus} | Entretien: {entretien} | En attente: {en_attente} | Rejetes: {rejetes}")
        run.bold = True
        doc.add_paragraph()
        table = doc.add_table(rows=1, cols=7); table.style = 'Table Grid'
        hdr_cells = table.rows[0].cells
        for i, header in enumerate(['Rang', 'N°', 'Candidat', 'Poste', 'Statut', 'Score', 'Synthese']):
            hdr_cells[i].text = header
            for paragraph in hdr_cells[i].paragraphs:
                for run in paragraph.runs:
                    run.bold = True; run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            shading = OxmlElement('w:shd'); shading.set(qn('w:fill'), '1E293B')
            hdr_cells[i]._tc.get_or_add_tcPr().append(shading)
        for rank, c in enumerate(sorted_candidats[:100], 1):
            row_cells = table.add_row().cells
            analyse_details = c.get('analyse_details_parsed', {})
            synthese = analyse_details.get('synthese_recruteur', '')[:100]
            row_cells[0].text = str(rank); row_cells[1].text = str(c.get('numero_dossier', ''))
            row_cells[2].text = f"{c.get('nom', '')} {c.get('prenom', '')}"
            row_cells[3].text = str(c.get('poste', ''))[:30]
            statut = c.get('statut', 'en_attente')
            if statut == 'retenu': row_cells[4].text = 'Retenu'
            elif statut == 'entretien': row_cells[4].text = 'Entretien'
            elif statut == 'rejete': row_cells[4].text = 'Rejete'
            else: row_cells[4].text = 'En attente'
            try: row_cells[5].text = f"{float(c.get('score', 0)):.1f}"
            except: row_cells[5].text = '0'
            row_cells[6].text = synthese
        buf = io.BytesIO(); doc.save(buf); buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Erreur generation Word: {e}")
        return None

# =====================================================================
# ROUTES API
# =====================================================================
@app.route('/api/postes', methods=['GET'])
def get_postes():
    return jsonify({"postes": POSTES, "postes_actifs": POSTES_ACTIFS, "postes_clotures": POSTES_CLOTURES}), 200

@app.route('/api/postes/actifs', methods=['GET'])
def get_postes_actifs():
    return jsonify(POSTES_ACTIFS), 200

@app.route('/api/grille/<poste>', methods=['GET'])
def get_grille(poste):
    g = GRILLE.get(poste)
    if not g: return jsonify({'error': 'Poste inconnu', 'postes_disponibles': list(GRILLE.keys())}), 404
    return jsonify(g), 200

@app.route('/api/auth/login', methods=['POST', 'OPTIONS'])
def login():
    if request.method == 'OPTIONS': return '', 204
    data = request.get_json(silent=True)
    if not data: return jsonify({'error': 'JSON manquant'}), 400
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    hashed_password = hash_pwd(password)
    if not supabase:
        return jsonify({'error': 'Service indisponible'}), 503
    try:
        response = supabase.table('recruteurs').select('*').eq('email', email).execute()
        if response.data and len(response.data) > 0:
            recruteur = response.data[0]
            if recruteur.get('password') == hashed_password:
                access_token = create_access_token(identity=str(recruteur['id']))
                return jsonify({'token': access_token, 'nom': recruteur.get('nom', 'Recruteur'), 'email': recruteur.get('email', email)}), 200
    except Exception as e:
        logger.error(f"Erreur login: {e}")
        return jsonify({'error': 'Erreur interne lors de la connexion'}), 500
    return jsonify({'error': 'Identifiants incorrects'}), 401

@app.route('/api/candidats/postuler', methods=['POST'])
def postuler():
    try:
        if request.headers.get('X-API-KEY') != CDOTCHAD_API_KEY: return jsonify({'error': 'Acces refuse. Cle API invalide.'}), 401
        nom = (request.form.get('nom') or '').strip()
        prenom = (request.form.get('prenom') or '').strip()
        email = (request.form.get('email') or '').strip().lower()
        telephone = (request.form.get('telephone') or '').strip()
        poste = (request.form.get('poste') or '').strip()
        if not nom or not prenom or not email or poste not in POSTES: return jsonify({'error': 'Champs obligatoires manquants ou poste invalide'}), 400
        if supabase:
            existing = supabase.table('candidats').select('*').eq('email', email).eq('poste', poste).execute()
            if existing.data and len(existing.data) > 0: return jsonify({'error': f'Vous avez deja soumis une candidature pour le poste "{poste}".'}), 409
            all_candidats = supabase.table('candidats').select('numero_dossier').eq('poste', poste).execute()
            max_num = 0
            for c in all_candidats.data:
                existing_num = c.get('numero_dossier', '')
                if existing_num:
                    try:
                        num_val = int(existing_num)
                        if num_val > max_num: max_num = num_val
                    except ValueError: pass
            numero_dossier = str(max_num + 1)
        def save_file_to_supabase(field, suffix):
            f = request.files.get(field)
            if f and f.filename and allowed_file(f.filename):
                ext = f.filename.rsplit('.', 1)[-1].lower()
                blob_name = f"{uuid.uuid4().hex}_{suffix}.{ext}"
                result = upload_file_to_supabase(f, blob_name, f.content_type)
                return result if result else ''
            return ''
        cv_filename = save_file_to_supabase('cv', 'cv')
        if request.files.get('cv') and not cv_filename: return jsonify({'error': "Echec de l'envoi du CV, merci de reessayer."}), 500
        lettre_filename = save_file_to_supabase('lettre', 'lettre')
        if request.files.get('lettre') and not lettre_filename: return jsonify({'error': "Echec de l'envoi de la lettre de motivation, merci de reessayer."}), 500
        att_filenames = []
        for f in request.files.getlist('attestation'):
            if f and f.filename and allowed_file(f.filename):
                ext = f.filename.rsplit('.', 1)[-1].lower()
                blob_name = f"{uuid.uuid4().hex}_attestation.{ext}"
                result = upload_file_to_supabase(f, blob_name, f.content_type)
                if result: att_filenames.append(blob_name)
        token = uuid.uuid4().hex
        supabase.table('candidats').insert({"token": token, "nom": nom, "prenom": prenom, "email": email, "telephone": telephone, "poste": poste, "numero_dossier": numero_dossier, "cv_filename": cv_filename, "lettre_filename": lettre_filename, "attestation_filenames": json.dumps(att_filenames, ensure_ascii=False), "statut": "en_attente", "note": "", "score": "0", "checklist": "", "flags_eliminatoires": "", "score_breakdown": "", "analyse_status": "pending", "date_candidature": datetime.datetime.now().isoformat()}).execute()
        if is_poste_actif(poste):
            threading.Thread(target=run_analysis_for_candidat, args=(token, cv_filename, lettre_filename, att_filenames, poste, False), daemon=True).start()
            analyse_msg = f'Analyse automatique en cours avec {len(ACTIVE_MODELS)} modele(s)'
        else:
            analyse_msg = 'Poste cloture : candidature enregistree sans analyse'
            supabase.table('candidats').update({"analyse_status": "closed_post_no_analysis", "analyse_auto_date": datetime.datetime.now().isoformat()}).eq('token', token).execute()
        nom_complet = f"{prenom} {nom}".strip()
        sujet_confirmation = f"Confirmation de candidature : {poste}"
        corps_confirmation = f"""Bonjour {nom_complet},
Nous accusons reception de votre candidature pour le poste de {poste}.
Votre dossier sera analyse par notre systeme d'analyse automatique dans les plus brefs delais.
Vous recevrez une notification lorsque l'analyse sera terminee.
Sans reponse de notre part sous deux (2) semaines, veuillez considerer que votre candidature n'a pas ete retenue.
Pour toute information : contact@cdotchad.com.
Cordialement,
L'equipe RecrutBank"""
        threading.Thread(target=send_email, args=(email, sujet_confirmation, corps_confirmation), daemon=True).start()
        return jsonify({'message': 'Candidature soumise avec succes', 'token': token, 'numero_dossier': numero_dossier, 'analyse': analyse_msg, 'poste_statut': 'actif' if is_poste_actif(poste) else 'cloture', 'moteur': f"{len(ACTIVE_MODELS)} modeles"}), 201
    except Exception as e:
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/candidats/statut/<token>', methods=['GET'])
def get_statut(token):
    if supabase:
        response = supabase.table('candidats').select('*').eq('token', token).execute()
        if response.data and len(response.data) > 0:
            data = response.data[0]
            hidden = {'cv_filename', 'lettre_filename', 'attestation_filenames', 'checklist', 'flags_eliminatoires', 'analyse_details', 'score_breakdown'}
            return jsonify({k: v for k, v in data.items() if k not in hidden}), 200
    return jsonify({'error': 'Candidature introuvable'}), 404

@app.route('/api/recruteur/stats', methods=['GET'])
@jwt_required()
def get_stats():
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    response = supabase.table('candidats').select('*').execute()
    keys = response.data if response.data else []
    stats = {"total": len(keys), "en_attente": 0, "retenu": 0, "rejete": 0, "entretien": 0, "by_poste": []}
    counts = {}
    for c in keys:
        statut = c.get('statut', 'en_attente')
        if statut in stats: stats[statut] += 1
        else: stats['en_attente'] += 1
        p = c.get('poste', 'Inconnu')
        counts[p] = counts.get(p, 0) + 1
    stats['by_poste'] = [{'poste': p, 'n': n} for p, n in sorted(counts.items(), key=lambda x: -x[1])]
    return jsonify(stats), 200

@app.route('/api/recruteur/postes/stats', methods=['GET'])
@jwt_required()
def get_postes_stats():
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    response = supabase.table('candidats').select('*').execute()
    keys = response.data if response.data else []
    actifs_count = 0; clotures_count = 0; par_poste_actif = {}; par_poste_cloture = {}
    for c in keys:
        poste = c.get('poste', '')
        if poste in POSTES_ACTIFS:
            actifs_count += 1; par_poste_actif[poste] = par_poste_actif.get(poste, 0) + 1
        else:
            clotures_count += 1; par_poste_cloture[poste] = par_poste_cloture.get(poste, 0) + 1
    return jsonify({'total': len(keys), 'postes_actifs': {'count': actifs_count, 'liste': POSTES_ACTIFS, 'par_poste': par_poste_actif, 'eligible_reanalyse': True}, 'postes_clotures': {'count': clotures_count, 'liste': POSTES_CLOTURES, 'par_poste': par_poste_cloture, 'eligible_reanalyse': False}}), 200

@app.route('/api/recruteur/candidats', methods=['GET'])
@jwt_required()
def list_candidats():
    poste_filter = request.args.get('poste', '')
    statut_filter = request.args.get('statut', '')
    search = request.args.get('search', '').lower()
    min_score = request.args.get('min_score', type=int)
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    response = supabase.table('candidats').select('*').execute()
    all_candidats = response.data if response.data else []
    result = []
    for c in all_candidats:
        c['id'] = c.get('token', '')
        if poste_filter and c.get('poste') != poste_filter: continue
        if statut_filter and c.get('statut', 'en_attente') != statut_filter: continue
        if min_score is not None:
            try:
                if int(float(c.get('score', 0))) < min_score: continue
            except (ValueError, TypeError): continue
        if search:
            hay = (f"{c.get('nom','')} {c.get('prenom','')} {c.get('email','')} {c.get('poste','')} {c.get('numero_dossier','')}").lower()
            if search not in hay: continue
        for field in ['score_breakdown', 'flags_eliminatoires', 'analyse_details', 'checklist']:
            if c.get(field):
                try: c[f'{field}_parsed'] = json.loads(c[field])
                except Exception: pass
        result.append(c)
    return jsonify(sort_candidats(result)), 200

@app.route('/api/recruteur/candidats/<token>', methods=['GET'])
@jwt_required()
def get_candidat_detail(token):
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    response = supabase.table('candidats').select('*').eq('token', token).execute()
    if not response.data or len(response.data) == 0: return jsonify({'error': 'Candidat introuvable'}), 404
    data = response.data[0]; data['id'] = token
    if data.get('attestation_filenames'):
        try: data['attestation_filenames_parsed'] = json.loads(data['attestation_filenames'])
        except Exception: data['attestation_filenames_parsed'] = []
    for field in ['checklist', 'flags_eliminatoires', 'analyse_details', 'score_breakdown']:
        if data.get(field):
            try: data[f'{field}_parsed'] = json.loads(data[field])
            except Exception: pass
    return jsonify(data), 200

@app.route('/api/recruteur/candidats/<token>/statut', methods=['PUT'])
@jwt_required()
def update_candidat(token):
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    response = supabase.table('candidats').select('*').eq('token', token).execute()
    if not response.data or len(response.data) == 0: return jsonify({'error': 'Candidat introuvable'}), 404
    data = request.get_json(silent=True) or {}
    statut = data.get('statut', 'en_attente'); note = data.get('note', '')
    if statut not in ('en_attente', 'retenu', 'rejete', 'entretien'): return jsonify({'error': 'Statut invalide'}), 400
    update_data = {"statut": statut, "note": note, "decision_date": datetime.datetime.now().isoformat(), "decided_by": get_jwt_identity()}
    if statut == "rejete": update_data["decision"] = "Rejet - Decision du recruteur"
    elif statut == "retenu": update_data["decision"] = "Retenu - Decision du recruteur"
    elif statut == "entretien": update_data["decision"] = "Entretien - Decision du recruteur"
    supabase.table('candidats').update(update_data).eq('token', token).execute()
    return jsonify({'message': 'Mis a jour avec succes', 'statut': statut}), 200

@app.route('/api/recruteur/candidats/<token>/analyze', methods=['POST'])
@jwt_required()
def trigger_analyze(token):
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    response = supabase.table('candidats').select('*').eq('token', token).execute()
    if not response.data or len(response.data) == 0: return jsonify({'error': 'Candidat introuvable'}), 404
    data = response.data[0]
    cv_fn = data.get('cv_filename'); lm_fn = data.get('lettre_filename')
    att_raw = data.get('attestation_filenames', '[]'); poste = data.get('poste')
    if not cv_fn: return jsonify({'error': 'CV manquant pour analyse'}), 400
    force = request.args.get('force', '0') == '1'
    if not force and not is_poste_actif(poste):
        return jsonify({'error': f'Le poste "{poste}" est cloture. Utilisez ?force=1 pour forcer l\'analyse.', 'poste': poste, 'statut': 'cloture'}), 403
    supabase.table('candidats').update({"analyse_status": "pending", "analyse_manual_trigger": datetime.datetime.now().isoformat()}).eq('token', token).execute()
    threading.Thread(target=run_analysis_for_candidat, args=(token, cv_fn, lm_fn, att_raw, poste, force), daemon=True).start()
    return jsonify({'message': f'Analyse relancee avec {len(ACTIVE_MODELS)} modele(s)', 'token': token, 'moteur': f"{len(ACTIVE_MODELS)} modeles"}), 202

@app.route('/api/recruteur/reanalyze-status', methods=['GET'])
@jwt_required()
def get_reanalyze_status():
    try:
        if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
        response = supabase.table('candidats').select('token, poste, analyse_status, analyse_auto_date').execute()
        keys = response.data if response.data else []
        active_candidates = [d for d in keys if d.get('poste') in POSTES_ACTIFS]
        total = len(active_candidates)
        status_counts = {'pending': 0, 'reanalyzing': 0, 'analyzing': 0, 'completed': 0, 'error': 0, 'skipped_closed_post': 0, 'closed_post_no_analysis': 0, 'reanalyzing_auto': 0}
        in_progress = False
        for data in active_candidates:
            status = data.get('analyse_status', 'pending')
            if status in status_counts: status_counts[status] += 1
            if status in ('reanalyzing', 'analyzing', 'pending'): in_progress = True
        processed = status_counts.get('completed', 0) + status_counts.get('error', 0)
        return jsonify({'total': total, 'processed': processed, 'in_progress': in_progress, 'status_counts': status_counts, 'postes_concernes': POSTES_ACTIFS, 'timestamp': datetime.datetime.now().isoformat()}), 200
    except Exception as e:
        logger.error(f"Erreur reanalyze-status: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/reanalyze-one/<token>', methods=['POST'])
@jwt_required()
def reanalyze_one_candidate(token):
    try:
        if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
        response = supabase.table('candidats').select('*').eq('token', token).execute()
        if not response.data or len(response.data) == 0: return jsonify({'error': 'Candidat introuvable'}), 404
        data = response.data[0]; poste = data.get('poste')
        if not is_poste_actif(poste):
            return jsonify({'error': f'Le poste "{poste}" est cloture. Reanalyse desactivee.', 'poste': poste, 'statut': 'cloture'}), 403
        cv_fn = data.get('cv_filename')
        if not cv_fn: return jsonify({'error': 'CV manquant pour analyse'}), 400
        lm_fn = data.get('lettre_filename'); att_raw = data.get('attestation_filenames', '[]')
        supabase.table('candidats').update({"analyse_status": "reanalyzing", "reanalyze_trigger": datetime.datetime.now().isoformat(), "reanalyze_reason": "Reanalyse manuelle (un seul candidat)"}).eq('token', token).execute()
        threading.Thread(target=run_analysis_for_candidat, args=(token, cv_fn, lm_fn, att_raw, poste, True), daemon=True).start()
        return jsonify({'message': 'Reanalyse lancee (multi-modeles)', 'token': token, 'poste': poste}), 202
    except Exception as e:
        logger.error(f"Erreur reanalyze-one: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/reanalyze-all', methods=['POST'])
@jwt_required()
def reanalyze_all_candidates():
    try:
        if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
        response = supabase.table('candidats').select('*').execute()
        keys = response.data if response.data else []
        if not keys: return jsonify({'message': 'Aucune candidature a reanalyser'}), 200
        candidates_to_reanalyze = [data for data in keys if data.get('poste') in POSTES_ACTIFS and data.get('cv_filename')]
        candidates_skipped = len(keys) - len(candidates_to_reanalyze)
        if not candidates_to_reanalyze: return jsonify({'message': 'Aucun candidat sur poste actif avec CV a reanalyser', 'skipped_closed_posts': candidates_skipped}), 200
        now_iso = datetime.datetime.now().isoformat()
        for c in candidates_to_reanalyze:
            try: supabase.table('candidats').update({"analyse_status": "reanalyzing", "reanalyze_trigger": now_iso, "reanalyze_reason": "Reanalyse parallellisee (postes actifs)"}).eq('token', c.get('token')).execute()
            except Exception: pass
        def analyze_one(data):
            try:
                token = data.get('token'); cv_fn = data.get('cv_filename'); lm_fn = data.get('lettre_filename')
                att_raw = data.get('attestation_filenames', '[]'); poste = data.get('poste')
                if not cv_fn: return (token, False, "CV manquant")
                run_analysis_for_candidat(token, cv_fn, lm_fn, att_raw, poste, False)
                return (token, True, "OK")
            except Exception as e: return (data.get('token'), False, str(e))
        MAX_WORKERS = min(8, len(candidates_to_reanalyze))
        logger.info(f"Reanalyse parallele : {len(candidates_to_reanalyze)} candidats, {MAX_WORKERS} workers")
        start_time = time.time(); reanalyzed_count = 0; errors = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = {executor.submit(analyze_one, c): c for c in candidates_to_reanalyze}
            for future in as_completed(futures):
                try:
                    token, success, msg = future.result(timeout=300)
                    if success: reanalyzed_count += 1
                    else: errors.append(f"Token {token}: {msg}")
                except Exception as e: errors.append(f"Timeout ou erreur: {str(e)}")
        elapsed = time.time() - start_time; gc.collect()
        return jsonify({'message': f'Reanalyse terminee en {elapsed:.1f}s', 'reanalyzed_count': reanalyzed_count, 'total_candidates': len(candidates_to_reanalyze), 'skipped_closed_posts': candidates_skipped, 'workers_used': MAX_WORKERS, 'elapsed_seconds': round(elapsed, 1), 'errors': errors[:10]}), 202
    except Exception as e:
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/reanalyze-poste/<poste>', methods=['POST'])
@jwt_required()
def reanalyze_by_poste(poste):
    if poste not in POSTES: return jsonify({'error': f'Poste inconnu: {poste}'}), 400
    if not is_poste_actif(poste):
        return jsonify({'error': f'Le poste "{poste}" est cloture. Reanalyse desactivee.', 'poste': poste, 'statut': 'cloture', 'postes_actifs': POSTES_ACTIFS}), 403
    try:
        if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
        response = supabase.table('candidats').select('*').eq('poste', poste).execute()
        keys = response.data if response.data else []
        if not keys: return jsonify({'message': f'Aucune candidature pour le poste "{poste}"'}), 200
        candidates_with_cv = [k for k in keys if k.get('cv_filename')]
        if not candidates_with_cv: return jsonify({'message': f'Aucun CV trouve pour le poste "{poste}"'}), 200
        now_iso = datetime.datetime.now().isoformat()
        for data in candidates_with_cv:
            try: supabase.table('candidats').update({"analyse_status": "reanalyzing", "reanalyze_trigger": now_iso, "reanalyze_reason": f"Reanalyse manuelle parallele : {poste}"}).eq('token', data.get('token')).execute()
            except Exception: pass
        def analyze_one(data):
            try:
                token = data.get('token'); cv_fn = data.get('cv_filename'); lm_fn = data.get('lettre_filename')
                att_raw = data.get('attestation_filenames', '[]')
                if not cv_fn: return (token, False, "CV manquant")
                run_analysis_for_candidat(token, cv_fn, lm_fn, att_raw, poste, True)
                return (token, True, "OK")
            except Exception as e: return (data.get('token'), False, str(e))
        MAX_WORKERS = min(8, len(candidates_with_cv))
        start_time = time.time(); reanalyzed_count = 0; errors = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = [executor.submit(analyze_one, c) for c in candidates_with_cv]
            for future in as_completed(futures):
                try:
                    token, success, msg = future.result(timeout=300)
                    if success: reanalyzed_count += 1
                    else: errors.append(f"Token {token}: {msg}")
                except Exception as e: errors.append(f"Erreur: {str(e)}")
        elapsed = time.time() - start_time; gc.collect()
        return jsonify({'message': f'Reanalyse terminee pour le poste "{poste}"', 'poste': poste, 'statut': 'actif', 'reanalyzed_count': reanalyzed_count, 'total_candidates': len(candidates_with_cv), 'workers_used': MAX_WORKERS, 'elapsed_seconds': round(elapsed, 1), 'errors': errors[:10]}), 202
    except Exception as e:
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/cleanup-closed', methods=['POST'])
@jwt_required()
def cleanup_closed_statuses():
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    response = supabase.table('candidats').select('token, poste, analyse_status').execute()
    fixed = 0
    for row in (response.data or []):
        if row.get('poste') in POSTES_CLOTURES and row.get('analyse_status') in ('reanalyzing', 'analyzing', 'pending'):
            supabase.table('candidats').update({"analyse_status": "completed"}).eq('token', row['token']).execute()
            fixed += 1
    return jsonify({'message': f'{fixed} dossier(s) de postes clotures stabilises (scores conserves)', 'fixed': fixed, 'postes_concernes': POSTES_CLOTURES}), 200

@app.route('/api/recruteur/uploads/<path:filename>', methods=['GET'])
@jwt_required()
def download_upload(filename):
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    try:
        file_bytes = download_file_from_supabase_robust(filename)
        if not file_bytes: return jsonify({'error': 'Fichier introuvable'}), 404
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
        mimetype = 'application/octet-stream'
        if ext == 'pdf': mimetype = 'application/pdf'
        elif ext == 'docx': mimetype = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        elif ext == 'doc': mimetype = 'application/msword'
        elif ext == 'txt': mimetype = 'text/plain'
        return send_file(io.BytesIO(file_bytes), mimetype=mimetype, as_attachment=False, download_name=filename)
    except Exception as e:
        logger.error(f"Erreur telechargement upload {filename}: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/export/<fmt>', methods=['GET'])
@jwt_required()
def export_candidates(fmt):
    try:
        poste_filter = request.args.get('poste', '')
        statut_filter = request.args.get('statut', '')
        date_start = request.args.get('date_start', '')
        date_end = request.args.get('date_end', '')
        min_score = request.args.get('min_score', type=int)
        if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
        response = supabase.table('candidats').select('*').execute()
        all_candidats = response.data if response.data else []
        result = []
        for c in all_candidats:
            c['id'] = c.get('token', '')
            if poste_filter and c.get('poste') != poste_filter: continue
            if statut_filter and c.get('statut', 'en_attente') != statut_filter: continue
            if min_score is not None:
                try:
                    if int(float(c.get('score', 0))) < min_score: continue
                except (ValueError, TypeError): continue
            if date_start or date_end:
                dc = c.get('date_candidature', '')
                if dc:
                    try:
                        dc_date = dc[:10]
                        if date_start and dc_date < date_start: continue
                        if date_end and dc_date > date_end: continue
                    except Exception: pass
            for field in ['score_breakdown', 'flags_eliminatoires', 'analyse_details', 'checklist']:
                if c.get(field):
                    try: c[f'{field}_parsed'] = json.loads(c[field])
                    except Exception: pass
            result.append(c)
        result = sort_candidats(result)
        poste_label = poste_filter if poste_filter else "Tous les postes"
        ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        if fmt == 'excel':
            buf = generate_excel_report_enhanced(result, poste_label)
            if not buf: return jsonify({'error': 'Erreur generation Excel'}), 500
            return send_file(buf, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', as_attachment=True, download_name=f"candidatures_{ts}.xlsx")
        elif fmt == 'pdf':
            buf = generate_pdf_report_enhanced(result, poste_label)
            if not buf: return jsonify({'error': 'Erreur generation PDF'}), 500
            return send_file(buf, mimetype='application/pdf', as_attachment=True, download_name=f"candidatures_{ts}.pdf")
        elif fmt == 'word':
            buf = generate_word_report_enhanced(result, poste_label)
            if not buf: return jsonify({'error': 'Erreur generation Word'}), 500
            return send_file(buf, mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document', as_attachment=True, download_name=f"candidatures_{ts}.docx")
        elif fmt == 'csv':
            csv_str = generate_csv_report_enhanced(result, poste_label)
            if not csv_str: return jsonify({'error': 'Erreur generation CSV'}), 500
            return send_file(io.BytesIO(csv_str.encode('utf-8-sig')), mimetype='text/csv; charset=utf-8', as_attachment=True, download_name=f"candidatures_{ts}.csv")
        else:
            return jsonify({'error': f'Format inconnu: {fmt}. Utilisez excel, pdf, word ou csv.'}), 400
    except Exception as e:
        traceback.print_exc()
        logger.error(f"Erreur export: {e}")
        return jsonify({'error': str(e)}), 500

# =====================================================================
# ZIP : bucket dedie + multipart <=40Mo + memoire-safe + watchdog
# =====================================================================
ZIP_GC_EVERY = 5
ZIP_STALE_SECONDS = 180
ZIP_DEAD_SECONDS = 600
ZIP_WATCHDOG_EVERY = 60

def _zip_heartbeat(job_id, progress=None, status=None, extra=None):
    if not supabase: return
    payload = {'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    if progress is not None: payload['progress'] = progress
    if status is not None: payload['status'] = status
    if extra: payload.update(extra)
    try:
        supabase.table('zip_jobs').update(payload).eq('job_id', job_id).execute()
    except Exception as e:
        logger.warning(f"ZIP heartbeat {job_id} echoue (non bloquant): {e}")

def _storage_upload_retry(bucket, name, payload, attempts=3):
    last = None
    for a in range(attempts):
        try:
            if hasattr(payload, 'seek'): payload.seek(0)
            try:
                resp = supabase.storage.from_(bucket).upload(name, payload, {"content-type": "application/zip", "upsert": "true"})
            except TypeError:
                if hasattr(payload, 'seek'): payload.seek(0)
                resp = supabase.storage.from_(bucket).upload(name, payload, {"content-type": "application/zip", "upsert": True})
            if isinstance(resp, dict) and resp.get('error'): raise RuntimeError(resp['error'])
            return True
        except Exception as e:
            last = e
            logger.warning(f"ZIP upload {name} tentative {a+1}/{attempts} echouee: {e}")
            time.sleep(2 * (a + 1))
    raise RuntimeError(f"Echec upload {name} apres {attempts} tentatives: {last}")

def _build_zip_job_robust(job_id, candidats, poste_filter):
    tmp_path = None
    total = len(candidats)
    logger.info(f"ZIP {job_id}: demarrage ({total} candidats, poste='{poste_filter or 'tous'}')")
    try:
        _zip_heartbeat(job_id, status='running')
        zip_bucket = SUPABASE_ZIP_BUCKET
        try:
            supabase.storage.from_(zip_bucket).list('', {"limit": 1})
        except Exception:
            _ensure_zip_bucket()
            supabase.storage.from_(zip_bucket).list('', {"limit": 1})
        tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.zip')
        tmp_path = tmp_file.name; tmp_file.close()
        files_added = 0; files_missing = 0
        with zipfile.ZipFile(tmp_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for idx, c in enumerate(candidats):
                cand_name = f"{c.get('nom','Inconnu')}_{c.get('prenom','')}".strip().replace(' ','_').replace('/','_').replace('\\','_')
                dossier = str(c.get('numero_dossier','SansNumero')).replace('/','_').replace('\\','_')
                folder = f"{dossier}_{cand_name}"
                pieces = [('CV', c.get('cv_filename')), ('Lettre', c.get('lettre_filename'))]
                atts = c.get('attestation_filenames_parsed', [])
                if isinstance(atts, str):
                    try: atts = json.loads(atts)
                    except Exception: atts = []
                for att in (atts or []): pieces.append(('Certificat', att))
                for label, blob in pieces:
                    if not blob: continue
                    data = None
                    try:
                        data = download_file_from_supabase_robust(blob)
                        if data: zf.writestr(f"{folder}/{label}_{blob}", data); files_added += 1
                        else: files_missing += 1
                    except Exception as e:
                        files_missing += 1; logger.warning(f"ZIP {job_id}: {label} manquant {folder}: {e}")
                    finally:
                        if data is not None: del data
                        gc.collect()
                _zip_heartbeat(job_id, progress=idx+1)
                if (idx+1) % ZIP_GC_EVERY == 0: gc.collect()
                logger.info(f"ZIP {job_id}: candidat {idx+1}/{total} traite ({folder})")
        zip_size = os.path.getsize(tmp_path)
        logger.info(f"ZIP {job_id}: archive construite : {files_added} fichier(s), {files_missing} manquant(s), {zip_size/(1024*1024):.2f} Mo")
        if zip_size <= ZIP_CHUNK_BYTES:
            with open(tmp_path, 'rb') as f:
                _storage_upload_retry(zip_bucket, f"{job_id}.zip", f)
            storage_path = f"{job_id}.zip"
            logger.info(f"ZIP {job_id}: upload simple reussi ({zip_bucket}/{storage_path})")
        else:
            parts = []
            with open(tmp_path, 'rb') as f:
                i = 0
                while True:
                    block = f.read(ZIP_CHUNK_BYTES)
                    if not block: break
                    name = f"{job_id}.zip.part{i}"
                    _storage_upload_retry(zip_bucket, name, block)
                    parts.append(name)
                    logger.info(f"ZIP {job_id}: partie {i} uploadée ({len(block)/(1024*1024):.1f} Mo)")
                    i += 1
                    del block; gc.collect()
            storage_path = json.dumps(parts)
            logger.info(f"ZIP {job_id}: upload multipart reussi ({len(parts)} parties)")
        supabase.table('zip_jobs').update({'status':'done','storage_path':storage_path,'progress':total,'error_message':None,'updated_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}).eq('job_id',job_id).execute()
        logger.info(f"ZIP {job_id}: TERMINE et pret au telechargement")
    except Exception as e:
        logger.error(f"Erreur generation ZIP job {job_id}: {e}")
        traceback.print_exc()
        try:
            supabase.table('zip_jobs').update({'status':'error','error_message':str(e)[:500],'updated_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}).eq('job_id',job_id).execute()
        except Exception: pass
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try: os.remove(tmp_path)
            except Exception: pass
        gc.collect()

def resume_orphaned_zip_jobs():
    if not supabase: return
    try:
        now = datetime.datetime.now(datetime.timezone.utc)
        stale_iso = (now - datetime.timedelta(seconds=ZIP_STALE_SECONDS)).isoformat()
        dead_iso = (now - datetime.timedelta(seconds=ZIP_DEAD_SECONDS)).isoformat()
        dead = supabase.table('zip_jobs').select('job_id').in_('status', ['running', 'pending']).lt('updated_at', dead_iso).execute()
        for s in (dead.data or []):
            supabase.table('zip_jobs').update({'status': 'error', 'error_message': 'Generation interrompue (redemarrage serveur). Relancez le telechargement.', 'updated_at': now.isoformat()}).eq('job_id', s['job_id']).execute()
            logger.warning(f"ZIP {s['job_id']} marque en erreur (>{ZIP_DEAD_SECONDS}s sans heartbeat)")
        orphans = supabase.table('zip_jobs').select('*').in_('status', ['running', 'pending']).lt('updated_at', stale_iso).execute()
        if not orphans.data:
            return
        logger.info(f"Watchdog ZIP : {len(orphans.data)} job(s) a reprendre")
        for job in orphans.data:
            job_id = job.get('job_id')
            tokens_json = job.get('candidate_tokens')
            if not tokens_json:
                supabase.table('zip_jobs').update({'status': 'error', 'error_message': 'Job interrompu sans snapshot. Relancez le telechargement.', 'updated_at': now.isoformat()}).eq('job_id', job_id).execute()
                continue
            try: tokens = json.loads(tokens_json)
            except Exception: continue
            resp = supabase.table('candidats').select('*').in_('token', tokens).execute()
            candidats = resp.data or []
            for c in candidats:
                if c.get('attestation_filenames'):
                    try: c['attestation_filenames_parsed'] = json.loads(c['attestation_filenames'])
                    except Exception: c['attestation_filenames_parsed'] = []
            supabase.table('zip_jobs').update({'status': 'running', 'progress': 0, 'updated_at': now.isoformat()}).eq('job_id', job_id).execute()
            logger.info(f"ZIP {job_id} relance avec {len(candidats)} candidats (snapshot)")
            threading.Thread(target=_build_zip_job_robust, args=(job_id, candidats, ''), daemon=True).start()
    except Exception as e:
        logger.error(f"Erreur resume_orphaned_zip_jobs: {e}")

def _zip_watchdog_loop():
    while True:
        time.sleep(ZIP_WATCHDOG_EVERY)
        try: resume_orphaned_zip_jobs()
        except Exception as e: logger.debug(f"ZIP watchdog: {e}")

threading.Thread(target=_zip_watchdog_loop, daemon=True).start()

@app.route('/api/recruteur/dossiers/zip/start', methods=['GET'])
@jwt_required()
def start_zip_dossiers():
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    try:
        poste_filter = request.args.get('poste', '')
        date_start = request.args.get('date_start', '')
        date_end = request.args.get('date_end', '')
        response = supabase.table('candidats').select('*').execute()
        all_candidats = response.data if response.data else []
        result = []
        for c in all_candidats:
            if poste_filter and c.get('poste') != poste_filter: continue
            if date_start or date_end:
                dc = c.get('date_candidature', '')
                if dc:
                    try:
                        dc_date = dc[:10]
                        if date_start and dc_date < date_start: continue
                        if date_end and dc_date > date_end: continue
                    except Exception: pass
            if c.get('attestation_filenames'):
                try: c['attestation_filenames_parsed'] = json.loads(c['attestation_filenames'])
                except Exception: c['attestation_filenames_parsed'] = []
            result.append(c)
        if not result: return jsonify({'error': 'Aucun candidat trouve avec les filtres actuels'}), 404
        job_id = uuid.uuid4().hex
        candidate_tokens = [c.get('token') for c in result]
        supabase.table('zip_jobs').insert({'job_id': job_id, 'status': 'running', 'progress': 0, 'total': len(result), 'candidate_tokens': json.dumps(candidate_tokens), 'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}).execute()
        logger.info(f"ZIP {job_id}: job cree ({len(result)} candidats, poste='{poste_filter or 'tous'}')")
        threading.Thread(target=_build_zip_job_robust, args=(job_id, result, poste_filter), daemon=True).start()
        return jsonify({'job_id': job_id, 'total': len(result)}), 200
    except Exception as e:
        logger.error(f"Erreur start ZIP: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/dossiers/zip/status/<job_id>', methods=['GET'])
@jwt_required()
def get_zip_status(job_id):
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    try:
        response = supabase.table('zip_jobs').select('*').eq('job_id', job_id).execute()
        if not response.data: return jsonify({'error': 'Job introuvable ou expire'}), 404
        job = response.data[0]
        return jsonify({'status': job.get('status', 'pending'), 'progress': job.get('progress', 0), 'total': job.get('total', 0), 'error': job.get('error_message'), 'updated_at': job.get('updated_at')}), 200
    except Exception as e:
        logger.error(f"Erreur get_zip_status: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/dossiers/zip/download/<job_id>', methods=['GET'])
@jwt_required()
def download_zip_dossiers(job_id):
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    try:
        response = supabase.table('zip_jobs').select('*').eq('job_id', job_id).execute()
        if not response.data: return jsonify({'error': 'Job introuvable ou expire'}), 404
        job = response.data[0]
        if job.get('status') != 'done':
            return jsonify({'error': f"Le ZIP n'est pas pret (statut: {job.get('status')})"}), 400
        storage_path = job.get('storage_path')
        if not storage_path: return jsonify({'error': 'Chemin de stockage introuvable'}), 404
        parts = None
        try:
            parsed = json.loads(storage_path)
            if isinstance(parsed, list) and parsed: parts = parsed
        except Exception: parts = None
        poste_filter = request.args.get('poste', '')
        base = "Dossiers_Candidats"
        if poste_filter: base += "_" + re.sub(r"[^A-Za-z0-9_-]+", "_", poste_filter)
        download_name = base + ".zip"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.zip'); tmp_path = tmp.name; tmp.close()
        try:
            with open(tmp_path, 'wb') as out:
                if parts:
                    for p in parts:
                        data = supabase.storage.from_(SUPABASE_ZIP_BUCKET).download(p)
                        out.write(data); del data; gc.collect()
                else:
                    data = supabase.storage.from_(SUPABASE_ZIP_BUCKET).download(storage_path)
                    out.write(data); del data; gc.collect()
        except Exception as e_dl:
            try: os.remove(tmp_path)
            except Exception: pass
            if parts:
                return jsonify({'error': f'Impossible de recuperer les parties du ZIP: {e_dl}'}), 500
            try:
                s = supabase.storage.from_(SUPABASE_ZIP_BUCKET).create_signed_url(storage_path, 300)
                url = (s.get('signedURL') or s.get('signedUrl') or s.get('Signed URL') or s.get('url') or (s.get('data') or {}).get('signedURL')) if isinstance(s, dict) else None
                if url:
                    resp = make_response(redirect(url, code=302)); resp.headers['Cache-Control']='no-store'; return resp
            except Exception: pass
            return jsonify({'error': 'Impossible de recuperer le ZIP depuis le stockage'}), 500
        resp = send_file(tmp_path, mimetype='application/zip', as_attachment=True, download_name=download_name, conditional=True)
        @resp.call_on_close
        def _cleanup(p=tmp_path):
            try: os.remove(p)
            except Exception: pass
        logger.info(f"ZIP {job_id}: servi au navigateur ({download_name}, {'multipart' if parts else 'simple'})")
        return resp
    except Exception as e:
        logger.error(f"Erreur download_zip_dossiers: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/dossiers/zip/debug/<job_id>', methods=['GET'])
@jwt_required()
def debug_zip_job(job_id):
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    try:
        r = supabase.table('zip_jobs').select('*').eq('job_id', job_id).execute()
        job = r.data[0] if r.data else None
        storage_info = None
        if job and job.get('storage_path'):
            sp = job['storage_path']
            try:
                parsed = json.loads(sp)
                if isinstance(parsed, list): sp = parsed[0] if parsed else None
            except Exception: pass
            if sp:
                try: storage_info = supabase.storage.from_(SUPABASE_ZIP_BUCKET).info(sp)
                except Exception as e: storage_info = {'error': str(e)}
        try:
            files = supabase.storage.from_(SUPABASE_ZIP_BUCKET).list('', {"limit": 50})
            storage_list = [{'name': (x.get('name') if isinstance(x, dict) else getattr(x, 'name', None))} for x in (files or [])]
        except Exception as e:
            storage_list = {'error': str(e)}
        return jsonify({'job': job, 'storage_info': storage_info, 'zip_listing': storage_list, 'bucket': SUPABASE_ZIP_BUCKET, 'server_time': datetime.datetime.now(datetime.timezone.utc).isoformat()}), 200
    except Exception as e:
        logger.error(f"Erreur debug_zip_job: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/recruteur/dossiers/zip/jobs', methods=['GET'])
@jwt_required()
def list_zip_jobs():
    if not supabase: return jsonify({'error': 'Supabase non configure'}), 500
    try:
        r = supabase.table('zip_jobs').select('job_id, status, progress, total, storage_path, error_message, created_at, updated_at').order('created_at', desc=True).limit(10).execute()
        return jsonify(r.data or []), 200
    except Exception as e:
        logger.error(f"Erreur list_zip_jobs: {e}")
        return jsonify({'error': str(e)}), 500

# =====================================================================
# API LECTURE POUR CDOTCHAD (LECTURE SEULE)
# =====================================================================
def require_cdotchad_read_key():
    key = request.headers.get('X-API-KEY') or request.args.get('api_key')
    if key != CDOTCHAD_READ_API_KEY:
        logger.warning(f"Tentative d'acces cdotchad avec cle invalide depuis {request.remote_addr}")
        return jsonify({'error': 'Acces refuse. Cle API de lecture invalide.'}), 401
    return None

@app.route('/api/cdotchad/health', methods=['GET'])
def cdotchad_health():
    return jsonify({'status': 'ok', 'service': 'RecrutBank - API de consultation', 'version': 'v15.9', 'endpoints': ['/api/cdotchad/stats', '/api/cdotchad/candidats', '/api/cdotchad/candidats/<token>', '/api/cdotchad/postes']}), 200

@app.route('/api/cdotchad/stats', methods=['GET'])
def cdotchad_stats():
    auth_error = require_cdotchad_read_key()
    if auth_error: return auth_error
    if not supabase: return jsonify({'error': 'Service indisponible'}), 500
    try:
        response = supabase.table('candidats').select('*').execute()
        keys = response.data if response.data else []
        stats = {"total": len(keys), "en_attente": 0, "retenu": 0, "rejete": 0, "entretien": 0, "by_poste": [], "score_moyen": 0, "generated_at": datetime.datetime.now().isoformat()}
        counts = {}; scores = []
        for c in keys:
            statut = c.get('statut', 'en_attente')
            if statut in stats: stats[statut] += 1
            else: stats['en_attente'] += 1
            p = c.get('poste', 'Inconnu'); counts[p] = counts.get(p, 0) + 1
            try: scores.append(float(c.get('score', 0)))
            except (ValueError, TypeError): pass
        stats['by_poste'] = [{'poste': p, 'nombre': n} for p, n in sorted(counts.items(), key=lambda x: -x[1])]
        if scores: stats['score_moyen'] = round(sum(scores) / len(scores), 2)
        return jsonify(stats), 200
    except Exception as e:
        logger.error(f"Erreur cdotchad_stats: {e}")
        return jsonify({'error': 'Erreur interne'}), 500

@app.route('/api/cdotchad/candidats', methods=['GET'])
def cdotchad_list_candidats():
    auth_error = require_cdotchad_read_key()
    if auth_error: return auth_error
    if not supabase: return jsonify({'error': 'Service indisponible'}), 500
    try:
        poste_filter = request.args.get('poste', '')
        statut_filter = request.args.get('statut', '')
        min_score = request.args.get('min_score', type=int)
        search = request.args.get('search', '').lower()
        response = supabase.table('candidats').select('*').execute()
        all_candidats = response.data if response.data else []
        result = []
        for c in all_candidats:
            if poste_filter and c.get('poste') != poste_filter: continue
            if statut_filter and c.get('statut', 'en_attente') != statut_filter: continue
            if min_score is not None:
                try:
                    if int(float(c.get('score', 0))) < min_score: continue
                except (ValueError, TypeError): continue
            if search:
                hay = (f"{c.get('nom','')} {c.get('prenom','')} {c.get('poste','')} {c.get('numero_dossier','')}").lower()
                if search not in hay: continue
            for field in ['score_breakdown', 'flags_eliminatoires', 'analyse_details', 'checklist']:
                if c.get(field):
                    try: c[f'{field}_parsed'] = json.loads(c[field])
                    except Exception: pass
            analyse_details = c.get('analyse_details_parsed', {})
            score_breakdown = c.get('score_breakdown_parsed', {})
            result.append({'token': c.get('token'), 'numero_dossier': c.get('numero_dossier'), 'nom': c.get('nom'), 'prenom': c.get('prenom'), 'poste': c.get('poste'), 'statut': c.get('statut'), 'score': c.get('score'), 'decision': c.get('decision'), 'date_candidature': c.get('date_candidature'), 'analyse_status': c.get('analyse_status'), 'synthese': analyse_details.get('synthese_recruteur', ''), 'points_forts': analyse_details.get('points_forts', []), 'points_vigilance': analyse_details.get('points_vigilance', []), 'flags_eliminatoires': analyse_details.get('flags_eliminatoires', []), 'score_max': score_breakdown.get('score_max', 14), 'banking_years': score_breakdown.get('banking_years_detecte', 0), 'anglais_niveau': score_breakdown.get('anglais_niveau', ''), 'diplome_niveau': analyse_details.get('diplome_niveau', '')})
        result = sort_candidats(result)
        return jsonify({'total': len(result), 'candidats': result, 'generated_at': datetime.datetime.now().isoformat()}), 200
    except Exception as e:
        logger.error(f"Erreur cdotchad_list_candidats: {e}")
        return jsonify({'error': 'Erreur interne'}), 500

@app.route('/api/cdotchad/candidats/<token>', methods=['GET'])
def cdotchad_candidat_detail(token):
    auth_error = require_cdotchad_read_key()
    if auth_error: return auth_error
    if not supabase: return jsonify({'error': 'Service indisponible'}), 500
    try:
        response = supabase.table('candidats').select('*').eq('token', token).execute()
        if not response.data or len(response.data) == 0: return jsonify({'error': 'Candidat introuvable'}), 404
        data = response.data[0]
        for field in ['checklist', 'flags_eliminatoires', 'analyse_details', 'score_breakdown']:
            if data.get(field):
                try: data[f'{field}_parsed'] = json.loads(data[field])
                except Exception: pass
        analyse_details = data.get('analyse_details_parsed', {})
        score_breakdown = data.get('score_breakdown_parsed', {})
        checklist = data.get('checklist_parsed', {})
        return jsonify({'token': data.get('token'), 'numero_dossier': data.get('numero_dossier'), 'nom': data.get('nom'), 'prenom': data.get('prenom'), 'poste': data.get('poste'), 'statut': data.get('statut'), 'score': data.get('score'), 'decision': data.get('decision'), 'date_candidature': data.get('date_candidature'), 'analyse_status': data.get('analyse_status'), 'synthese': analyse_details.get('synthese_recruteur', ''), 'points_forts': analyse_details.get('points_forts', []), 'points_vigilance': analyse_details.get('points_vigilance', []), 'flags_eliminatoires': analyse_details.get('flags_eliminatoires', []), 'score_max': score_breakdown.get('score_max', 14), 'checklist': checklist, 'banking_years': score_breakdown.get('banking_years_detecte', 0), 'anglais_niveau': score_breakdown.get('anglais_niveau', ''), 'diplome_niveau': analyse_details.get('diplome_niveau', '')}), 200
    except Exception as e:
        logger.error(f"Erreur cdotchad_candidat_detail: {e}")
        return jsonify({'error': 'Erreur interne'}), 500

@app.route('/api/cdotchad/postes', methods=['GET'])
def cdotchad_postes():
    auth_error = require_cdotchad_read_key()
    if auth_error: return auth_error
    return jsonify({'postes_actifs': POSTES_ACTIFS, 'postes_clotures': POSTES_CLOTURES, 'total': len(POSTES)}), 200

# =====================================================================
# INITIALISATION
# =====================================================================
sync_postes_to_memory()
_ensure_zip_bucket()
resume_orphaned_zip_jobs()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
