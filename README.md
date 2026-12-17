# PayLens | EasyPay AI service

[Open the demonstration labs and Arabic speaking notes](notebooks/README.md)

This repository contains the private AI service, an isolated bank-side reporting adapter and a local Streamlit lab. EasyPay owns login, authorization policy, accounting, approvals and payment execution.

## Try the banking assistant

```powershell
python -m pip install -r requirements-chat-demo.txt
python -m streamlit run streamlit_chat.py --server.address 127.0.0.1
```

Ask **My spending this month**, then **What about last month?** or **صرفت كام على الأكل الشهر ده؟**. Switch the synthetic account in the sidebar, inspect retrieval and run the security checks. No keys or bank connection are required.

**Breaking change in 0.4** — [Read the issuer, Redis, SQL Server and mTLS integration guide](docs/chat-review.md) before deploying. Production requires a bank-issued single-use authorization and a separate read-only bank service. No SQL credentials or customer report directory belong in the AI runtime.

## Setup

```powershell
python -m pip install -r requirements-dev.txt
# Keep your existing .env, but remove CATEGORIES_JSON and rotate any disclosed secrets.
python -m uvicorn app.main:app --reload
python -m pytest -q
```

The private API requires X-Service-Token on every route. The production entry point disables interactive docs. Copy .env.example to .env and replace SERVICE_API_KEY with a random secret. GET /health checks liveness. GET /ready checks receipt configuration only. SMS and external OCR text processing default to off. GET /ready/chat checks chat dependencies.

## Local Swagger UI

Use the same environment and `SERVICE_API_KEY` as above. Stop any server on port 8000, then run this from the repository root.

```powershell
python -m uvicorn dev:app --reload --host 127.0.0.1
```

Open [Swagger UI](http://127.0.0.1:8000/docs). Click **Authorize**, enter the raw value of `SERVICE_API_KEY` without a Bearer prefix, then try **GET /health**. Expect HTTP 200 and `{"status":"ok"}`. The browser loads Swagger UI assets from a CDN. Keep this entry point local. Only the documentation and schema are public on the local server. All API operations still require the service token.

To try **POST /v1/receipts/extract**, select a PNG in `notebooks/samples` and enter `[{"id":7,"name":"Groceries"},{"id":18,"name":"مطاعم"}]` for categories. This requires Tesseract with eng and ara. Only filtered OCR text and reviewed category labels go to Gemini after approval. Use the offline notebooks for a demo without external requests.

## Trusted backend category contract

`POST /v1/receipts/extract` uses `multipart/form-data`:

- `image`: JPEG, PNG or WebP receipt image.
- `categories`: JSON array of `{"id": integer, "name": string}` entries taken from the **authenticated user's authorized active categories in EasyPay**.
- `X-Service-Token`: secret shared by the EasyPay backend and this private AI service.

The backend must determine user identity and allowed categories; never forward arbitrary category JSON submitted by the mobile/web user. Keep this service on a private network, with TLS and gateway rate limiting. A shared service token authenticates the calling backend but does **not** identify end users.

Example with a local test image:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/v1/receipts/extract" `
  -H "X-Service-Token: YOUR_NEW_SERVICE_TOKEN" `
  -F "image=@C:\path\receipt.jpg" `
  -F 'categories=[{"id":1,"name":"Groceries"},{"id":12,"name":"University"},{"id":14,"name":"Subscriptions"}]'
```

Example response (illustrative only):

```json
{
  "extraction": {
    "merchant": "METRO",
    "total": "373.99",
    "currency": "EGP",
    "date": "2021-09-17",
    "suggested_category": "Groceries",
    "document_type": "receipt",
    "confidence": null
  },
  "suggested_category_id": 1,
  "requires_review": true,
  "warnings": []
}
```

## Responsibility boundaries

Gemini does not convert foreign currency, execute transactions, save expenses, calculate reports or assign uncalibrated confidence scores. AI validation warns about missing fields, foreign currencies, future dates and non-expense documents. The EasyPay backend must check duplicates against its ledger, verify historical FX rates, reconcile card settlements, obtain user confirmation and exclude unresolved records from monthly aggregates.

The category provider is an adapter: `CategoryProvider` and `BackendProvidedCategoryProvider` process authorized per-request categories, while `InMemoryCategoryProvider` supports isolated tests. The service holds no category database and the Gemini prompt cannot invent category IDs.

Do not upload real financial documents to a third-party API without appropriate consent and a suitable data-processing arrangement.

## Integration guide

Use Python 3.12. Run the numbered labs (Lab 09 downloads public samples on first use) with `python demo/run.py` or follow the notebook guide. Docker uses the Linux runtime lock. Only grant the trusted backend network access.

| Requirement | Implementation | Owner of remaining work |
|---|---|---|
| FR-AI-01–07 | Multipart image, Gemini structured extraction, catalog match and review warnings | Backend redacts images, checks consent and converts currency. Mobile lets users edit drafts. |
| FR-AI-08–09 | Every draft requires review, no writes | Backend handles duplicates, links and report inclusion. |
| FR-AI-10–14 | POST /v1/chat handles bilingual help, scoped reports and transaction inquiries | Backend signs per-question assertions and publishes owner-scoped totals. |
| FR-AI-15–16 | POST /v1/messages/parse accepts shared text when SMS_ENABLED=true | Mobile owns paste, permissions and any future capture. |

### Authenticated chat

The new POST /v1/chat body contains only a question. See the [security review, backend contract and Streamlit setup](docs/chat-review.md). Both the service token and a signed chat assertion are required. The previous two-request contract has been removed.

```powershell
python -m pip install -r requirements-chat-demo.txt
python -m streamlit run streamlit_chat.py --server.address 127.0.0.1
```

### SMS templates

Send JSON such as `{"text":"Paid EGP 25 at Metro on 2025-05-01"}`. Supported patterns include Paid, Debited or Purchase of followed by currency, amount, at, merchant, on and ISO date. Arabic supports تم خصم, تم دفع or دفعت followed by amount, currency, لدى or عند or إلى, merchant, بتاريخ and ISO date. Unsupported formats require manual entry. Never send an inbox. A parsed message proves neither settlement nor authenticity.

### Operational limits

* The single model call has one additional attempt for malformed output or selected transient errors, 1,024 output tokens per attempt and a shared timeout budget. Provider failure returns 503. No autonomous tools, retrieval index or persistent memory are needed for these bounded operations.
* Set RECEIPT_UPLOADS_APPROVED=true only behind a backend that obtains consent and redacts sensitive pixels and labels before each request. Local OCR and pattern filtering reduce disclosure but cannot guarantee removal of all personal information. Treat image instructions as hostile and verify all drafts.
* Trace logs include request ID, status, route, duration, model and prompt version. Chat uses Redis quotas. Other routes have a per-process limit. Enforce TLS, distributed user quotas, spend caps, hard request deadlines and body limits at the gateway. Keep secrets separate per environment. Disable provider uploads or revert the feature branch for rollback.
* Before production agree on reporting rules, test against real backend accounts and consented labeled receipts, verify model availability and pricing, and run security, load, privacy and monitoring reviews. Offline fixtures test logic only. No production accuracy or cost claim is made.
