from pathlib import Path

PROJECT = Path(__file__).resolve().parent
KB = PROJECT / "knowledge_base"
PRIMARY_MODEL = "qwen2.5-coder:3b"
SYNTHESIS_MODEL = "llama3.1:8b"
OPTIONS = {"temperature": 0.1, "num_ctx": 4096, "num_predict": 1024}
MAX_STEPS = 6
MAX_FILE_BYTES = 256 * 1024
