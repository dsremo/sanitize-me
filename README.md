# SanitizeMe

A personal data-removal toolkit for the Indian and global web. SanitizeMe scans where your email, phone, and username show up online; checks if any of those have appeared in known breaches; and helps you actually get the data taken down through legal opt-out letters under DPDP, GDPR, and CCPA.

There are three pieces in this repo:

- **`web/`** — a Next.js dashboard where the user runs scans and tracks opt-out progress
- **`android/`** — an Android app that sits alongside the dashboard and adds on-device features (HTTPS interception via a local CA, archive removal helpers)
- **`backend/`** — a FastAPI service that does the actual scanning, account discovery, breach lookups, and outbound legal-letter generation

## What it does

1. **Account discovery.** Given an email or username, find every site that account exists on. Uses public probing techniques (forgot-password endpoints via `holehe`, public profile lookups, OSINT-style username enumeration).

2. **Breach checks.** Cross-references the email against breach corpora (HaveIBeenPwned-style, with local breach data fallback).

3. **Phone discovery.** Reverse-lookup APIs (NumVerify, APILayer) to identify phone-number footprint.

4. **Data-broker opt-out.** A built-in catalogue of 200+ data brokers (`backend/data/brokers.json`) with structured opt-out URLs, methods (web form, email, snail mail), legal basis (GDPR, CCPA, DPDP), difficulty rating, and region. The app auto-generates the right opt-out letter for each.

5. **Legal letter templates.** DPDP, GDPR, and CCPA-compliant takedown letters in `backend/api/legal_templates.py`, parameterised on the user's data and the broker's response window.

6. **Web archive removal.** Scripts in `backend/api/archive_removal.py` handle Wayback Machine and Common Crawl removal requests, and emit a properly-formatted `robots.txt` that excludes AI scraper user-agents.

7. **OAuth integration map.** `backend/api/oauth_integrations.py` lists which OAuth providers a given account hangs off (Google, Apple, Facebook, etc.) so the user can revoke at the source.

8. **Temp email and bulk actions.** Spin up disposable inboxes for new sign-ups; run bulk scans / opt-outs across multiple accounts in one go.

## Repo layout

```
.
+-- web/                  Next.js dashboard (TypeScript + React)
|   +-- src/app/          App Router pages: scan, report, dashboard
|   +-- package.json
+-- android/              Android app (Kotlin + Gradle)
|   +-- app/src/main/     Activities, HTTPS interceptor, CA cert export
+-- backend/              FastAPI service
|   +-- main.py
|   +-- api/              Route handlers (one file per feature)
|   +-- scrapers/         Account / phone / public-record discovery
|   +-- db/               SQLAlchemy models + DB session
|   +-- data/brokers.json Curated catalogue of 200+ data brokers
|   +-- requirements.txt
+-- README.md
```

## Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# fill in NUMVERIFY_API_KEY, APILAYER_KEY (optional, for phone discovery)
uvicorn main:app --reload --port 8000
```

Endpoints (excerpt):

| Method | Path | Purpose |
|---|---|---|
| POST | `/scan/email` | Account + breach discovery for an email |
| POST | `/scan/phone` | Reverse phone lookup |
| POST | `/scan/username` | Username footprint via OSINT |
| GET | `/brokers` | Full broker catalogue |
| POST | `/optout/{broker_id}` | Generate opt-out letter for a broker |
| POST | `/letters/dpdp` | Generate DPDP takedown letter |
| POST | `/archive/wayback-removal` | Submit a Wayback Machine removal request |
| GET | `/report/{user_id}` | Aggregated report (used by the web dashboard) |

## Web dashboard

```bash
cd web
npm install
npm run dev          # http://localhost:3000
```

The dashboard hits the FastAPI backend at `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).

## Android app

Requires Android Studio, SDK 34+, device on Android 8.0+ (API 26).

```bash
cd android
./gradlew assembleDebug
adb install app/build/outputs/apk/debug/app-debug.apk
```

Optional: enable HTTPS interception by exporting the SanitizeMe CA cert from inside the app and installing it under Settings -> Security -> Install Certificate -> CA Certificate. This lets the app inspect outbound HTTPS traffic and surface third-party tracking domains.

## External tools

The backend optionally shells out to `holehe` for forgot-password probing across 120+ sites. Install it on your `PATH`:

```bash
pipx install holehe
```

If `holehe` is not on `PATH`, that scanner is silently skipped and the rest of the pipeline still works.

## Status

Local-only. The backend runs on `uvicorn :8000` and the dashboard on `next dev :3000`. There is no hosted instance.

## License

MIT.
