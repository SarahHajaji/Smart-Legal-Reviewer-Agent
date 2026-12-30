"""External tool: SQLite database of approved regulation articles."""
import json, os, re, sqlite3, urllib.request
from pathlib import Path

DATA = Path(__file__).parent / "data" / "regulations.json"
CITATION = re.compile(r"المادة\s*\(?\s*(\d+)\s*\)?\s*من\s+(نظام[^،,.؛\n\)\]]+)")

def find_citations(text: str) -> list[tuple[int, str]]:
    return [(int(n), law.strip()) for n, law in CITATION.findall(text)]

def lookup_article(law: str, number: int, path: Path = None) -> str | None:
    rows = json.loads((path or DATA).read_text(encoding="utf-8"))
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE a (law TEXT, number INTEGER, text TEXT)")
        db.executemany("INSERT INTO a VALUES (:law, :number, :text)", rows)
        row = db.execute("SELECT text FROM a WHERE law=? AND number=?", (law, number)).fetchone()
        return row[0] if row else None
    finally:
        db.close()

def web_search(law: str, number: int) -> list[str]:
    """Tavily search. Only the law name and article number leave the machine.
    Results are leads for manual review and never mark a citation as verified."""
    body = {"query": f"المادة {number} من {law[:80]}", "max_results": 3,
            "include_domains": ["laws.boe.gov.sa"]}
    req = urllib.request.Request(
        "https://api.tavily.com/search", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [x["url"] for x in json.load(r)["results"]]

def load_rows() -> list[dict]:
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
