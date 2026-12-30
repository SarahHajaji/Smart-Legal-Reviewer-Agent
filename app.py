import json, os
from pathlib import Path

import streamlit as st

import observability
import security
import tools
from agents import parse
from doctypes import LABELS, TYPES
from graph import approve, run
from main import load_env
from template import to_docx, to_html

load_env()
st.set_page_config(page_title="مراجعة المستندات القانونية", page_icon=None)
try:  # Streamlit Cloud secrets
    for key, value in st.secrets.items():
        os.environ.setdefault(key, str(value))
except FileNotFoundError:
    pass

st.markdown("""<style>
.stApp{direction:rtl;text-align:right} [data-testid=stExpander],[data-testid=stMetric]{direction:ltr;text-align:left} code,pre{direction:ltr}
.hero{background:linear-gradient(120deg,#0f2a47,#1f5c8b);color:#fff;padding:24px;border-radius:14px;margin-bottom:16px}
.hero h1{color:#fff;font-size:1.7rem;margin:0;padding:0}
</style><div class="hero"><h1>منصة مراجعة المستندات القانونية</h1>
<div>مراجعة، تحقق من الإحالات، وتحسين الصياغة، ثم اعتماد بشري للمسودة</div></div>""", unsafe_allow_html=True)
if not os.getenv("LLM_API_KEY"):
    st.error("أضف LLM_API_KEY لتشغيل الوكلاء")
    st.stop()
role = st.sidebar.selectbox("الدور", list(security.ROLES), format_func=str.title, key="role")

def reset():
    for key in ("result", "approved"):
        st.session_state.pop(key, None)

doc_type = st.selectbox("نوع المستند", TYPES, format_func=LABELS.get, key="doc_type", on_change=reset)
kind = TYPES[doc_type]
FIELDS = kind["fields"]
SAMPLES = {"": None, "مثال مكتمل": "good", "نزاع استثماري": "fraud", "استخدام حساب رقمي": "digital",
           "مستند معدل وبيانات شخصية": "forgery", "فيها أخطاء وإحالة غير صحيحة": "errors",
           "هجوم حقن تعليمات": "injection"} if doc_type == "memo" else {"": None, "مثال مكتمل": doc_type}

def load_sample():
    file = SAMPLES[st.session_state[f"sample_{doc_type}"]]
    data = parse(Path(f"samples/{file}.txt").read_text(encoding="utf-8"), doc_type) if file else {}
    for name in FIELDS:
        st.session_state[f"in_{name}"] = data.get(name, "")
    reset()

st.selectbox("مثال جاهز (اختياري)", SAMPLES, key=f"sample_{doc_type}", on_change=load_sample)
def run_with_spinner(text, role, doc_type):
    with st.spinner("جاري المراجعة..."):
        return run(text, role, doc_type)

with st.sidebar.expander("المواد المعتمدة"):
    for row in json.loads(tools.DATA.read_text(encoding="utf-8")):
        st.write(f"**المادة ({row['number']}) من {row['law']}**: {row['text']}")
values = {name: (st.text_input if name in kind["head"] else st.text_area)(name, key=f"in_{name}")
          for name in FIELDS}
if st.button("راجع وصغ المسودة", type="primary"):
    text = "\n".join(f"{k}: {v}" for k, v in values.items() if v.strip())
    for key in ("result", "approved"):
        st.session_state.pop(key, None)
    st.session_state.result = run_with_spinner(text, role, doc_type)

def agent_panel(run_id):
    rows = [json.loads(l) for l in observability.LOG_FILE.read_text(encoding="utf-8").splitlines()]
    rows = [r for r in rows if r["run_id"] == run_id]
    agents = [("Guard", ["guard"], "Validates input and masks personal data"),
              ("Planner", ["planner"], "Plans the checks"),
              ("Reviewer", ["reviewer"], "Reviews the text for errors"),
              ("Citation Verifier and Researcher", ["citation_verifier"], "Verifies citations"),
              ("Drafter", ["drafter"], "Writes the draft"),
              ("Critic", ["critic"], "Critiques the draft and sends it back")]
    done = {r.get("node") for r in rows if r["event"] == "node"}
    with st.expander(f"Agents: {len(agents)} total, {sum(n[0] in done for _, n, _ in agents)} ran"):
        for title, (node,), job in agents:
            runs = [r for r in rows if r["event"] == "node" and r["node"] == node]
            with st.container(border=True):
                st.markdown(f"**{title}**: {job}")
                if not runs:
                    st.caption("Not called in this run")
                    continue

                for r in rows:
                    if node == "planner" and r["event"] == "plan":
                        st.write("Plan:", ", ".join(r["steps"]))
                    
                    if node == "citation_verifier" and r.get("chosen_by") == "researcher":
                        st.write("Tool chosen:", r["tool"])
                    
        for r in rows:
            if r["event"] == "error":
                st.error(f"Error: {r.get('agent') or r.get('tool') or r.get('node')} ({r['error']})")

STATUS = {"pending_approval": "Ready", "needs_fix": "Needs fix", "blocked": "Blocked"}
result = st.session_state.get("result")
if result:
    status = result["status"]
    cols = st.columns(3)
    cols[0].metric("Status", STATUS.get(status, status))
    cols[1].metric("Notes", len(result.get("issues", [])))
    cols[2].metric("Citation accuracy", "N/A" if result["metrics"].get("citation_accuracy_pct") is None else f"{result['metrics']['citation_accuracy_pct']}%")
    agent_panel(result["run_id"])
    ai = ("Reviewer: ", "Researcher: ", "Source for manual check")
    notes = result.get("issues", [])
    verified = [f"Article {c['article']}, {c['law']}" for c in result.get("citations", []) if c["verified"]]
    groups = [("Found in the local reference database", verified,
               "Existence only, in a synthetic demo database. It does not confirm validity or applicability."),
              ("Automated rule checks", [n for n in notes if not n.startswith(ai)], "Pattern-based checks."),
              ("AI suggestions: need human review", [n for n in notes if n.startswith(ai)], "Not verified.")]
    with st.expander("Review notes", expanded=status != "pending_approval"):
        for title, items, caption in groups:
            st.markdown(f"**{title}** ({len(items)})")
            st.caption(caption)
            for item in items:
                st.write("•", item)
    st.caption("Contract terms and clauses are not legally validated. The draft wording may be AI-edited.")
    if result.get("draft"):
        final = st.text_area("المسودة (يمكنك تعديلها)", result["draft"], height=300)
        if st.session_state.get("approved") != final:
            st.session_state.pop("approved", None)
        if status != "pending_approval":
            st.warning("زر الاعتماد مقفل: راجع الملاحظات (حقول ناقصة أو إحالة غير متحققة). "
                       "صحح المستند ثم اضغط «راجع وصغ المسودة» من جديد.")
        if not security.allowed(role, "approve"):
            st.info("الاعتماد متاح للمراجع فقط. اختر Reviewer من الشريط الجانبي.")
        if st.button("اعتماد المستند", type="primary", disabled=status != "pending_approval" or not security.allowed(role, "approve")):
            outcome, edits = approve(result, final, role, True)
            if outcome == "approved":
                st.session_state.approved = final
                st.success(f"تم الاعتماد. الأسطر المعدلة: {edits}")
            else:
                st.error("تعذر الاعتماد: النص المعدل فيه إحالة غير موجودة أو بيانات شخصية")
        ok = st.session_state.get("approved") == final and security.allowed(role, "approve")
        st.html(to_html(final, ok))
        st.download_button("تنزيل Word", to_docx(final, ok), f"{doc_type}.docx")
