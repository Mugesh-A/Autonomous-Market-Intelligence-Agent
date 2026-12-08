import argparse
import sys

import httpx
from ollama import ResponseError
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from config import KB
from harness.agent_loop import fixture_demo, investigate

SAMPLE_QUESTION = "Analyze current port congestion impacts on semiconductor shipping routes"


def main():
    parser = argparse.ArgumentParser(description="Investigate a local logistics Markdown graph.")
    parser.add_argument("question", nargs="?")
    parser.add_argument("--heavy", action="store_true", help="Use llama3.1:8b for final synthesis.")
    parser.add_argument("--demo", action="store_true", help="Replay the fixed semiconductor example offline.")
    args = parser.parse_args()
    if args.demo and (args.question or args.heavy):
        parser.error("--demo replays a fixed question. Use it by itself.")
    if not args.demo and not args.question:
        parser.error("Supply a question or --demo.")
    con = Console(highlight=False, markup=False)

    def trace(message):
        con.print(Text(message, style="cyan"))

    try:
        if not KB.is_dir() or not next(KB.rglob("*.md"), None):
            raise ValueError("Empty knowledge base. Run python crawler/sample_seed_data.py first.")
        if args.demo:
            trace("Offline fixture replay | semiconductor shipping and port congestion")
            answer = fixture_demo(trace)
        else:
            try:
                answer = investigate(args.question, trace, args.heavy)
            except (ConnectionError, ResponseError) as exc:
                missing = isinstance(exc, ConnectionError) or exc.status_code == 404
                if (not missing or args.heavy or args.question.strip().casefold() != SAMPLE_QUESTION.casefold()
                        or not (KB / "demo-chip-lane.md").is_file()):
                    raise
                trace("Local model unavailable | replaying the fixed synthetic example offline")
                answer = fixture_demo(trace)
        con.print(Panel(Text(answer), title="Intelligence brief"))
    except (ConnectionError, httpx.HTTPError, ResponseError, ValueError, OSError) as exc:
        con.print(Text(f"Query failed: {exc}", style="red"))
        con.print("Check ollama serve and ollama list. For the offline sample run python main.py --demo.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
