"""
adk_agent.py - VERSION 2: Google ADK (Agent Development Kit), READY-MADE harness.

Same instruction, same model, same three tools as api_agent.py, but there is
no loop here. Compare with api_agent.py and look for the
"ADK DOES FOR YOU:" comments:

  api_agent.py (by hand)                     ->  here (inside ADK)
  -----------------------------------------------------------------------
  FunctionDeclaration + JSON Schema          ->  generated from the function
                                                 signature + docstring
  disable automatic function calling + loop  ->  Runner.run_async runs the loop
  _execute_tool() + function_response parts  ->  ADK calls the function and
                                                 builds the function_response
  the `contents` history list                ->  Session (InMemorySessionService)
  `while turns < MAX_TURNS`                  ->  RunConfig(max_llm_calls=...)
  path check inside read_document            ->  also a before_tool_callback
  _generate_with_retry()                     ->  RetryingGemini (below): we
                                                 EXTEND ADK here - see why there
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, AsyncGenerator, Callable, Optional

from google.adk.agents import Agent
from google.adk.agents.invocation_context import LlmCallsLimitExceededError
from google.adk.agents.run_config import RunConfig
from google.adk.models.google_llm import Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types
from pydantic import Field

import shared

VERSION = "ADK"
OUTPUT_FILENAME = "study_guide_adk.md"
APP_NAME = "study_buddy"
USER_ID = "student"


# ---------------------------------------------------------------------------
# Callback: a guard that runs BEFORE every tool call
# ---------------------------------------------------------------------------
# ADK calls this with the tool and the arguments the model chose.
#   * return None  -> the tool runs normally
#   * return a dict -> the tool is SKIPPED and the dict is sent to the model
#                      as the tool's result (the function_response)
# Careful: return None, not {} - an empty dict also skips the tool.
# (The parameter names must be exactly tool, args, tool_context:
# ADK passes them by keyword.)

def block_outside_paths(tool: BaseTool, args: dict[str, Any],
                        tool_context: ToolContext) -> Optional[dict]:
    path = args.get("path")
    if path is None:
        return None  # this tool takes no path - let it run
    try:
        shared.resolve_safe_path(str(path))
    except PermissionError as e:
        print(f"  [ADK] callback blocked {tool.name}({path})")
        return {"status": "error", "message": str(e)}
    return None


# ---------------------------------------------------------------------------
# Extending the ready-made harness: retries
# ---------------------------------------------------------------------------
# ADK has a built-in retry (Gemini(retry_options=types.HttpRetryOptions(...))),
# but it decides by HTTP status code only: it cannot tell a per-minute 429
# (worth waiting for) from a DAILY-quota 429 (waiting is pointless), and it
# reports its waits only to a log. So we subclass ADK's Gemini model and wrap
# each model call with the SAME shared.RetryPolicy that api_agent.py uses.
# This is the normal way to customize a ready-made harness: ADK still runs the
# loop; we only replace one small piece of it.

class RetryingGemini(Gemini):
    """ADK's Gemini model + the shared retry policy + status messages."""

    on_status: Optional[Callable[[str], None]] = Field(default=None, exclude=True)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        policy = shared.RetryPolicy()
        while True:
            yielded = False
            try:
                async for response in super().generate_content_async(llm_request, stream):
                    yielded = True
                    yield response
                return
            except Exception as error:
                if yielded:
                    raise           # never retry after part of an answer was sent on
                plan = policy.plan(error)   # may raise a clear quota/timeout error
                if plan is None:
                    raise
                if self.on_status:
                    self.on_status(f"[ADK] {plan.reason} - retrying in "
                                   f"{plan.wait_seconds:.0f}s (retry {policy.retries + policy.timeouts})")
                await asyncio.sleep(plan.wait_seconds)


# ---------------------------------------------------------------------------
# The agent definition - declarative, no loop
# ---------------------------------------------------------------------------

def build_agent(on_status: Callable[[str], None] = print) -> Agent:
    # ADK creates the genai.Client itself, so the same http_options as in
    # api_agent.py (request timeout + optional NetFree SSL) go in client_kwargs.
    return Agent(
        name="study_buddy",
        model=RetryingGemini(
            model=shared.MODEL_NAME,
            client_kwargs={"http_options": shared.http_options()},
            on_status=on_status,
        ),
        instruction=shared.SYSTEM_INSTRUCTION,
        # ADK DOES FOR YOU: plain Python functions become tools. ADK reads the
        # name, the type hints and the docstring and builds the
        # FunctionDeclaration (JSON Schema) that api_agent.py writes by hand.
        tools=[shared.list_files, shared.read_document, shared.save_study_guide],
        before_tool_callback=block_outside_paths,
    )


# ---------------------------------------------------------------------------
# Running it: Runner + Session
# ---------------------------------------------------------------------------

async def _run(materials_folder: str, on_status: Callable[[str], None]) -> shared.AgentResult:
    shared.check_api_key()
    shared.start_run(materials_folder, OUTPUT_FILENAME)

    # ADK DOES FOR YOU: message-history management.
    # The Session stores every event (user message, model turns,
    # function_calls, function_responses). The Runner sends this history to
    # the model on each call - the `contents` list of api_agent.py.
    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=str(uuid.uuid4())
    )
    runner = Runner(agent=build_agent(on_status), app_name=APP_NAME,
                    session_service=session_service)

    # ADK DOES FOR YOU: the turn limit. Same MAX_TURNS as api_agent.py.
    run_config = RunConfig(max_llm_calls=shared.MAX_TURNS)

    message = types.Content(role="user", parts=[types.Part(text=shared.INITIAL_USER_MESSAGE)])
    usage = shared.TokenCounter()
    turns = 0
    final_text = ""
    note = ""
    started = time.perf_counter()

    # ADK DOES FOR YOU: THE LOOP and TOOL EXECUTION.
    # run_async calls the model, runs any requested tools, adds the
    # function_responses to the session, and calls the model again - until a
    # final text answer. We only *watch* the events it produces.
    try:
        async for event in runner.run_async(
            user_id=USER_ID, session_id=session.id,
            new_message=message, run_config=run_config,
        ):
            # Every model response carries usage_metadata; tool-result events
            # do not. So counting usage events = counting model calls (turns).
            if event.usage_metadata is not None and not event.partial:
                turns += 1
                usage.add(event.usage_metadata)
                calls = event.get_function_calls()
                on_status(f"[ADK] turn {turns}: "
                          + (", ".join(_describe_call(c) for c in calls) or "text answer"))
            if event.is_final_response() and event.content and event.content.parts:
                final_text = "".join(p.text or "" for p in event.content.parts if not p.thought)
    except LlmCallsLimitExceededError:
        note = f"turn limit reached ({shared.MAX_TURNS})"

    seconds = time.perf_counter() - started
    return shared.finish_run(VERSION, final_text, turns, seconds, usage, note)


def run_adk_agent(materials_folder: str,
                  on_status: Callable[[str], None] = print) -> shared.AgentResult:
    """Synchronous entry point (ADK itself is async)."""
    return asyncio.run(_run(materials_folder, on_status))


def _describe_call(call: types.FunctionCall) -> str:
    args = dict(call.args or {})
    if "path" in args:
        return f"{call.name}({args['path']})"
    if "content" in args:
        return f"{call.name}({len(str(args['content']))} chars)"
    return f"{call.name}()"


if __name__ == "__main__":
    import sys

    result = run_adk_agent(sys.argv[1] if len(sys.argv) > 1 else "sample_materials")
    print(f"Saved to {result.output_path} after {result.turns} turns.")
