# Smart Legal Reviewer Agent | مراجعة وصياغة المستندات القانونية

**Live demo:** https://smart-legal-reviewer-agent-s.streamlit.app/

## Project Overview
A general-purpose Legal AI Review Agent.

**Problem:** reviewing legal documents by hand is hard: errors, contradictions, missing information, wrong legal citations and weak drafting are easy to miss.

**Target users:** lawyers, legal consultants, legal researchers, law students, law firms and companies.

**Example uses:** checking a memo before it is sent, verifying cited articles, reviewing a dispute summary, training law students on drafting.

**Why agents:** the task has distinct steps (planning, checking, source verification, drafting, critique) with decisions and retries between them. The human stays the decision maker.

> Academic prototype. All regulations, names and cases are **synthetic** and are not real Saudi laws. Do not enter real case data.

## Supported Document Types
| Type (`--type`) | Required sections | Citations |
|---|---|---|
| Legal Memorandum (`memo`) | reference, dates, party, facts, grounds, requests | required |
| Contract (`contract`) | parties, subject, obligations, payment, term | optional |
| Legal Agreement (`agreement`) | parties, purpose, obligations, term | optional |
| Legal Report (`report`) | subject, facts, analysis, recommendations | optional |
| General Legal Document (`general`) | title, text | optional |

Types are defined in `doctypes.py`.

**Verified vs. suggested:** "verified" means only that a cited article exists in the local synthetic database. Clauses, applicability and legal correctness are not validated. AI findings are suggestions that need human review.

## User Roles (RBAC)
| Role | Review and draft | Approve | Access |
|---|---|---|---|
| Author | yes | no | default |
| Reviewer | yes | yes | `REVIEWER_CODE` |
| Supervisor | yes | yes | `SUPERVISOR_CODE` |

Reviewer and Supervisor currently have the same permissions; they are separate so an organisation can extend them.

## Customization
To adapt the platform: regulations in `data/regulations.json`, document types, fields and headings in `doctypes.py`, permissions in `security.py`.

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
  U[Author / Reviewer / Supervisor] --> C[CLI] --> G[LangGraph agents]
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
  S -- yes --> H{Reviewer or Supervisor approves?}
  H -- yes --> OK[approved]
  H -- no --> NO[rejected]
```
**Reasoning patterns:** Plan-and-Execute (Planner → Reviewer) and Reflection (Drafter ↔ Critic).

## Security & Guardrails
Prompt injection detection (Arabic and English patterns), input validation, PII masking (ID, phone, email, IBAN), party name hidden from the LLM, RBAC, output filtering, fail-closed citation checking, human approval.

Limits: pattern matching can be bypassed, and names other than the header party name are not masked.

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
python main.py samples/good.txt --role reviewer   # asks for the access code
python -m pytest -q
```
Input headers: رقم المرجع، تاريخ المذكرة، تاريخ الواقعة، الطرف المعني، الوقائع، الأسانيد، الطلبات.

## Web App and Deployment
`streamlit run app.py` shows the memo in a formatted right-to-left template and exports it to Word.
To deploy on Streamlit Community Cloud, select this repository with `app.py` as the entry file and add `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `TAVILY_API_KEY` as secrets. Add `REVIEWER_CODE` and `SUPERVISOR_CODE` as secrets too. Without a valid code a visitor is an Author and cannot approve. This is a prototype access code, not full user authentication.

## Testing
Normal flow, invalid inputs, missing field, database failure, LLM failure, prompt injection, RBAC, PII and reflection.

## Future Improvements
Approved official regulation sources with RAG and semantic checking of citations, Word/PDF input, stronger name masking, local LLM hosting.

## SDAIA Academy
https://github.com/SDAIAAcademy
