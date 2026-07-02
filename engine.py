"""Execute (or export) the agent-core workflow graph.

The whole orchestration lives in workflow.json: nodes are declared, edges
are declared, routing conditions are declared. Nothing about how a
message flows through the agent is hidden inside runtime code -- you can
read the graph, print it as a Mermaid diagram, or watch the node-by-node
execution trace.

Usage:
    python engine.py --channel telegram --message "remember my badge code is 4921"
    python engine.py --channel slack --message "12 * (3 + 4)"
    python engine.py --channel telegram --message "what's the time?"
    python engine.py --channel slack --message "hello there"
    python engine.py --export-mermaid          # print the graph as Mermaid
"""

from __future__ import annotations

import argparse
import json
import os
from collections import deque

from nodes import NODE_TYPES

HERE = os.path.dirname(os.path.abspath(__file__))


def load_workflow(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        wf = json.load(fh)
    ids = {n["id"] for n in wf["nodes"]}
    for edge in wf["edges"]:
        assert edge["from"] in ids and edge["to"] in ids, f"bad edge {edge}"
    return wf


def run(wf: dict, channel: str, message: str, show_trace: bool = True) -> dict:
    nodes = {n["id"]: n for n in wf["nodes"]}
    ctx = {"message": message, "channel": channel}

    start = next(n["id"] for n in wf["nodes"]
                 if n["type"] == "trigger" and n["config"]["channel"] == channel)
    queue = deque([start])
    step = 0
    while queue:
        node_id = queue.popleft()
        node = nodes[node_id]
        handler = NODE_TYPES[node["type"]]
        note = handler(node.get("config", {}), ctx)
        step += 1
        if show_trace:
            print(f"  {step:>2}. [{node['type']:<12}] {node_id:<18} {note}")
        for edge in wf["edges"]:
            if edge["from"] != node_id:
                continue
            if "when" in edge and edge["when"] != ctx.get("route"):
                continue
            if "when_channel" in edge and edge["when_channel"] != ctx["channel"]:
                continue
            queue.append(edge["to"])
    return ctx


def export_mermaid(wf: dict) -> str:
    lines = ["flowchart TD"]
    shapes = {"trigger": ("([", "])"), "router": ("{", "}"),
              "output": ("[[", "]]")}
    for node in wf["nodes"]:
        left, right = shapes.get(node["type"], ("[", "]"))
        label = f"{node['id']}<br/><i>{node['type']}</i>"
        lines.append(f"    {node['id']}{left}\"{label}\"{right}")
    for edge in wf["edges"]:
        cond = edge.get("when") or edge.get("when_channel")
        arrow = f"-->|{cond}|" if cond else "-->"
        lines.append(f"    {edge['from']} {arrow} {edge['to']}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workflow", default=os.path.join(HERE, "workflow.json"))
    ap.add_argument("--channel", choices=("telegram", "slack"),
                    default="telegram")
    ap.add_argument("--message", help="inbound message text")
    ap.add_argument("--export-mermaid", action="store_true",
                    help="print the workflow graph as a Mermaid diagram")
    ap.add_argument("--quiet", action="store_true", help="hide the trace")
    args = ap.parse_args()

    wf = load_workflow(args.workflow)
    if args.export_mermaid:
        print(export_mermaid(wf))
        return
    if not args.message:
        raise SystemExit("provide --message (or --export-mermaid)")

    print(f"workflow '{wf['name']}': {len(wf['nodes'])} nodes, "
          f"{len(wf['edges'])} edges")
    run(wf, args.channel, args.message, show_trace=not args.quiet)


if __name__ == "__main__":
    main()
