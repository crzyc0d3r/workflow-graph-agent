"""Node implementations for the workflow-graph agent core.

Every node is a plain function `handler(config, ctx) -> note` that reads
and mutates the shared context dict and returns a short human-readable
note for the execution trace. Registering a new node type is one entry
in NODE_TYPES -- the graph in workflow.json decides how nodes are wired.
"""

from __future__ import annotations

import ast
import datetime
import json
import operator
import os
import re

MEMORY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           ".agent_memory.json")
SHORT_TERM_LIMIT = 20

# ------------------------------------------------------------- memory io

def _load_memory() -> dict:
    if os.path.exists(MEMORY_PATH):
        with open(MEMORY_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {"short": [], "long": []}


def _save_memory(mem: dict) -> None:
    with open(MEMORY_PATH, "w", encoding="utf-8") as fh:
        json.dump(mem, fh, indent=2)


# ------------------------------------------------------------ safe calc

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def safe_eval(expr: str):
    """Evaluate arithmetic only -- numbers, + - * / % ** and parentheses."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("unsupported expression")
    return ev(ast.parse(expr, mode="eval"))


# ----------------------------------------------------------------- nodes

def trigger(config, ctx):
    ctx["channel"] = config["channel"]
    return f"message received on #{config['channel']}"


def transform(config, ctx):
    if config["op"] == "normalize":
        ctx["text"] = " ".join(ctx["message"].split())
        return f"normalized to {ctx['text']!r}"
    if config["op"] == "compose":
        ctx["reply"] = ctx.get("draft_reply", "(no reply produced)")
        return "final reply composed"
    raise ValueError(f"unknown transform op {config['op']}")


def memory_read(config, ctx):
    mem = _load_memory()
    key = "short_memory" if config["kind"] == "short" else "long_memory"
    ctx[key] = mem[config["kind"]]
    return f"loaded {len(ctx[key])} {config['kind']}-term item(s)"


def router(config, ctx):
    text = ctx["text"]
    lowered = text.lower()
    if lowered.startswith("remember "):
        ctx["route"] = "remember"
    elif re.fullmatch(r"[0-9\s+\-*/().%]+", text) and any(c.isdigit() for c in text):
        ctx["route"] = "calc"
    elif "time" in lowered or "date" in lowered:
        ctx["route"] = "clock"
    else:
        ctx["route"] = "chat"
    return f"routed to '{ctx['route']}'"


def tool(config, ctx):
    if config["tool"] == "calc":
        try:
            result = safe_eval(ctx["text"])
            ctx["draft_reply"] = f"{ctx['text']} = {result}"
        except (ValueError, SyntaxError, ZeroDivisionError) as exc:
            ctx["draft_reply"] = f"could not evaluate {ctx['text']!r}: {exc}"
        return "ran calculator"
    if config["tool"] == "clock":
        now = datetime.datetime.now(datetime.timezone.utc)
        ctx["draft_reply"] = now.strftime("It is %H:%M UTC on %A, %d %B %Y.")
        return "ran clock"
    raise ValueError(f"unknown tool {config['tool']}")


def llm(config, ctx):
    if os.environ.get("OPENAI_API_KEY"):
        ctx["draft_reply"] = _real_llm(ctx)
        return "LLM reply (remote model)"
    facts = ctx.get("long_memory", [])
    turns = ctx.get("short_memory", [])
    parts = [f"You said: {ctx['text']!r}."]
    if facts:
        parts.append("Things I remember: " + "; ".join(facts[-3:]) + ".")
    parts.append(f"(mock model; {len(turns)} prior turn(s) in short-term memory)")
    ctx["draft_reply"] = " ".join(parts)
    return "LLM reply (offline mock)"


def _real_llm(ctx):
    """Optional OpenAI-compatible call (env: OPENAI_API_KEY, OPENAI_BASE_URL,
    AGENT_MODEL). Kept tiny on purpose."""
    import urllib.request
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    system = ("You are a concise personal assistant. Known facts: "
              + "; ".join(ctx.get("long_memory", [])[-10:]))
    body = json.dumps({
        "model": os.environ.get("AGENT_MODEL", "gpt-4o-mini"),
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": ctx["text"]}],
    }).encode()
    req = urllib.request.Request(
        f"{base}/chat/completions", data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    return data["choices"][0]["message"]["content"].strip()


def memory_write(config, ctx):
    mem = _load_memory()
    if config["kind"] == "long":
        fact = ctx["text"][len("remember "):].strip()
        mem["long"].append(fact)
        ctx["draft_reply"] = f"Noted. I'll remember: {fact}"
        note = f"stored long-term fact {fact!r}"
    else:
        mem["short"].append({"channel": ctx["channel"], "user": ctx["text"],
                             "assistant": ctx.get("reply", "")})
        mem["short"] = mem["short"][-SHORT_TERM_LIMIT:]
        note = "appended turn to short-term memory"
    _save_memory(mem)
    return note


def output(config, ctx):
    if ctx["channel"] != config["channel"]:
        return f"skipped (#{config['channel']} is not the origin channel)"
    print(f"[{config['channel']}] {ctx['reply']}")
    return f"delivered reply to #{config['channel']}"


NODE_TYPES = {
    "trigger": trigger,
    "transform": transform,
    "memory_read": memory_read,
    "router": router,
    "tool": tool,
    "llm": llm,
    "memory_write": memory_write,
    "output": output,
}
