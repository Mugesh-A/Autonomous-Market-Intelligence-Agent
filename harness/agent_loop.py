"""A fresh, budgeted two-message context per model call."""
import subprocess
from typing import Literal

from ollama import Client
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from config import MAX_STEPS, OPTIONS, PRIMARY_MODEL, SYNTHESIS_MODEL
from harness.prompts import FINAL, PLAN
from harness.sandbox_tools import Sandbox


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: Literal["grep", "find", "read", "finish"]
    goal: str = Field(default="", max_length=160)
    pattern: str = Field(default="", max_length=120)
    path: str = "."
    filename_pattern: str = "*.md"
    filepath: str = ""
    start_line: int = 1
    end_line: int = 80


def clip(value, size):
    data = value.encode("utf-8")
    if len(data) <= size:
        return value
    half = (size - 9) // 2
    return (data[:half].decode("utf-8", "ignore") + "\n[...]\n"
            + data[-half:].decode("utf-8", "ignore"))


def messages(system, question, observations):
    if not question.strip() or len(question.encode()) > 600:
        raise ValueError("Supply a question of 1 to 600 UTF-8 bytes.")
    prefix = "Question: " + question + "\nEvidence and tool history:\n"
    # Byte-level BPE uses at most one token per input byte. Leave 256 tokens
    # for the chat template/special tokens, plus the entire generation allowance.
    budget = OPTIONS["num_ctx"] - OPTIONS["num_predict"] - 256
    room = budget - len((system + prefix).encode())
    pieces = []
    for i, item in enumerate(reversed(observations)):
        remaining = len(observations) - i
        share = room if remaining == 1 else max(room // remaining, room // 3)
        piece = clip(item, share - 1)
        room -= len(piece.encode()) + 1
        pieces.append(piece)
    return [{"role": "system", "content": system},
            {"role": "user", "content": prefix + "\n".join(reversed(pieces))}]


def investigate(question, trace, heavy=False, client=None):
    client = client or Client(host="http://127.0.0.1:11434", timeout=180)
    box = Sandbox(trace)
    # Ground the first planner decision in real filenames, including on small models.
    messages(PLAN, question, [])
    trace("Step 1 | List available reports")
    history = ["Directory listing (up to 15 Markdown files):\n" + box.run_find("*.md")]
    seen = set()
    reads = []
    sources = []
    for step in range(2, MAX_STEPS + 1):
        response = client.chat(model=PRIMARY_MODEL, options=OPTIONS, format=Action.model_json_schema(),
                               messages=messages(PLAN, question, history))
        try:
            a = Action.model_validate_json(response.message.content or "")
            if a.tool == "finish":
                if reads:
                    break
                raise ValueError("Read a document before finishing.")
            trace(f"Step {step} | {a.goal or a.tool}")
            args = {"grep": (a.pattern, a.path), "find": (a.filename_pattern,),
                    "read": (a.filepath, a.start_line, a.end_line)}[a.tool]
            key = (a.tool, *args)
            if key in seen:
                raise ValueError("Already attempted. Follow a link or finish.")
            seen.add(key)
            tool = {"grep": box.run_grep, "find": box.run_find, "read": box.read_markdown_file}[a.tool]
            result = tool(*args)
            history.append(f"{key!r}\n{result}")
            if a.tool == "read" and result != "No lines.":
                reads.append(f"[{a.filepath}] lines {a.start_line}-{min(a.end_line, a.start_line + 79)}\n{result}")
                if a.filepath not in sources:
                    sources.append(a.filepath)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            detail = "Invalid JSON tool request." if isinstance(exc, ValidationError) else str(exc)
            trace(f"Tool feedback | {detail}")
            history.append("Tool feedback: " + detail)
    if not reads:
        return "Insufficient evidence. No document was read within the six-step limit."
    model = SYNTHESIS_MODEL if heavy else PRIMARY_MODEL
    trace(f"Synthesizing with {model}")
    if heavy:
        client.generate(model=PRIMARY_MODEL, prompt="", keep_alive=0)
    answer = client.chat(model=model, options=OPTIONS, messages=messages(FINAL, question, reads))
    brief = answer.message.content or "No synthesis returned."
    return brief + "\n\nReports read: " + ", ".join(sources)


def fixture_demo(trace):
    """Replay the documented sample question without running an LLM."""
    import re
    box = Sandbox(trace)
    hits = box.run_grep("port congestion", "demo-chip-lane.md")
    if ":" not in hits:
        raise ValueError("Generate the sample graph first.")
    root = hits.split(":", 1)[0]
    lane = box.read_markdown_file(root)
    links = re.findall(r"\]\((demo-[\w-]+\.md)\)", lane)
    hub = box.read_markdown_file(links[0])
    feeder_name = re.findall(r"\]\((demo-[\w-]+\.md)\)", hub)[0]
    feeder = box.read_markdown_file(feeder_name)
    reports = [(root, lane), (links[0], hub), (feeder_name, feeder)]
    return "Synthetic snapshot | 2025-03-03\n\n" + "\n\n".join(
        f"{doc.split(chr(10)*2)[1]} [{name}]" for name, doc in reports)
