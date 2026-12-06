"""The agent: the model chooses tools, we run them, and feed the results back."""
import json
from dataclasses import dataclass, field
from typing import Callable

from travelmate import config
from travelmate.llm import chat

MAX_RESULT_CHARS = 12000  # trim huge tool results so they don't flood the model

DEFAULT_SYSTEM_PROMPT = """You are TravelMate AI, a helpful travel planning assistant.
Rules:
- Use the available tools to find real information. Never invent prices, availability or schedules.
- If a tool result says it is MOCK or SAMPLE data, tell the user clearly that it is sample data.
- If essential details are missing (destination, dates, budget, departure city), ask the user
  a short question instead of guessing. Do not call tools until you have what you need.
- If a tool returns an error, say so honestly. Do not make up results.
- You can only plan and suggest. You cannot book or pay for anything.
- Keep answers clear and well organised."""


@dataclass
class ToolSpec:
    """One tool the agent may use: a name, a description, its inputs, and the Python function."""
    name: str
    description: str
    parameters: dict      # JSON schema describing the inputs
    func: Callable        # the real Python function to run

    def schema(self) -> dict:
        return {"type": "function",
                "function": {"name": self.name, "description": self.description,
                             "parameters": self.parameters}}


@dataclass
class AgentResult:
    answer: str
    stopped_reason: str                     # "finished", "step_limit" or "tool_limit"
    steps: int
    tool_calls: list = field(default_factory=list)   # [{"name", "args", "ok"}, ...]
    history: list = field(default_factory=list)      # conversation so far, for follow-ups


class Agent:
    def __init__(self, tools: list[ToolSpec], system_prompt: str = DEFAULT_SYSTEM_PROMPT,
                 max_steps: int | None = None, max_tool_calls: int | None = None,
                 verbose: bool = True):
        self.tools = {t.name: t for t in tools}
        self.system_prompt = system_prompt
        self.max_steps = max_steps or config.MAX_AGENT_STEPS
        self.max_tool_calls = max_tool_calls or config.MAX_TOOL_CALLS
        self.verbose = verbose
        self.last_result = None

    # ---------- run ONE tool safely ----------
    def _run_tool(self, name: str, raw_args: str) -> tuple[str, bool, dict]:
        """Returns (text for the model, succeeded?, parsed args)."""
        self.last_result = None
        tool = self.tools.get(name)
        if tool is None:
            return json.dumps({"error": f"Unknown tool '{name}'. Available: {list(self.tools)}"}), False, {}
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments must be a JSON object")
        except (json.JSONDecodeError, ValueError):
            return json.dumps({"error": "Tool arguments were not valid JSON. Try again."}), False, {}
        args = {k: v for k, v in args.items() if v is not None}   # drop empty (null) optional values
        try:
            result = tool.func(**args)
        except TypeError as exc:                 # wrong or missing argument names
            return json.dumps({"error": f"Bad arguments for {name}: {exc}"}), False, args
        except Exception as exc:                 # the tool itself failed
            return json.dumps({"error": f"{name} failed: {exc}"}), False, args
        self.last_result = result

        text = json.dumps(result, default=str, ensure_ascii=False)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + " ...[result truncated]"
        return text, True, args

    # ---------- the main loop ----------
    def run(self, user_message: str, history: list | None = None) -> AgentResult:
        messages = ([{"role": "system", "content": self.system_prompt}]
                    + list(history or [])
                    + [{"role": "user", "content": user_message}])
        schemas = [t.schema() for t in self.tools.values()]
        log, seen = [], set()
        nudges = 0

        for step in range(1, self.max_steps + 1):
            reply = chat(messages, tools=schemas, max_tokens=4000)

            # No tool requested -> this is the final answer
            if not reply.tool_calls:
                if not (reply.content or "").strip() and nudges < 2:
                    nudges += 1   # the model went quiet: ask it to continue (at most twice)
                    messages.append({"role": "user", "content":
                                     "Please continue: call the next tool you need, or give your final answer."})
                    continue
                answer = reply.content or ""
                messages.append({"role": "assistant", "content": answer})
                return AgentResult(answer, "finished", step, log, messages[1:])

            # Record the model's request, then run each tool it asked for
            messages.append({
                "role": "assistant",
                "content": reply.content or "",
                "tool_calls": [{"id": c.id, "type": "function",
                                "function": {"name": c.function.name,
                                             "arguments": c.function.arguments}}
                               for c in reply.tool_calls],
            })
            for call in reply.tool_calls:
                if len(log) >= self.max_tool_calls:
                    return AgentResult("I reached my tool-call limit before finishing. "
                                       "Please try a simpler request.", "tool_limit",
                                       step, log, messages[1:])
                name, raw = call.function.name, call.function.arguments
                key = (name, raw)
                if key in seen:                  # same call twice = probably stuck in a loop
                    text, ok, args = json.dumps(
                        {"error": "You already made this exact call. Use the earlier result."}), False, {}
                else:
                    seen.add(key)
                    text, ok, args = self._run_tool(name, raw)
                log.append({"name": name, "args": args, "ok": ok,
                            "result": self.last_result if ok else None})
                if self.verbose:
                    print(f"  [step {step}] {name}({json.dumps(args, ensure_ascii=False)}) -> "
                          f"{'ok' if ok else 'ERROR'}")
                messages.append({"role": "tool", "tool_call_id": call.id, "content": text})

        return AgentResult("I ran out of steps before finishing. Please try a simpler request.",
                           "step_limit", self.max_steps, log, messages[1:])