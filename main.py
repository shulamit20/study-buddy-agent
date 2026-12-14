"""
main.py - command-line entry point.

    python main.py <materials_folder> --mode api|adk|both

The two functions run_agents() and comparison_rows() hold all the logic and
know nothing about the screen. Both this CLI and app.py (Streamlit) call
them, so a different UI (e.g. React behind an API) could call them too.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from google.genai import errors as genai_errors

import shared
from adk_agent import run_adk_agent
from api_agent import run_api_agent

MODES = ("api", "adk", "both")


# ---------------------------------------------------------------------------
# Logic (UI-independent)
# ---------------------------------------------------------------------------

# Only one run at a time: the tools share one run state (shared.py), and two
# parallel runs would also spend the free-tier quota twice.
_run_lock = threading.Lock()


def run_agents(materials_folder: str, mode: str = "both",
               on_status: Callable[[str], None] = print) -> dict[str, shared.AgentResult]:
    """Run one version or both. Returns {"API": result, "ADK": result}.

    on_status receives short progress messages - turns, retry waits,
    timeouts (print for the CLI, a status widget for Streamlit).
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    folder = Path(materials_folder).expanduser()
    if not folder.is_dir():
        raise NotADirectoryError(f"Materials folder not found: {folder.resolve()}")
    shared.check_api_key()

    if not _run_lock.acquire(blocking=False):
        raise RuntimeError("Another run is already in progress - wait for it to finish.")
    try:
        results: dict[str, shared.AgentResult] = {}
        if mode in ("api", "both"):
            on_status(f"Running API version (model: {shared.MODEL_NAME})...")
            results["API"] = run_api_agent(str(folder), on_status)
        if mode == "both":
            # Free tier: a short pause so the two versions don't hit the
            # per-minute quota together.
            on_status(f"Pausing {shared.PAUSE_BETWEEN_VERSIONS}s between versions (free-tier quota)...")
            time.sleep(shared.PAUSE_BETWEEN_VERSIONS)
        if mode in ("adk", "both"):
            on_status(f"Running ADK version (model: {shared.MODEL_NAME})...")
            results["ADK"] = run_adk_agent(str(folder), on_status)
        return results
    finally:
        _run_lock.release()


def _causes(error: BaseException):
    """The error and the errors it was raised from (ADK may wrap the original)."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        yield error
        error = error.__cause__ or error.__context__


def describe_error(error: BaseException) -> str:
    """A short, human explanation of any run error (for the CLI and the UI)."""
    for cause in _causes(error):
        if isinstance(cause, (shared.QuotaExhaustedError, shared.ModelTimeoutError)):
            return str(cause)
        if isinstance(cause, genai_errors.APIError):
            return "Gemini API error: " + describe_api_error(cause)
        if "CERTIFICATE_VERIFY_FAILED" in str(cause):
            return "SSL certificate error. On NetFree, set NETFREE_CA_CERT in .env (see README)."
    return f"{type(error).__name__}: {error}"


def describe_api_error(error: genai_errors.APIError) -> str:
    """A short explanation of a Gemini API error."""
    hints = {
        400: "check GOOGLE_API_KEY in .env (invalid key?)",
        403: "the key is not allowed to use this API/model",
        404: f"model '{shared.MODEL_NAME}' not found - check GEMINI_MODEL in .env",
        429: "free-tier quota exhausted even after retries - wait, or switch GEMINI_MODEL (see README)",
        503: "the model is still overloaded after retries - try again in a few minutes",
    }
    hint = hints.get(error.code, "")
    return f"{error.code} {error.status}: {error.message}" + (f" -> {hint}" if hint else "")


def comparison_rows(results: dict[str, shared.AgentResult]) -> list[dict[str, str]]:
    """One row per metric, one column per version - ready for any table widget."""

    def tokens(value: int | None) -> str:
        return "n/a" if value is None else f"{value:,}"

    metrics = {
        "Turns (model calls)": lambda r: str(r.turns),
        "Files read": lambda r: str(len(r.files_read)),
        "Time (s)": lambda r: f"{r.seconds:.1f}",
        "Input tokens": lambda r: tokens(r.input_tokens),
        "Output tokens": lambda r: tokens(r.output_tokens),
        "Total tokens": lambda r: tokens(r.total_tokens),
        "Output file": lambda r: r.output_path.name if r.output_path else "(none)",
    }
    # The "Note" row only when at least one version has a note (empty otherwise).
    if any(result.note for result in results.values()):
        metrics["Note"] = lambda r: r.note
    return [
        {"Metric": name, **{version: get(result) for version, result in results.items()}}
        for name, get in metrics.items()
    ]


# ---------------------------------------------------------------------------
# CLI presentation
# ---------------------------------------------------------------------------

def _print_table(rows: list[dict[str, str]]) -> None:
    columns = list(rows[0])
    widths = [max(len(c), *(len(r[c]) for r in rows)) for c in columns]
    line = "  ".join(c.ljust(w) for c, w in zip(columns, widths))
    print(line)
    print("-" * len(line))
    for row in rows:
        print("  ".join(row[c].ljust(w) for c, w in zip(columns, widths)))


def main() -> int:
    # Windows consoles may not default to UTF-8; Hebrew paths/messages need it.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Study Buddy agent: API vs ADK.")
    parser.add_argument("materials_folder", help="folder with md/txt/py/pdf/pptx files")
    parser.add_argument("--mode", choices=MODES, default="both", help="which version to run (default: both)")
    args = parser.parse_args()

    try:
        results = run_agents(args.materials_folder, args.mode,
                             on_status=lambda message: print(f"  {message}"))
    except (NotADirectoryError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error: {describe_error(e)}", file=sys.stderr)
        return 1

    print()
    for result in results.values():
        where = result.output_path or "(no file saved)"
        print(f"[{result.version}] study guide: {where}")
        print(f"[{result.version}] files read: {', '.join(result.files_read) or '(none)'}")
    print()
    _print_table(comparison_rows(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
