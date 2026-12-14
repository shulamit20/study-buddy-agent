"""
api_agent.py - VERSION 1: Gemini API directly, with a HAND-WRITTEN harness.

The "harness" is everything around the model that turns it into an agent:
  1. THE LOOP            - keep calling the model until it is done
  2. TOOL EXECUTION      - when the model asks for a tool, run the real function
  3. HISTORY MANAGEMENT  - keep the whole conversation and resend it every turn
  4. TURN LIMIT          - stop a model that never finishes
  (+ error handling and retries)

In this file all four are explicit Python code. Look for the
"HARNESS:" comments. In adk_agent.py the same four jobs are done inside the
ADK library, and you will not see them in the code.

The model itself is stateless: every call gets the FULL history, and every
call returns either text or a request to call a function (function_call).
"""

from __future__ import annotations

import time
from typing import Callable

from google import genai
from google.genai import types

import shared

VERSION = "API"
OUTPUT_FILENAME = "study_guide_api.md"


# ---------------------------------------------------------------------------
# Tool declarations - written BY HAND as JSON Schema
# ---------------------------------------------------------------------------
# The model never sees our Python code. It only sees these declarations:
# a name, a description, and a JSON Schema of the parameters. From them it
# decides which tool to call and with which arguments.
# (In adk_agent.py, ADK generates exactly this from the function signature
# and docstring in shared.py.)

TOOL_DECLARATIONS = [
    types.FunctionDeclaration(
        name="list_files",
        description=(
            "Lists the study material files available in the materials folder. "
            "Returns relative paths that can be passed to read_document."
        ),
        parameters_json_schema={"type": "object", "properties": {}},
    ),
    types.FunctionDeclaration(
        name="read_document",
        description="Reads one study material file and returns its text.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "The file's relative path, exactly as returned by list_files.",
                }
            },
            "required": ["path"],
        },
    ),
    types.FunctionDeclaration(
        name="save_study_guide",
        description="Saves the finished study guide (Markdown, in Hebrew) to the output folder.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "The complete study guide in Markdown.",
                }
            },
            "required": ["content"],
        },
    ),
]


def _make_config() -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=shared.SYSTEM_INSTRUCTION,
        tools=[types.Tool(function_declarations=TOOL_DECLARATIONS)],
        # VERY IMPORTANT: turn OFF automatic function calling.
        # With it on, google-genai would run the tools and loop for us,
        # i.e. the library would be the harness. We want the loop in OUR code.
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )


# ---------------------------------------------------------------------------
# HARNESS: retry with backoff + timeout (free-tier protection)
# ---------------------------------------------------------------------------

def _generate_with_retry(client: genai.Client, contents: list[types.Content],
                         config: types.GenerateContentConfig,
                         on_status: Callable[[str], None]) -> types.GenerateContentResponse:
    """Call the model; on 429/503/timeout ask the shared RetryPolicy what to do.

    Each call already has a timeout (shared.http_options), so a stalled
    connection raises instead of hanging forever. The policy decides whether
    to wait and retry or to stop (e.g. the daily quota is used up).
    (adk_agent.py plugs the same policy into ADK's model class.)
    """
    policy = shared.RetryPolicy()
    while True:
        try:
            return client.models.generate_content(
                model=shared.MODEL_NAME, contents=contents, config=config
            )
        except Exception as error:
            plan = policy.plan(error)      # may raise a clear quota/timeout error
            if plan is None:
                raise                       # not retryable / out of retries
            on_status(f"[API] {plan.reason} - retrying in {plan.wait_seconds:.0f}s "
                      f"(retry {policy.retries + policy.timeouts})")
            time.sleep(plan.wait_seconds)


# ---------------------------------------------------------------------------
# HARNESS: tool execution
# ---------------------------------------------------------------------------

def _execute_tool(name: str, args: dict) -> dict:
    """Run the Python function the model asked for, and never crash.

    Any failure (unknown tool, wrong arguments, an exception inside the tool)
    becomes an error dict that is sent back to the model as the
    function_response, so the model can see what went wrong and adapt.
    """
    function = shared.TOOL_FUNCTIONS.get(name)
    if function is None:
        return {"status": "error", "message": f"Unknown tool: {name}"}
    try:
        return function(**args)
    except Exception as e:
        return {"status": "error", "message": f"Tool {name} failed: {type(e).__name__}: {e}"}


# ---------------------------------------------------------------------------
# The agent
# ---------------------------------------------------------------------------

def run_api_agent(materials_folder: str,
                  on_status: Callable[[str], None] = print) -> shared.AgentResult:
    """Run the agent with the hand-written harness. Returns an AgentResult.

    on_status receives progress lines (turns, retries) - print for the CLI,
    the status box in Streamlit.
    """
    shared.check_api_key()
    shared.start_run(materials_folder, OUTPUT_FILENAME)

    # genai.Client() reads GOOGLE_API_KEY / GEMINI_API_KEY from the environment.
    # http_options carries the request timeout and the optional NetFree SSL setup.
    client = genai.Client(http_options=shared.http_options())
    config = _make_config()
    usage = shared.TokenCounter()
    started = time.perf_counter()

    # HARNESS: message-history management.
    # `contents` IS the conversation. It starts with the user's request and
    # grows every turn: model turn, tool results, model turn, ...
    # The whole list is sent on every call, because the model remembers nothing.
    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part(text=shared.INITIAL_USER_MESSAGE)])
    ]

    final_text = ""
    note = ""
    turns = 0

    # HARNESS: the loop + the turn limit.
    # Each iteration = one model call. At most MAX_TURNS calls.
    while turns < shared.MAX_TURNS:
        turns += 1
        response = _generate_with_retry(client, contents, config, on_status)
        usage.add(response.usage_metadata)

        if not response.candidates or response.candidates[0].content is None:
            note = "model returned no content"
            break
        model_turn = response.candidates[0].content

        # HARNESS: history - append the model's turn exactly as received.
        # (It may include hidden "thought signatures" that Gemini needs back
        # on the next call, so we keep the original Content object.)
        contents.append(model_turn)

        function_calls = response.function_calls or []
        on_status(f"[API] turn {turns}: "
                  + (", ".join(_describe_call(c) for c in function_calls) or "text answer"))

        # Stop condition: a text-only answer means the agent is done.
        if not function_calls:
            final_text = response.text or ""
            break

        # HARNESS: tool execution - run every requested function and
        # wrap each result as a function_response part.
        response_parts = []
        for call in function_calls:
            result = _execute_tool(call.name, dict(call.args or {}))
            response_parts.append(
                types.Part.from_function_response(name=call.name, response=result, id=call.id)
            )

        # HARNESS: history - the tool results go back as the next "user" turn.
        contents.append(types.Content(role="user", parts=response_parts))
    else:
        # The while-loop ended without `break`: the model never finished.
        note = f"turn limit reached ({shared.MAX_TURNS})"

    seconds = time.perf_counter() - started
    return shared.finish_run(VERSION, final_text, turns, seconds, usage, note)


def _describe_call(call: types.FunctionCall) -> str:
    """Short log text for a function_call, e.g. read_document(stack.md)."""
    args = dict(call.args or {})
    if "path" in args:
        return f"{call.name}({args['path']})"
    if "content" in args:
        return f"{call.name}({len(str(args['content']))} chars)"
    return f"{call.name}()"


if __name__ == "__main__":
    import sys

    result = run_api_agent(sys.argv[1] if len(sys.argv) > 1 else "sample_materials")
    print(f"Saved to {result.output_path} after {result.turns} turns.")
