"""
BRAIN AI - Your Intelligent Knowledge Assistant
Complete AI-Powered Private Digital Library Application
Unified Flask Backend with Neon PostgreSQL, pgvector, PyMuPDF & Ollama RAG
"""

import os
import sys
import time
import json
import requests
from datetime import datetime, timedelta
from urllib.parse import quote_plus
from dotenv import load_dotenv

# Web & Database Framework
from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, jsonify, send_from_directory, session,
    Response, stream_with_context
)
from werkzeug.utils import secure_filename
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text, func
from pgvector.sqlalchemy import Vector
import fitz  # PyMuPDF

# Optional environment loading (if .env exists)
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


# ==============================================================================
# 1. APPLICATION CONFIGURATION (INTEGRATED SELF-CONTAINED CONFIG)
# ==============================================================================

class Config:
    """BRAIN AI Application & RAG Configuration."""

    APP_NAME = "BRAIN AI"
    APP_TAGLINE = "Your Intelligent Knowledge Assistant"
    SECRET_KEY = os.getenv("SECRET_KEY", "rzmt-secret-key-super-secure-local-dev")

    # Neon PostgreSQL Database URI (Directly Integrated)
    DEFAULT_DATABASE_URL = (
        "postgresql://neondb_owner:npg_6gp9xDaLQnUP@ep-steep-shadow-bdx5bug6-pooler.c-8.us-east-2.aws.neon.tech/%20ai_document_assistant%3B?sslmode=require"
    )
    DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL).strip()

    if DATABASE_URL:
        # Standardize driver to psycopg2 for SQLAlchemy
        if DATABASE_URL.startswith("postgres://"):
            SQLALCHEMY_DATABASE_URI = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
        elif DATABASE_URL.startswith("postgresql://"):
            SQLALCHEMY_DATABASE_URI = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
        else:
            SQLALCHEMY_DATABASE_URI = DATABASE_URL
    else:
        # Fallback to discrete parameters
        db_user = os.getenv("DB_USER", "postgres")
        db_password = os.getenv("DB_PASSWORD", "your_postgresql_password")
        db_host = os.getenv("DB_HOST", "localhost")
        db_port = os.getenv("DB_PORT", "5432")
        db_name = os.getenv("DB_NAME", "ai_document_assistant")
        db_sslmode = os.getenv("DB_SSLMODE", "prefer")

        ssl_param = f"?sslmode={db_sslmode}" if db_sslmode else ""
        SQLALCHEMY_DATABASE_URI = (
            f"postgresql+psycopg2://{quote_plus(db_user)}:{quote_plus(db_password)}"
            f"@{db_host}:{db_port}/{db_name}{ssl_param}"
        )

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_timeout": 30,
        "connect_args": {
            "connect_timeout": 5,
        },
    }

    # Storage Paths
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 50 MB max file size
    ALLOWED_EXTENSIONS = {"pdf"}

    # Ollama AI Configuration (Integrated defaults)
    OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")

    # RAG Vector Search & Chunking Hyperparameters
    EMBEDDING_DIM = 768  # nomic-embed-text generates 768-dim embeddings
    CHUNK_SIZE = 800     # characters per chunk
    CHUNK_OVERLAP = 150  # character overlap
    TOP_K_RETRIEVAL = 4  # top passages to retrieve


# ==============================================================================
# 2. FLASK & DATABASE INITIALIZATION
# ==============================================================================

app = Flask(__name__)
app.config.from_object(Config)

# Ensure upload directory exists
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# Initialize SQLAlchemy
db = SQLAlchemy(app)


# ==============================================================================
# 3. DATABASE MODELS (PostgreSQL + pgvector)
# ==============================================================================

class Document(db.Model):
    """Stores uploaded PDF document metadata in Neon PostgreSQL."""
    __tablename__ = "documents"

    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), unique=True, nullable=False)
    title = db.Column(db.String(255), nullable=True)
    file_size = db.Column(db.BigInteger, default=0)
    page_count = db.Column(db.Integer, default=0)
    chunk_count = db.Column(db.Integer, default=0)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Automatic cascade deletion: deleting document removes all vector chunks
    chunks = db.relationship(
        "DocumentChunk",
        backref="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="dynamic"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "filename": self.filename,
            "stored_name": self.stored_name,
            "title": self.title or self.filename,
            "file_size": self.file_size,
            "page_count": self.page_count,
            "chunk_count": self.chunk_count,
            "uploaded_at": self.uploaded_at.isoformat() if self.uploaded_at else None,
        }


class DocumentChunk(db.Model):
    """Stores text passages and 768-dim embeddings in pgvector."""
    __tablename__ = "document_chunks"

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(
        db.Integer,
        db.ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    chunk_index = db.Column(db.Integer, nullable=False)
    page_number = db.Column(db.Integer, nullable=False)
    content = db.Column(db.Text, nullable=False)
    # nomic-embed-text generates 768-dimensional vectors
    embedding = db.Column(Vector(Config.EMBEDDING_DIM), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ChatHistory(db.Model):
    """Stores conversations, RAG answers, and cited document sources."""
    __tablename__ = "chat_history"

    id = db.Column(db.Integer, primary_key=True)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    sources = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "question": self.question,
            "answer": self.answer,
            "sources": self.sources or [],
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "formatted_time": self.created_at.strftime("%I:%M %p") if self.created_at else "",
            "formatted_date": self.created_at.strftime("%b %d, %Y") if self.created_at else "",
        }


# ==============================================================================
# 4. DOCUMENT EXTRACTION & CHUNKING (PyMuPDF)
# ==============================================================================

def extract_pdf_data(file_path):
    """Extracts text page-by-page and reads document metadata using PyMuPDF."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"PDF file not found at: {file_path}")

    doc = fitz.open(file_path)
    file_size = os.path.getsize(file_path)
    total_pages = len(doc)

    metadata = {
        "title": doc.metadata.get("title") or os.path.basename(file_path),
        "author": doc.metadata.get("author") or "Unknown",
        "page_count": total_pages,
        "file_size": file_size,
    }

    pages = []
    for page_index in range(total_pages):
        page = doc.load_page(page_index)
        page_number = page_index + 1
        raw_text = page.get_text("text") or ""
        clean_text = raw_text.replace("\x00", " ")
        clean_text = "\n".join(line.strip() for line in clean_text.splitlines() if line.strip())
        if clean_text:
            pages.append((page_number, clean_text))

    doc.close()
    return pages, metadata


def split_text(text, chunk_size=Config.CHUNK_SIZE, overlap=Config.CHUNK_OVERLAP):
    """Recursively splits text into overlapping chunks along natural boundaries."""
    if not text or not text.strip():
        return []

    text = text.strip()
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    text_len = len(text)

    while start < text_len:
        end = start + chunk_size
        if end >= text_len:
            chunks.append(text[start:].strip())
            break

        slice_to_search = text[start + int(chunk_size * 0.6):end]
        split_pos = -1

        for sep in ["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " "]:
            last_idx = slice_to_search.rfind(sep)
            if last_idx != -1:
                split_pos = start + int(chunk_size * 0.6) + last_idx + len(sep)
                break

        if split_pos == -1 or split_pos <= start:
            split_pos = end

        chunk = text[start:split_pos].strip()
        if chunk:
            chunks.append(chunk)

        start = max(start + 1, split_pos - overlap)

    return chunks


# ==============================================================================
# 5. OLLAMA EMBEDDINGS & RETRIEVAL (nomic-embed-text)
# ==============================================================================

def embed_texts(texts):
    """Generates 768-dimensional embeddings for a list of strings via Ollama."""
    if not texts:
        return []

    ollama_url = Config.OLLAMA_URL
    model_name = Config.OLLAMA_EMBED_MODEL
    cleaned_texts = [t.strip() if t and t.strip() else " " for t in texts]

    # Try batch endpoint /api/embed (modern Ollama)
    try:
        response = requests.post(
            f"{ollama_url}/api/embed",
            json={"model": model_name, "input": cleaned_texts},
            timeout=120
        )
        if response.status_code == 200:
            embeddings = response.json().get("embeddings", [])
            if embeddings and len(embeddings) == len(cleaned_texts):
                return embeddings
    except Exception:
        pass

    # Fallback to single-prompt /api/embeddings
    embeddings = []
    for text_item in cleaned_texts:
        try:
            resp = requests.post(
                f"{ollama_url}/api/embeddings",
                json={"model": model_name, "prompt": text_item},
                timeout=60
            )
            resp.raise_for_status()
            vec = resp.json().get("embedding")
            if not vec:
                raise ValueError("Ollama returned an empty embedding vector.")
            embeddings.append(vec)
        except requests.exceptions.ConnectionError:
            raise ConnectionError(f"Cannot connect to Ollama at {ollama_url}. Ensure Ollama is running.")
        except requests.exceptions.HTTPError as http_err:
            if resp.status_code == 404:
                raise RuntimeError(f"Embedding model '{model_name}' not found. Run 'ollama pull {model_name}'.")
            raise http_err

    return embeddings


def embed_single_text(text):
    """Embeds a single query string into a 768-dim vector."""
    results = embed_texts([text])
    return results[0] if results else []


def add_chunks_to_db(document_id, chunks_data, vectors):
    """Persists document chunks and pgvector embeddings into Neon PostgreSQL."""
    if len(chunks_data) != len(vectors):
        raise ValueError("Mismatch between number of chunks and vectors.")

    records = [
        DocumentChunk(
            document_id=document_id,
            chunk_index=chunk_meta["chunk_index"],
            page_number=chunk_meta["page_number"],
            content=chunk_meta["content"],
            embedding=vec,
        )
        for chunk_meta, vec in zip(chunks_data, vectors)
    ]
    db.session.bulk_save_objects(records)
    db.session.commit()
    return len(records)


def search_chunks(query_vector, limit=Config.TOP_K_RETRIEVAL):
    """Performs cosine similarity search using pgvector on document_chunks."""
    distance_expr = DocumentChunk.embedding.cosine_distance(query_vector)
    similarity_expr = (1 - distance_expr).label("similarity")

    results = (
        db.session.query(
            DocumentChunk.id,
            DocumentChunk.content,
            DocumentChunk.page_number,
            DocumentChunk.document_id,
            Document.filename,
            Document.title,
            Document.stored_name,
            similarity_expr
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .order_by(distance_expr.asc())
        .limit(limit)
        .all()
    )

    matches = []
    for row in results:
        sim = float(row.similarity) if row.similarity is not None else 0.0
        matches.append({
            "chunk_id": row.id,
            "document_id": row.document_id,
            "filename": row.filename,
            "title": row.title or row.filename,
            "page": row.page_number,
            "text": row.content,
            "similarity": round(sim, 4),
            "relevance_percent": max(0, min(100, round(sim * 100, 1))),
        })

    return matches


def retrieve(question, limit=Config.TOP_K_RETRIEVAL):
    """Retrieves top matching passages for a question using semantic vector search."""
    if not question or not question.strip():
        return []

    query_vector = embed_single_text(question.strip())
    if not query_vector:
        return []

    return search_chunks(query_vector, limit=limit)


# ==============================================================================
# 6. OLLAMA GENERATION (Qwen 2.5)
# ==============================================================================

BRAIN_AI_SYSTEM_PROMPT = """You are BRAIN AI, a fast, helpful, and friendly conversational AI assistant.
Answer the user directly, concisely, and helpfully in a natural tone. Use clean markdown formatting."""

def generate_answer(question, sources=None, model=None):
    """Generates a fast, natural conversational answer using local Ollama model (Qwen 2.5)."""
    model_name = model or Config.OLLAMA_MODEL
    ollama_url = Config.OLLAMA_URL

    if sources and len(sources) > 0:
        formatted_sources = []
        for i, s in enumerate(sources, start=1):
            filename = s.get("filename") or s.get("title") or "Document"
            page = s.get("page", "?")
            snippet = s.get("text", "").strip()
            formatted_sources.append(
                f"--- REFERENCE {i} [{filename}, Page {page}] ---\n{snippet}"
            )
        context_str = "\n\n".join(formatted_sources)
        user_prompt = f"""REFERENCE CONTEXT:
{context_str}

USER MESSAGE:
{question}

Please answer the user's message helpfully and concisely."""
    else:
        user_prompt = question

    payload = {
        "model": model_name,
        "prompt": user_prompt,
        "system": BRAIN_AI_SYSTEM_PROMPT,
        "stream": False,
        "keep_alive": "60m",
        "options": {
            "temperature": 0.7,
            "top_p": 0.9,
            "num_predict": 300,   # Fast, concise generation
            "num_thread": 8,     # Utilize all 8 CPU threads
            "num_ctx": 1024,     # Lightweight context for rapid prompt eval
        }
    }

    try:
        response = requests.post(
            f"{ollama_url}/api/generate",
            json=payload,
            timeout=120
        )
        response.raise_for_status()
        return response.json().get("response", "").strip()

    except requests.exceptions.Timeout:
        raise TimeoutError(f"Request to Ollama timed out for model '{model_name}'.")
    except requests.exceptions.ConnectionError:
        raise ConnectionError(f"Cannot connect to Ollama at {ollama_url}. Ensure Ollama is running.")


def stream_answer(question, sources=None, model=None):
    """
    Real-time streaming generator for typewriter animation.
    Connects to Ollama /api/generate with stream=True and yields token chunks.
    """
    model_name = model or Config.OLLAMA_MODEL
    ollama_url = Config.OLLAMA_URL

    if sources and len(sources) > 0:
        formatted_sources = []
        for i, s in enumerate(sources, start=1):
            filename = s.get("filename") or s.get("title") or "Document"
            page = s.get("page", "?")
            snippet = s.get("text", "").strip()
            formatted_sources.append(
                f"--- REFERENCE {i} [{filename}, Page {page}] ---\n{snippet}"
            )
        context_str = "\n\n".join(formatted_sources)
        user_prompt = f"""REFERENCE CONTEXT:
{context_str}

USER MESSAGE:
{question}

Please answer the user's message helpfully and naturally, incorporating any relevant facts from the references above if applicable."""
    else:
        user_prompt = question

    payload = {
        "model": model_name,
        "prompt": user_prompt,
        "system": BRAIN_AI_SYSTEM_PROMPT,
        "stream": True,
        "options": {
            "temperature": 0.7,
            "top_p": 0.9,
            "num_predict": 1024,
        }
    }

    try:
        resp = requests.post(
            f"{ollama_url}/api/generate",
            json=payload,
            stream=True,
            timeout=300
        )
        resp.raise_for_status()

        full_tokens = []
        for line in resp.iter_lines():
            if not line:
                continue
            try:
                chunk = json.loads(line.decode("utf-8"))
                token = chunk.get("response", "")
                is_done = chunk.get("done", False)
                if token:
                    full_tokens.append(token)
                    yield {"token": token, "done": False}
                if is_done:
                    break
            except Exception:
                continue

        complete_response = "".join(full_tokens).strip()
        yield {"token": "", "done": True, "full_text": complete_response}

    except Exception as exc:
        yield {"token": f"\n\n[Error: {str(exc)}]", "done": True, "full_text": "", "error": str(exc)}


# ==============================================================================
# 7. HELPERS & SYSTEM DIAGNOSTICS
# ==============================================================================

def allowed_file(filename):
    """Checks if uploaded file is an allowed PDF."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def format_file_size(size_bytes):
    """Formats bytes into readable KB/MB."""
    if not size_bytes:
        return "0 KB"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


app.jinja_env.filters["filesize"] = format_file_size


@app.context_processor
def inject_global_context():
    """Provides current user session and app branding to all templates."""
    user = session.get("user", {
        "name": "Research Analyst",
        "email": "analyst@brain.ai",
        "role": "admin"
    })
    return {
        "current_user": user,
        "app_name": Config.APP_NAME,
        "app_tagline": Config.APP_TAGLINE,
        "active_endpoint": request.endpoint
    }


_health_cache = None
_health_cache_time = 0

def check_system_health(force=False):
    """Checks the live status of Neon PostgreSQL, Ollama, and models with 10s caching."""
    global _health_cache, _health_cache_time
    now = time.time()
    if not force and _health_cache is not None and (now - _health_cache_time) < 10:
        return _health_cache

    health = {
        "database": {"connected": False, "message": "Not connected", "neon": False},
        "ollama": {"running": False, "message": "Ollama service unavailable"},
        "models": {
            "embed": {"name": Config.OLLAMA_EMBED_MODEL, "available": False},
            "llm": {"name": Config.OLLAMA_MODEL, "available": False},
            "installed": []
        }
    }

    # 1. Database Connection Check
    try:
        db.session.execute(text("SELECT 1;"))
        health["database"]["connected"] = True
        health["database"]["message"] = "Connected"
        db_uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
        if "neon.tech" in db_uri:
            health["database"]["neon"] = True
            health["database"]["message"] = "Connected (Neon Cloud)"
    except Exception as exc:
        health["database"]["message"] = str(exc)

    # 2. Ollama & Models Check
    try:
        resp = requests.get(f"{Config.OLLAMA_URL}/api/tags", timeout=2)
        if resp.status_code == 200:
            health["ollama"]["running"] = True
            health["ollama"]["message"] = "Running"
            installed_models = [m.get("name") for m in resp.json().get("models", [])]
            health["models"]["installed"] = installed_models
            health["models"]["embed"]["available"] = any(
                Config.OLLAMA_EMBED_MODEL in m for m in installed_models
            )
            health["models"]["llm"]["available"] = any(
                Config.OLLAMA_MODEL in m for m in installed_models
            )
    except Exception:
        health["ollama"]["message"] = f"Cannot reach Ollama at {Config.OLLAMA_URL}"

    _health_cache = health
    _health_cache_time = now
    return health


def group_conversations_by_date(chats):
    """Categorizes chat history into Today, Previous 7 Days, and Older."""
    now = datetime.utcnow()
    today_start = datetime(now.year, now.month, now.day)
    seven_days_ago = today_start - timedelta(days=7)

    groups = {
        "today": [],
        "previous_7_days": [],
        "older": []
    }
    for chat in chats:
        c_dict = chat.to_dict()
        c_time = chat.created_at or now
        if c_time >= today_start:
            groups["today"].append(c_dict)
        elif c_time >= seven_days_ago:
            groups["previous_7_days"].append(c_dict)
        else:
            groups["older"].append(c_dict)
    return groups


# Auto-create tables and pgvector extension if database is available
with app.app_context():
    try:
        db.session.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        db.session.commit()
        db.create_all()
    except Exception:
        pass


# ==============================================================================
# 8. WEB PAGES & USER INTERFACE ROUTES
# ==============================================================================

@app.route("/")
def index():
    """Flagship ChatGPT-Style Conversational Interface."""
    health = check_system_health()
    grouped_chats = {"today": [], "previous_7_days": [], "older": []}
    documents = []

    if health["database"]["connected"]:
        try:
            chats = ChatHistory.query.order_by(ChatHistory.created_at.desc()).limit(60).all()
            grouped_chats = group_conversations_by_date(chats)
            documents = Document.query.order_by(Document.uploaded_at.desc()).all()
        except Exception:
            pass

    return render_template(
        "chat.html",
        health=health,
        grouped_chats=grouped_chats,
        documents=documents,
    )


@app.route("/chat", methods=["GET", "POST"])
def chat():
    """Chat route handling both JSON API calls and page rendering."""
    if request.method == "POST":
        return api_chat()
    return index()


@app.route("/admin")
def admin():
    """Enterprise Admin Dashboard & Document Ingestion Console."""
    health = check_system_health()

    total_docs = 0
    total_pages = 0
    total_chunks = 0
    total_chats = 0
    documents = []
    recent_chats = []

    if health["database"]["connected"]:
        try:
            total_docs = Document.query.count()
            total_pages = db.session.query(func.coalesce(func.sum(Document.page_count), 0)).scalar() or 0
            total_chunks = db.session.query(func.coalesce(func.sum(Document.chunk_count), 0)).scalar() or 0
            total_chats = ChatHistory.query.count()
            documents = Document.query.order_by(Document.uploaded_at.desc()).all()
            recent_chats = ChatHistory.query.order_by(ChatHistory.created_at.desc()).limit(10).all()
        except Exception:
            pass

    return render_template(
        "admin.html",
        health=health,
        total_docs=total_docs,
        total_pages=total_pages,
        total_chunks=total_chunks,
        total_chats=total_chats,
        documents=documents,
        recent_chats=recent_chats,
    )


@app.route("/documents")
def documents():
    """Document inventory view (renders admin document management)."""
    return admin()


@app.route("/upload", methods=["GET", "POST"])
def upload():
    """Form upload handler."""
    health = check_system_health()

    if request.method == "POST":
        if not health["database"]["connected"]:
            flash("Database is not connected. Please configure your Neon PostgreSQL in .env.", "error")
            return redirect(url_for("admin"))

        if not health["models"]["embed"]["available"]:
            flash(
                f"Embedding model '{Config.OLLAMA_EMBED_MODEL}' is not ready in Ollama. "
                f"Run 'ollama pull {Config.OLLAMA_EMBED_MODEL}'.",
                "error"
            )
            return redirect(url_for("admin"))

        file = request.files.get("file")
        if not file or not file.filename:
            flash("Please choose a PDF document to upload.", "error")
            return redirect(url_for("admin"))

        if not allowed_file(file.filename):
            flash("Invalid format. Only PDF (.pdf) files are supported.", "error")
            return redirect(url_for("admin"))

        original_name = secure_filename(file.filename)
        storage_token = os.urandom(8).hex()
        stored_name = f"{storage_token}_{original_name}"
        saved_path = os.path.join(app.config["UPLOAD_FOLDER"], stored_name)
        file.save(saved_path)

        try:
            pages, meta = extract_pdf_data(saved_path)
            if not pages:
                raise ValueError("No readable text could be extracted. The PDF may be scanned or empty.")

            chunks_data = []
            chunk_texts = []
            global_chunk_idx = 0

            for page_num, page_text in pages:
                page_chunks = split_text(page_text, chunk_size=Config.CHUNK_SIZE, overlap=Config.CHUNK_OVERLAP)
                for chunk_content in page_chunks:
                    chunks_data.append({
                        "chunk_index": global_chunk_idx,
                        "page_number": int(page_num),
                        "content": chunk_content,
                    })
                    chunk_texts.append(chunk_content)
                    global_chunk_idx += 1

            if not chunk_texts:
                raise ValueError("Could not create text chunks from the extracted text.")

            embeddings = embed_texts(chunk_texts)

            new_doc = Document(
                filename=original_name,
                stored_name=stored_name,
                title=meta.get("title") or original_name,
                file_size=meta.get("file_size") or os.path.getsize(saved_path),
                page_count=len(pages),
                chunk_count=len(chunks_data),
            )
            db.session.add(new_doc)
            db.session.flush()

            add_chunks_to_db(new_doc.id, chunks_data, embeddings)

            flash(
                f"Successfully ingested '{original_name}'! "
                f"Processed {len(pages)} pages into {len(chunks_data)} vector chunks.",
                "success"
            )
            return redirect(url_for("admin"))

        except Exception as exc:
            db.session.rollback()
            if os.path.exists(saved_path):
                os.remove(saved_path)
            flash(f"Failed to process document: {str(exc)}", "error")
            return redirect(url_for("admin"))

    return redirect(url_for("admin"))


@app.route("/documents/download/<int:doc_id>")
def download_document(doc_id):
    """Preview or download the original uploaded PDF."""
    doc = Document.query.get_or_404(doc_id)
    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        doc.stored_name,
        as_attachment=False,
        download_name=doc.filename
    )


@app.route("/documents/delete/<int:doc_id>", methods=["POST"])
def delete_document(doc_id):
    """Deletes document record, cascading pgvector chunks, and removes local PDF file."""
    doc = Document.query.get_or_404(doc_id)
    filename = doc.filename
    stored_name = doc.stored_name

    try:
        db.session.delete(doc)
        db.session.commit()

        local_path = os.path.join(app.config["UPLOAD_FOLDER"], stored_name)
        if os.path.exists(local_path):
            os.remove(local_path)

        flash(f"Document '{filename}' and all its vector indices were deleted.", "success")
    except Exception as exc:
        db.session.rollback()
        flash(f"Error deleting document: {str(exc)}", "error")

    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
        return jsonify({"success": True, "message": f"Deleted {filename}"})

    return redirect(url_for("admin"))


# ==============================================================================
# 9. AUTHENTICATION ROUTES
# ==============================================================================

@app.route("/login", methods=["GET", "POST"])
def login():
    """Modern SaaS login view."""
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        role = "admin" if ("admin" in email.lower() or request.form.get("role") == "admin") else "user"
        name = request.form.get("name") or (email.split("@")[0].replace(".", " ").title() if email else "Research Analyst")

        session["user"] = {
            "name": name,
            "email": email or "analyst@brain.ai",
            "role": role
        }
        flash(f"Welcome to BRAIN AI, {name}!", "success")
        return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """User registration view."""
    if request.method == "POST":
        name = request.form.get("name", "User").strip()
        email = request.form.get("email", "").strip()

        session["user"] = {
            "name": name or "User",
            "email": email or "user@brain.ai",
            "role": "user"
        }
        flash(f"Account created successfully. Welcome, {name}!", "success")
        return redirect(url_for("index"))

    return render_template("register.html")


@app.route("/logout")
def logout():
    """Signs out user and redirects to login."""
    session.pop("user", None)
    flash("You have been signed out.", "info")
    return redirect(url_for("login"))


# ==============================================================================
# 10. REST API ENDPOINTS
# ==============================================================================

@app.route("/api/chat", methods=["POST"])
def api_chat():
    """
    Conversational AI Chat endpoint with real-time typewriter streaming.
    Streams tokens live using Server-Sent Events (SSE) for instant writing animation.
    """
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or request.form.get("question") or "").strip()
    stream_requested = data.get("stream", True)
    if not question:
        return jsonify({"error": "Question is required"}), 400

    try:
        if not stream_requested:
            answer = generate_answer(question)
            history_id = None
            try:
                history_entry = ChatHistory(
                    question=question,
                    answer=answer,
                    sources=[]
                )
                db.session.add(history_entry)
                db.session.commit()
                history_id = history_entry.id
            except Exception:
                db.session.rollback()

            return jsonify({
                "id": history_id,
                "question": question,
                "answer": answer,
                "sources": [],
                "created_at": datetime.utcnow().isoformat()
            })

        # Real-time streaming response for writing animation
        def generate():
            complete_answer = ""
            for chunk in stream_answer(question):
                if not chunk.get("done"):
                    token_str = chunk.get("token", "")
                    yield f"data: {json.dumps({'token': token_str, 'done': False})}\n\n"
                else:
                    complete_answer = chunk.get("full_text", "")

            # Save to database upon completion
            history_id = None
            try:
                history_entry = ChatHistory(
                    question=question,
                    answer=complete_answer,
                    sources=[]
                )
                db.session.add(history_entry)
                db.session.commit()
                history_id = history_entry.id
            except Exception:
                db.session.rollback()

            yield f"data: {json.dumps({'done': True, 'sources': [], 'id': history_id})}\n\n"

        return Response(stream_with_context(generate()), mimetype="text/event-stream")

    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/conversations", methods=["GET"])
def api_conversations():
    """Returns past conversations grouped by Today, Previous 7 Days, and Older."""
    try:
        chats = ChatHistory.query.order_by(ChatHistory.created_at.desc()).limit(80).all()
        grouped = group_conversations_by_date(chats)
        return jsonify({
            "success": True,
            "grouped": grouped,
            "total": len(chats),
            "recent": [c.to_dict() for c in chats]
        })
    except Exception as exc:
        return jsonify({
            "error": str(exc),
            "grouped": {"today": [], "previous_7_days": [], "older": []}
        }), 500


@app.route("/api/conversations/<int:chat_id>", methods=["GET", "DELETE"])
def api_conversation_detail(chat_id):
    """Fetches or deletes a single conversation record."""
    chat_entry = ChatHistory.query.get_or_404(chat_id)
    if request.method == "DELETE":
        try:
            db.session.delete(chat_entry)
            db.session.commit()
            return jsonify({"success": True, "message": "Conversation deleted."})
        except Exception as exc:
            db.session.rollback()
            return jsonify({"error": str(exc)}), 500

    return jsonify(chat_entry.to_dict())


@app.route("/api/conversations/clear", methods=["POST", "DELETE"])
def api_clear_conversations():
    """Clears all conversation history."""
    try:
        ChatHistory.query.delete()
        db.session.commit()
        return jsonify({"success": True, "message": "All conversations cleared."})
    except Exception as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 500


@app.route("/api/upload", methods=["POST"])
def api_upload():
    """Asynchronous PDF upload and ingestion endpoint for drag-and-drop UI."""
    health = check_system_health()
    if not health["database"]["connected"]:
        return jsonify({"error": "Database is not connected. Configure Neon PostgreSQL in .env"}), 500

    if not health["models"]["embed"]["available"]:
        return jsonify({"error": f"Embedding model '{Config.OLLAMA_EMBED_MODEL}' is missing in Ollama."}), 500

    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"error": "No file uploaded"}), 400

    if not allowed_file(file.filename):
        return jsonify({"error": "Invalid format. Only PDF files are supported."}), 400

    original_name = secure_filename(file.filename)
    storage_token = os.urandom(8).hex()
    stored_name = f"{storage_token}_{original_name}"
    saved_path = os.path.join(app.config["UPLOAD_FOLDER"], stored_name)
    file.save(saved_path)

    try:
        pages, meta = extract_pdf_data(saved_path)
        if not pages:
            raise ValueError("No readable text could be extracted. The PDF may be scanned or empty.")

        chunks_data = []
        chunk_texts = []
        global_chunk_idx = 0

        for page_num, page_text in pages:
            page_chunks = split_text(page_text, chunk_size=Config.CHUNK_SIZE, overlap=Config.CHUNK_OVERLAP)
            for chunk_content in page_chunks:
                chunks_data.append({
                    "chunk_index": global_chunk_idx,
                    "page_number": int(page_num),
                    "content": chunk_content,
                })
                chunk_texts.append(chunk_content)
                global_chunk_idx += 1

        if not chunk_texts:
            raise ValueError("Could not create text chunks from extracted text.")

        embeddings = embed_texts(chunk_texts)

        new_doc = Document(
            filename=original_name,
            stored_name=stored_name,
            title=meta.get("title") or original_name,
            file_size=meta.get("file_size") or os.path.getsize(saved_path),
            page_count=len(pages),
            chunk_count=len(chunks_data),
        )
        db.session.add(new_doc)
        db.session.flush()

        add_chunks_to_db(new_doc.id, chunks_data, embeddings)

        return jsonify({
            "success": True,
            "document": new_doc.to_dict(),
            "message": f"Successfully ingested '{original_name}' ({len(pages)} pages, {len(chunks_data)} vector chunks)"
        })
    except Exception as exc:
        db.session.rollback()
        if os.path.exists(saved_path):
            os.remove(saved_path)
        return jsonify({"error": str(exc)}), 500


@app.route("/api/documents", methods=["GET"])
def api_documents():
    """Returns list of library documents in JSON format."""
    try:
        docs = Document.query.order_by(Document.uploaded_at.desc()).all()
        return jsonify({"documents": [d.to_dict() for d in docs]})
    except Exception as exc:
        return jsonify({"error": str(exc), "documents": []}), 500


@app.route("/api/search", methods=["GET"])
def api_search():
    """Pure vector semantic search endpoint without LLM generation."""
    query = request.args.get("q", "").strip()
    limit = int(request.args.get("limit", Config.TOP_K_RETRIEVAL))
    if not query:
        return jsonify({"error": "Query parameter 'q' is required"}), 400

    try:
        results = retrieve(query, limit=limit)
        return jsonify({"query": query, "results": results})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/health")
def api_health():
    """Live system diagnostic endpoint."""
    return jsonify(check_system_health())


# ==============================================================================
# 11. DATABASE INITIALIZATION CLI & APP ENTRY POINT
# ==============================================================================

def init_db():
    """Initializes pgvector extension, database tables, and HNSW index."""
    with app.app_context():
        print(f"[*] Initializing database tables on: {app.config['SQLALCHEMY_DATABASE_URI'].split('@')[-1]}")
        try:
            db.session.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
            db.session.commit()
            print("[+] pgvector extension verified / enabled.")
        except Exception as exc:
            db.session.rollback()
            print(f"[!] Extension notice: {exc}")

        db.create_all()
        print("[+] PostgreSQL tables (documents, document_chunks, chat_history) created.")

        try:
            db.session.execute(text(
                "CREATE INDEX IF NOT EXISTS document_chunks_embedding_hnsw_idx "
                "ON document_chunks USING hnsw (embedding vector_cosine_ops);"
            ))
            db.session.commit()
            print("[+] HNSW vector index verified.")
        except Exception as exc:
            db.session.rollback()
            print(f"[!] HNSW index notice: {exc}")

        print("[OK] Database ready.")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--init-db":
        init_db()
    else:
        print(f"[*] Starting {Config.APP_NAME} server on http://127.0.0.1:5000 ...")
        app.run(host="0.0.0.0", port=5000, debug=False)
