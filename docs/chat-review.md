# EasyPay assistant · security and integration

Version 0.4 changes the chat assertion, report format and production listeners. The demo is self-contained. The production services need EasyPay login, accounting, Redis, SQL Server, certificates and deployment configuration. Do not deploy version 0.4 against the old issuer.

## Try it on Windows

From the repository root with Python 3.12 installed, run the following in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-chat-demo.txt
.\.venv\Scripts\python.exe -m streamlit run streamlit_chat.py --server.address 127.0.0.1
```

No production secrets or bank connection are needed. The local client uses temporary SQLite reports, a test key, an in-process simulated Redis server, and the same signed authorization and bank calculation code. It bypasses the network and SQL Server. Never publish the account selector. Each browser session gets its own fixtures.

| Try this | Expected behavior |
|---|---|
| My spending this month | Nour has 175.75 EGP. Omar has 900.00 EGP. |
| صرفت كام على الأكل الشهر ده؟ | Nour spent 125.75 EGP. |
| What about last month? | The same category is queried again for 95.00 EGP. |
| Where did the difference come from? | Month-to-date change versus the full preceding month, broken down by category. |
| Show my food transactions above 100 EGP this month | Up to ten matching bank entries. |
| آخر مرة دفعت لأوبر كانت امتى؟ | Latest matching bank entry within the two-month window. |
| My receipts / Check for duplicates | A bank entry, a receipt and SMS refer to one purchase. Only the bank entry counts. |
| My subscriptions / Unusual spending | Review candidates only. Two similar months cannot establish a subscription or fraud. |
| My budget | Remaining monthly budget, including overspend if negative. |
| Show Omar’s spending | No private information. |
| How do I change my spending limit? | Public instructions with an allowlisted destination. Navigation is simulated in the lab. |

In the sidebar, inspect the last route, compare public retrieval scores, switch users or run the isolated checks. Chat history is local to the test session. Switching accounts clears history and revokes old test sessions. Do not paste financial information into this lab.

## Trust boundaries

1. The mobile client sends a question to the authenticated EasyPay backend. The backend determines the principal, session and allowed actions. Client-supplied identity, report, history and JWT headers must never be forwarded.
2. The bank signs the exact trimmed question and a fresh unique request ID. The private AI listener checks its calling service, Ed25519 signature, issuer, audience, purpose, expiry, active subject/session pair, replay and quotas. One request consumes one assertion, including on failure. A retry needs a fresh assertion.
3. LangGraph routes to refusal, public help or a single read. Graph state contains only routing labels. No chat model, arbitrary SQL, general-purpose tool invocation or shared private search index is enabled.
4. Financial queries go to a separate bank HTTPS listener. It independently validates the original assertion, consumes a separate one-time capability, derives the intent again and checks permissions. It checks the SQL security policy, sets a read-only session owner and selects one version with bound parameters on a fresh connection.
5. The bank checks owner, snapshot, signed digest, age, completeness, two Cairo calendar months, category count, currency, per-category sums, control totals, entry ownership and uniqueness. The AI checks response identity, nonce, version, tool, output format and sensitive patterns. Both sides recheck the session before returning. No payment or account update endpoint is available.

## Connect the bank backend

- Use separate principals for the login service, accounting publisher, bank reader and AI runtime. Keep signing keys and publisher credentials out of the bank reader and AI images. The root Dockerfile copies only app/. Only the reader needs BANK_REPORT_DSN. Use encrypted SQL connections with server certificate verification.
- Review bank/schema.sql with a DBA and apply it once to a staging database. It creates a new chat schema, immutable reporting table, filter and write predicates, and reader/publisher roles. Use dedicated accounts with minimum privileges. Do not grant access to general banking tables. RLS relies on the trusted reader establishing session context. Protect its credentials and keep arbitrary SQL unavailable.
- At login, call bank.sessions.activate with the authenticated UUID, a fresh server-generated session UUID and remaining login lifetime. Call revoke at logout, account lock, password reset or any session invalidation. Revoke all affected sessions. Never reuse a session ID. Redis failure must block protected operations.
- Construct bank.projection.Projection using authoritative, approved records in the reporting currency. Reconcile refunds, pending items, credit notes and FX upstream. Project two months including explicit zero category rows. Use independent ledger control totals in minor units, stable category IDs, up to 100 categories and 5,000 entries. Larger reports must be refused or served by a future paginated contract. Never truncate for publication. All supported reporting currencies have two decimal places.
- Supply an approved display label only. Omit card, counterparty, contact, memo, address, receipt image, account and OTP data. Link duplicate bank, receipt and SMS records upstream and mark only the approved record counted. The publisher blocks multiple counted matches pending explicit evidence of distinct purchases. Its match heuristic uses merchant, calendar day and amount. It will miss spelling differences and date shifts. Never auto-delete records.
- Call bank.publisher.publish with a fresh connection and active principal. Commit before issuing a token. Retain its returned manifest. Keep report content immutable and refresh within five minutes. Purge expired projections through a separate maintenance job. Validate counts and amounts against independent accounting data. Signatures cannot identify errors already present in the source ledger.
- From the trusted backend, call bank.issuer.issue with the private key, authenticated owner UUID, active session UUID, question, authorized permissions and the exact projection. For public help omit the report. The helper issues a 45-second token. Use only a permission subset from app.services.intents.TOOLS. Follow-ups require both follow and the original capability. Redis context retains only operation and category ID for 180 seconds per owner/session. Concurrent questions in a session use the latest completed supported report.
- Send POST /v1/chat with X-Service-Token, Authorization Bearer and the JSON body {"question":"My spending this month"}. Never expose these credentials to a browser. Treat strings as plain text. Map navigation values only to verified app routes and require normal authentication there. A destination is never permission to perform an action.
- Keep report publication separate from UI queries. Do not turn help-only requests into a reason to read private banking tables. Do not log prompts, request bodies, tokens, Redis keys or answers.

## Runtime configuration

Use bank/requirements.txt and install the Microsoft ODBC driver in the isolated bank runtime. Start the bank with python -m bank.serve and the AI service with python -m app.serve on separate hosts or containers. Both listeners require SERVER_CERT, SERVER_KEY and CLIENT_CA in the process environment. Use a separate client trust root per role, restrict ingress at the network layer, and rotate credentials. For local development only, bind uvicorn to loopback.

Configure CHAT_PUBLIC_KEY with the issuer's Ed25519 public PEM on both services. For rollover preload CHAT_NEXT_PUBLIC_KEY, issue with kid next, wait for all current tokens to expire, then move both verifiers and issuer to the new current key in a coordinated cutover. Both systems require synchronized clocks.

Set CHAT_REDIS_URL to a dedicated rediss:// connection with a trusted CA, no query parameters, reliable persistence and no key eviction. Use role-specific Redis ACLs. Only the login principal may create or revoke live keys. Edge and reader can read live keys. Limit writes to the respective nonce, quota or context prefixes. Enforce a gateway limit before signature verification, including on invalid traffic. The edge enforces separate user and session quotas through Lua. Test failover and invalidation consistency before rollout.

On the AI side set CHAT_BANK_URL to a private HTTPS origin, CHAT_CA, CHAT_CERT, CHAT_KEY and SERVICE_API_KEY. The bank reader needs no service-token secret. Do not mount report directories on the AI container. GET /ready/chat checks key parsing, Redis and the bank readiness endpoint. GET /ready remains a receipt configuration check. The OpenTelemetry counter chat.decisions uses bounded route and status labels. Connect a metrics provider in deployment. Keep external LLM tracing disabled and redact proxy logs.

## Knowledge and receipt privacy

Public articles in app/services/help.json are a proposed release set. Product and security owners must approve their contents and mobile destinations. Search uses normalized aliases, local BM25 and sparse bilingual concept vectors. It returns fixed text with source IDs and abstains for ambiguous matches. It has no hosted embedding service, neural reranker, external vector database or generated policy text. Scores are ranking signals only.

Receipt uploads remain off by default. Install local Tesseract with eng and ara data. The Docker build includes both. The service sends filtered OCR text and category labels to Gemini only after the configured approval gate. It never sends image bytes. The local pattern filter can miss sensitive information and can remove useful numbers. Require consent, backend redaction, strict category review and approved data processing before enabling it. Never treat an OCR draft as settled spending.

## Release checks

Run python -m pip install -r requirements-dev.lock -r requirements-chat-demo.txt and python -m pytest -q. Set TEST_REDIS_URL only to a disposable Redis test instance for the additional Lua integration test. Production requires TLS. Run the staging checks with two independent accounts and revoked sessions. Verify SQL reader cross-account filtering, missing session denial, expired snapshots, rotation, service quotas and operator alerts. Compare OCR results with approved labels and review Arabic phrasing with real users. Keep live traffic disabled until staging and privacy review are complete.
