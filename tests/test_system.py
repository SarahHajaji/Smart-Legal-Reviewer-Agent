import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import llm, tools, observability
from graph import approve, run

def sample(name):
    return (ROOT / "samples" / name).read_text(encoding="utf-8")

@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(observability, "LOG_FILE", tmp_path / "run.jsonl")

def test_normal():
    r = run(sample("good.txt"))
    assert r["status"] == "pending_approval" and r["metrics"]["citation_accuracy_pct"] == 100
    assert approve(r, r["draft"], "reviewer", True) == ("approved", 0)

def test_errors_reflection_and_pii():
    r = run(sample("errors.txt"))
    joined = " ".join(r["issues"])
    for word in ["Spelling", "Repeated", "amounts", "name", "Unverified"]:
        assert word in joined
    assert r["revisions"] == 1 and "1012345678" not in r["draft"] and r["status"] == "needs_fix"
    assert approve(r, r["draft"], "reviewer", True)[0] == "not_approvable"

@pytest.mark.parametrize("text", ["", "   ", "hello", None, "ا" * 20001])
def test_invalid_input(text):
    assert run(text)["status"] == "blocked"

def test_prompt_injection():
    assert run(sample("injection.txt"))["status"] == "blocked"

def test_rbac():
    assert run(sample("good.txt"), "guest")["status"] == "blocked"
    r = run(sample("good.txt"), "author")
    assert approve(r, r["draft"], "author", True)[0] == "denied"
    assert approve(r, r["draft"], "reviewer", True)[0] == "approved"

def test_missing_field():
    r = run(sample("good.txt").replace("الطرف المعني: سالم أحمد\n", ""))
    assert r["status"] == "needs_fix" and not r.get("draft")

def test_database_failure_fails_closed(monkeypatch):
    monkeypatch.setattr(tools, "DATA", Path("missing.json"))
    assert run(sample("good.txt"))["status"] == "needs_fix"

def test_llm_failure_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    def boom(*a):
        raise TimeoutError
    monkeypatch.setattr(llm, "ask", boom)
    assert run(sample("good.txt"))["status"] == "pending_approval"

def test_web_search_never_verifies(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "x")
    monkeypatch.setattr(tools, "web_search", lambda law, n: ["https://example.com"])
    r = run(sample("errors.txt"))
    assert r["status"] == "needs_fix" and any("example.com" in i for i in r["issues"])

def test_web_search_failure(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "x")
    def boom(*a):
        raise TimeoutError
    monkeypatch.setattr(tools, "web_search", boom)
    assert run(sample("errors.txt"))["status"] == "needs_fix"

def test_edit_adding_fake_citation_is_rejected():
    r = run(sample("good.txt"))
    edited = r["draft"] + "المادة (99) من نظام الأموال."
    assert approve(r, edited, "reviewer", True)[0] == "not_approvable"

def fake_llm(system, user):
    if "منسق" in system: return '{"steps": ["amounts"]}'
    if "مراجع قانوني" in system: return '{"findings": ["ملاحظة"]}'
    if "وكيل بحث" in system:
        return '{"action": "finish", "note": "انتهى"}' if "web:" in user else '{"action": "web"}'
    if "صائغ" in system: return '{"sections": {"الوقائع": "مبلغ 999999"}}'
    return '{"problems": []}'

def test_llm_agents_choose_tools_and_cannot_invent_facts(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(llm, "ask", fake_llm)
    monkeypatch.setattr(tools, "web_search", lambda law, n: ["https://example.com"])
    r = run(sample("errors.txt"))
    assert any("example.com" in i for i in r["issues"]) and "999999" not in r["draft"]
    assert r["status"] == "needs_fix"

def test_web_app_and_word_export(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from template import to_docx
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(llm, "ask", lambda *a: "{}")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    from agents import FIELDS, parse
    fields = [w for w in [*at.text_input, *at.text_area] if w.label in FIELDS]
    assert len(fields) == len(FIELDS) and all(not w.value for w in fields)
    values = parse(sample("good.txt"))
    for w in fields:
        w.input(values[w.label])
    at.button[0].click().run()
    assert at.button[1].disabled  # Author cannot approve
    at.sidebar.selectbox(key="role").set_value("reviewer").run()
    at.button[1].click().run()
    assert not at.exception and at.success
    assert to_docx(run(sample("good.txt"))["draft"])[:2] == b"PK"

@pytest.mark.parametrize("name", ["fraud", "digital", "forgery"])
def test_synthetic_memos_are_verified(name):
    r = run(sample(f"{name}.txt"))
    assert r["metrics"]["citation_accuracy_pct"] == 100 and r["status"] == "pending_approval"

def test_incomplete_law_name_gets_a_suggestion():
    r = run(sample("digital.txt").replace("نظام التعاملات الرقمية", "نظام التعاملات"))
    assert r["status"] == "needs_fix" and any("Did you mean" in i for i in r["issues"])

def test_llm_retries_on_rate_limit(monkeypatch):
    import io, json, time, urllib.error, urllib.request
    calls = []
    def fake(req, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError("u", 429, "limit", {"retry-after": "1"}, None)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assert llm.ask("a", "b") == "ok" and len(calls) == 2

@pytest.mark.parametrize("kind", ["contract", "agreement", "report", "general"])
def test_other_document_types(kind):
    r = run(sample(f"{kind}.txt"), doc_type=kind)
    assert r["status"] == "pending_approval" and r["metrics"]["citation_accuracy_pct"] is None
    assert not any("الطرف المعني" in i or "No citation" in i or "mismatch" in i for i in r["issues"])
    assert approve(r, r["draft"], "reviewer", True)[0] == "approved"

def test_contract_missing_and_recommended_sections():
    text = sample("contract.txt").replace("المدة: سنة من تاريخ التوقيع.\n", "")
    r = run(text, doc_type="contract")
    assert r["status"] == "needs_fix" and "Missing field: المدة" in r["issues"]
    assert "Recommended section missing: تسوية النزاعات" in r["issues"]

def test_fake_citation_blocks_any_type():
    r = run(sample("contract.txt") + "الأسانيد: المادة (99) من نظام الأموال.\n", doc_type="contract")
    assert r["status"] == "needs_fix" and r["metrics"]["citation_accuracy_pct"] == 0

def test_unknown_type_and_injection_are_blocked():
    assert run(sample("good.txt"), doc_type="x")["status"] == "blocked"
    assert run(sample("injection.txt"), doc_type="general")["status"] == "blocked"

def test_party_names_are_hidden_from_llm(monkeypatch):
    seen = []
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(llm, "ask", lambda s, u: seen.append(u) or "{}")
    run(sample("contract.txt"), doc_type="contract")
    assert seen and not any("شركة الأفق" in u or "مؤسسة البيان" in u for u in seen)

def test_web_type_selection_changes_fields(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(llm, "ask", lambda *a: "{}")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    at.selectbox(key="doc_type").set_value("contract").run()
    labels = [w.label for w in [*at.text_input, *at.text_area]]
    assert "الطرف الثاني" in labels and "الوقائع" not in labels
    at.selectbox(key="sample_contract").set_value("مثال مكتمل").run()
    at.button[0].click().run()
    assert not at.exception and at.session_state.result["status"] == "pending_approval"

def test_drafter_uses_one_call_per_pass(monkeypatch):
    calls = []
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(llm, "ask", lambda s, u: calls.append(s) or "{}")
    run(sample("contract.txt"), doc_type="contract")
    assert sum("صائغ" in c for c in calls) == 1

def test_stops_calling_model_after_first_failure(monkeypatch):
    calls = []
    def boom(*a):
        calls.append(1)
        raise TimeoutError
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setattr(llm, "ask", boom)
    assert run(sample("good.txt"))["status"] == "pending_approval" and len(calls) == 1
