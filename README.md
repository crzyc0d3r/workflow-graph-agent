# workflow-graph-agent

An assistant-agent core rebuilt as an **explicit, inspectable workflow
graph** instead of orchestration logic buried inside a runtime.

Personal-agent gateways typically run a multi-stage loop -- channel
intake, routing, memory reads, tool execution, reply, memory write-back,
channel-matched delivery -- inside an opaque process you steer only
through a config file. This project takes the opposite stance, the same
one visual workflow builders take: **every routing decision, tool call,
and memory access is a declared node with declared edges.** The entire
agent is a JSON document you can read, diff, render as a diagram, and
watch execute node by node.

## What it does

`workflow.json` declares a 14-node / 17-edge agent core:

- **multi-channel triggers** (mock `telegram` and `slack` inbound),
- **short-term memory** (rolling window of recent turns) and
  **long-term memory** ("remember ..." facts), persisted to a local
  JSON store,
- a **router** that dispatches to a calculator tool, a clock tool, a
  long-term memory write, or an LLM chat reply,
- an **LLM node** that runs a deterministic offline mock by default, or
  any OpenAI-compatible endpoint if `OPENAI_API_KEY` is set (placeholder
  env var -- see below),
- **channel-matched outputs** that deliver the reply back to the
  originating channel only.

`engine.py` executes the graph (printing a node-by-node trace) or
exports it as a Mermaid diagram, so the orchestration you *run* is
always the orchestration you *see*.

## Code map

| File | Responsibility |
| --- | --- |
| `workflow.json` | The entire orchestration: node declarations, edges, routing conditions. Edit this to rewire the agent. |
| `engine.py` | Graph loader/validator, queue-based executor with conditional edges, execution trace, Mermaid exporter. |
| `nodes.py` | Node type implementations (trigger, transform, memory read/write, router, tools, LLM, output) + JSON memory store + AST-sandboxed calculator. |
| `requirements.txt` | Empty on purpose -- standard library only. |

## Architecture

(Equivalent to `python engine.py --export-mermaid`.)

```mermaid
flowchart TD
    trigger_telegram(["trigger: telegram"]) --> normalize
    trigger_slack(["trigger: slack"]) --> normalize
    normalize["normalize text"] --> memory_read_short["read short-term memory"]
    memory_read_short --> memory_read_long["read long-term memory"]
    memory_read_long --> router{router}
    router -->|calc| tool_calc["tool: calculator"]
    router -->|clock| tool_clock["tool: clock"]
    router -->|remember| memory_store_fact["write long-term fact"]
    router -->|chat| llm_chat["LLM reply (mock or API)"]
    tool_calc --> compose["compose reply"]
    tool_clock --> compose
    memory_store_fact --> compose
    llm_chat --> compose
    compose --> memory_write_turn["append turn to short-term memory"]
    memory_write_turn -->|telegram| out_telegram[["output: telegram"]]
    memory_write_turn -->|slack| out_slack[["output: slack"]]
```

## Run it

```bash
python engine.py --channel telegram --message "remember my badge code is 4921"
python engine.py --channel telegram --message "hello there"      # mock LLM uses the stored fact
python engine.py --channel slack --message "12 * (3 + 4)"        # calculator route
python engine.py --channel slack --message "what's the time?"    # clock route
python engine.py --export-mermaid                                # print the graph
```

Memory persists across runs in `.agent_memory.json` (gitignored); delete
the file to reset. Optional real LLM (never commit real keys):

```bash
export OPENAI_API_KEY=sk-...        # plus optionally OPENAI_BASE_URL, AGENT_MODEL
```

## Upstream projects

- [Sim](https://github.com/simstudioai/sim) -- the open-source visual
  workflow builder whose canvas-of-blocks model this project mirrors in
  minimal JSON-plus-Python form (self-hostable, works with local models
  via [Ollama](https://github.com/ollama/ollama)).
- [OpenClaw](https://github.com/openclaw/openclaw) -- the
  gateway-style personal agent whose core loop (multi-channel routing,
  persistent memory, tool execution) motivates the graph modeled here.
