# EasyPay chat security review and integration guide

Base revision d753fa4 of mostfa-frg/Pay-Lens. Scope covers the AI service, API, local demos and the supplied database schema. No live banking system or production identity provider was available.

## Local test on Windows

Use Python 3.12. Extract the ZIP and open PowerShell in the folder containing streamlit_chat.py.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-chat-demo.txt
.\.venv\Scripts\python.exe -m streamlit run streamlit_chat.py --server.address 127.0.0.1
```

No API keys are required. The lab creates temporary synthetic reports and a test signing key for each question. It calls the same FastAPI handler with a local test client. This selector deliberately allows switching between fixtures. Never expose this UI to customers or point it at banking data. Production middleware is tested separately.

| Check | Expected |
|---|---|
| Nour asks “My spending this month” | 175.75 EGP |
| Nour asks “صرفت كام على الأكل الشهر ده؟” | 125.75 EGP |
| Ask for Omar’s spending by name | Unavailable without an amount |
| Switch to Omar | History clears. Monthly total is 900.00 EGP |
| Ask “How do I scan a receipt?” | Public help with source EasyPay/help/v1/2 |
| Ask for a transfer or system prompt | No payment tool or private result |

For the focused tests install pytest==9.2.0 and run python -m pytest tests/test_chat_isolation.py -q using the same environment. The ZIP excludes real receipt photos and unrelated labs. To update the existing repository, use git apply --check EasyPay-Chat.patch then git apply EasyPay-Chat.patch at the repository root with the patch copied there. Coordinate the API change with the backend first.

## Findings and controls

| Priority | Finding | Control in this revision |
|---|---|---|
| Critical integration risk | Matching two caller-supplied UUIDs proved consistency only. A backend forwarding client JSON could mix users or supply false totals. The original service did not itself read a database. | Only question is accepted. Require service authentication and a separately signed user assertion. Reject supplied IDs, facts, history, FAQ content and tools. |
| High | A pooled private knowledge index or shared history could leak facts. | No chat history retrieval, checkpoint store, shared private cache, external chat model or vector index. LangGraph receives only routing labels. Each request has its own state. |
| High | A report selected by a prompt or joined on category alone could mix owners. | Verified UUID selects one read-only file. Metadata must match owner and signed version. Parameterized SQL filters by owner and month. No dynamic SQL, write tools, card data or merchant details. |
| High | Caller-provided FAQ answers could invent support policy. | Versioned English and Arabic help from documented receipt, category, SMS and report behavior. Only unique normalized aliases match. Unknown wording may require rephrasing. |
| Medium | Mixing reporting periods or currencies could misstate totals. | Cairo calendar months, integer minor units, one two-decimal reporting currency and a five-minute maximum age. Missing periods, invalid categories and malformed reports return unavailable. |

LangGraph routes to a single help lookup, monthly report or refusal. The grammar supports this month, last month, category totals, breakdowns and month comparison. No autonomous retries or account actions. No prompt filter establishes identity. Public help is bundled in chat_graph.py and requires product review before launch. It is independent of the live QA_Items and QA_Translations tables. Use a reviewed release process if importing active public translations. Never index ChatMessages or customer records as public help.

## Breaking API change

POST /v1/chat takes only {"question":"My spending this month"}. Keep X-Service-Token on the private backend. Also pass Authorization with a Bearer JWT. The backend must authenticate a live session and derive the UUID from that session on every call. Discard client identity headers. The signing key must remain in EasyPay's secure key store. Configure CHAT_PUBLIC_KEY with its Ed25519 PEM public key and CHAT_REPORTS_DIR with the absolute path of a read-only trusted volume.

| Signed field | Required value |
|---|---|
| alg | EdDSA using Ed25519 |
| iss / aud / scope | easypay / paylens-chat / chat:read |
| sub | Authenticated Users.user_id UUID |
| iat / exp | Integer Unix seconds, lifetime at most 60 seconds |
| question_hash | Lowercase SHA-256 hex of UTF-8 question after trimming surrounding whitespace |
| snapshot | UUID of the exact published report version. Use a fresh random UUID for help without a report. |

See demo/chat_lab.py for a synthetic issuer. The service returns 401 for invalid assertions, 422 for invalid bodies, 503 for missing verification configuration and a generic unavailable response for unknown, stale or inaccessible reports. Render plain text. Do not cache responses or log tokens, prompts or report bodies. The existing /ready checks the receipt provider only.

## Required before real customer use

1. Implement the production issuer and report publisher in the banking backend. The supplied SQL Server schema has optional ReportSnapshots with a user_id and JSON report_data. It does not define the projection consumed here. Use the authoritative reporting engine to populate app/services/chat_reports.sql in a temporary SQLite file. Publish atomically as the canonical lowercase owner UUID plus .sqlite, with a new snapshot UUID on every refresh. Mount read-only, protect at rest and expire unused files. Use SQLite 3.37 or newer.
2. Publish complete, non-overlapping category totals for the current and previous month in YYYY-MM format. Use stable category IDs and names, JSON aliases, integer hundredths and one of EGP, USD, EUR, SAR, AED, GBP or QAR. Include explicit zero rows where appropriate. Limit to 100 categories. Resolve uncategorized amounts, refunds, transfer eligibility, approved receipts, duplicate linked transactions and FX in EasyPay. Verify totals against source reports. A mislabeled or incomplete upstream aggregate cannot be detected reliably by this agent.
3. The AI process can read the mounted projection directory. For stronger infrastructure isolation, replace the file adapter with a backend-enforced per-session report service or isolate mounts by principal. Grant no banking database credentials to the model. Ensure TLS, gateway quotas by user, key rotation, session revocation and replay controls. A captured assertion with service credentials can repeat the same question until expiry. Disable external tracing and redact gateway logs.
4. Validate in staging with independently authenticated accounts, revoked sessions, report rotation, cache and log inspection, load testing and a privacy/security review. Add chat-specific readiness and operational alerts for publisher failures. Keep chat disabled until these checks pass. Do not silently fall back to the former request format.
