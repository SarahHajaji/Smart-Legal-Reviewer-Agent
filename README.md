# Mudhakkira | مساعد مراجعة وصياغة المذكرات القانونية

**Live demo:** https://smart-legal-reviewer-agent-s.streamlit.app/

## Project Overview
**Problem:** reviewing legal memos by hand is slow, and it is easy to miss incomplete data, inconsistent names or dates, wrong citations, spelling errors, repetition and contradictions.
**Target users:** public prosecution members and legal trainees.
**Why agents:** the task has distinct steps (planning, checking, source verification, drafting, critique) with decisions and retries between them. The human stays the decision maker.

> Academic prototype. All regulations, names and cases are **synthetic** and are not real Saudi laws. Do not enter real case data.

## Agents and Their Roles
| Agent | Responsibility |
|---|---|
| Guard | Input validation, injection detection, RBAC, PII masking |
| Planner / Coordinator | Selects the checks that apply to the document |
| Reviewer | Executes the plan; optionally asks an LLM for contradictions |
| Citation Verifier | Looks up every cited article in the SQLite database |
| Drafter | Fills the approved memo template and applies feedback |
| Critic | Reviews the draft and sends it back (max 2 revisions) |

With an LLM key, the Planner, Reviewer, Researcher, Drafter and Critic reason with the model, and the Researcher chooses its own tool (database or Tavily) in a loop. The Guard, citation verification and approval rules stay deterministic, and model rewrites that change numbers or citations are rejected. Without a key the CLI runs rule-based.

**Why multi-agent:** separating the writer from the checker enables self-critique, each agent has one testable responsibility, and security is isolated from drafting.

## Architecture Diagram
```mermaid
flowchart LR
  U[Prosecutor / Trainee] --> C[CLI] --> G[LangGraph agents]
  U --> W[Streamlit app] --> G
  G --> DB[(SQLite regulations)]
  G -. masked text .-> L[Groq LLM, optional]
  G -. law and article only .-> T[Tavily search, optional]
  G --> LOG[(JSONL logs)]
  G --> H[Human approval]
```

## Workflow Diagram
```mermaid
flowchart TD
  A[Input] --> B{Guard}
  B -- invalid / injection / no permission --> X[Blocked]
  B -- ok --> P[Planner] --> R[Reviewer] --> V[Citation Verifier]
  V --> Q{All fields present?}
  Q -- no --> F[Finalize + output filter]
  Q -- yes --> D[Drafter] --> K{Critic: issues and retries left?}
  K -- yes --> D
  K -- no --> F
  F --> S{Citations verified?}
  S -- no --> N[needs_fix]
  S -- yes --> H{Prosecutor approves?}
  H -- yes --> OK[approved]
  H -- no --> NO[rejected]
```
**Reasoning patterns:** Plan-and-Execute (Planner → Reviewer) and Reflection (Drafter ↔ Critic).

## Security & Guardrails
Prompt injection detection (Arabic and English patterns), input validation, PII masking (ID, phone, email, IBAN), party name hidden from the LLM, RBAC, output filtering, fail-closed citation checking, human approval.

Limits: pattern matching can be bypassed, and names other than the header defendant name are not masked.

## Monitoring & Success Metrics
`logs/run.jsonl` records node execution time, the plan, tool calls, errors, blocks and approvals, without document text.
Metrics: processing time, issues found, citation accuracy %, revisions, lines edited by the reviewer. Time saved must be measured against a manual review.

## Project Structure
```
app.py            web interface
template.py       memo template and Word export
main.py           CLI and human approval
graph.py          LangGraph workflow
agents.py         the agents and checks
tools.py          SQLite citation tool
security.py       guardrails
observability.py  logging
llm.py            optional LLM client
data/ samples/ tests/
```

## Technologies & AI Tools Used
Python 3.10+, LangGraph, SQLite, pytest, Groq (OpenAI-compatible LLM API) and Tavily search (both optional).

## Installation and Setup
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
Optional services: copy `.env.example` to `.env` and add your Groq key (`LLM_API_KEY`) and Tavily key (`TAVILY_API_KEY`). `main.py` loads it; `.env` is git-ignored.

## How to Run
```bash
python main.py samples/good.txt
python main.py samples/errors.txt
python main.py samples/injection.txt
python main.py samples/good.txt --role trainee
python -m pytest -q
```
Input headers: رقم القضية، تاريخ المذكرة، تاريخ الواقعة، المتهم، الوقائع، الأسانيد، الطلبات.

## Web App and Deployment
`streamlit run app.py` shows the memo in a formatted right-to-left template and exports it to Word.
To deploy on Streamlit Community Cloud, select this repository with `app.py` as the entry file and add `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `TAVILY_API_KEY` as secrets. The web app has no login, so anyone with the link can approve; roles are enforced only in the CLI (`--role`).

## Testing
Normal flow, invalid inputs, missing field, database failure, LLM failure, prompt injection, RBAC, PII and reflection.

## Related Real-World Experience
- Singapore AGC (January 2026): in-house AI tools help prosecutors draft replies to representations and statements of facts for simple plead-guilty cases. [AGC speech](https://www.agc.gov.sg/newsroom/opening-of-the-legal-year-2026-speech-by-the-attorney-general-lucien-wong-s-c-)
- Rotterdam District Court (March 2025): AI as a writing aid for a draft sentencing motivation, not for judicial decisions. This was a court, not a prosecution office. [Announcement](https://www.rechtspraak.nl/organisatie-en-contact/organisatie/rechtbanken/rechtbank-rotterdam/nieuws/2025/03/rechtbank-rotterdam-doet-proef-met-artificial-intelligence-als-schrijfhulp-in-een-strafvonnis)

## Future Improvements
Approved official regulation sources with RAG and semantic checking of citations, Word/PDF input, stronger name masking, a web interface, local LLM hosting.

## SDAIA Academy
https://github.com/SDAIAAcademy
