"""Structured JSONL logging. Document text is never written to the log."""
import json, time, uuid
from functools import wraps
from pathlib import Path

LOG_FILE = Path(__file__).parent / "logs" / "run.jsonl"

def log(run_id: str, event: str, **data):
    LOG_FILE.parent.mkdir(exist_ok=True)
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "run_id": run_id, "event": event, **data}
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

def new_run_id() -> str:
    return uuid.uuid4().hex[:8]

def traced(fn):
    @wraps(fn)
    def wrapper(state):
        start = time.perf_counter()
        try:
            return fn(state)
        except Exception as e:
            log(state["run_id"], "error", node=fn.__name__, error=type(e).__name__)
            raise
        finally:
            log(state["run_id"], "node", node=fn.__name__,
                duration_ms=round((time.perf_counter() - start) * 1000, 2))
    return wrapper
