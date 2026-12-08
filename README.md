# Logistics agent harness

Query a local graph of Markdown reports with Ollama. The agent searches literal text, opens evidence, follows relative links, and produces a brief with source filenames. No embedding model, index build, or vector database is required.

## Quick start

Run from this directory with Python 3.11 or newer. On Linux or WSL2:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python crawler/sample_seed_data.py
python main.py --demo
```

On native Windows use PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python crawler/sample_seed_data.py
.\.venv\Scripts\python main.py --demo
```

The offline replay follows three reports from the **fictional March 3, 2025 snapshot**. The seed generator refreshes twelve reserved `demo-*.md` files in `knowledge_base/`. For a live-only analysis, move the demo files out of that folder before querying. The CLI uses Rich to display each lookup's goal, exact native command or Windows operation, and the final brief.

## Run the local agent

To open the web interface, run `python web.py` from the active virtual environment and visit [the local research desk](http://127.0.0.1:8765/). Start the Ollama server and pull the primary model as described below for custom questions.

Install [Ollama](https://ollama.com/download). In a Linux/WSL2 terminal start one server with a single inference slot and a single resident model:

```bash
OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
```

On Windows, quit an existing Ollama tray instance before starting a server with custom settings:

```powershell
$env:OLLAMA_NUM_PARALLEL = "1"
$env:OLLAMA_MAX_LOADED_MODELS = "1"
ollama serve
```

In a second terminal, activate the virtual environment (or use its Python executable explicitly). Run the server and Python on the same side of WSL2 so the client can use `127.0.0.1:11434`.

```bash
ollama pull qwen2.5-coder:3b
python crawler/sample_seed_data.py
python main.py "Analyze current port congestion impacts on semiconductor shipping routes"
ollama ps
```

The exact sample question falls back to the labeled fixture replay if the server or model is missing and the sample graph is present. Other questions require Ollama. To exercise autonomous exploration, check for numbered model-selected steps. For example, try `python main.py "How does the inventory buffer compare with a missed sailing?"`.

The primary model runs with `temperature=0.1`, `num_ctx=4096`, and `num_predict=1024`. Check the PROCESSOR column in `ollama ps` during or just after a query to verify full GPU residency on your driver and available VRAM. Concurrent desktop workloads affect placement and latency. [Ollama memory and GPU guidance](https://docs.ollama.com/faq)

For optional 8B synthesis:

```bash
ollama pull llama3.1:8b
python main.py --heavy "Which carrier actions would protect production continuity?"
```

The 3B model handles every lookup. The harness unloads it before requesting the 8B final answer. Expect CPU offload and slower generation with 4 GB of VRAM.

## Harvest pages

```bash
python -m playwright install chromium
# On Linux hosts missing browser libraries, use python -m playwright install --with-deps chromium.
python -m crawler.logistics_spider https://www.portofrotterdam.com/en/news-and-press-releases --pages 12 --topic "port operations"
```

Replace the example seed with a site you have permission to crawl. Multiple seed URLs are supported. To use installed Google Chrome, set `CHROMIUM_CHANNEL=chrome` (PowerShell: `$env:CHROMIUM_CHANNEL = "chrome"`). The spider respects Scrapy robots rules for scheduled pages, follows links on seed hostnames, limits depth to three and schedules at most the specified page count. It drops images, media and fonts, and extracts text after DOMContentLoaded. Late-loading widgets may need site-specific waits.

Rendered HTML is staged on disk. At the end of the crawl, each captured target gets a stable URL-derived filename. The spider rewrites anchors to successfully captured pages, keeps other HTTP(S) links absolute, and publishes each file by atomic replacement. Frontmatter stores source URL, UTC scrape time and topic. Scrape time describes collection, not the event date.

## Memory on a 16 GB laptop

Run harvesting and inference sequentially. Scrapy admits two concurrent requests. Chromium uses one context, up to two pages, a renderer-process limit of two, and a 256 MiB V8 old-space setting. The spider rejects rendered documents over 2 MiB and stores up to 256 KiB of Markdown per page. On supported Unix platforms the Scrapy Playwright memory extension checks process usage every five seconds and initiates shutdown at 6 GiB. Windows lacks Scrapy's Unix memory monitor. The browser flags and periodic checks are soft controls. [Scrapy Playwright documentation](https://github.com/scrapy-plugins/scrapy-playwright)

For a **hard aggregate crawl limit** on Linux with systemd and delegated memory controls, run:

```bash
systemd-run --user --scope -p MemoryMax=8G -p MemorySwapMax=0 "$PWD/.venv/bin/python" -m crawler.logistics_spider https://www.portofrotterdam.com/en/news-and-press-releases --pages 12
```

The kernel can stop the crawl at the limit. On WSL2 you can also bound the entire VM by setting `memory=8GB` in the `[wsl2]` section of `%UserProfile%\.wslconfig` and restarting WSL after saving your work. This setting applies to all WSL2 tasks. Neither configuration limits unrelated Windows applications.

## Execution boundary

- `config.py` anchors the repository to the project directory and holds the model and hardware settings.
- `harness/sandbox_tools.py` exposes literal, case-insensitive grep (up to 15 matching lines), basename glob search (15 files), and 1-based inclusive reads (80 lines). Linux/WSL2 executes fixed argument arrays for grep, find, and head. Native Windows uses Python. Each input file must be a regular, single-link Markdown file within the repository. Absolute paths, traversal, symlinks and Windows reparse points are rejected.
- `harness/agent_loop.py` starts with a directory listing and allows up to five model-selected steps. Ollama constrains actions to a JSON schema. The harness validates each action, feeds errors back to the planner, and rejects repeat lookups. One final model call receives evidence from successful reads. The application appends the names of the reports it actually read. Each call rebuilds its prompt within a conservative UTF-8 byte budget, reserving 1,024 tokens for generation and 256 for the chat template. Long excerpts retain their beginning and end.
- The model can request only these read-only operations. Keep write access to the graph with trusted local users. Run queries against a stable graph. The path checks assume another process cannot swap a validated file or directory during a lookup. Model-written citations and inferences should be checked against the named reports.
