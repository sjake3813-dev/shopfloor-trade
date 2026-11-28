# ShopFloor Trade

**K-Dub Hacks 2026 · Manufacturing AI (FEWA Group) · Track A: Your Data, Working for You.** Trade-ready product data
for a 45-person manufacturer: a CUSMA content tracker and an EU Digital Product Passport from one set of evidence,
with the company in control of what goes out. Built solo by Jacob Smith with Claude Code and the CODITECT framework,
as a case study.

> Prove an input once, reuse it for CUSMA and the passport.

**Live demo:** https://shopfloor-trade.fly.dev

| Sign in as | Username | What you see |
|---|---|---|
| Avonbrook staff | `admin` | The whole app |
| Brennick's buyer (a U.S. customer) | `customer` | Only Brennick's portal: their parts, published origin statements, their requests |

Judges: the sign-in page has one-click **Demo admin** and **Demo customer** buttons. Demo sessions can do everything
except change the AI key or the privacy rules. Set the secret `SFR_DEMO_BUTTONS=0` to turn the buttons (and their
sessions) off after judging. The product passport at `/passport/AMB-230` is public.

## What it does

| Area | What you get | AI or rules |
|---|---|---|
| Evidence room | Every file and website page gets an ID, type, language, date and standing (current / superseded / draft / expired / irrelevant) | Local extraction (PDF, DOCX, XLSX, CSV, EML, EDI, OCR in English and French); catalog by AI |
| Living evidence | Expired or missing supplier certificates, a supplier list that says "valid" when the certificate expired, unapproved suppliers on BOMs, all re-checked against today's date | Rules only, no AI |
| Trade home | The five parts at a glance: regional value content, Canadian content, unproven inputs, what's been published to the customer | Rules |
| Contradictions | Where the website, invoices and certificates disagree: a CUSMA certificate claiming origin the BOM can't support, HS 8431.39 against 7326.90, "Québec aluminium" against a UAE-cast mill certificate, passport mass 1.24 vs 1.42 kg | AI, every quote checked |
| Ask the evidence | Plain-language questions answered with cited quotes, across English, French and Spanish documents | Multilingual search + AI |
| Phone scanner | Photograph a certificate or packing slip at `/scan.html`: OCR, filed in the evidence room, rules re-run at once, AI triage says which red tags it could clear or raise | OCR + rules + AI |
| CUSMA content | Every BOM input traced to supplier and origin with evidence; regional value content (transaction value and net cost) and Canadian content computed line by line; HS suggestions for a broker | Evidence by AI, math by rules |
| Product passport | AMB-230 passport fields for the EU buyer, each with its source; the public QR page shows only approved fields, in **English or French** (`?lang=fr`) | AI, cited; translation cached once |
| Customer portal | Brennick signs in and sees only its own parts. Avonbrook publishes origin statements (signed by a person) and answers document requests with files from the evidence room | Rules and people |
| Buyer-agent MCP | `https://shopfloor-trade.fly.dev/buyer/brennick/mcp`: Brennick's own AI agent asks "Does BMH-IM-5120 qualify under CUSMA?" or "Show me the passport for AMB-230 in French" and gets the published answer with its sources. Tools: `my_parts`, `cusma_origin`, `product_passport`, `request_document`, `my_requests`. Same sign-in and same "published only" rule as the portal; each customer reaches only its own endpoint | Rules |
| Internal MCP (stdio) | Avonbrook's own agents: evidence search, documents (withheld refused), live alerts, CUSMA, passport, Ask | Rules + AI |

## Architecture

```mermaid
flowchart LR
  A[Company folder<br/>+ website] --> B[Local extraction<br/>PDF, Word, Excel, email, EDI,<br/>tesseract OCR eng+fra]
  P[Phone scanner] --> B
  B --> C{Privacy filter}
  C -- withheld --> X[(never sent)]
  C --> D[Evidence corpus<br/>stable IDs D001...]
  D --> R[Rules engine<br/>dates, money, BOM math]
  D --> E[Evidence packs<br/>~40k characters each,<br/>one per clause group or theme]
  E --> M[AI model<br/>parallel requests]
  M --> Q[Quote checker<br/>every quote matched<br/>against the source]
  R --> H[Human review<br/>approve / needs info / reject]
  Q --> H
  H --> U[Web app]
  H --> CP[Customer portal]
  H --> PP[Public passport QR]
  H --> MCP[MCP server]
```

**How it plugs into a headless CMS like Payload.** The company's files stay in a folder it controls (local disk,
a NAS or its own cloud bucket); this app is an index and an API on top, never a copy. Each catalog `doc_type` maps
to a Payload collection (Invoices, MillCertificates, SupplierCertificates, BOMs, Procedures…), and every extracted
value keeps `source` (doc ID + exact quote), `verified` (the quote check) and `approved_by` (the human review),
which is exactly what `data/store/reviews.json` holds today. The MCP server would then query Payload's REST or
GraphQL API instead of the JSON store, with the same tools and the same "published data only" rule for buyers.

```mermaid
flowchart LR
  F[(Company-owned folder<br/>or bucket)] --> S[ShopFloor Ready<br/>extract, check, review]
  S -- "values + source + verified + approved_by" --> P[Payload CMS<br/>collections per doc type]
  P --> M[MCP server / REST API]
  M --> AG[Buyer's or auditor's AI agent]
```

**Trade-offs we made**
- **Small evidence packs instead of one huge prompt.** The event model is slow on long prompts, so each ISO clause group, contradiction theme and supplier group gets its own pack of about 40k characters, sent in parallel. A whole contradiction pass takes about 90 seconds instead of timing out after 20 minutes. Results are cached per pack, so a failed piece re-runs alone.
- **Rules for anything with a date or a dollar amount.** The AI never decides whether a certificate is expired or what the regional value content is. Code does, every time.
- **Multilingual retrieval.** Questions are expanded with French and Spanish terms (cast → coulée, certificate → certificat, supplier → fournisseur) so the French mill certificate is found for an English question.
- **Quote checking instead of trusting the model.** Every quote is matched against the original text: ✓ found, ≈ mostly, ? not found.
- **Unproven counts against you.** An input with no origin proof is non-originating until a person says otherwise.

## Models and services

| What | Used for |
|---|---|
| **GLM-5.3 on Spur Compute** (`spur-glm-5-3`, hosted in Canada, no data retention), OpenAI-compatible API | All AI analyses in the live demo, using the event's credits. About US$0.50 of credits for the whole data room |
| **Anthropic Claude** (optional) | Same code path with structured outputs and prompt caching; switch by pasting an Anthropic key in Data control |
| tesseract OCR (English + French) | Scans and phone photos |
| FastAPI, plain JavaScript (no build step) | Server and web app |
| Fly.io (Toronto region, persistent volume) | Hosting |
| MCP Python SDK | The agent front door |

## How the company stays in control

- Files stay in the company's folder (`data/avonbrook-raw/`); the app is an index on top.
- **Privacy rules run before any AI call.** Files named `DO_NOT_SHARE`, HR exports, or files with home phones and birth dates are withheld automatically; a reviewer can block or allow any file.
- **Egress log.** Every AI call records when, why, which files and how many tokens.
- **A person decides.** Every clause, contradiction, HS code, passport field and customer statement has Approve / Needs info / Reject, with a name and time, saved in `data/store/reviews.json`.
- **Customers see only what is published.** A customer account is blocked from every page and API except its own portal.
- Nothing is a legal or customs determination; the auditor still certifies and the broker still rules.

## Rule-based sentinels (no AI)

Run on every document, every time, against today's date (`app/sentinel.py`):

- **Expiry sentinel** reads certificates and letters in English, French and Spanish ("Valid To", "Date d'expiration", "est échu depuis le…", "vigencia hasta").
- **Register vs source** catches a register that says "valid" while the supplier's own certificate says expired.
- **Training sentinel** finds lapsed welder tickets (critical when the notes tie the person to a product), expiring qualifications and missing orientation records.
- **Revision sentinel** groups versions of one document and flags exports built on an outdated revision.
- **Payables sentinel** flags the same invoice entered or paid twice.

## MCP front doors for agents

**A buyer's agent (over HTTP, published data only):**

```bash
claude mcp add --transport http avonbrook https://shopfloor-trade.fly.dev/buyer/brennick/mcp \
  --header "Authorization: Basic $(printf 'customer:PASSWORD' | base64)"
```

Then ask your agent: "Does BMH-IM-5120 qualify under CUSMA?", "Show me the AMB-230 passport in French", or
"Ask Avonbrook for the mill certificate for lot 26-0611". The request lands in Avonbrook's Customer portal queue.

**Avonbrook's own agents (stdio, on the company's machine):**

```bash
claude mcp add avonbrook -- "$PWD/.venv/bin/python" -m app.mcp_server
```

Tools: `search_evidence`, `get_document` (withheld files refused), `live_alerts`, `cusma_content`,
`product_passport` (approved public fields only), `iso_readiness_summary`, `ask_avonbrook`.
Every call is logged in `data/store/access_log.jsonl` and shown in the Data control tab.

## Run it

```bash
cd shopfloor-trade
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # add SFR_API_KEY (Spur or another OpenAI-compatible gateway) or an Anthropic key
# put the Avonbrook data room in data/avonbrook-raw/
.venv/bin/python -m app.corpus          # extract the files and crawl the website
.venv/bin/python -m app.run_all         # run every AI analysis once (cached afterwards)
.venv/bin/uvicorn app.server:app --port 8077
```

Open http://localhost:8077. Requires `tesseract` (with the French language pack) for OCR. With no passwords set,
the local app opens without a sign-in.

**Deploy (Fly.io):** `fly deploy --app shopfloor-trade --ha=false`. Secrets: `SFR_PROVIDER`, `SFR_API_KEY`,
`SFR_BASE_URL`, `SFR_MODEL`, `SFR_PASSWORD` (admin) and `SFR_CUSTOMER_PASSWORD`.

**Companion app:** the ISO 9001 side (readiness, audit rehearsal, coach) is a separate application, ShopFloor Audit,
built on the same evidence core.

## What we'd build next

- **Keep the evidence fresh:** agents that watch the inbox and supplier portals, re-check certificates as they arrive, and close red tags with a person's approval.
- **Broker hand-off:** export each part's origin file (inputs, proofs, RVC math, HS reasoning) as a package a customs broker can sign off in one sitting.
- **Every customer on the portal:** Harrowgate and Lindqvist & Haag accounts, with passport data and certificates published per customer.
- **Structured records:** each document type becomes a collection (invoices, mill certificates, supplier certificates, BOMs) where every value keeps its source, confidence and verified flag.
- **Passports for every part:** the same approved fields generated for AMB-210 to AMB-250, each behind its own QR code.

All Avonbrook data is fictitious (K-Dub Hacks 2026) and is not included in this repository.
