"""The agents: Guard, Planner, Reviewer, Citation Verifier, Drafter, Critic."""
import os
import re
from datetime import date
from difflib import SequenceMatcher

import brain, llm, security, tools
from doctypes import DRAFT_MARK, ORDINALS, TYPES
from observability import log, traced

FIELDS = ["رقم المرجع", "تاريخ المذكرة", "تاريخ الواقعة", "الطرف المعني", "الوقائع", "الأسانيد", "الطلبات"]
SPELLING = {"الى": "إلى", "هاذا": "هذا", "هذة": "هذه", "اللذي": "الذي", "لاكن": "لكن",
            "انشاء الله": "إن شاء الله", "مسؤلية": "مسؤولية", "إستلم": "استلم"}
def spec(fields_or_state) -> dict:
    return TYPES[fields_or_state.get("_type") or fields_or_state.get("doc_type") or "memo"]

AR = r"\u0621-\u064A"
MAX_REVISIONS = 1

def parse(text: str, doc_type: str = "memo") -> dict:
    names = TYPES[doc_type]["fields"]
    fields, current = {}, None
    for line in text.splitlines():
        m = re.match(rf"\s*({'|'.join(names)})\s*:\s*(.*)", line)
        if m:
            current = m[1]
            fields[current] = m[2].strip()
        elif current and line.strip():
            fields[current] = f"{fields[current]}\n{line.strip()}".strip()
    if doc_type == "general" and "نص المستند" not in fields:
        fields["نص المستند"] = text.strip()
        fields.setdefault("عنوان المستند", "مستند قانوني")
    return fields

def values(fields):
    return {k: v for k, v in fields.items() if k != "_type"}

def check_completeness(text, fields):
    kind = spec(fields)
    issues = [f"Missing field: {f}" for f in kind["required"] if not fields.get(f)]
    issues += [f"Recommended section missing: {f}" for f in kind["recommended"] if not fields.get(f)]
    parties = [fields.get(p) for p in kind["parties"] if fields.get(p)]
    if len(parties) != len(set(parties)):
        issues.append("Both parties have the same name")
    return issues

def check_dates(text, fields):
    issues, parsed = [], {}
    for raw in set(re.findall(r"\d{4}-\d{1,2}-\d{1,2}", text)):
        try:
            parsed[raw] = date(*map(int, raw.split("-")))
        except ValueError:
            issues.append(f"Invalid date: {raw}")
    memo, incident = (parsed.get(fields.get(k)) for k in (spec(fields)["date"], "تاريخ الواقعة"))
    if memo and incident and incident > memo:
        issues.append("Incident date is after the memo date")
    for raw in re.findall(r"\d{4}-\d{1,2}-\d{1,2}", fields.get("الوقائع", "")):
        if incident and raw != fields.get("تاريخ الواقعة"):
            issues.append(f"Date in the facts differs from the incident date: {raw}")
    return issues

def check_names(text, fields):
    issues = []
    body = " ".join(fields.get(k, "") for k in spec(fields)["body"])
    for name in " ".join(fields.get(p, "") for p in spec(fields)["parties"]).split():
        for word in set(re.findall(rf"[{AR}]+", body)):
            a, b = name.removeprefix("ال"), word.removeprefix("ال")  # the article inflates similarity
            if len(name) >= 4 and a and b and a != b and a[0] == b[0] \
                    and SequenceMatcher(None, a, b).ratio() >= 0.75:
                issues.append(f"Possible mismatch in party name: {word} / {name}")
    return issues

def spelling_errors(text):
    return [f"Spelling: {w} ← {r}" for w, r in SPELLING.items()
            if re.search(rf"(?<![{AR}]){w}(?![{AR}])", text)]

def check_spelling(text, fields):
    return spelling_errors(text)

def sentences(text):
    return [s.strip() for s in re.split(r"[.\n؟!]", text) if len(s.strip()) > 15]

def check_repetition(text, fields):
    seen, issues = set(), []
    for s in sentences("\n".join(values(fields).values()) or text):
        if s in seen:
            issues.append(f"Repeated sentence: {s[:40]}")
        seen.add(s)
    return issues

def check_amounts(text, fields):
    amounts = set(re.findall(r"مبلغ(?:ا)?(?: وقدره)?\s*\(?(\d[\d,]*)", text))
    return [f"Conflicting amounts: {', '.join(sorted(amounts))}"] if len(amounts) > 1 else []

CHECKS = {"completeness": check_completeness, "dates": check_dates, "names": check_names,
          "spelling": check_spelling, "repetition": check_repetition, "amounts": check_amounts}

@traced
def guard(state):
    text = state.get("text")
    errors = security.validate_input(text)
    if not security.allowed(state.get("role"), "review"):
        errors.append("Insufficient permission")
    if state.get("doc_type", "memo") not in TYPES:
        errors.append("Unknown document type")
    if isinstance(text, str) and security.detect_injection(security.normalize(text)):
        errors.append("Prompt injection attempt detected")
    if errors:
        log(state["run_id"], "blocked", reasons=errors)
        return {"status": "blocked", "issues": errors}
    clean, masked = security.mask_pii(security.normalize(text))
    log(state["run_id"], "pii_masked", count=masked)
    return {"text": clean, "fields": {**parse(clean, state.get("doc_type", "memo")), "_type": state.get("doc_type", "memo")}, "status": "running", "revisions": 0}

@traced
def planner(state):
    """Plan-and-Execute: choose only the checks that apply to this document."""
    plan = ["completeness", "spelling", "repetition"]
    if re.search(r"\d{4}-\d", state["text"]):
        plan.append("dates")
    if any(state["fields"].get(p) for p in spec(state)["parties"]):
        plan.append("names")
    if "مبلغ" in state["text"]:
        plan.append("amounts")
    data = brain.think(state, "planner",
                       f'أنت منسق. اختر الفحوصات المناسبة من: {list(CHECKS)}. الشكل: {{"steps": []}}',
                       brain.mask_name(state, state["text"]))
    # the model may add checks but can never remove the mandatory ones
    plan += [s for s in brain.as_list(data, "steps") if s in CHECKS and s not in plan]
    log(state["run_id"], "plan", steps=plan)
    return {"plan": plan}

@traced
def reviewer(state):
    issues = []
    for step in state["plan"]:
        issues += CHECKS[step](state["text"], state["fields"])
    data = brain.think(state, "reviewer",
                       f'نوع المستند: {spec(state)["title"]}. ' 'أنت مراجع قانوني. اذكر التناقضات والنواقص الموضوعية فقط. الشكل: {"findings": []}',
                       brain.mask_name(state, "\n".join(f"{k}: {v}" for k, v in values(state["fields"]).items())))
    issues += [f"Reviewer: {f}" for f in brain.as_list(data, "findings")]
    return {"issues": issues}

@traced
def citation_verifier(state):
    results = []
    for number, law in tools.find_citations(state["text"]):
        try:
            found = tools.lookup_article(law, number) is not None
        except Exception as e:  # fail closed: unverifiable is treated as invalid
            log(state["run_id"], "error", tool="regulations_db", error=type(e).__name__)
            found = False
        log(state["run_id"], "tool_call", tool="regulations_db", article=number, found=found)
        results.append({"article": number, "law": law, "verified": found})
    issues = [f"Unverified citation: Article {r['article']}, {r['law']}"
              for r in results if not r["verified"]]
    for r in results:  # conditional: research only unverified citations
        if r["verified"]:
            continue
        note, links = "", []
        if llm.available():
            note, links = brain.research(state, r["law"], r["article"])
        elif os.getenv("TAVILY_API_KEY"):
            try:
                log(state["run_id"], "tool_call", tool="tavily_search", article=r["article"])
                links = tools.web_search(r["law"], r["article"])
            except Exception as e:
                log(state["run_id"], "error", tool="tavily_search", error=type(e).__name__)
        if note:
            issues.append(f"Researcher: {note}")
        issues += [f"Source for manual check (not approved): {u}" for u in links]
    known = {row["law"] for row in tools.load_rows()}
    for r in results:
        close = [name for name in known if not r["verified"] and name.startswith(r["law"])]
        if close:
            issues.append(f"Did you mean «{close[0]}»? Write the full law name")
    if not results and spec(state)["citations_required"]:
        issues.append("No citation found in the required format")
    return {"citations": results, "issues": state["issues"] + issues}

@traced
def drafter(state):
    """Builds the memo from the approved template; on retries, applies the critic's feedback."""
    kind = spec(state)
    fields = values(state["fields"])
    if state.get("feedback"):  # reflection: fix spelling and remove repeated sentences
        for key, value in fields.items():
            for wrong, right in SPELLING.items():
                value = re.sub(rf"(?<![{AR}]){wrong}(?![{AR}])", right, value)
            seen, kept = set(), []
            for part in re.split(r"(?<=[.\n])", value):
                norm = part.strip(" .\n")
                if len(norm) <= 15 or norm not in seen:
                    kept.append(part)
                seen.add(norm)
            fields[key] = "".join(kept).strip()
    notes = state.get("feedback") or []
    sections = {k: fields[k] for k in kind["body"] if k != "الأسانيد" and fields.get(k)}
    fields.update(brain.rewrite(state, sections, notes))
    for c in state["citations"]:
        if not c["verified"]:
            pattern = rf"(المادة\s*\(?\s*{c['article']}\s*\)?\s*من\s+{re.escape(c['law'])})"
            fields = {k: re.sub(pattern, r"\1 [غير متحقق]", v) for k, v in fields.items()}
    lines = [kind["title"] + DRAFT_MARK] + [f"{k}: {fields[k]}" for k in kind["head"]]
    sections = [k for k in kind["fields"] if k not in kind["head"] and fields.get(k)]
    for ordinal, name in zip(ORDINALS, sections):
        lines += ["", f"{ordinal}: {name}", fields[name]]
    return {"draft": "\n".join(lines) + "\n"}

@traced
def critic(state):
    """Reflection / self-critique of the drafter's output."""
    feedback = spelling_errors(state["draft"]) + check_repetition(state["draft"], {})
    data = brain.think(state, "critic",
                       'أنت ناقد للمسودات. اذكر فقط مشاكل الصياغة التي تصلح دون إضافة وقائع، '
                       'وأعد قائمة فارغة إن كانت سليمة. الشكل: {"problems": []}',
                       brain.mask_name(state, state["draft"]))
    feedback += brain.as_list(data, "problems")
    log(state["run_id"], "critique", findings=len(feedback), revision=state["revisions"])
    return {"feedback": feedback, "revisions": state["revisions"] + bool(feedback)}

@traced
def finalize(state):
    """Output filter and the status the human sees."""
    draft, leaked = security.mask_pii(state.get("draft", ""))
    cites = state.get("citations", [])
    blocked = not draft or leaked or spelling_errors(draft) or check_repetition(draft, {}) or (spec(state)["citations_required"] and not cites) \
        or any(not c["verified"] for c in cites)
    accuracy = round(100 * sum(c["verified"] for c in cites) / len(cites)) if cites else None
    return {"draft": draft, "status": "needs_fix" if blocked else "pending_approval",
            "metrics": {"issues_found": len(state["issues"]), "citation_accuracy_pct": accuracy,
                        "revisions": state["revisions"]}}
