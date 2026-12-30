"""LangGraph orchestration and human approval."""
import difflib, time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

import agents, security, tools
from observability import log, new_run_id

class State(TypedDict, total=False):
    run_id: str
    role: str
    doc_type: str
    text: str
    fields: dict
    plan: list
    issues: list
    citations: list
    draft: str
    feedback: list
    revisions: int
    status: str
    metrics: dict

def after_guard(s):
    return END if s["status"] == "blocked" else "planner"

def after_citations(s):
    complete = all(s["fields"].get(f) for f in agents.spec(s)["required"])
    return "drafter" if complete else "finalize"

def after_critic(s):
    retry = s["feedback"] and s["revisions"] <= agents.MAX_REVISIONS
    return "drafter" if retry else "finalize"

def build():
    g = StateGraph(State)
    for name in ["guard", "planner", "reviewer", "citation_verifier", "drafter", "critic", "finalize"]:
        g.add_node(name, getattr(agents, name))
    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, ["planner", END])
    g.add_edge("planner", "reviewer")
    g.add_edge("reviewer", "citation_verifier")
    g.add_conditional_edges("citation_verifier", after_citations, ["drafter", "finalize"])
    g.add_edge("drafter", "critic")
    g.add_conditional_edges("critic", after_critic, ["drafter", "finalize"])
    g.add_edge("finalize", END)
    return g.compile()

def run(text, role="author", doc_type="memo"):
    run_id, start = new_run_id(), time.perf_counter()
    result = build().invoke({"run_id": run_id, "role": role, "text": text, "doc_type": doc_type})
    result.setdefault("metrics", {})["duration_sec"] = round(time.perf_counter() - start, 3)
    log(run_id, "finished", status=result["status"], **result["metrics"])
    return result

def safe_to_approve(text, doc_type="memo") -> bool:
    """Re-check the human-edited text: citations must exist and no PII may be added."""
    clean = security.normalize(text)
    try:
        cites = tools.find_citations(clean)
        return (bool(cites) or not agents.TYPES[doc_type]["citations_required"]) and not security.mask_pii(clean)[1] and "غير متحقق" not in clean \
            and all(tools.lookup_article(law, n) for n, law in cites)
    except Exception:
        return False

def approve(result, final_text, role, decision: bool):
    """Human-in-the-loop: only a reviewer or supervisor can approve a clean draft."""
    if not security.allowed(role, "approve"):
        status = "denied"
    elif result["status"] != "pending_approval":
        status = "not_approvable"
    else:
        status = "approved" if decision else "rejected"
    if status == "approved" and not safe_to_approve(final_text, result.get("doc_type", "memo")):
        status = "not_approvable"
    diff = difflib.ndiff(result.get("draft", "").splitlines(), final_text.splitlines())
    edits = sum(line.startswith(("+ ", "- ")) for line in diff)
    log(result["run_id"], "approval", status=status, human_edits=edits)
    return status, edits
