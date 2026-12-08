"""Start the local logistics query interface with python web.py."""
import argparse
import html
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import httpx
from ollama import ResponseError

from config import PRIMARY_MODEL
from harness.agent_loop import fixture_demo, investigate
from main import SAMPLE_QUESTION


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Logistics intelligence</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f3ef;color:#192c30;font:16px/1.55 Inter,Segoe UI,sans-serif}
header{background:#152f33;color:#f8f6ee;padding:16px max(5vw,24px);font-weight:600}
main{max-width:840px;margin:7vh auto;padding:0 24px}h1{font:normal clamp(36px,6vw,62px)/1.1 Georgia,serif;margin:0 0 28px}
form,section{background:white;padding:clamp(18px,4vw,34px);border:1px solid #cdd4cf;border-radius:10px;margin-bottom:18px}
label{font-weight:650}textarea{display:block;width:100%;margin:10px 0 18px;border:1px solid #91a19b;border-radius:5px;padding:12px;font:inherit;resize:vertical}
button{border:0;border-radius:5px;padding:11px 18px;background:#155b50;color:white;font:600 15px Inter,Segoe UI,sans-serif;cursor:pointer}
button:disabled{opacity:.65}h2{font:normal 29px Georgia,serif;margin:0 0 16px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}
details pre{font:13px/1.6 Consolas,monospace}summary{cursor:pointer}small{display:block;margin-top:12px;color:#52625e}
</style><header>Logistics / Market intelligence</header><main><h1>Research desk</h1>
<form method="post" action="/" onsubmit="this.querySelector('button').disabled=true;this.querySelector('button').textContent='Investigating…'">
<label for="q">Research question</label><textarea id="q" name="q" rows="3" required>QUESTION</textarea>
<button type="submit">Run investigation</button><small>The sample question supports offline replay. Custom questions use local Ollama.</small>
</form>RESULT</main></html>"""

SLOT = threading.Lock()


class Desk(BaseHTTPRequestHandler):
    def page(self, question=SAMPLE_QUESTION, result="", status=200):
        body = PAGE.replace("RESULT", result).replace("QUESTION", html.escape(question), 1).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.page()
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/":
            return self.send_error(404)
        address = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != address or self.headers.get("Origin") not in (None, "http://" + address):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_error(400)
        if not 0 < length <= 4096:
            return self.send_error(413)
        question = parse_qs(self.rfile.read(length).decode("utf-8", "replace")).get("q", [""])[0].strip()
        if not SLOT.acquire(blocking=False):
            return self.page(question, "<section>An investigation is already running. Try again shortly.</section>", 429)
        trace = []
        try:
            try:
                answer = investigate(question, trace.append)
                title = "Intelligence brief"
            except (ConnectionError, ResponseError) as exc:
                if question.casefold() != SAMPLE_QUESTION.casefold() or (isinstance(exc, ResponseError) and exc.status_code != 404):
                    raise
                answer = fixture_demo(trace.append)
                title = "Offline sample brief"
        except (OSError, ValueError, httpx.HTTPError, ResponseError) as exc:
            if isinstance(exc, (ConnectionError, httpx.ConnectError)):
                detail = ("Start Ollama on this computer with ollama serve. In a second terminal, "
                          f"run ollama pull {PRIMARY_MODEL}, then submit your question again.")
            elif isinstance(exc, ResponseError) and exc.status_code == 404:
                detail = f"Download the local model with ollama pull {PRIMARY_MODEL}, then retry."
            else:
                detail = str(exc)
            return self.page(question, "<section><h2>Query unavailable</h2><pre>" + html.escape(detail) + "</pre></section>", 503)
        finally:
            SLOT.release()
        self.page(question, f"<section><h2>{title}</h2><pre>{html.escape(answer)}</pre>"
                  "<details><summary>Tool activity</summary><pre>" + html.escape("\n".join(trace)) + "</pre></details></section>")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Desk) as server:
        server.serve_forever()
