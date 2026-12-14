"""
app.py - a simple Streamlit UI.

    streamlit run app.py

This file only draws the screen. All the logic comes from main.py
(run_agents, comparison_rows, describe_error) - the same functions the CLI
uses - so the UI could later be replaced (e.g. with React) without touching
the agent code.

Why a background thread?
Streamlit re-runs this whole script on every interaction, and if a rerun
arrives while the script is still running, Streamlit stops it and replays
the last button click. Running the agent directly under `if st.button(...)`
can therefore start it TWICE from a single click. So the click only starts a
Job in a background thread; reruns just look at the job's progress and can
never start it again.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import streamlit as st

import shared
from main import comparison_rows, describe_error, run_agents


@dataclass
class Job:
    """One agent run, executed in a background thread."""
    folder: str
    mode: str
    messages: list[str] = field(default_factory=list)
    results: dict | None = None
    error: str | None = None
    done: bool = False

    def start(self) -> None:
        threading.Thread(target=self._work, daemon=True).start()

    def _status(self, message: str) -> None:
        print(f"  {message}")           # terminal log, as in the CLI
        self.messages.append(message)   # shown in the UI status box

    def _work(self) -> None:
        try:
            self.results = run_agents(self.folder, self.mode, on_status=self._status)
        except Exception as e:          # turn any failure into a message for the UI
            self.error = describe_error(e)
            print(f"  Error: {self.error}")
        finally:
            self.done = True


st.set_page_config(page_title="Study Buddy Agent", page_icon="📚", layout="wide")
st.title("📚 Study Buddy Agent")
st.caption(f"Model: `{shared.MODEL_NAME}` · max {shared.MAX_TURNS} turns per run · "
           f"{shared.MODEL_TIMEOUT_SECONDS}s timeout per model call")

job: Job | None = st.session_state.get("job")
running = job is not None and not job.done

folder = st.text_input("Materials folder", value="sample_materials", disabled=running)
mode_label = st.radio("Version", ["API", "ADK", "Both"], horizontal=True, index=2,
                      disabled=running)
# Disabled while a job runs, and checked again in code: even a click that
# Streamlit replays after an interrupted rerun cannot start a second run.
if st.button("Run", type="primary", disabled=running) and not running:
    job = Job(folder=folder, mode=mode_label.lower())
    st.session_state["job"] = job
    job.start()
    st.rerun()       # redraw at once with the controls disabled


@st.fragment(run_every=1.0)
def show_progress() -> None:
    """Redrawn every second while the job runs (only this part of the page)."""
    current: Job | None = st.session_state.get("job")
    if current is None:
        return
    if current.done:         # the job just finished: redraw the whole page once
        st.rerun(scope="app")
    with st.status("The agent is working...", expanded=True):
        for message in current.messages:
            st.write(message)


def show_guide(text: str) -> None:
    """Render the Hebrew guide right-to-left."""
    # Blank lines around the content let Markdown render inside the <div>.
    st.markdown(f'<div dir="rtl">\n\n{text}\n\n</div>', unsafe_allow_html=True)


def show_result(result: shared.AgentResult) -> None:
    if result.note:
        st.warning(result.note)
    if result.guide:
        show_guide(result.guide)
    else:
        st.info("No study guide was produced.")


if running:
    show_progress()
elif job is not None:
    # Finished: the run log (collapsed), then the error or the results.
    with st.expander("Run log", expanded=job.error is not None):
        for message in job.messages:
            st.write(message)
    if job.error:
        st.error(job.error)
    elif job.results:
        if len(job.results) == 1:
            show_result(next(iter(job.results.values())))
        else:
            # "Both" mode: one tab per version, comparison table below.
            tabs = st.tabs([f"{version} guide" for version in job.results])
            for tab, result in zip(tabs, job.results.values()):
                with tab:
                    show_result(result)
        st.subheader("Comparison")
        st.table(comparison_rows(job.results))
