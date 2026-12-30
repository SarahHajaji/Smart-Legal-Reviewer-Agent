"""Optional LLM (any OpenAI-compatible API). Without a key the system runs rule-based."""
import json, os, time, urllib.error, urllib.request

def available() -> bool:
    return bool(os.getenv("LLM_API_KEY"))

def ask(system: str, user: str) -> str:
    base = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    body = {"model": os.getenv("LLM_MODEL", "gpt-4o-mini"),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if "gpt-oss" in body["model"]:
        body["reasoning_effort"] = "low"
    req = urllib.request.Request(
        f"{base}/chat/completions", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}",
                 "Content-Type": "application/json", "User-Agent": "smart-legal-reviewer/1.0"})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)["choices"][0]["message"]["content"].strip()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503) or attempt == 1:
                raise
            try:
                wait = float(e.headers.get("retry-after"))
            except (TypeError, ValueError):
                wait = 5 * (attempt + 1)
            time.sleep(min(wait, 30))
