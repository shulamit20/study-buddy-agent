"""
shared.py - code shared by BOTH versions of the agent.

Everything that defines *what* the agent is lives here:
  * the configuration (model, limits),
  * the system instruction (the agent's "personality" and task),
  * the three tools (plain Python functions),
  * the path-safety check,
  * the unified result structure (AgentResult).

What is NOT here is the *harness* - the loop that talks to the model and runs
the tools. That part is exactly what differs between the two versions:
  * api_agent.py writes the harness by hand,
  * adk_agent.py gets the harness ready-made from Google ADK.
Because both versions use the same instruction and the same tools, any
difference in the results comes from the harness alone.
"""

from __future__ import annotations

import os
import random
import ssl
from dataclasses import dataclass, field
from pathlib import Path

import certifi
from dotenv import load_dotenv
from google.genai import types

# ---------------------------------------------------------------------------
# Environment: .env file + optional NetFree certificate
# ---------------------------------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "output"
_CERTS_DIR = PROJECT_DIR / ".certs"


_ssl_context: ssl.SSLContext | None = None


def setup_environment() -> None:
    """Load .env and, if requested, trust the NetFree SSL certificate.

    NetFree intercepts SSL with its own certificate, so on a filtered
    connection the public CA list (certifi) is not enough. Two problems:
      1. The NetFree certificate must be trusted.
      2. Python 3.13+ checks certificates in "strict" mode by default, and the
         NetFree CA certificate fails it ("CA cert does not include key usage
         extension") even when trusted.

    If NETFREE_CA_CERT points to the NetFree certificate file, we:
      * build one bundle = certifi's public CAs + the NetFree certificate,
        and point SSL_CERT_FILE / REQUESTS_CA_BUNDLE at it;
      * build an SSLContext from that bundle with ONLY the strict flag turned
        off (the chain and host name are still fully verified).
    Both versions pass this context to google-genai through http_options()
    below (ADK uses google-genai underneath), so one setting covers both.
    """
    global _ssl_context
    # override=False: a variable already set in the real environment wins.
    load_dotenv(PROJECT_DIR / ".env", override=False)

    cert_path = os.environ.get("NETFREE_CA_CERT", "").strip().strip('"')
    if not cert_path:
        return  # Optional feature - nothing to do.

    cert_file = Path(cert_path)
    if not cert_file.is_file():
        raise FileNotFoundError(
            f"NETFREE_CA_CERT points to a file that does not exist: {cert_file}"
        )

    raw = cert_file.read_bytes()
    if b"BEGIN CERTIFICATE" in raw:
        extra_pem = raw.decode("ascii", errors="ignore")
    else:
        # The certificate was saved in binary (DER) format - convert it to PEM.
        extra_pem = ssl.DER_cert_to_PEM_cert(raw)

    _CERTS_DIR.mkdir(exist_ok=True)
    bundle = _CERTS_DIR / "combined-ca.pem"
    public_cas = Path(certifi.where()).read_text(encoding="ascii")
    bundle.write_text(public_cas + "\n" + extra_pem + "\n", encoding="ascii")

    os.environ["SSL_CERT_FILE"] = str(bundle)
    os.environ["REQUESTS_CA_BUNDLE"] = str(bundle)

    context = ssl.create_default_context(cafile=str(bundle))
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    _ssl_context = context


# Run once, on import, so MODEL_NAME below already sees the .env values.
setup_environment()


def http_options() -> types.HttpOptions:
    """google-genai HTTP options used by BOTH versions.

    * timeout - every model call gives up after MODEL_TIMEOUT_SECONDS instead
      of waiting forever on a stalled connection (the timeout then becomes a
      retry or a clear error - see retry_plan below).
    * the NetFree SSL context, if NETFREE_CA_CERT is set.

    api_agent.py passes this to genai.Client; adk_agent.py passes it to ADK's
    Gemini model, which creates its own genai.Client internally.
    """
    options = types.HttpOptions(timeout=int(MODEL_TIMEOUT_SECONDS * 1000))  # in ms
    if _ssl_context is not None:
        # httpx (google-genai's default transport) takes the context as
        # "verify"; aiohttp, if installed, is used for async calls and takes "ssl".
        try:
            import aiohttp  # noqa: F401
            async_args = {"ssl": _ssl_context}
        except ImportError:
            async_args = {"verify": _ssl_context}
        options.client_args = {"verify": _ssl_context}
        options.async_client_args = async_args
    return options


def check_api_key() -> None:
    """Fail early with a clear message if no API key is configured.

    Both libraries read the key from the environment by themselves:
    GOOGLE_API_KEY or GEMINI_API_KEY (if both are set, GOOGLE_API_KEY wins).
    So we never pass the key in code - we only check that it exists.
    """
    if not (os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")):
        raise RuntimeError(
            "No API key found. Copy .env.example to .env and set GOOGLE_API_KEY."
        )


# ---------------------------------------------------------------------------
# Configuration - one place for every knob
# ---------------------------------------------------------------------------

# The model, read from .env so you can switch without editing code.
# gemini-3.6-flash is a stable (non-preview) Flash model with a free tier.
MODEL_NAME = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.6-flash"

MAX_TURNS = 10                # max model calls in one run (both versions)
MAX_CHARS_PER_FILE = 20_000   # longer documents are truncated
SUPPORTED_EXTENSIONS = {".md", ".txt", ".py", ".pdf", ".pptx"}

# Free-tier protection (used by both versions - see retry_plan below).
RETRY_STATUS_CODES = [429, 503]   # 429 = quota exceeded, 503 = model overloaded
MAX_RETRIES = 4                   # retries after the first attempt
RETRY_INITIAL_DELAY = 5.0         # seconds; doubles every retry: 5, 10, 20, 40
RETRY_MAX_DELAY = 60.0            # never wait longer than this for one retry
MODEL_TIMEOUT_SECONDS = 120       # one model call may take at most this long
MAX_TIMEOUT_RETRIES = 1           # a timed-out call is retried once, then it fails
PAUSE_BETWEEN_VERSIONS = 10       # seconds between API and ADK in "both" mode


# ---------------------------------------------------------------------------
# Retry policy - ONE policy, used by both versions
# ---------------------------------------------------------------------------
# After a failed model call, RetryPolicy decides: wait N seconds and try
# again, or stop. It is shared so both versions behave the same:
#   * 503 (overloaded) / per-minute 429  -> wait and retry (backoff, or the
#                                           delay the server asks for)
#   * daily-quota 429                    -> stop at once: retrying cannot help
#   * timeout                            -> retry once, then a clear error
#   * anything else                      -> stop (the caller re-raises)

class QuotaExhaustedError(RuntimeError):
    """The free-tier quota is used up for longer than it makes sense to wait."""


class ModelTimeoutError(RuntimeError):
    """The model did not answer within MODEL_TIMEOUT_SECONDS, even after a retry."""


def _timeout_error_types() -> tuple[type[BaseException], ...]:
    """Timeout exceptions of google-genai's transports (httpx, httpx2 if present)."""
    found: list[type[BaseException]] = [TimeoutError]
    for module_name in ("httpx", "httpx2"):
        try:
            module = __import__(module_name)
            found.append(module.TimeoutException)
        except (ImportError, AttributeError):
            pass
    return tuple(found)


TIMEOUT_ERRORS = _timeout_error_types()


@dataclass
class RetryPlan:
    wait_seconds: float
    reason: str          # human text for the status line, e.g. "503 model overloaded"


def _walk(value):
    """Yield every dict nested anywhere inside an API error's JSON details."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


def quota_details(error: Exception) -> tuple[bool, float | None]:
    """Read a 429 error: (is it a DAILY quota?, seconds the server asks us to wait).

    Gemini's 429 body lists the violated quota, e.g.
      QuotaFailure.violations[].quotaId = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    and how long to wait:
      RetryInfo.retryDelay = "36s"
    """
    is_daily = False
    server_delay = None
    for item in _walk(getattr(error, "details", None)):
        quota_id = str(item.get("quotaId", ""))
        if "perday" in quota_id.lower():
            is_daily = True
        delay = item.get("retryDelay")
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                server_delay = float(delay[:-1])
            except ValueError:
                pass
    if "per day" in str(getattr(error, "message", "") or "").lower():
        is_daily = True
    return is_daily, server_delay


class RetryPolicy:
    """Tracks the retries of ONE model call. Create a new one for every call."""

    def __init__(self) -> None:
        self.retries = 0
        self.timeouts = 0

    def plan(self, error: Exception) -> RetryPlan | None:
        """Return how long to wait before retrying, or None to give up.

        Raises QuotaExhaustedError / ModelTimeoutError when a clear message is
        better than the raw error.
        """
        # --- timeouts ---------------------------------------------------
        if isinstance(error, TIMEOUT_ERRORS):
            if self.timeouts >= MAX_TIMEOUT_RETRIES:
                raise ModelTimeoutError(
                    f"The model did not answer within {MODEL_TIMEOUT_SECONDS}s "
                    f"({self.timeouts + 1} attempts). The connection may be stalled - "
                    "try again in a few minutes."
                ) from error
            self.timeouts += 1
            return RetryPlan(2.0, f"no answer within {MODEL_TIMEOUT_SECONDS}s (timeout)")

        # --- HTTP errors from the API ------------------------------------
        code = getattr(error, "code", None)
        if code not in RETRY_STATUS_CODES:
            return None                                  # not retryable

        if code == 429:
            is_daily, server_delay = quota_details(error)
            if is_daily:
                raise QuotaExhaustedError(
                    f"The DAILY free-tier quota for {MODEL_NAME} is used up. It resets "
                    "at midnight Pacific time (about 10:00 Israel time). Try again "
                    "then, or set another model in GEMINI_MODEL (each model has its "
                    "own quota)."
                ) from error
            if server_delay is not None and server_delay > RETRY_MAX_DELAY:
                raise QuotaExhaustedError(
                    f"The free-tier quota for {MODEL_NAME} is used up; the server asks "
                    f"to wait {server_delay / 60:.0f} minutes. Try again later."
                ) from error

        if self.retries >= MAX_RETRIES:
            return None                                  # give up, re-raise
        backoff = RETRY_INITIAL_DELAY * (2 ** self.retries) + random.uniform(0, 1)
        if code == 429 and server_delay is not None:
            backoff = max(backoff, server_delay + 1)     # respect the server's hint
        self.retries += 1
        reason = "429 per-minute quota" if code == 429 else "503 model overloaded"
        return RetryPlan(min(backoff, RETRY_MAX_DELAY), reason)


# ---------------------------------------------------------------------------
# The system instruction - ONE text, shared by both versions
# ---------------------------------------------------------------------------
# Note: ADK treats {curly_braces} in an instruction as session-state
# placeholders, so this text deliberately contains no curly braces.

SYSTEM_INSTRUCTION = """\
You are Study Buddy, an agent that turns a folder of study materials into a
study guide written in Hebrew.

Work like this:
1. Call list_files to see which materials exist.
2. Decide which files are relevant and read them with read_document.
   You may request several files in the same turn.
3. Write the study guide and save it by calling save_study_guide exactly once,
   passing the complete guide as Markdown.
4. After saving, reply with one short sentence confirming that the guide was saved.

The study guide must be written in Hebrew. Technical terms (for example:
stack, queue, recursion, hash table) may stay in English. It must contain
these three sections, with these Hebrew headings:

## סיכום לפי נושאים
A short summary (2-4 sentences) for each topic found in the materials.

## מושגי מפתח
A bulleted list of key concepts, each with a one-line definition.

## שאלות תרגול
Exactly 5 practice questions, each followed by its answer. Put a blank line
between each question and its answer, and between one question-answer pair
and the next, so each one is shown on its own line.

Base the guide only on the materials you read. If a file could not be read,
continue with the others. Do not invent file names: use only names returned by
list_files.
"""

# The first user message that starts every run.
INITIAL_USER_MESSAGE = (
    "Please create a study guide from the study materials in my folder."
)


# ---------------------------------------------------------------------------
# Run state - which folder we work on and what happened during the run
# ---------------------------------------------------------------------------
# The tools take no "folder" argument (the model should not choose the folder),
# so the folder is set once per run here. Runs are sequential, never parallel.

@dataclass
class _RunState:
    materials_root: Path | None = None
    output_filename: str = "study_guide.md"
    files_read: list[str] = field(default_factory=list)
    saved_path: Path | None = None
    saved_content: str | None = None


_state = _RunState()


def start_run(materials_folder: str | Path, output_filename: str) -> None:
    """Prepare the shared state for a new run. Called by each version."""
    root = Path(materials_folder).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Materials folder not found: {root}")
    global _state
    _state = _RunState(materials_root=root, output_filename=output_filename)


def run_state() -> _RunState:
    """Read-only access to the state of the current run."""
    return _state


# ---------------------------------------------------------------------------
# Path safety
# ---------------------------------------------------------------------------

def resolve_safe_path(path: str) -> Path:
    """Turn a path from the model into an absolute path INSIDE the materials folder.

    Raises PermissionError for anything outside it, e.g. "../secret.txt",
    "C:/Windows/win.ini" or a path that escapes through a symlink.
    """
    if _state.materials_root is None:
        raise RuntimeError("No run in progress: call start_run() first.")
    root = _state.materials_root
    # Relative paths are relative to the materials folder; absolute ones stay as is.
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(root):
        raise PermissionError(f"Access denied: '{path}' is outside the materials folder.")
    return candidate


# ---------------------------------------------------------------------------
# The three tools
# ---------------------------------------------------------------------------
# Each tool returns a dict with "status": "ok" or "error". Errors are returned,
# not raised, so the model can read them and continue.
#
# The docstrings matter: ADK builds the tool description that the model sees
# from the function signature and docstring. (api_agent.py writes the same
# description by hand as a JSON Schema.)

def list_files() -> dict:
    """Lists the study material files available in the materials folder.

    Returns:
        A dict with "files": a list of relative file paths that can be passed
        to read_document. Only supported types (md, txt, py, pdf, pptx) are listed.
    """
    root = _state.materials_root
    if root is None:
        return {"status": "error", "message": "No materials folder is set."}
    files = sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    return {"status": "ok", "files": files, "count": len(files)}


def read_document(path: str) -> dict:
    """Reads one study material file and returns its text.

    Args:
        path: The file's relative path, exactly as returned by list_files.

    Returns:
        A dict with "text" (the file content, possibly truncated) and
        "truncated" (true if the text was cut to the maximum length).
    """
    try:
        file = resolve_safe_path(path)
    except PermissionError as e:
        return {"status": "error", "message": str(e)}

    if not file.is_file():
        return {"status": "error", "message": f"File not found: {path}"}
    suffix = file.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        return {"status": "error", "message": f"Unsupported file type: {suffix}"}

    try:
        if suffix == ".pdf":
            text = _read_pdf(file)
        elif suffix == ".pptx":
            text = _read_pptx(file)
        else:
            text = file.read_text(encoding="utf-8", errors="replace")
    except Exception as e:  # a corrupt file must not crash the agent
        return {"status": "error", "message": f"Could not read {path}: {e}"}

    if not text.strip():
        return {
            "status": "error",
            "message": (
                f"No text found in {path}. It may be a scanned PDF or slides "
                "made only of images. Skip this file."
            ),
        }

    truncated = len(text) > MAX_CHARS_PER_FILE
    if truncated:
        text = text[:MAX_CHARS_PER_FILE] + (
            f"\n\n[TRUNCATED: only the first {MAX_CHARS_PER_FILE} characters are shown.]"
        )

    rel = file.relative_to(_state.materials_root).as_posix()
    if rel not in _state.files_read:
        _state.files_read.append(rel)
    return {"status": "ok", "path": rel, "text": text, "truncated": truncated}


def save_study_guide(content: str) -> dict:
    """Saves the finished study guide (Markdown, in Hebrew) to the output folder.

    Args:
        content: The complete study guide in Markdown.

    Returns:
        A dict with "saved_to": the path of the saved file.
    """
    if not content or not content.strip():
        return {"status": "error", "message": "The study guide is empty."}
    # The file name is fixed by the program, never by the model, so the
    # model cannot write anywhere except the output folder.
    OUTPUT_DIR.mkdir(exist_ok=True)
    target = OUTPUT_DIR / _state.output_filename
    target.write_text(content, encoding="utf-8")
    _state.saved_path = target
    _state.saved_content = content
    return {"status": "ok", "saved_to": f"output/{target.name}"}


def _read_pdf(file: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(file)
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "").strip()
        if page_text:
            pages.append(f"--- Page {number} ---\n{page_text}")
    return "\n\n".join(pages)


def _read_pptx(file: Path) -> str:
    from pptx import Presentation

    presentation = Presentation(file)
    slides = []
    for number, slide in enumerate(presentation.slides, start=1):
        lines = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                lines.append(shape.text_frame.text.strip())
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    lines.append(" | ".join(cell.text for cell in row.cells))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"(Speaker notes) {notes}")
        if lines:
            slides.append(f"--- Slide {number} ---\n" + "\n".join(lines))
    return "\n\n".join(slides)


# Maps a tool name to its function. api_agent.py uses this to dispatch calls.
TOOL_FUNCTIONS = {
    "list_files": list_files,
    "read_document": read_document,
    "save_study_guide": save_study_guide,
}


# ---------------------------------------------------------------------------
# The unified result - both versions return this
# ---------------------------------------------------------------------------

@dataclass
class AgentResult:
    version: str                       # "API" or "ADK"
    guide: str                         # the study guide text ("" if none)
    output_path: Path | None           # where the guide was saved
    turns: int                         # number of model calls
    files_read: list[str]              # files read successfully
    seconds: float                     # wall-clock run time
    input_tokens: int | None = None    # None = not reported
    output_tokens: int | None = None
    total_tokens: int | None = None
    note: str = ""                     # e.g. "turn limit reached"


def finish_run(version: str, final_text: str, turns: int, seconds: float,
               usage: "TokenCounter", note: str = "") -> AgentResult:
    """Build the AgentResult. Used by both versions at the end of a run.

    If the model answered without calling save_study_guide, its final text is
    saved as the guide, so the run still produces a file.
    """
    if _state.saved_content is None and final_text.strip():
        save_study_guide(final_text)
        note = (note + "; " if note else "") + "model did not call save_study_guide, saved its final text"
    return AgentResult(
        version=version,
        guide=_state.saved_content or "",
        output_path=_state.saved_path,
        turns=turns,
        files_read=list(_state.files_read),
        seconds=round(seconds, 1),
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        total_tokens=usage.total_tokens,
        note=note,
    )


class TokenCounter:
    """Sums the usage_metadata that Gemini returns with every response.

    Both libraries expose the same google.genai usage_metadata object, so
    one counter serves both versions. Stays None if no usage was reported.
    """

    def __init__(self) -> None:
        self.input_tokens: int | None = None
        self.output_tokens: int | None = None
        self.total_tokens: int | None = None

    def add(self, usage) -> None:
        if usage is None:
            return
        self.input_tokens = (self.input_tokens or 0) + (usage.prompt_token_count or 0)
        # Output = visible answer + hidden "thinking" tokens (both are billed).
        self.output_tokens = (self.output_tokens or 0) + (usage.candidates_token_count or 0) \
            + (usage.thoughts_token_count or 0)
        self.total_tokens = (self.total_tokens or 0) + (usage.total_token_count or 0)
