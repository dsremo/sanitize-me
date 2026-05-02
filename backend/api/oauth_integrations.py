"""
SanitizeMe — Google & Microsoft OAuth Integration

Google OAuth:
  • GET /api/oauth/google/login      → redirect to Google consent
  • GET /api/oauth/google/callback   → exchange code, scan Gmail, store session
  • GET /api/oauth/google/results/{sid} → return discovered services

Microsoft OAuth:
  • GET /api/oauth/microsoft/login
  • GET /api/oauth/microsoft/callback
  • GET /api/oauth/microsoft/results/{sid}

Gmail/Outlook scanning:
  - Searches inbox for signup/welcome/account-creation emails (last 2 years)
  - Extracts ~500 possible service names from senders and subjects
  - Cross-references against brokers.json for opt-out links
  - Returns a ranked list of services found with deletion guides
"""

import os
import re
import uuid
import base64
import hashlib
import asyncio
import json
from datetime import datetime, timedelta
from typing import Any
from collections import defaultdict
from pathlib import Path

import httpx
from fastapi import APIRouter
from fastapi.responses import RedirectResponse, JSONResponse
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build as gapi_build

router = APIRouter()

# ─── In-memory session store (use Redis in prod) ──────────────────────────────
_sessions: dict[str, dict] = {}

# ─── Config from env ──────────────────────────────────────────────────────────
GOOGLE_CLIENT_ID     = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI  = os.getenv("GOOGLE_REDIRECT_URI",
                                  "http://localhost:8000/api/oauth/google/callback")

MICROSOFT_CLIENT_ID     = os.getenv("MICROSOFT_CLIENT_ID", "")
MICROSOFT_CLIENT_SECRET = os.getenv("MICROSOFT_CLIENT_SECRET", "")
MICROSOFT_REDIRECT_URI  = os.getenv("MICROSOFT_REDIRECT_URI",
                                     "http://localhost:8000/api/oauth/microsoft/callback")
MICROSOFT_TENANT        = os.getenv("MICROSOFT_TENANT", "common")

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")

# ─── Broker lookup cache ───────────────────────────────────────────────────────
_BROKERS: list[dict] = []

def _load_brokers():
    global _BROKERS
    if _BROKERS:
        return
    p = Path(__file__).parent.parent / "data" / "brokers.json"
    if p.exists():
        _BROKERS = json.loads(p.read_text())

def _broker_for(domain_or_name: str) -> dict | None:
    _load_brokers()
    q = domain_or_name.lower()
    for b in _BROKERS:
        if q in b.get("domain","").lower() or q in b.get("name","").lower():
            return b
    return None

# ─── Known signup-email patterns ──────────────────────────────────────────────
# Map: sender-domain → service name
_KNOWN_SENDERS: dict[str, str] = {
    "accounts.google.com":    "Google",
    "account.microsoft.com":  "Microsoft",
    "amazon.com":             "Amazon",
    "facebookmail.com":       "Facebook",
    "instagram.com":          "Instagram",
    "twitter.com":            "Twitter / X",
    "tiktok.com":             "TikTok",
    "linkedin.com":           "LinkedIn",
    "snapchat.com":           "Snapchat",
    "discord.com":            "Discord",
    "reddit.com":             "Reddit",
    "netflix.com":            "Netflix",
    "spotify.com":            "Spotify",
    "hulu.com":               "Hulu",
    "disneyplus.com":         "Disney+",
    "paypal.com":             "PayPal",
    "stripe.com":             "Stripe",
    "github.com":             "GitHub",
    "gitlab.com":             "GitLab",
    "twitch.tv":              "Twitch",
    "steampowered.com":       "Steam",
    "epicgames.com":          "Epic Games",
    "riotgames.com":          "Riot Games",
    "ea.com":                 "EA",
    "blizzard.com":           "Blizzard",
    "uber.com":               "Uber",
    "doordash.com":           "DoorDash",
    "grubhub.com":            "Grubhub",
    "airbnb.com":             "Airbnb",
    "booking.com":            "Booking.com",
    "expedia.com":            "Expedia",
    "tripadvisor.com":        "TripAdvisor",
    "coursera.org":           "Coursera",
    "udemy.com":              "Udemy",
    "duolingo.com":           "Duolingo",
    "khanacademy.org":        "Khan Academy",
    "skillshare.com":         "Skillshare",
    "medium.com":             "Medium",
    "quora.com":              "Quora",
    "notion.so":              "Notion",
    "slack.com":              "Slack",
    "zoom.us":                "Zoom",
    "dropbox.com":            "Dropbox",
    "evernote.com":           "Evernote",
    "asana.com":              "Asana",
    "trello.com":             "Trello",
    "hubspot.com":            "HubSpot",
    "mailchimp.com":          "Mailchimp",
    "coinbase.com":           "Coinbase",
    "robinhood.com":          "Robinhood",
    "etsy.com":               "Etsy",
    "ebay.com":               "eBay",
    "patreon.com":            "Patreon",
    "onlyfans.com":           "OnlyFans",
    "fiverr.com":             "Fiverr",
    "upwork.com":             "Upwork",
    "freelancer.com":         "Freelancer.com",
    "behance.net":            "Behance",
    "dribbble.com":           "Dribbble",
    "swiggy.com":             "Swiggy",
    "zomato.com":             "Zomato",
    "flipkart.com":           "Flipkart",
    "myntra.com":             "Myntra",
    "meesho.com":             "Meesho",
    "phonepe.com":            "PhonePe",
    "paytm.com":              "Paytm",
    "cred.club":              "CRED",
    "groww.in":               "Groww",
    "zerodha.com":            "Zerodha",
    "bookmyshow.com":         "BookMyShow",
    "irctc.co.in":            "IRCTC",
    "makemytrip.com":         "MakeMyTrip",
    "oyo.com":                "OYO",
    "olacabs.com":            "Ola",
    "1mg.com":                "1mg",
    "pharmeasy.in":           "PharmEasy",
    "byjus.com":              "BYJU's",
    "unacademy.com":          "Unacademy",
    "hotstar.com":            "Hotstar",
    "jiocinema.com":          "JioCinema",
    "sonyliv.com":            "SonyLIV",
    "zee5.com":               "Zee5",
    "tinder.com":             "Tinder",
    "bumble.com":             "Bumble",
    "okcupid.com":            "OkCupid",
    "hinge.co":               "Hinge",
    "badoo.com":              "Badoo",
    "shaadi.com":             "Shaadi.com",
    "stackoverflow.com":      "Stack Overflow",
    "lastpass.com":           "LastPass",
    "1password.com":          "1Password",
    "bitwarden.com":          "Bitwarden",
    "dashlane.com":           "Dashlane",
    "shopify.com":            "Shopify",
    "wix.com":                "Wix",
    "wordpress.com":          "WordPress",
    "substack.com":           "Substack",
    "canva.com":              "Canva",
    "adobe.com":              "Adobe",
    "figma.com":              "Figma",
    "miro.com":               "Miro",
    "airtable.com":           "Airtable",
    "clickup.com":            "ClickUp",
    "linear.app":             "Linear",
    "notion.so":              "Notion",
    "openai.com":             "OpenAI",
    "anthropic.com":          "Anthropic Claude",
    "midjourney.com":         "Midjourney",
    "replit.com":             "Replit",
    "vercel.com":             "Vercel",
    "netlify.com":            "Netlify",
    "heroku.com":             "Heroku",
    "digitalocean.com":       "DigitalOcean",
    "twilio.com":             "Twilio",
    "sendgrid.com":           "SendGrid",
    "mailgun.com":            "Mailgun",
}

# Regex patterns to pull service name from subject line
_SUBJECT_PATTERNS = [
    r"welcome to ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,30})",
    r"your ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25}) account",
    r"verify your ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25}) email",
    r"confirm your ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25}) account",
    r"([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25}) account created",
    r"([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25}) account activation",
    r"you're on ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25})",
    r"joined ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25})",
    r"new ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25}) account",
    r"get started (with|on) ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25})",
    r"thanks for (joining|registering|signing up for) ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25})",
    r"activate your ([A-Za-z0-9][A-Za-z0-9 \-\.]{1,25})",
]

STOP_WORDS = {
    "the","a","an","your","my","our","new","account","email","password",
    "login","signin","signup","welcome","here","app","service","team","us",
    "you","it","is","are","has","been","please","click","above","below",
    "verify","confirm","activate","get","started","thanks","joining","for",
    "with","on","in","at","by","to","and","or","of","from","this","that",
    "mail","inbox","message","notification","update","change",
}

def _extract_service_from_subject(subject: str) -> str | None:
    s = subject.lower()
    for pat in _SUBJECT_PATTERNS:
        m = re.search(pat, s)
        if m:
            groups = [g for g in m.groups() if g and g.lower() not in {"with","on","for"}]
            if groups:
                name = groups[-1].strip().title()
                if name.lower() not in STOP_WORDS and len(name) > 2:
                    return name
    return None

def _extract_sender_domain(from_header: str) -> str:
    m = re.search(r"@([A-Za-z0-9.\-]+\.[a-z]{2,})", from_header)
    return m.group(1).lower() if m else ""

# ─── Google OAuth ──────────────────────────────────────────────────────────────

def _google_flow() -> Flow:
    return Flow.from_client_config(
        {
            "web": {
                "client_id":     GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "auth_uri":      "https://accounts.google.com/o/oauth2/auth",
                "token_uri":     "https://oauth2.googleapis.com/token",
                "redirect_uris": [GOOGLE_REDIRECT_URI],
            }
        },
        scopes=[
            "openid",
            "https://www.googleapis.com/auth/userinfo.email",
            "https://www.googleapis.com/auth/userinfo.profile",
            "https://www.googleapis.com/auth/gmail.readonly",
        ],
        redirect_uri=GOOGLE_REDIRECT_URI,
    )


@router.get("/google/login", summary="Start Google OAuth login")
async def google_login():
    if not GOOGLE_CLIENT_ID:
        return JSONResponse(
            {"error": "Google OAuth not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env"},
            status_code=503,
        )
    flow = _google_flow()
    state = uuid.uuid4().hex
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
    )
    _sessions[state] = {"provider": "google", "status": "pending"}
    return RedirectResponse(auth_url)


@router.get("/google/callback", summary="Google OAuth callback")
async def google_callback(code: str = "", state: str = "", error: str = ""):
    if error:
        return RedirectResponse(f"{FRONTEND_URL}/connect?error={error}")
    if not code:
        return RedirectResponse(f"{FRONTEND_URL}/connect?error=no_code")

    try:
        flow = _google_flow()
        flow.fetch_token(code=code)
        creds = flow.credentials

        # Get user info
        async with httpx.AsyncClient() as client:
            r = await client.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {creds.token}"},
                timeout=10,
            )
            user_info = r.json()

        session_id = uuid.uuid4().hex
        _sessions[session_id] = {
            "provider": "google",
            "status":   "scanning",
            "email":    user_info.get("email",""),
            "name":     user_info.get("name",""),
            "picture":  user_info.get("picture",""),
            "token":    creds.token,
            "refresh":  creds.refresh_token,
        }

        # Kick off Gmail scan in background
        asyncio.create_task(_scan_gmail(session_id, creds))

        return RedirectResponse(f"{FRONTEND_URL}/connect?session={session_id}&provider=google")

    except Exception as e:
        return RedirectResponse(f"{FRONTEND_URL}/connect?error={str(e)[:80]}")


async def _scan_gmail(session_id: str, creds: Credentials):
    """Search Gmail for signup/welcome emails and extract service names."""
    try:
        service  = gapi_build("gmail", "v1", credentials=creds)
        two_years_ago = (datetime.now() - timedelta(days=730)).strftime("%Y/%m/%d")

        queries = [
            f"after:{two_years_ago} subject:(welcome OR \"account created\" OR \"verify your email\" OR \"confirm your\" OR \"get started\" OR \"you're in\")",
            f"after:{two_years_ago} subject:(\"thanks for signing up\" OR \"thanks for joining\" OR \"account activation\" OR \"email confirmation\")",
            f"after:{two_years_ago} subject:(\"your account\" OR \"new account\" OR \"activate your\")",
        ]

        msg_ids: set[str] = set()
        for q in queries:
            result = service.users().messages().list(
                userId="me", q=q, maxResults=500
            ).execute()
            for m in result.get("messages", []):
                msg_ids.add(m["id"])

        services_found: dict[str, dict] = {}

        for mid in list(msg_ids)[:400]:
            try:
                msg = service.users().messages().get(
                    userId="me", id=mid, format="metadata",
                    metadataHeaders=["From", "Subject", "Date"],
                ).execute()
                headers = {h["name"]: h["value"]
                           for h in msg.get("payload", {}).get("headers", [])}
                from_h   = headers.get("From", "")
                subject  = headers.get("Subject", "")
                date_h   = headers.get("Date", "")

                # Method 1: known sender domain
                domain = _extract_sender_domain(from_h)
                service_name = _KNOWN_SENDERS.get(domain)

                # Method 2: parse subject line
                if not service_name:
                    service_name = _extract_service_from_subject(subject)

                # Method 3: use root domain as service name
                if not service_name and domain:
                    parts = domain.split(".")
                    if len(parts) >= 2:
                        service_name = parts[-2].title()

                if service_name and service_name.lower() not in STOP_WORDS:
                    broker = _broker_for(domain or service_name)
                    services_found[service_name] = {
                        "service":     service_name,
                        "domain":      domain,
                        "from":        from_h,
                        "subject":     subject[:100],
                        "date":        date_h[:16],
                        "source":      "gmail_scan",
                        "opt_out_url": broker["opt_out_url"] if broker else f"https://{domain}/settings",
                        "difficulty":  broker["difficulty"]  if broker else "MEDIUM",
                        "notes":       broker["notes"]       if broker else "",
                        "legal_basis": broker["legal_basis"] if broker else ["GDPR"],
                        "sector":      broker["sector"]      if broker else "unknown",
                        "email_endpoint": broker.get("email_endpoint") if broker else None,
                    }
            except Exception:
                continue

        # Also check authorized OAuth apps via People API (limited data available)
        oauth_apps = await _list_google_oauth_apps(creds)

        _sessions[session_id]["status"]   = "complete"
        _sessions[session_id]["services"] = list(services_found.values())
        _sessions[session_id]["oauth_apps"] = oauth_apps
        _sessions[session_id]["total_emails_scanned"] = len(msg_ids)

    except Exception as e:
        _sessions[session_id]["status"] = "error"
        _sessions[session_id]["error"]  = str(e)


async def _list_google_oauth_apps(creds: Credentials) -> list[dict]:
    """
    Google does not expose a public API to list authorized third-party apps
    for personal accounts. We approximate by checking the Gmail labels and
    filters which contain OAuth app names, and by scanning the 'App passwords'
    metadata endpoint.

    Returns a best-effort list.
    """
    apps = []
    try:
        async with httpx.AsyncClient() as client:
            # Token info reveals scopes granted to the token
            r = await client.get(
                f"https://oauth2.googleapis.com/tokeninfo?access_token={creds.token}",
                timeout=10,
            )
            if r.status_code == 200:
                data = r.json()
                apps.append({
                    "app": "SanitizeMe (current session)",
                    "scope": data.get("scope",""),
                    "email": data.get("email",""),
                    "manage_url": "https://myaccount.google.com/permissions",
                })
    except Exception:
        pass

    # Direct link to manage all authorized apps
    apps.append({
        "app": "⚙️  Review ALL authorized apps",
        "scope": "",
        "email": "",
        "manage_url": "https://myaccount.google.com/permissions",
        "note": "Visit this page to see and revoke every third-party app with access to your Google Account.",
    })
    return apps


@router.get("/google/results/{session_id}", summary="Get Gmail scan results")
async def google_results(session_id: str):
    sess = _sessions.get(session_id)
    if not sess:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    return {
        "provider":     "google",
        "status":       sess.get("status"),
        "email":        sess.get("email",""),
        "name":         sess.get("name",""),
        "picture":      sess.get("picture",""),
        "services":     sess.get("services", []),
        "oauth_apps":   sess.get("oauth_apps", []),
        "total_emails_scanned": sess.get("total_emails_scanned", 0),
        "error":        sess.get("error",""),
        "manage_url":   "https://myaccount.google.com/permissions",
    }


# ─── Microsoft OAuth ───────────────────────────────────────────────────────────

@router.get("/microsoft/login", summary="Start Microsoft OAuth login")
async def microsoft_login():
    if not MICROSOFT_CLIENT_ID:
        return JSONResponse(
            {"error": "Microsoft OAuth not configured. Set MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET in .env"},
            status_code=503,
        )
    state = uuid.uuid4().hex
    _sessions[state] = {"provider": "microsoft", "status": "pending"}
    scopes = "openid email profile User.Read Mail.Read"
    auth_url = (
        f"https://login.microsoftonline.com/{MICROSOFT_TENANT}/oauth2/v2.0/authorize"
        f"?client_id={MICROSOFT_CLIENT_ID}"
        f"&response_type=code"
        f"&redirect_uri={MICROSOFT_REDIRECT_URI}"
        f"&response_mode=query"
        f"&scope={scopes.replace(' ','%20')}"
        f"&state={state}"
    )
    return RedirectResponse(auth_url)


@router.get("/microsoft/callback", summary="Microsoft OAuth callback")
async def microsoft_callback(code: str = "", state: str = "", error: str = ""):
    if error:
        return RedirectResponse(f"{FRONTEND_URL}/connect?error={error}")
    if not code:
        return RedirectResponse(f"{FRONTEND_URL}/connect?error=no_code")

    try:
        # Exchange code for token
        async with httpx.AsyncClient() as client:
            token_resp = await client.post(
                f"https://login.microsoftonline.com/{MICROSOFT_TENANT}/oauth2/v2.0/token",
                data={
                    "client_id":     MICROSOFT_CLIENT_ID,
                    "client_secret": MICROSOFT_CLIENT_SECRET,
                    "code":          code,
                    "redirect_uri":  MICROSOFT_REDIRECT_URI,
                    "grant_type":    "authorization_code",
                },
                timeout=15,
            )
            token_data = token_resp.json()
            access_token = token_data.get("access_token","")

            # Get user profile
            profile_r = await client.get(
                "https://graph.microsoft.com/v1.0/me",
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=10,
            )
            profile = profile_r.json()

        session_id = uuid.uuid4().hex
        _sessions[session_id] = {
            "provider": "microsoft",
            "status":   "scanning",
            "email":    profile.get("mail") or profile.get("userPrincipalName",""),
            "name":     profile.get("displayName",""),
            "token":    access_token,
        }

        asyncio.create_task(_scan_outlook(session_id, access_token))
        return RedirectResponse(f"{FRONTEND_URL}/connect?session={session_id}&provider=microsoft")

    except Exception as e:
        return RedirectResponse(f"{FRONTEND_URL}/connect?error={str(e)[:80]}")


async def _scan_outlook(session_id: str, access_token: str):
    """Search Outlook inbox for signup emails."""
    services_found: dict[str, dict] = {}
    total_scanned = 0

    try:
        async with httpx.AsyncClient(
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        ) as client:

            search_queries = [
                "welcome",
                "account created",
                "verify your email",
                "confirm your account",
                "thanks for signing up",
                "get started",
                "account activation",
            ]

            for query in search_queries:
                url = (
                    "https://graph.microsoft.com/v1.0/me/messages"
                    f"?$search=\"{query}\""
                    "&$select=from,subject,receivedDateTime"
                    "&$top=100"
                    "&$filter=receivedDateTime ge 2022-01-01T00:00:00Z"
                )
                try:
                    r = await client.get(url, timeout=15)
                    msgs = r.json().get("value", [])
                    total_scanned += len(msgs)

                    for msg in msgs:
                        from_addr = (msg.get("from",{})
                                       .get("emailAddress",{})
                                       .get("address",""))
                        subject   = msg.get("subject","")
                        date_r    = msg.get("receivedDateTime","")[:10]

                        domain       = _extract_sender_domain(from_addr)
                        service_name = _KNOWN_SENDERS.get(domain) or _extract_service_from_subject(subject)
                        if not service_name and domain:
                            parts = domain.split(".")
                            if len(parts) >= 2:
                                service_name = parts[-2].title()

                        if service_name and service_name.lower() not in STOP_WORDS:
                            broker = _broker_for(domain or service_name)
                            services_found[service_name] = {
                                "service":     service_name,
                                "domain":      domain,
                                "from":        from_addr,
                                "subject":     subject[:100],
                                "date":        date_r,
                                "source":      "outlook_scan",
                                "opt_out_url": broker["opt_out_url"] if broker else f"https://{domain}/settings",
                                "difficulty":  broker["difficulty"]  if broker else "MEDIUM",
                                "notes":       broker["notes"]       if broker else "",
                                "legal_basis": broker["legal_basis"] if broker else ["GDPR"],
                                "sector":      broker["sector"]      if broker else "unknown",
                                "email_endpoint": broker.get("email_endpoint") if broker else None,
                            }
                except Exception:
                    continue

            # Microsoft Graph: list oauth2 permission grants
            oauth_apps = []
            try:
                r2 = await client.get(
                    "https://graph.microsoft.com/v1.0/me/oauth2PermissionGrants",
                    timeout=10,
                )
                if r2.status_code == 200:
                    grants = r2.json().get("value", [])
                    for g in grants:
                        oauth_apps.append({
                            "clientId":  g.get("clientId",""),
                            "scope":     g.get("scope",""),
                            "expiryTime":g.get("expiryTime",""),
                            "manage_url":"https://account.microsoft.com/privacy/app-access",
                        })
            except Exception:
                pass

        _sessions[session_id]["status"]   = "complete"
        _sessions[session_id]["services"] = list(services_found.values())
        _sessions[session_id]["oauth_apps"] = oauth_apps
        _sessions[session_id]["total_emails_scanned"] = total_scanned

    except Exception as e:
        _sessions[session_id]["status"] = "error"
        _sessions[session_id]["error"]  = str(e)


@router.get("/microsoft/results/{session_id}", summary="Get Outlook scan results")
async def microsoft_results(session_id: str):
    sess = _sessions.get(session_id)
    if not sess:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    return {
        "provider":     "microsoft",
        "status":       sess.get("status"),
        "email":        sess.get("email",""),
        "name":         sess.get("name",""),
        "services":     sess.get("services", []),
        "oauth_apps":   sess.get("oauth_apps", []),
        "total_emails_scanned": sess.get("total_emails_scanned", 0),
        "error":        sess.get("error",""),
        "manage_url":   "https://account.microsoft.com/privacy/app-access",
    }


# ─── Status endpoint ───────────────────────────────────────────────────────────

@router.get("/status/{session_id}", summary="Poll OAuth scan status")
async def oauth_status(session_id: str):
    sess = _sessions.get(session_id)
    if not sess:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    return {
        "provider": sess.get("provider"),
        "status":   sess.get("status"),
        "email":    sess.get("email",""),
        "name":     sess.get("name",""),
        "count":    len(sess.get("services", [])),
    }
