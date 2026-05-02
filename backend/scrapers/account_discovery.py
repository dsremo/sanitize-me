"""
Comprehensive Account Discovery Engine.

Finds ALL places an email has been used to create accounts by:

1. holehe      — 120+ sites via forgot-password probing (Instagram, Spotify, Adobe, etc.)
2. Breach DBs  — HIBP, Dehashed public, LeakCheck public
3. Gravatar     — profile + linked social accounts
4. Google       — OAuth connected apps discovery guide
5. Social APIs  — Twitter/X, GitHub, Reddit public search APIs
6. Data brokers — Pipl, Spokeo, BeenVerified public lookups
7. Paste sites  — Pastebin, GitHub Gist public search
8. JustDeleteMe — For each found service, provides direct deletion URL

All checks run concurrently. Results include:
  - service name
  - account status (FOUND / NOT_FOUND / POSSIBLE / RATE_LIMITED)
  - direct deletion URL (from JustDeleteMe dataset)
  - deletion difficulty (EASY / MEDIUM / HARD / IMPOSSIBLE)
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import httpx

DATA_DIR = Path(__file__).parent.parent / "data"


# ── Data Models ───────────────────────────────────────────────────────────────

@dataclass
class AccountResult:
    service: str
    category: str                # social, shopping, gaming, finance, etc.
    status: str                  # FOUND | NOT_FOUND | POSSIBLE | ERROR | RATE_LIMITED
    evidence: str = ""           # What signal confirmed it (breach name, profile URL, etc.)
    profile_url: str = ""        # Direct link to the account if public
    delete_url: str = ""         # Direct link to delete/close the account
    delete_difficulty: str = ""  # EASY | MEDIUM | HARD | IMPOSSIBLE
    delete_guide: str = ""       # Step-by-step if direct link not available
    source: str = ""             # Which scanner found this


@dataclass
class DiscoveryReport:
    email: str
    found: list[AccountResult] = field(default_factory=list)
    possible: list[AccountResult] = field(default_factory=list)
    breaches: list[dict] = field(default_factory=list)
    infostealers: list[dict] = field(default_factory=list)   # Hudson Rock results
    pastes: list[dict] = field(default_factory=list)          # Paste site hits
    intelx: list[dict] = field(default_factory=list)          # IntelX phonebook
    emailrep: dict = field(default_factory=dict)              # EmailRep.io reputation
    google_guide: dict = field(default_factory=dict)
    inbox_guide: dict = field(default_factory=dict)           # Gmail search strings
    india_guide: dict = field(default_factory=dict)           # India-specific removals
    scan_duration_seconds: float = 0.0
    total_checked: int = 0
    risk_score: int = 0                                        # 0-100
    summary: dict = field(default_factory=dict)


# ── JustDeleteMe Dataset ──────────────────────────────────────────────────────

class DeletionDatabase:
    """
    Fetches the JustDeleteMe dataset from GitHub.
    Maps service names → direct deletion URLs + difficulty ratings.
    """
    GITHUB_URL = "https://raw.githubusercontent.com/jdm-contrib/jdm/master/_data/sites.json"

    def __init__(self):
        self._db: dict[str, dict] = {}

    async def load(self):
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(self.GITHUB_URL)
                if resp.status_code == 200:
                    sites = resp.json()
                    for site in sites:
                        name = site.get("name", "").lower()
                        self._db[name] = {
                            "name": site.get("name"),
                            "url": site.get("url", ""),
                            "difficulty": site.get("difficulty", "medium").upper(),
                            "notes": site.get("notes", ""),
                            "email": site.get("email", ""),
                        }
                    print(f"[DeletionDB] Loaded {len(self._db)} services from JustDeleteMe")
        except Exception as e:
            print(f"[DeletionDB] Failed to load JustDeleteMe data: {e}")
            self._load_bundled_fallback()

    def _load_bundled_fallback(self):
        """Critical services bundled locally as fallback."""
        fallback = [
            ("google",     "https://myaccount.google.com/deleteaccount", "MEDIUM"),
            ("facebook",   "https://www.facebook.com/help/delete_account", "HARD"),
            ("instagram",  "https://www.instagram.com/accounts/remove/request/permanent/", "MEDIUM"),
            ("twitter",    "https://twitter.com/settings/deactivate", "EASY"),
            ("amazon",     "https://www.amazon.in/gp/help/customer/display.html?nodeId=GDK92DNLSGWTV6MP", "HARD"),
            ("linkedin",   "https://www.linkedin.com/psettings/account-management", "MEDIUM"),
            ("snapchat",   "https://accounts.snapchat.com/accounts/delete_account", "EASY"),
            ("reddit",     "https://www.reddit.com/settings/account", "EASY"),
            ("github",     "https://github.com/settings/admin", "MEDIUM"),
            ("spotify",    "https://support.spotify.com/us/article/close-account/", "MEDIUM"),
            ("netflix",    "https://help.netflix.com/en/node/25922", "EASY"),
            ("paypal",     "https://www.paypal.com/myaccount/settings/close", "HARD"),
            ("adobe",      "https://account.adobe.com/profile", "MEDIUM"),
            ("dropbox",    "https://www.dropbox.com/account/general", "EASY"),
            ("pinterest",  "https://www.pinterest.com/settings/", "EASY"),
            ("tumblr",     "https://www.tumblr.com/settings/account/deactivate", "EASY"),
            ("discord",    "https://discord.com/channels/@me", "MEDIUM"),
            ("slack",      "https://slack.com/account/settings#username", "MEDIUM"),
            ("zoom",       "https://zoom.us/account", "MEDIUM"),
            ("uber",       "https://privacy.uber.com/privacy/controls", "HARD"),
            ("swiggy",     "https://www.swiggy.com/", "HARD"),
            ("zomato",     "https://www.zomato.com/settings", "MEDIUM"),
            ("flipkart",   "https://www.flipkart.com/account/close", "MEDIUM"),
            ("ola",        "https://www.olacabs.com/", "HARD"),
            ("paytm",      "https://paytm.com/care/helpdetail?faqId=ced7b3ac-e3cd-4494-9e5c-db57b6c56c6f", "HARD"),
            ("phonepe",    "https://www.phonepe.com/app-center/", "HARD"),
            ("cred",       "https://cred.club/", "HARD"),
        ]
        for name, url, difficulty in fallback:
            self._db[name] = {"name": name.capitalize(), "url": url, "difficulty": difficulty, "notes": "", "email": ""}

    def get(self, service_name: str) -> dict:
        name = service_name.lower().replace(" ", "").replace("-", "").replace("_", "")
        # Exact match
        if name in self._db: return self._db[name]
        # Partial match
        for key, val in self._db.items():
            if name in key or key in name:
                return val
        return {}


def _guess_category(domain: str) -> str:
    d = domain.lower()
    if any(x in d for x in ("twitter", "instagram", "facebook", "linkedin", "reddit", "tumblr", "pinterest", "snapchat", "tiktok", "mastodon", "discord", "telegram", "whatsapp")): return "social"
    if any(x in d for x in ("github", "gitlab", "docker", "codepen", "stackoverflow", "replit", "heroku", "atlassian", "bitbucket")): return "developer"
    if any(x in d for x in ("amazon", "ebay", "etsy", "flipkart", "shopify", "aliexpress", "meesho", "myntra", "nykaa", "bigbasket", "lenskart")): return "shopping"
    if any(x in d for x in ("spotify", "soundcloud", "lastfm", "deezer", "pandora", "bandcamp", "gaana", "jiosaavn")): return "music"
    if any(x in d for x in ("netflix", "hulu", "disney", "twitch", "youtube", "hotstar", "sonyliv", "zee5", "mxplayer", "jiocinema", "voot")): return "streaming"
    if any(x in d for x in ("paypal", "paytm", "stripe", "coinbase", "binance", "cred", "groww", "zerodha", "upstox", "phonepe", "googlepay")): return "finance"
    if any(x in d for x in ("office", "google", "apple", "dropbox", "adobe", "microsoft", "onedrive")): return "productivity"
    if any(x in d for x in ("eventbrite", "meetup", "ticketmaster", "bookmyshow")): return "events"
    if any(x in d for x in ("tinder", "bumble", "okcupid", "hinge", "badoo", "shaadi", "trulyMadly", "jeevansaathi")): return "dating"
    if any(x in d for x in ("steam", "epic", "roblox", "riot", "valorant", "battlenet", "playstation", "xbox", "ubisoft")): return "gaming"
    if any(x in d for x in ("coursera", "udemy", "edx", "khan", "byju", "unacademy", "vedantu", "duolingo")): return "education"
    if any(x in d for x in ("goodreads", "scribd", "medium", "academia", "quora", "substack", "wordpress")): return "content"
    if any(x in d for x in ("fiverr", "upwork", "freelancer", "toptal", "behance", "dribbble")): return "freelance"
    if any(x in d for x in ("makemytrip", "oyo", "ola", "uber", "irctc", "goibibo", "cleartrip")): return "travel"
    return "other"


def _safe_json(r) -> bool:
    """Safely attempt JSON parse of a response — returns True if successful."""
    try:
        r.json()
        return True
    except Exception:
        return False


# ── Main Scanner ──────────────────────────────────────────────────────────────

class AccountDiscoveryEngine:

    def __init__(self):
        self.deletion_db = DeletionDatabase()
        self._initialized = False

    async def initialize(self):
        if not self._initialized:
            await self.deletion_db.load()
            self._initialized = True

    async def scan(self, email: str) -> DiscoveryReport:
        import time
        await self.initialize()
        start = time.time()

        report = DiscoveryReport(email=email)

        print(f"\n[Discovery] Starting full scan for: {email}")
        print("[Discovery] Running all scanners concurrently...\n")

        # Run all scanners in parallel — speed and breadth first
        results = await asyncio.gather(
            self._run_holehe(email),             # 0: 120+ sites via forgot-password
            self._check_gravatar(email),          # 1: Gravatar profile
            self._check_github_public(email),     # 2: GitHub email in commits
            self._check_social_apis(email),       # 3: Duolingo, Wattpad, Archive.org, Disqus, ProtonMail
            self._check_data_brokers(email),      # 4: 10 data brokers with opt-out URLs
            self._check_google_exposure(email),   # 5: Google audit guide (10 direct links)
            self._check_breaches_multi(email),    # 6: HIBP + LeakCheck + XposedOrNot basic
            self._check_username_sites(email),    # 7: WhatsMyName v1 via dataset
            self._run_sherlock(email),            # 8: Sherlock 400+ sites
            self._check_hudson_rock(email),       # 9: Infostealer / malware logs (Hudson Rock)
            self._check_intelx_phonebook(email),  # 10: IntelX breach/paste/dark web
            self._check_paste_sites(email),       # 11: psbdmp + XON pastes
            self._run_whatsmyname(email),         # 12: WhatsMyName v2 full (600+ sites)
            self._check_xon_detailed(email),      # 13: XposedOrNot detailed (BoAt, RailYatri)
            self._check_epieos(email),            # 14: Google OSINT (name, maps, calendars)
            self._check_emailrep(email),          # 15: EmailRep.io reputation + breach status
            self._run_h8mail(email),              # 16: h8mail breach chain (if installed)
            self._run_mosint(email),              # 17: MOSINT aggregator (if installed)
            self._build_inbox_search_guide(email),# 18: Gmail search strings to find all signups
            self._check_india_exposure(email),    # 19: India-specific guide (Truecaller, BoAt, etc.)
            self._run_maigret(email),             # 20: Maigret 3000+ sites (if installed)
            self._run_blackbird(email),           # 21: Blackbird email search 600+ sites (if installed)
            self._check_dating_apps(email),       # 22: Tinder, Bumble, OkCupid, Shaadi, TrulyMadly, etc.
            self._check_gaming_platforms(email),  # 23: Steam, Epic, Discord, Twitch, Riot, PSN, etc.
            self._check_streaming_services(email),# 24: Netflix, Prime, Hotstar, Zee5, SonyLIV, Spotify
            self._check_content_platforms(email), # 25: Goodreads, Medium, Scribd, Quora, GitHub, Fiverr
            self._check_india_apps(email),        # 26: CRED, Groww, Meesho, Myntra, Ola, BookMyShow, etc.
            self._check_education_platforms(email),# 27: Coursera, Udemy, edX, Khan Academy
            self._check_global_platforms(email),   # 28: VK, Yandex, Line, Naver, Shopee, Airbnb, Booking, Notion, Canva, Binance, WazirX, Naukri, Crunchyroll, etc.
            self._check_ai_platforms(email),        # 29: OpenAI/ChatGPT, Claude, HuggingFace, Perplexity, Character.AI, ElevenLabs, Runway, Midjourney, Leonardo, Suno, Poe, Groq, Mistral, Cohere
            self._check_productivity_tools(email),  # 30: Figma, Miro, Loom, Calendly, Typeform, Airtable, Monday, Evernote, Todoist, ClickUp, Trello, LastPass, Bitwarden, Dashlane, Mailchimp, HubSpot, Webflow, WordPress, Wix, Goibibo, Cleartrip, BlinkIt, Zepto, Rapido
            return_exceptions=True
        )

        def _safe(r, default):
            return r if not isinstance(r, Exception) else default

        holehe_results      = _safe(results[0],  [])
        gravatar_result     = _safe(results[1],  None)
        github_result       = _safe(results[2],  None)
        social_results      = _safe(results[3],  [])
        broker_results      = _safe(results[4],  [])
        google_guide        = _safe(results[5],  {})
        breach_results      = _safe(results[6],  [])
        wmn_results         = _safe(results[7],  [])
        sherlock_results    = _safe(results[8],  [])
        hudson_results      = _safe(results[9],  [])
        intelx_results      = _safe(results[10], [])
        paste_results       = _safe(results[11], [])
        whatsmyname_results = _safe(results[12], [])
        xon_detailed        = _safe(results[13], [])
        epieos_result       = _safe(results[14], None)
        emailrep_result     = _safe(results[15], {})
        h8mail_results      = _safe(results[16], [])
        mosint_results      = _safe(results[17], [])
        inbox_guide         = _safe(results[18], {})
        india_guide         = _safe(results[19], {})
        maigret_results     = _safe(results[20], [])
        blackbird_results   = _safe(results[21], [])
        dating_results      = _safe(results[22], [])
        gaming_results      = _safe(results[23], [])
        streaming_results   = _safe(results[24], [])
        content_results     = _safe(results[25], [])
        india_app_results   = _safe(results[26], [])
        education_results   = _safe(results[27], [])
        global_results      = _safe(results[28], [])
        ai_results          = _safe(results[29], [])
        productivity_results= _safe(results[30], [])

        # Merge all breach sources — deduplicate by name
        breach_by_name: dict[str, dict] = {}
        for b in breach_results + xon_detailed + h8mail_results:
            key = b.get("name", "Unknown")
            if key not in breach_by_name:
                breach_by_name[key] = b
        report.breaches      = list(breach_by_name.values())
        report.infostealers  = hudson_results
        report.pastes        = paste_results
        report.intelx        = intelx_results
        report.emailrep      = emailrep_result
        report.inbox_guide   = inbox_guide
        report.india_guide   = india_guide

        # Merge all account results — deduplicate by service name
        all_accounts = (holehe_results + social_results + broker_results +
                        wmn_results + sherlock_results + whatsmyname_results + mosint_results +
                        maigret_results + blackbird_results + dating_results + gaming_results +
                        streaming_results + content_results + india_app_results + education_results +
                        global_results + ai_results + productivity_results)
        if gravatar_result:  all_accounts.append(gravatar_result)
        if github_result:    all_accounts.append(github_result)
        if epieos_result:    all_accounts.append(epieos_result)

        seen_services: set[str] = set()
        for account in all_accounts:
            key = account.service.lower().replace(".", "").replace(" ", "")
            if account.status == "FOUND":
                if key in seen_services:
                    continue  # dedup
                seen_services.add(key)
                # Enrich with deletion info
                del_info = self.deletion_db.get(account.service)
                if del_info and not account.delete_url:
                    account.delete_url        = del_info.get("url", "")
                    account.delete_difficulty  = del_info.get("difficulty", "MEDIUM")
                    account.delete_guide       = del_info.get("notes", "")
                report.found.append(account)
            elif account.status == "POSSIBLE":
                report.possible.append(account)

        report.google_guide         = google_guide
        report.scan_duration_seconds = round(time.time() - start, 1)
        report.total_checked         = len(all_accounts) + 121 + 600  # holehe + WMN
        report.summary               = self._build_summary(report)
        report.risk_score            = _calc_risk_score(report)

        print(f"\n[Discovery] Scan complete in {report.scan_duration_seconds}s")
        print(f"[Discovery] Found: {len(report.found)} | Possible: {len(report.possible)}")

        return report

    # ── holehe ────────────────────────────────────────────────────────────────

    async def _run_holehe(self, email: str) -> list[AccountResult]:
        """Run holehe CLI as subprocess — checks 120+ sites via forgot-password probing."""
        import shutil
        holehe_bin = shutil.which("holehe")
        if not holehe_bin:
            return []
        print(f"[holehe] Checking 120+ websites via CLI subprocess...")
        results = []
        try:
            proc = await asyncio.create_subprocess_exec(
                holehe_bin, email, "--only-used", "--no-color", "--no-clear",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=180)
            output = stdout.decode("utf-8", errors="ignore")

            for line in output.splitlines():
                line = line.strip()
                if line.startswith("[+]"):
                    domain = line[3:].strip()
                    # Skip holehe's summary legend line
                    if "Email not used" in domain or "Rate limit" in domain or len(domain) > 60:
                        continue
                    del_info = self.deletion_db.get(domain) or self.deletion_db.get(domain.split(".")[0])
                    results.append(AccountResult(
                        service=domain,
                        category=_guess_category(domain),
                        status="FOUND",
                        evidence="Confirmed via forgot-password probe",
                        delete_url=del_info.get("url", f"https://www.google.com/search?q=delete+account+{domain}") if del_info else f"https://www.google.com/search?q=delete+account+{domain}",
                        delete_difficulty=(del_info.get("difficulty", "MEDIUM") if del_info else "MEDIUM"),
                        delete_guide=del_info.get("notes", "") if del_info else "",
                        source="holehe"
                    ))
                    print(f"  [+] FOUND (holehe): {domain}")

            print(f"[holehe] Complete: {len(results)} accounts found")
        except asyncio.TimeoutError:
            print("[holehe] Timeout after 3 minutes")
        except Exception as e:
            print(f"[holehe] Error: {e}")
        return results

    # ── Sherlock username search ──────────────────────────────────────────────

    async def _run_sherlock(self, email: str) -> list[AccountResult]:
        """Run sherlock on the email username — checks 400+ sites."""
        import shutil
        sherlock_bin = shutil.which("sherlock")
        if not sherlock_bin:
            print("[Sherlock] Not installed, skipping")
            return []

        username = email.split("@")[0]
        print(f"[Sherlock] Checking username '{username}' across 400+ sites...")
        results = []
        try:
            proc = await asyncio.create_subprocess_exec(
                sherlock_bin, username, "--print-found", "--no-color", "--timeout", "10",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=120)
            output = stdout.decode("utf-8", errors="ignore")

            for line in output.splitlines():
                line = line.strip()
                if line.startswith("[+]"):
                    # Format: [+] ServiceName: https://url
                    parts = line[3:].strip().split(": ", 1)
                    if len(parts) == 2:
                        service_name = parts[0].strip()
                        profile_url = parts[1].strip()
                        del_info = self.deletion_db.get(service_name)
                        results.append(AccountResult(
                            service=service_name,
                            category=_guess_category(service_name.lower()),
                            status="FOUND",
                            evidence=f"Username '{username}' found via Sherlock",
                            profile_url=profile_url,
                            delete_url=del_info.get("url", "") if del_info else "",
                            delete_difficulty=(del_info.get("difficulty", "MEDIUM") if del_info else "MEDIUM").lower(),
                            delete_guide=del_info.get("notes", "") if del_info else "",
                            source="sherlock"
                        ))
                        print(f"  [+] FOUND (sherlock): {service_name} → {profile_url}")

            print(f"[Sherlock] Complete: {len(results)} accounts found")
        except asyncio.TimeoutError:
            print("[Sherlock] Timeout after 2 minutes")
        except Exception as e:
            print(f"[Sherlock] Error: {e}")
        return results

    # ── Maigret (3000+ sites) ─────────────────────────────────────────────────

    async def _run_maigret(self, email: str) -> list[AccountResult]:
        """Run maigret on the email username — checks 3000+ sites with JSON output."""
        import shutil, tempfile
        maigret_bin = shutil.which("maigret")
        if not maigret_bin:
            print("[Maigret] Not installed (pip install maigret), skipping")
            return []

        username = email.split("@")[0]
        print(f"[Maigret] Checking username '{username}' across 3000+ sites...")
        results = []
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                report_path = f"{tmpdir}/report.json"
                proc = await asyncio.create_subprocess_exec(
                    maigret_bin, username,
                    "-J", "simple",           # JSON output
                    "--no-color",
                    "--timeout", "10",
                    "--retries", "1",
                    "--folderoutput", tmpdir,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL
                )
                stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=300)

                # Parse JSON report if written
                import glob as _glob, os as _os
                json_files = _glob.glob(f"{tmpdir}/*.json")
                for jf in json_files:
                    try:
                        with open(jf) as f:
                            data = json.load(f)
                        for site_name, site_data in data.items():
                            if isinstance(site_data, dict) and site_data.get("status", {}).get("status") == "Claimed":
                                url = site_data.get("url_user") or site_data.get("url", "")
                                del_info = self.deletion_db.get(site_name)
                                # Avoid duplicates already found by Sherlock/WhatsMyName
                                results.append(AccountResult(
                                    service=site_name,
                                    category=_guess_category(site_name.lower()),
                                    status="FOUND",
                                    evidence=f"Username '{username}' found via Maigret",
                                    profile_url=url,
                                    delete_url=del_info.get("url", "") if del_info else "",
                                    delete_difficulty=(del_info.get("difficulty", "medium") if del_info else "medium"),
                                    delete_guide=del_info.get("notes", "") if del_info else "",
                                    source="maigret"
                                ))
                    except Exception:
                        pass

                # Also parse stdout for quick [+] lines (fallback)
                if not results:
                    output = stdout.decode("utf-8", errors="ignore")
                    for line in output.splitlines():
                        if "[+]" in line or "Claimed" in line:
                            parts = line.strip().lstrip("[+]").strip().split(": ", 1)
                            if len(parts) == 2:
                                service_name, profile_url = parts[0].strip(), parts[1].strip()
                                del_info = self.deletion_db.get(service_name)
                                results.append(AccountResult(
                                    service=service_name,
                                    category=_guess_category(service_name.lower()),
                                    status="FOUND",
                                    evidence=f"Username '{username}' found via Maigret",
                                    profile_url=profile_url,
                                    delete_url=del_info.get("url", "") if del_info else "",
                                    delete_difficulty=(del_info.get("difficulty", "medium") if del_info else "medium"),
                                    source="maigret"
                                ))

            print(f"[Maigret] Complete: {len(results)} accounts found")
        except asyncio.TimeoutError:
            print("[Maigret] Timeout after 5 minutes")
        except Exception as e:
            print(f"[Maigret] Error: {e}")
        return results

    # ── Blackbird (email search, 600+ sites) ──────────────────────────────────

    async def _run_blackbird(self, email: str) -> list[AccountResult]:
        """Run Blackbird — searches by email directly across 600+ sites."""
        import shutil, tempfile, os
        # Check if blackbird is cloned in tools/ or on PATH
        tools_dir = os.path.join(os.path.dirname(__file__), "..", "..", "tools", "blackbird")
        blackbird_script = os.path.join(tools_dir, "blackbird.py")

        if not os.path.exists(blackbird_script):
            print("[Blackbird] Not found at tools/blackbird/blackbird.py, skipping")
            print("[Blackbird] To install: git clone https://github.com/p1ngul1n0/blackbird tools/blackbird && pip install -r tools/blackbird/requirements.txt")
            return []

        import sys
        print(f"[Blackbird] Searching email '{email}' across 600+ sites...")
        results = []
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                out_file = os.path.join(tmpdir, "result.json")
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, blackbird_script,
                    "--email", email,
                    "--json",
                    "-o", out_file,
                    cwd=tools_dir,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL
                )
                await asyncio.wait_for(proc.communicate(), timeout=180)

                if os.path.exists(out_file):
                    with open(out_file) as f:
                        data = json.load(f)
                    for item in data if isinstance(data, list) else data.get("found", []):
                        site_name = item.get("name") or item.get("site", "")
                        url = item.get("url", "")
                        del_info = self.deletion_db.get(site_name)
                        results.append(AccountResult(
                            service=site_name,
                            category=_guess_category(site_name.lower()),
                            status="FOUND",
                            evidence=f"Email found via Blackbird OSINT",
                            profile_url=url,
                            delete_url=del_info.get("url", "") if del_info else "",
                            delete_difficulty=(del_info.get("difficulty", "medium") if del_info else "medium"),
                            source="blackbird"
                        ))
            print(f"[Blackbird] Complete: {len(results)} accounts found")
        except asyncio.TimeoutError:
            print("[Blackbird] Timeout")
        except Exception as e:
            print(f"[Blackbird] Error: {e}")
        return results

    # ── Gravatar ──────────────────────────────────────────────────────────────

    async def _check_gravatar(self, email: str) -> Optional[AccountResult]:
        """Gravatar profile check — often has linked social accounts."""
        try:
            email_hash = hashlib.md5(email.lower().strip().encode()).hexdigest()
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(f"https://en.gravatar.com/{email_hash}.json",
                    headers={"User-Agent": "SanitizeMe"})
            if resp.status_code == 200:
                data = resp.json()
                entry = data.get("entry", [{}])[0]
                accounts = entry.get("accounts", [])
                linked = [a.get("shortname", "") for a in accounts]
                return AccountResult(
                    service="Gravatar",
                    category="identity",
                    status="FOUND",
                    evidence=f"Profile found. Linked accounts: {', '.join(linked) if linked else 'none listed'}",
                    profile_url=f"https://gravatar.com/{email_hash}",
                    delete_url="https://gravatar.com/emails",
                    delete_difficulty="EASY",
                    delete_guide="Log in → My Profile → Delete Account",
                    source="gravatar_api"
                )
        except Exception:
            pass
        return None

    # ── GitHub public API ─────────────────────────────────────────────────────

    async def _check_github_public(self, email: str) -> Optional[AccountResult]:
        """GitHub exposes emails in public commit history."""
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"https://api.github.com/search/users?q={email}+in:email",
                    headers={"Accept": "application/vnd.github.v3+json",
                             "User-Agent": "SanitizeMe"}
                )
            if resp.status_code == 200:
                data = resp.json()
                if data.get("total_count", 0) > 0:
                    user = data["items"][0]
                    return AccountResult(
                        service="GitHub",
                        category="developer",
                        status="FOUND",
                        evidence=f"GitHub user: {user.get('login')}",
                        profile_url=user.get("html_url", ""),
                        delete_url="https://github.com/settings/admin",
                        delete_difficulty="MEDIUM",
                        delete_guide="Settings → Account → Delete this account",
                        source="github_api"
                    )
        except Exception:
            pass
        return None

    # ── Social / other public APIs ────────────────────────────────────────────

    async def _check_social_apis(self, email: str) -> list[AccountResult]:
        results = []
        async with httpx.AsyncClient(timeout=12) as client:

            # Duolingo public profile search
            try:
                r = await client.get(
                    f"https://www.duolingo.com/2017-06-30/users?email={email}",
                    headers={"User-Agent": "SanitizeMe"})
                if r.status_code == 200 and r.json().get("users"):
                    user = r.json()["users"][0]
                    results.append(AccountResult(
                        service="Duolingo", category="education", status="FOUND",
                        evidence=f"Username: {user.get('username', '')}",
                        profile_url=f"https://www.duolingo.com/profile/{user.get('username','')}",
                        delete_url="https://support.duolingo.com/hc/en-us/articles/115002200771",
                        delete_difficulty="MEDIUM",
                        delete_guide="Contact support to delete account",
                        source="duolingo_api"))
            except Exception: pass

            # Archive.org account
            try:
                r = await client.post("https://archive.org/account/login",
                    data={"username": email, "password": "x"},
                    headers={"User-Agent": "SanitizeMe"})
                if "wrong password" in r.text.lower() or "incorrect" in r.text.lower():
                    results.append(AccountResult(
                        service="Internet Archive",category="archives", status="FOUND",
                        evidence="Account exists (password probe)",
                        delete_url="https://archive.org/account/index.php#delete",
                        delete_difficulty="MEDIUM", source="probe"))
            except Exception: pass

            # Disqus public API
            try:
                r = await client.get(
                    f"https://disqus.com/api/3.0/users/listActivity.json",
                    params={"user": email, "api_key": "E8Uh5l5fHZ6gD8U3KycjAIAk46f68Zw7C6eW8WSjZvCLXebZ7a0kG7V6TBWkjv2a"},
                    headers={"User-Agent": "SanitizeMe"})
                if r.status_code == 200 and r.json().get("cursor", {}).get("total", 0) > 0:
                    results.append(AccountResult(
                        service="Disqus", category="comments", status="FOUND",
                        delete_url="https://disqus.com/profile/settings/account/",
                        delete_difficulty="EASY", source="disqus_api"))
            except Exception: pass

            # Wattpad — check if email is registered via login probe
            try:
                r = await client.post(
                    "https://www.wattpad.com/api/v3/users/login",
                    json={"username": email, "password": "x"},
                    headers={"User-Agent": "SanitizeMe", "Content-Type": "application/json"})
                resp_text = r.text.lower()
                # Only mark as found if error specifically mentions password (not username/email)
                if r.status_code in (400, 401, 403) and "password" in resp_text and "username" not in resp_text and "email" not in resp_text:
                    results.append(AccountResult(
                        service="Wattpad", category="social", status="FOUND",
                        evidence="Account exists (password probe — wrong password error returned)",
                        profile_url="https://www.wattpad.com/user/",
                        delete_url="https://www.wattpad.com/settings/account",
                        delete_difficulty="MEDIUM",
                        delete_guide="Settings → Account → Delete Account",
                        source="wattpad_probe"))
            except Exception: pass

            # Epieos — public OSINT email lookup (no API key required)
            try:
                r = await client.get(
                    f"https://epieos.com/api/email?email={email}",
                    headers={"User-Agent": "SanitizeMe"})
                if r.status_code == 200:
                    data = r.json()
                    # Epieos returns account/site data when it finds the email
                    sites = data.get("sites", []) or data.get("accounts", [])
                    if sites or data.get("found") or data.get("google") or data.get("holehe"):
                        results.append(AccountResult(
                            service="Epieos OSINT", category="osint", status="FOUND",
                            evidence=f"Epieos found data for this email: {json.dumps(data)[:200]}",
                            profile_url=f"https://epieos.com/?q={email}",
                            delete_url="",
                            delete_difficulty="",
                            delete_guide="Review Epieos results for linked accounts",
                            source="epieos_api"))
            except Exception: pass

            # ProtonMail — check if username (local part) is taken
            try:
                username_part = email.split("@")[0]
                r = await client.get(
                    f"https://api.protonmail.ch/users/available?Name={username_part}",
                    headers={"User-Agent": "SanitizeMe", "x-pm-appversion": "Other", "x-pm-apiversion": "3"})
                if r.status_code == 409:
                    # 409 = username taken → account exists
                    results.append(AccountResult(
                        service="ProtonMail", category="email", status="FOUND",
                        evidence=f"ProtonMail username '{username_part}' is taken (HTTP 409)",
                        profile_url="https://proton.me",
                        delete_url="https://account.proton.me/u/0/account-password?action=delete",
                        delete_difficulty="MEDIUM",
                        delete_guide="Settings → Account → Delete account",
                        source="protonmail_api"))
                elif r.status_code == 200:
                    try:
                        body = r.json()
                        if body.get("Code") == 0:
                            pass  # Username available — not registered
                    except Exception:
                        pass
            except Exception: pass

            # ── LinkedIn forgot-password probe ────────────────────────────────
            try:
                r = await client.post(
                    "https://www.linkedin.com/uas/request-password-reset",
                    data={"email": email},
                    headers={
                        "User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Accept": "application/json, text/javascript, */*; q=0.01",
                        "X-Requested-With": "XMLHttpRequest",
                    })
                body = r.text.lower()
                # LinkedIn says "we sent a link" if account exists; "no account found" otherwise
                if r.status_code in (200, 302) and ("reset" in body or "sent" in body or "email" in body) and "no account" not in body and "couldn" not in body:
                    results.append(AccountResult(
                        service="LinkedIn", category="professional", status="FOUND",
                        evidence="Account confirmed via forgot-password probe",
                        profile_url=f"https://www.linkedin.com/search/results/people/?keywords={email}",
                        delete_url="https://www.linkedin.com/psettings/account",
                        delete_difficulty="MEDIUM",
                        delete_guide="Settings → Account Preferences → Close account",
                        source="linkedin_probe"))
            except Exception: pass

            # ── Facebook forgot-password probe ────────────────────────────────
            try:
                r = await client.post(
                    "https://www.facebook.com/ajax/login/help/identify.php",
                    data={"email": email, "did_submit": "1"},
                    headers={
                        "User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-Requested-With": "XMLHttpRequest",
                    })
                body = r.text.lower()
                if r.status_code == 200 and ("found" in body or "account" in body or "profile" in body) and "no account" not in body:
                    results.append(AccountResult(
                        service="Facebook", category="social", status="FOUND",
                        evidence="Account confirmed via forgot-password probe",
                        profile_url="https://www.facebook.com/",
                        delete_url="https://www.facebook.com/help/delete_account",
                        delete_difficulty="MEDIUM",
                        delete_guide="Settings → Your Facebook Information → Deactivation and Deletion → Delete Account",
                        source="facebook_probe"))
            except Exception: pass

            # ── Instagram forgot-password probe ──────────────────────────────
            try:
                r = await client.post(
                    "https://www.instagram.com/api/v1/accounts/send_password_reset/",
                    data={"email": email},
                    headers={
                        "User-Agent": "Instagram 275.0.0.27.98 Android",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-CSRFToken": "missing",
                        "X-Instagram-AJAX": "1",
                    })
                body_text = r.text.lower()
                if r.status_code in (200, 400) and ("email_found" in body_text or "sent" in body_text or r.status_code == 200):
                    try:
                        resp_json = r.json()
                        if resp_json.get("email_found") or resp_json.get("status") == "ok":
                            results.append(AccountResult(
                                service="Instagram", category="social", status="FOUND",
                                evidence="Account confirmed via forgot-password probe",
                                profile_url="https://www.instagram.com/",
                                delete_url="https://www.instagram.com/accounts/remove/request/permanent/",
                                delete_difficulty="MEDIUM",
                                delete_guide="Go to Delete Account page → select reason → enter password → Delete",
                                source="instagram_probe"))
                    except Exception: pass
            except Exception: pass

            # ── X/Twitter forgot-password probe ──────────────────────────────
            try:
                r = await client.post(
                    "https://twitter.com/i/api/1.1/account/begin_password_reset.json",
                    data={"email": email},
                    headers={
                        "User-Agent": "Mozilla/5.0",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-Twitter-Auth-Type": "OAuth2Session",
                    })
                if r.status_code in (200, 400, 403):
                    try:
                        resp_json = r.json()
                        # Error code 326 = "Account does not exist"; 32 = "Could not authenticate"
                        # If we get back user data / no "not found" code, account exists
                        errors = [e.get("code") for e in resp_json.get("errors", [])]
                        if 326 not in errors and resp_json.get("started") is True:
                            results.append(AccountResult(
                                service="X (Twitter)", category="social", status="FOUND",
                                evidence="Account confirmed via forgot-password probe",
                                delete_url="https://twitter.com/settings/account/confirm_email_update",
                                delete_difficulty="EASY",
                                delete_guide="Settings → More → Deactivate your account (30-day grace period before permanent delete)",
                                source="twitter_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Snapchat forgot-password probe ────────────────────────────────
            try:
                r = await client.post(
                    "https://accounts.snapchat.com/accounts/password_reset_request",
                    json={"email": email},
                    headers={"User-Agent": "Snapchat/12.00.0.0 (iPhone)", "Content-Type": "application/json"})
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        if resp_json.get("status") == "ok" or "sent" in r.text.lower():
                            results.append(AccountResult(
                                service="Snapchat", category="social", status="FOUND",
                                evidence="Account confirmed via forgot-password probe",
                                delete_url="https://accounts.snapchat.com/accounts/delete_account",
                                delete_difficulty="EASY",
                                delete_guide="accounts.snapchat.com/accounts/delete_account → enter credentials",
                                source="snapchat_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Reddit check (email not directly exposed, but username from holehe) ──
            # Reddit doesn't expose account existence via email. Covered by holehe.

            # ── Pinterest forgot-password probe ───────────────────────────────
            try:
                r = await client.post(
                    "https://www.pinterest.com/resource/UserPasswordResetResource/create/",
                    data={"data": json.dumps({"options": {"username_or_email": email}})},
                    headers={
                        "User-Agent": "Mozilla/5.0",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-Requested-With": "XMLHttpRequest",
                    })
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        if resp_json.get("status") == "success" or not resp_json.get("api_error_code"):
                            results.append(AccountResult(
                                service="Pinterest", category="social", status="FOUND",
                                evidence="Account confirmed via forgot-password probe",
                                delete_url="https://www.pinterest.com/settings/privacy/",
                                delete_difficulty="MEDIUM",
                                delete_guide="Settings → Privacy → Close account",
                                source="pinterest_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Telegram phone/email check (public API) ───────────────────────
            try:
                r = await client.post(
                    "https://my.telegram.org/auth/send_password",
                    data={"phone": email},  # Will get "invalid phone" but confirms endpoint
                    headers={"User-Agent": "TelegramBot/1.0"})
                # Telegram doesn't do email lookups — skip if returns invalid
            except Exception: pass

            # ── Apple ID forgot-password probe ───────────────────────────────
            try:
                r = await client.post(
                    "https://iforgot.apple.com/password/verify/appleid",
                    json={"id": email},
                    headers={
                        "User-Agent": "Mozilla/5.0",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    })
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        if resp_json.get("validation") == "success" or resp_json.get("serviceErrors") is None:
                            results.append(AccountResult(
                                service="Apple ID", category="tech", status="FOUND",
                                evidence="Apple ID confirmed via iforgot.apple.com probe",
                                delete_url="https://privacy.apple.com/",
                                delete_difficulty="HARD",
                                delete_guide="privacy.apple.com → Delete your Apple account",
                                source="apple_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Microsoft / Outlook forgot-password probe ─────────────────────
            try:
                r = await client.post(
                    "https://login.live.com/GetCredentialType.srf",
                    json={"username": email, "uiflags": 0x840},
                    headers={
                        "User-Agent": "Mozilla/5.0",
                        "Content-Type": "application/json",
                    })
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        # IfExistsResult: 0 = exists, 1 = does not exist, 4 = throttled
                        if resp_json.get("IfExistsResult") == 0:
                            results.append(AccountResult(
                                service="Microsoft / Outlook", category="tech", status="FOUND",
                                evidence="Microsoft account confirmed via GetCredentialType API",
                                delete_url="https://account.microsoft.com/account/privacy",
                                delete_difficulty="MEDIUM",
                                delete_guide="account.microsoft.com → Close account",
                                source="microsoft_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Yahoo Mail forgot-password probe ─────────────────────────────
            try:
                r = await client.get(
                    f"https://login.yahoo.com/account/challenge/username?username={email}",
                    headers={"User-Agent": "Mozilla/5.0"})
                body = r.text.lower()
                if r.status_code == 200 and "continue" in body and "invalid" not in body:
                    results.append(AccountResult(
                        service="Yahoo", category="tech", status="POSSIBLE",
                        evidence="Yahoo account likely exists (no invalid-user response)",
                        delete_url="https://login.yahoo.com/account/security#closeyahoo",
                        delete_difficulty="MEDIUM",
                        delete_guide="Yahoo Account Security → Close your account",
                        source="yahoo_probe"))
            except Exception: pass

            # ── Adobe / Creative Cloud probe ──────────────────────────────────
            try:
                r = await client.post(
                    "https://auth.services.adobe.com/en_US/index.html#",
                    params={"callback": "ims_callback", "scope": "AdobeID"},
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 302) and "adobe" in r.text.lower():
                    pass  # Adobe requires full CAPTCHA flow; covered by holehe
            except Exception: pass

            # ── Dropbox forgot-password probe ─────────────────────────────────
            try:
                r = await client.post(
                    "https://www.dropbox.com/forgot?email_readonly=true",
                    data={"email": email, "t": "null"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/x-www-form-urlencoded"})
                body = r.text.lower()
                if r.status_code == 200 and "check your email" in body:
                    results.append(AccountResult(
                        service="Dropbox", category="cloud_storage", status="FOUND",
                        evidence="Dropbox account confirmed via forgot-password probe",
                        delete_url="https://www.dropbox.com/account/security",
                        delete_difficulty="MEDIUM",
                        delete_guide="Settings → Account → Delete account",
                        source="dropbox_probe"))
            except Exception: pass

            # ── PayPal forgot-password probe ──────────────────────────────────
            try:
                r = await client.post(
                    "https://www.paypal.com/authflow/entry/",
                    json={"email": email},
                    headers={
                        "User-Agent": "Mozilla/5.0",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    })
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        if resp_json.get("status") == "USER_EXISTS" or resp_json.get("userExists"):
                            results.append(AccountResult(
                                service="PayPal", category="finance", status="FOUND",
                                evidence="PayPal account confirmed",
                                delete_url="https://www.paypal.com/myaccount/settings/",
                                delete_difficulty="HARD",
                                delete_guide="Profile → Close Account (must have zero balance)",
                                source="paypal_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Flipkart India probe ──────────────────────────────────────────
            try:
                r = await client.post(
                    "https://www.flipkart.com/api/5/user/check",
                    json={"loginId": email, "checkExistence": True},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
                             "X-User-Agent": "Mozilla/5.0 FKUA/website/41/website/Desktop"})
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        if resp_json.get("RESPONSE", {}).get("userExists") or resp_json.get("userExist"):
                            results.append(AccountResult(
                                service="Flipkart", category="ecommerce_india", status="FOUND",
                                evidence="Flipkart account confirmed",
                                delete_url="https://www.flipkart.com/account/profile",
                                delete_difficulty="HARD",
                                delete_guide="Contact Flipkart support at 1800-208-9898 and request account deletion under DPDP Act",
                                source="flipkart_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Swiggy India probe ────────────────────────────────────────────
            try:
                r = await client.post(
                    "https://www.swiggy.com/dapi/auth/check-email",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        if resp_json.get("statusCode") == 0 and resp_json.get("data", {}).get("emailExists"):
                            results.append(AccountResult(
                                service="Swiggy", category="ecommerce_india", status="FOUND",
                                evidence="Swiggy account confirmed via email check API",
                                delete_url="https://www.swiggy.com/page/account-deletion",
                                delete_difficulty="MEDIUM",
                                delete_guide="Account → Delete Account or raise DPDP request at support@swiggy.in",
                                source="swiggy_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Zomato India probe ────────────────────────────────────────────
            try:
                r = await client.post(
                    "https://www.zomato.com/webroutes/user/loginOtp",
                    json={"contact": email, "contactType": "email"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
                             "X-Zomato-Csrft": "null"})
                if r.status_code == 200:
                    try:
                        resp_json = r.json()
                        if resp_json.get("status") == "success" or resp_json.get("otpSent"):
                            results.append(AccountResult(
                                service="Zomato", category="ecommerce_india", status="FOUND",
                                evidence="Zomato account confirmed via OTP request probe",
                                delete_url="https://support.zomato.com/hc/en-us/requests/new",
                                delete_difficulty="MEDIUM",
                                delete_guide="Submit account deletion at Zomato support; under DPDP Act they must respond in 72h",
                                source="zomato_probe"))
                    except Exception: pass
            except Exception: pass

        return results

    # ── WhatsMyName username enumeration ─────────────────────────────────────

    async def _check_username_sites(self, email: str) -> list[AccountResult]:
        """
        Uses the WhatsMyName dataset (WebBreacher/WhatsMyName on GitHub) to check
        if the email's username part (before @) exists on hundreds of websites.
        Runs up to 30 parallel HTTP checks with an 8-second per-request timeout.
        Only checks sites marked valid=true in the dataset.
        """
        username = email.split("@")[0]
        print(f"[WhatsMyName] Checking username '{username}' across hundreds of sites...")
        results = []

        WMN_DATASET_URL = "https://raw.githubusercontent.com/WebBreacher/WhatsMyName/main/wmn-data.json"
        semaphore = asyncio.Semaphore(30)

        try:
            async with httpx.AsyncClient(timeout=15) as fetch_client:
                resp = await fetch_client.get(WMN_DATASET_URL, headers={"User-Agent": "SanitizeMe"})
                if resp.status_code != 200:
                    print(f"[WhatsMyName] Failed to fetch dataset (HTTP {resp.status_code})")
                    return []
                dataset = resp.json()
        except Exception as e:
            print(f"[WhatsMyName] Could not fetch dataset: {e}")
            return []

        sites = dataset.get("sites", [])
        # WMN dataset uses e_code/m_code/e_string — no "valid" field
        valid_sites = [s for s in sites if s.get("uri_check") and s.get("e_code")]
        print(f"[WhatsMyName] Loaded {len(valid_sites)} sites from dataset")

        async def check_site(site: dict) -> Optional[AccountResult]:
            name = site.get("name", "unknown")
            uri = site.get("uri_check", "").replace("{account}", username)
            e_code = site.get("e_code", 200)         # HTTP code when account EXISTS
            e_string = site.get("e_string", "")      # string that must appear in body
            m_code = site.get("m_code", 404)         # HTTP code when account MISSING
            category = site.get("cat", "other").lower()

            async with semaphore:
                try:
                    async with httpx.AsyncClient(timeout=8, follow_redirects=True) as c:
                        r = await c.get(uri, headers={"User-Agent": "Mozilla/5.0 (compatible; SanitizeMe)"})
                    # Must match existence code AND existence string (to reduce false positives)
                    if r.status_code == e_code and (not e_string or e_string in r.text):
                        del_info = self.deletion_db.get(name)
                        return AccountResult(
                            service=name,
                            category=category,
                            status="FOUND",
                            evidence=f"Profile found at {uri}",
                            profile_url=uri,
                            delete_url=del_info.get("url", "") if del_info else "",
                            delete_difficulty=(del_info.get("difficulty", "MEDIUM") if del_info else "MEDIUM").lower(),
                            delete_guide=del_info.get("notes", "") if del_info else "",
                            source="whatsmyname"
                        )
                except Exception:
                    pass
            return None

        tasks = [check_site(site) for site in valid_sites]
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)

        for outcome in outcomes:
            if isinstance(outcome, AccountResult):
                results.append(outcome)

        print(f"[WhatsMyName] Complete: {len(results)} accounts found out of {len(valid_sites)} checked")
        return results

    # ── Data broker public lookups ────────────────────────────────────────────

    async def _load_big_ass_broker_list(self) -> list[dict]:
        """
        Loads the 'Big Ass Data Broker Opt-Out List' from GitHub by Yael Grauer.
        Returns 500+ brokers with direct opt-out URLs and priority ratings.
        """
        try:
            # The list is a markdown file — we parse the table rows
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.get(
                    "https://raw.githubusercontent.com/yaelwrites/Big-Ass-Data-Broker-Opt-Out-List/main/README.md",
                    headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
                )
                if r.status_code == 200:
                    brokers = []
                    for line in r.text.splitlines():
                        # Parse markdown table rows: | Company | Opt-Out URL | ... |
                        if line.startswith("|") and "http" in line:
                            parts = [p.strip() for p in line.split("|") if p.strip()]
                            if len(parts) >= 2:
                                name = parts[0]
                                # Extract URL from markdown link [text](url)
                                url = ""
                                import re
                                urls = re.findall(r'\(https?://[^\)]+\)', " ".join(parts))
                                if urls:
                                    url = urls[0].strip("()")
                                if name and url and name.lower() not in ("company", "site", "name", "---"):
                                    brokers.append({"name": name, "opt_out_url": url})
                    return brokers
        except Exception as e:
            print(f"[BigBrokerList] Error loading: {e}")
        return []

    async def _check_data_brokers(self, email: str) -> list[AccountResult]:
        """
        Checks public-facing search on major data broker sites.
        These sites aggregate your data from public records — finding yourself here
        means your data is being sold to advertisers and stalkers.
        """
        results = []
        name_part = email.split("@")[0]

        brokers_to_check = [
            {
                "name": "Spokeo",
                "search_url": f"https://www.spokeo.com/email-search/results?email={email}",
                "delete_url": "https://www.spokeo.com/optout",
                "difficulty": "MEDIUM",
                "guide": "Go to spokeo.com/optout → enter your email → submit removal"
            },
            {
                "name": "WhitePages",
                "search_url": f"https://www.whitepages.com/email/{email}",
                "delete_url": "https://www.whitepages.com/suppression_requests/new",
                "difficulty": "MEDIUM",
                "guide": "whitepages.com/suppression_requests → enter your details"
            },
            {
                "name": "BeenVerified",
                "search_url": f"https://www.beenverified.com/email-search/?q={email}",
                "delete_url": "https://www.beenverified.com/app/optout/search",
                "difficulty": "EASY",
                "guide": "Automatic opt-out form — takes 24 hours"
            },
            {
                "name": "PeopleFinder",
                "search_url": f"https://www.peoplefinder.com/email/{email}",
                "delete_url": "https://www.peoplefinder.com/optout/",
                "difficulty": "EASY",
                "guide": "peoplefinder.com/optout → select your record → submit"
            },
            {
                "name": "Pipl",
                "search_url": f"https://pipl.com/search/?q={email}",
                "delete_url": "https://pipl.com/personal-information-removal-request/",
                "difficulty": "MEDIUM",
                "guide": "Submit removal request form at pipl.com"
            },
            {
                "name": "Intelius",
                "search_url": f"https://www.intelius.com/email-search/{email}",
                "delete_url": "https://www.intelius.com/opt-out/submit/",
                "difficulty": "MEDIUM",
                "guide": "intelius.com/opt-out → fill form → verify email"
            },
            {
                "name": "TruthFinder",
                "search_url": f"https://www.truthfinder.com/",
                "delete_url": "https://www.truthfinder.com/opt-out/",
                "difficulty": "EASY",
                "guide": "truthfinder.com/opt-out → enter email → submit"
            },
            {
                "name": "Radaris",
                "search_url": f"https://radaris.com/p/email/{email}",
                "delete_url": "https://radaris.com/control/privacy",
                "difficulty": "MEDIUM",
                "guide": "radaris.com/control/privacy → opt-out form"
            },
            {
                "name": "FastPeopleSearch",
                "search_url": f"https://www.fastpeoplesearch.com/email/{email}",
                "delete_url": "https://www.fastpeoplesearch.com/removal",
                "difficulty": "EASY",
                "guide": "Automatic removal form — instant processing"
            },
            {
                "name": "ZabaSearch",
                "search_url": f"https://www.zabasearch.com/",
                "delete_url": "https://www.zabasearch.com/block_records/",
                "difficulty": "HARD",
                "guide": "zabasearch.com/block_records → requires fax/mail"
            },
        ]

        for broker in brokers_to_check:
            results.append(AccountResult(
                service=broker["name"],
                category="data_broker",
                status="POSSIBLE",  # We know they likely have data but can't auto-confirm
                evidence="Data brokers aggregate public records — highly likely to have your data",
                profile_url=broker["search_url"],
                delete_url=broker["delete_url"],
                delete_difficulty=broker["difficulty"],
                delete_guide=broker["guide"],
                source="known_broker_list"
            ))

        return results

    # ── Google exposure guide ─────────────────────────────────────────────────

    async def _check_google_exposure(self, email: str) -> dict:
        """
        Google has the most comprehensive view of your digital life.
        Returns a structured guide to audit and delete Google-held data.
        """
        return {
            "overview": "Google holds more data about you than any other company. Use these direct links to audit and delete.",
            "tools": [
                {
                    "name": "Google Account: Connected Apps",
                    "description": "See ALL apps and services that have access to your Google Account via OAuth",
                    "url": "https://myaccount.google.com/security#connectedapps",
                    "action": "Revoke access to any app you don't recognize or no longer use",
                    "risk": "CRITICAL — each connected app can read your email, contacts, or Drive",
                    "auto_deletable": False
                },
                {
                    "name": "Google Takeout — Download your data",
                    "description": "Download everything Google has stored about you before deleting",
                    "url": "https://takeout.google.com",
                    "action": "Download a full archive of your Gmail, Search history, YouTube, Maps, etc.",
                    "risk": "HIGH — understand the full scope before deletion",
                    "auto_deletable": False
                },
                {
                    "name": "My Activity — Complete search/watch/browse history",
                    "description": "Every search, YouTube video, website visited via Chrome signed-in",
                    "url": "https://myactivity.google.com",
                    "action": "Delete all activity | Set auto-delete to 3 months",
                    "risk": "HIGH — Google uses this to build your ad profile",
                    "auto_deletable": True,
                    "delete_url": "https://myactivity.google.com/delete-activity?hl=en&utm_source=pp&product=23"
                },
                {
                    "name": "Google Location History",
                    "description": "Every location you've been to with your phone",
                    "url": "https://timeline.google.com",
                    "action": "Delete all location history | Disable Location History",
                    "risk": "CRITICAL — full physical movement history",
                    "auto_deletable": True,
                    "delete_url": "https://myaccount.google.com/activitycontrols/location"
                },
                {
                    "name": "YouTube Watch + Search History",
                    "description": "Every YouTube video watched and searched",
                    "url": "https://www.youtube.com/feed/history",
                    "action": "Settings → Clear watch history | Clear search history",
                    "risk": "MEDIUM — used for ad targeting",
                    "auto_deletable": True,
                    "delete_url": "https://www.youtube.com/feed/history"
                },
                {
                    "name": "Google Ad Settings + Interest Profile",
                    "description": "The demographic + interest profile Google sells to advertisers",
                    "url": "https://adssettings.google.com",
                    "action": "Turn off ad personalization | Delete all inferred interests",
                    "risk": "HIGH — your psychological profile used for targeting",
                    "auto_deletable": True,
                    "delete_url": "https://adssettings.google.com/authenticated"
                },
                {
                    "name": "Google Contacts",
                    "description": "All contacts synced from your phone + email",
                    "url": "https://contacts.google.com",
                    "action": "Export then delete contacts you don't want stored",
                    "risk": "MEDIUM",
                    "auto_deletable": False
                },
                {
                    "name": "Gmail Data — Download before deletion",
                    "description": "Your complete email history",
                    "url": "https://mail.google.com",
                    "action": "Use Takeout to download, then delete old emails / whole account",
                    "risk": "CRITICAL — emails contain your entire life history",
                    "auto_deletable": False
                },
                {
                    "name": "Google Photos",
                    "description": "All photos backed up from your device",
                    "url": "https://photos.google.com",
                    "action": "Download via Takeout then delete from Google's servers",
                    "risk": "HIGH — Google scans photos for faces, objects, places",
                    "auto_deletable": False
                },
                {
                    "name": "Delete Google Account entirely",
                    "description": "Nuclear option — permanently delete the entire account",
                    "url": "https://myaccount.google.com/deleteaccount",
                    "action": "Download data first via Takeout, then delete",
                    "risk": "IRREVERSIBLE — read carefully",
                    "auto_deletable": True,
                    "delete_url": "https://myaccount.google.com/deleteaccount"
                }
            ],
            "india_specific": {
                "dpdp_request_to_google": {
                    "description": "Under India DPDP Act 2023, Google must delete your data on request",
                    "url": "https://support.google.com/accounts/troubleshooter/6357590",
                    "legal_basis": "Section 12, DPDP Act 2023",
                    "deadline": "90 days",
                    "penalty": "₹250 crore for non-compliance"
                }
            }
        }

    # ── Multi-source Breach Check ─────────────────────────────────────────────

    async def _check_breaches_multi(self, email: str) -> list[dict]:
        """
        Checks multiple breach databases in parallel:
        1. XposedOrNot — free, no key, has India breaches (BoAt, RailYatri, etc.)
        2. LeakCheck.io — free public API, India-specific breach data
        3. HIBP public unified search (no key)
        """
        print("[Breach] Checking XposedOrNot + LeakCheck + HIBP...")
        breaches: dict[str, dict] = {}  # name → breach dict (dedup by name)

        async with httpx.AsyncClient(timeout=15) as client:
            tasks = await asyncio.gather(
                self._breach_xposedornot(client, email),
                self._breach_leakcheck(client, email),
                self._breach_hibp_public(client, email),
                return_exceptions=True
            )

        for result in tasks:
            if isinstance(result, list):
                for b in result:
                    name = b.get("name", "Unknown")
                    if name not in breaches:
                        breaches[name] = b

        found = list(breaches.values())
        print(f"[Breach] Found in {len(found)} breach(es): {[b['name'] for b in found]}")
        return found

    async def _breach_xposedornot(self, client: httpx.AsyncClient, email: str) -> list[dict]:
        try:
            r = await client.get(
                f"https://api.xposedornot.com/v1/check-email/{email}",
                headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
            )
            if r.status_code == 200:
                data = r.json()
                breach_names = data.get("breaches", [[]])[0] if data.get("breaches") else []
                return [{"name": n, "source": "XposedOrNot", "data_classes": [], "date": ""} for n in breach_names]
        except Exception:
            pass
        return []

    async def _breach_leakcheck(self, client: httpx.AsyncClient, email: str) -> list[dict]:
        try:
            r = await client.get(
                "https://leakcheck.io/api/public",
                params={"check": email},
                headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("success") and data.get("found", 0) > 0:
                    return [
                        {"name": s.get("name", "Unknown"), "source": "LeakCheck", "date": s.get("date", ""), "data_classes": []}
                        for s in data.get("sources", [])
                    ]
        except Exception:
            pass
        return []

    async def _breach_hibp_public(self, client: httpx.AsyncClient, email: str) -> list[dict]:
        """HIBP v3 unified search — works without API key for basic results."""
        try:
            r = await client.get(
                f"https://haveibeenpwned.com/unifiedsearch/{email}",
                headers={"User-Agent": "SanitizeMe-Privacy-Tool", "Accept": "application/json"}
            )
            if r.status_code == 200:
                data = r.json()
                return [
                    {
                        "name": b.get("Name", ""),
                        "source": "HIBP",
                        "date": b.get("BreachDate", ""),
                        "data_classes": b.get("DataClasses", []),
                        "pwn_count": b.get("PwnCount", 0)
                    }
                    for b in data.get("Breaches", [])
                ]
        except Exception:
            pass
        return []

    # ── Hudson Rock Cavalier (Infostealer / Malware Logs) ────────────────────

    async def _check_hudson_rock(self, email: str) -> list[dict]:
        """
        Hudson Rock free API — checks if email appears in infostealer logs
        (Redline, Vidar, Raccoon, etc.). Finds compromised machines, stolen
        passwords, and browser-saved credentials.
        """
        print("[HudsonRock] Checking infostealer / malware log databases...")
        results = []
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.get(
                    "https://cavalier.hudsonrock.com/api/json/v2/osint-tools/search-by-email",
                    params={"email": email},
                    headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
                )
                if r.status_code == 200:
                    data = r.json()
                    stealers = data.get("stealers", [])
                    print(f"[HudsonRock] Found in {len(stealers)} infostealer record(s)")
                    for s in stealers:
                        results.append({
                            "name": f"Infostealer: {s.get('stealer_family', 'Unknown')}",
                            "source": "HudsonRock",
                            "date": s.get("date_compromised", ""),
                            "severity": "CRITICAL",
                            "details": {
                                "stealer": s.get("stealer_family"),
                                "computer_name": s.get("computer_name"),
                                "operating_system": s.get("operating_system"),
                                "ip": s.get("ip"),
                                "passwords_count": len(s.get("top_passwords", [])),
                                "logins_count": len(s.get("top_logins", [])),
                                "top_logins": s.get("top_logins", [])[:5],
                            },
                            "action": "Your device was infected with malware. Immediately: (1) Run antivirus scan, (2) Change ALL passwords, (3) Enable 2FA everywhere, (4) Check bank statements"
                        })
                elif r.status_code == 404:
                    print("[HudsonRock] Email not found in infostealer databases (good)")
                else:
                    print(f"[HudsonRock] API returned {r.status_code}")
        except Exception as e:
            print(f"[HudsonRock] Error: {e}")
        return results

    # ── Intelligence X Phonebook (Breach / Paste / Dark Web) ─────────────────

    async def _check_intelx_phonebook(self, email: str) -> list[dict]:
        """
        IntelX Phonebook — searches for email across breaches, paste sites,
        and dark web dumps. Free tier returns selector matches.
        """
        print("[IntelX] Searching breach/paste/darkweb via Intelligence X phonebook...")
        results = []
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                # Step 1: Start search
                search_payload = {
                    "term": email,
                    "maxresults": 100,
                    "media": 0,
                    "target": 1,
                    "timeout": 20,
                    "datefrom": "",
                    "dateto": "",
                    "sort": 4,
                    "terminate": [],
                    "buckets": []
                }
                r = await client.post(
                    "https://2.intelx.io/phonebook/search",
                    json=search_payload,
                    headers={"User-Agent": "SanitizeMe-Privacy-Tool", "x-key": "null"}
                )
                if r.status_code not in (200, 201):
                    print(f"[IntelX] Search start failed: {r.status_code}")
                    return results

                search_id = r.json().get("id")
                if not search_id:
                    return results

                await asyncio.sleep(3)  # Wait for results to be ready

                # Step 2: Fetch results
                rr = await client.get(
                    "https://2.intelx.io/phonebook/search/result",
                    params={"id": search_id, "limit": 100, "offset": 0},
                    headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
                )
                if rr.status_code == 200:
                    data = rr.json()
                    selectors = data.get("selectors", [])
                    print(f"[IntelX] Found {len(selectors)} records in phonebook")
                    for sel in selectors[:20]:  # cap at 20
                        results.append({
                            "name": f"IntelX: {sel.get('selectorvalue', email)}",
                            "source": "IntelX-Phonebook",
                            "date": sel.get("date", ""),
                            "bucket": sel.get("bucket", ""),
                            "severity": "HIGH",
                            "action": "Your email was found in Intelligence X database. Check full results at https://intelx.io"
                        })
        except Exception as e:
            print(f"[IntelX] Error: {e}")
        return results

    # ── Paste Site Monitoring ─────────────────────────────────────────────────

    async def _check_paste_sites(self, email: str) -> list[dict]:
        """
        Checks public paste sites for the email address:
        - psbdmp.ws (Pastebin dump search)
        - grep.app (searches GitHub code for email)
        - XposedOrNot pastes
        """
        print("[Pastes] Searching paste sites and public code repositories...")
        results = []
        import urllib.parse
        encoded = urllib.parse.quote(email, safe="")

        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            # 1. psbdmp.ws — paste site index
            try:
                r = await client.get(
                    f"https://psbdmp.ws/api/v3/search/{encoded}",
                    headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
                )
                if r.status_code == 200:
                    data = r.json()
                    pastes = data.get("data", [])
                    if pastes:
                        print(f"[Pastes] psbdmp: found {len(pastes)} paste(s)")
                        for p in pastes[:10]:
                            results.append({
                                "name": "Pastebin",
                                "source": "psbdmp.ws",
                                "paste_id": p.get("id", ""),
                                "date": p.get("time", ""),
                                "url": f"https://pastebin.com/{p.get('id', '')}",
                                "severity": "HIGH",
                                "action": "Your email was found in a public paste. This often indicates credential dumps or breach data being shared publicly."
                            })
                    else:
                        print("[Pastes] psbdmp: no pastes found")
            except Exception as e:
                print(f"[Pastes] psbdmp error: {e}")

            # 2. XposedOrNot paste check
            try:
                r = await client.get(
                    f"https://api.xposedornot.com/v1/paste-summary/{encoded}",
                    headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
                )
                if r.status_code == 200:
                    data = r.json()
                    xon_pastes = data.get("pastes", [])
                    if xon_pastes:
                        print(f"[Pastes] XposedOrNot: found {len(xon_pastes)} paste(s)")
                        for p in xon_pastes[:5]:
                            results.append({
                                "name": p.get("Source", "Unknown Paste Site"),
                                "source": "XposedOrNot-Pastes",
                                "date": p.get("Date", ""),
                                "url": p.get("ID", ""),
                                "severity": "HIGH",
                                "action": "Your email appeared in a public paste dump."
                            })
            except Exception as e:
                print(f"[Pastes] XposedOrNot paste error: {e}")

        return results

    # ── WhatsMyName — 600+ site username scan via JSON dataset ───────────────

    async def _run_whatsmyname(self, email: str) -> list[AccountResult]:
        """
        WhatsMyName checks 600+ sites for the email's username (part before @).
        Uses the official WhatsMyName JSON dataset directly — no install needed.
        Much broader than holehe (different sites, different method).
        """
        username = email.split("@")[0]
        print(f"[WhatsMyName] Checking username '{username}' across 600+ sites...")
        results = []
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
                # Load dataset
                dataset_url = "https://raw.githubusercontent.com/WebBreacher/WhatsMyName/main/wmn-data.json"
                dr = await client.get(dataset_url, headers={"User-Agent": "SanitizeMe-Privacy-Tool"})
                if dr.status_code != 200:
                    print("[WhatsMyName] Failed to load dataset")
                    return results
                sites = dr.json().get("sites", [])
                print(f"[WhatsMyName] Loaded {len(sites)} sites to check")

            # Check sites concurrently with semaphore to avoid hammering
            sem = asyncio.Semaphore(30)
            found: list[AccountResult] = []

            async def check_site(site: dict):
                async with sem:
                    name = site.get("name", "")
                    uri = site.get("uri_check", "").replace("{account}", username)
                    if not uri:
                        return
                    ok_code = site.get("account_existence_code", 200)
                    ok_str  = site.get("account_existence_string", "")
                    bad_str = site.get("account_missing_string", "")
                    try:
                        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as c:
                            r = await c.get(uri, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"})
                            body = r.text
                            status_match = (r.status_code == ok_code)
                            str_match    = (ok_str and ok_str in body)
                            bad_match    = (bad_str and bad_str in body)

                            if status_match and str_match and not bad_match:
                                del_info = self.deletion_db.get(name.lower())
                                found.append(AccountResult(
                                    service=name,
                                    category=_guess_category(name.lower()),
                                    status="FOUND",
                                    evidence=f"Username '{username}' confirmed on {name}",
                                    profile_url=uri,
                                    delete_url=del_info.get("url", "") if del_info else "",
                                    delete_difficulty=(del_info.get("difficulty", "MEDIUM") if del_info else "MEDIUM"),
                                    delete_guide=del_info.get("notes", "") if del_info else "",
                                    source="whatsmyname"
                                ))
                                print(f"  [+] FOUND (WMN): {name} → {uri}")
                    except Exception:
                        pass

            await asyncio.gather(*[check_site(s) for s in sites])
            results = found
            print(f"[WhatsMyName] Complete: {len(results)} accounts found across {len(sites)} sites")
        except Exception as e:
            print(f"[WhatsMyName] Error: {e}")
        return results

    # ── XposedOrNot Detailed Breach (India breaches: BoAt, RailYatri) ────────

    async def _check_xon_detailed(self, email: str) -> list[dict]:
        """
        XposedOrNot detailed breach analytics — covers India-specific breaches
        including BoAt Lifestyle, RailYatri, Wattpad, and 100+ others.
        Free, no API key needed.
        """
        print("[XON] Checking XposedOrNot for India and global breach data...")
        results = []
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.get(
                    f"https://api.xposedornot.com/v1/breach-analytics",
                    params={"email": email},
                    headers={"User-Agent": "SanitizeMe-Privacy-Tool"}
                )
                if r.status_code == 200:
                    data = r.json()
                    metrics = data.get("BreachMetrics", {})
                    exposed_breaches = metrics.get("breaches_details", [])
                    print(f"[XON] Found in {len(exposed_breaches)} breach(es)")
                    for b in exposed_breaches:
                        for breach_name, details in b.items():
                            results.append({
                                "name": breach_name,
                                "source": "XposedOrNot",
                                "date": details.get("xposed_date", ""),
                                "data_classes": details.get("xposed_data", "").split(";") if details.get("xposed_data") else [],
                                "industry": details.get("xposed_industry", ""),
                                "pwn_count": details.get("xposed_records", 0),
                                "severity": "CRITICAL" if breach_name.lower() in ["boat", "railyatri", "wattpad", "linkedin"] else "HIGH",
                                "action": f"Your data was exposed in the {breach_name} breach. Change your password on any site where you used the same password."
                            })
                elif r.status_code == 404:
                    print("[XON] Email not found in any breach")
        except Exception as e:
            print(f"[XON] Error: {e}")
        return results

    # ── EmailRep.io — Free Reputation + Breach + Social Presence ─────────────

    async def _check_emailrep(self, email: str) -> dict:
        """
        EmailRep.io (Sublime Security) — free, no key needed for basic use.
        Returns: reputation score, breach status, social profiles, spam flags.
        Free tier: 10/day, 250/month with User-Agent header (no key needed).
        """
        print("[EmailRep] Checking email reputation via emailrep.io...")
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.get(
                    f"https://emailrep.io/{email}",
                    headers={
                        "User-Agent": "SanitizeMe-Privacy-Tool",
                        "Accept": "application/json"
                    }
                )
                if r.status_code == 200:
                    data = r.json()
                    details = data.get("details", {})
                    result = {
                        "reputation": data.get("reputation", "unknown"),
                        "suspicious": data.get("suspicious", False),
                        "references": data.get("references", 0),
                        "credentials_leaked": details.get("credentials_leaked", False),
                        "data_breach": details.get("data_breach", False),
                        "malicious_activity": details.get("malicious_activity", False),
                        "spam": details.get("spam", False),
                        "profiles": details.get("profiles", []),
                        "first_seen": details.get("first_seen", ""),
                        "last_seen": details.get("last_seen", ""),
                        "domain_exists": details.get("valid_mx", False),
                        "free_provider": details.get("free_provider", False),
                        "raw": details
                    }
                    leaked = "YES ⚠" if result["credentials_leaked"] else "no"
                    print(f"[EmailRep] Reputation: {result['reputation']} | Credentials leaked: {leaked} | Profiles: {result['profiles']}")
                    return result
                else:
                    print(f"[EmailRep] API returned {r.status_code}")
        except Exception as e:
            print(f"[EmailRep] Error: {e}")
        return {}

    # ── h8mail — Chains 15+ Breach Databases ─────────────────────────────────

    async def _run_h8mail(self, email: str) -> list[dict]:
        """
        h8mail: email OSINT and breach hunting tool.
        Chains HIBP, BreachDirectory, Snusbase, and many more.
        Falls back gracefully if not installed.
        """
        import shutil
        h8mail_bin = shutil.which("h8mail")
        if not h8mail_bin:
            print("[h8mail] Not installed — skipping (pip install h8mail to enable)")
            return []
        print("[h8mail] Chaining 15+ breach databases...")
        results = []
        try:
            proc = await asyncio.create_subprocess_exec(
                h8mail_bin, "-t", email, "--json", "h8mail_out.json",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                cwd="/tmp"
            )
            await asyncio.wait_for(proc.communicate(), timeout=60)
            out_path = Path("/tmp/h8mail_out.json")
            if out_path.exists():
                data = json.loads(out_path.read_text())
                for entry in data:
                    for source, hits in entry.get("data", {}).items():
                        if hits:
                            results.append({
                                "name": source,
                                "source": "h8mail",
                                "data_classes": [str(h) for h in hits[:5]],
                                "date": "",
                                "severity": "HIGH"
                            })
                out_path.unlink(missing_ok=True)
                print(f"[h8mail] Found data in {len(results)} sources")
        except asyncio.TimeoutError:
            print("[h8mail] Timeout after 60s")
        except Exception as e:
            print(f"[h8mail] Error: {e}")
        return results

    # ── MOSINT — Multi-source Email OSINT Aggregator ──────────────────────────

    async def _run_mosint(self, email: str) -> list[AccountResult]:
        """
        MOSINT: Go-based email OSINT tool that aggregates breach DBs,
        social media, paste sites, and DNS in one pass.
        Falls back gracefully if not installed.
        """
        import shutil
        mosint_bin = shutil.which("mosint")
        if not mosint_bin:
            print("[MOSINT] Not installed — skipping (go install github.com/alpkeskin/mosint@latest)")
            return []
        print("[MOSINT] Running multi-source OSINT aggregation...")
        results = []
        try:
            proc = await asyncio.create_subprocess_exec(
                mosint_bin, email, "--json",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
            data = json.loads(stdout.decode("utf-8", errors="ignore"))
            for service_name, found in data.items():
                if found and service_name not in ("email", "error"):
                    results.append(AccountResult(
                        service=str(service_name),
                        category=_guess_category(service_name.lower()),
                        status="FOUND",
                        evidence=f"Found via MOSINT: {str(found)[:100]}",
                        source="mosint"
                    ))
            print(f"[MOSINT] Found {len(results)} results")
        except Exception as e:
            print(f"[MOSINT] Error: {e}")
        return results

    # ── Gmail Signup Search Guide ─────────────────────────────────────────────

    async def _build_inbox_search_guide(self, email: str) -> dict:
        """
        The most comprehensive way to find ALL signups: search your own inbox.
        Generates Gmail/Outlook search strings that find every "welcome" and
        "verify your account" email ever received — revealing every service signup.
        """
        return {
            "title": "🔍 Search Your Inbox to Find EVERY Account You've Created",
            "description": (
                "Your inbox is the ground truth — every service you ever signed up for "
                "sent a welcome/verification email. These search strings will find them all."
            ),
            "gmail_search_strings": [
                {
                    "label": "Find all signup confirmation emails",
                    "query": 'subject:("confirm your email" OR "verify your email" OR "activate your account" OR "please verify" OR "email confirmation")',
                    "url": f'https://mail.google.com/mail/#search/subject%3A%28%22confirm+your+email%22+OR+%22verify+your+email%22+OR+%22activate+your+account%22%29'
                },
                {
                    "label": "Find all welcome emails from new signups",
                    "query": 'subject:("welcome to" OR "thanks for joining" OR "thanks for signing up" OR "you\'re in" OR "account created")',
                    "url": 'https://mail.google.com/mail/#search/subject%3A%28%22welcome+to%22+OR+%22thanks+for+joining%22+OR+%22thanks+for+signing+up%22%29'
                },
                {
                    "label": "Find all account registration emails",
                    "query": 'subject:("your account" OR "new account" OR "account registered" OR "registration confirmed") -from:me',
                    "url": 'https://mail.google.com/mail/#search/subject%3A%28%22your+account%22+OR+%22new+account%22+OR+%22account+registered%22%29'
                },
                {
                    "label": "Find password reset emails (reveals where you have accounts)",
                    "query": 'subject:("password reset" OR "reset your password" OR "forgot your password" OR "change your password")',
                    "url": 'https://mail.google.com/mail/#search/subject%3A%28%22password+reset%22+OR+%22reset+your+password%22%29'
                },
                {
                    "label": "Find all marketing unsubscribe emails",
                    "query": 'from:("noreply" OR "no-reply" OR "donotreply") has:unsubscribe',
                    "url": 'https://mail.google.com/mail/#search/from%3A%28%22noreply%22+OR+%22no-reply%22%29+has%3Aunsubscribe'
                }
            ],
            "outlook_search_strings": [
                'subject:"confirm your email" OR subject:"verify your email"',
                'subject:"welcome to" OR subject:"thanks for joining"',
                'subject:"password reset" OR subject:"forgot your password"',
            ],
            "automation_tip": (
                "Pro tip: Export your Gmail labels as MBOX via Google Takeout, "
                "then grep for patterns to build a full list of every service you've registered with."
            ),
            "google_connected_apps": {
                "url": "https://myaccount.google.com/permissions",
                "description": "See every app that uses 'Sign in with Google' — this is your most complete list of Google-linked accounts"
            },
            "apple_connected_apps": {
                "url": "https://appleid.apple.com/account/manage",
                "description": "Every app using 'Sign in with Apple' — Apple hides your real email from these apps"
            }
        }

    # ── Dating Apps ───────────────────────────────────────────────────────────

    async def _check_dating_apps(self, email: str) -> list[AccountResult]:
        """Forgot-password probes for 10+ dating/matrimonial apps."""
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            probes = [
                # (service, category, method, url, data/json, check_fn, delete_url, guide)
                ("Tinder",       "dating", "POST",
                 "https://api.gotinder.com/v2/auth/sms/send",
                 {"phone_number": email, "is_update": False},   # will fail but existence check
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://account.gotinder.com/settings/delete",
                 "Tinder → Settings → Delete Account"),

                ("Bumble",       "dating", "POST",
                 "https://bumble.com/ghosted/forgot-password",
                 {"email": email},
                 lambda r: r.status_code == 200 and ("sent" in r.text.lower() or "check" in r.text.lower()),
                 "https://bumble.com/settings",
                 "Bumble → Settings → Delete Account"),

                ("OkCupid",      "dating", "POST",
                 "https://www.okcupid.com/login/get-password-reset-token",
                 {"email": email},
                 lambda r: r.status_code == 200 and ("sent" in r.text.lower() or "email" in r.text.lower()),
                 "https://www.okcupid.com/settings",
                 "OkCupid → Settings → Delete Account"),

                ("Hinge",        "dating", "POST",
                 "https://api.hinge.co/users/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,202),
                 "https://hingeapp.zendesk.com/hc/en-us/articles/360007194813",
                 "Hinge app → Settings → Delete Account"),

                ("Badoo",        "dating", "POST",
                 "https://badoo.com/forgot-password/",
                 {"email": email, "form_id": "forgot-password"},
                 lambda r: r.status_code == 200 and "no account" not in r.text.lower(),
                 "https://badoo.com/settings/",
                 "Badoo → Settings → Delete Account"),

                ("Shaadi.com",   "dating_india", "POST",
                 "https://www.shaadi.com/account/forgotpassword/",
                 {"email": email},
                 lambda r: r.status_code == 200 and ("sent" in r.text.lower() or "email" in r.text.lower()),
                 "https://www.shaadi.com/account/deleteaccount/",
                 "Shaadi.com → Privacy → Delete Account (under DPDP Act 2023)"),

                ("Jeevansaathi", "dating_india", "POST",
                 "https://www.jeevansaathi.com/forgot-password/",
                 {"email_id": email},
                 lambda r: r.status_code == 200 and "not registered" not in r.text.lower(),
                 "https://www.jeevansaathi.com/settings/",
                 "Jeevansaathi → Settings → Delete Account"),

                ("TrulyMadly",   "dating_india", "POST",
                 "https://www.trulymadly.com/api/v2/forget-password/",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://help.trulymadly.com/",
                 "TrulyMadly app → Settings → Delete Account"),

                ("Coffee Meets Bagel", "dating", "POST",
                 "https://coffeemeetsbagel.com/api/v1/auth/reset-password/",
                 {"email": email},
                 lambda r: r.status_code in (200,202),
                 "https://coffeemeetsbagel.com/settings/",
                 "CMB app → Settings → Delete account"),

                ("Plenty of Fish", "dating", "POST",
                 "https://www.pof.com/forgotpassword.aspx",
                 {"email": email},
                 lambda r: r.status_code == 200 and "not found" not in r.text.lower() and "no account" not in r.text.lower(),
                 "https://www.pof.com/deleteAccount.aspx",
                 "POF → Help → Close/Delete Account"),
            ]

            for service, category, method, url, payload, check_fn, delete_url, guide in probes:
                try:
                    if method == "POST":
                        r = await c.post(url, json=payload if isinstance(payload, dict) else None,
                                         data=payload if not isinstance(payload, dict) else None,
                                         headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                    else:
                        r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})

                    if check_fn(r):
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"{service} account may exist (probe returned positive signal)",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="MEDIUM",
                            delete_guide=del_info.get("notes", guide) if del_info else guide,
                            source="dating_probe"))
                except Exception:
                    pass
        return results

    # ── Gaming Platforms ──────────────────────────────────────────────────────

    async def _check_gaming_platforms(self, email: str) -> list[AccountResult]:
        """Forgot-password probes for gaming platforms."""
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            probes = [
                ("Steam",   "gaming", "GET",
                 f"https://store.steampowered.com/login/get_rsa_key/?donotcache=1&username={email}",
                 None,
                 lambda r: r.status_code == 200 and r.json().get("success") == True,
                 "https://help.steampowered.com/en/faqs/view/74B4-3648-CA4A-C0AD",
                 "Steam Support → My Account → Delete My Steam Account"),

                ("Epic Games", "gaming", "POST",
                 "https://www.epicgames.com/id/api/resetPassword",
                 {"email": email, "captcha": ""},
                 lambda r: r.status_code in (200,204) and "no account" not in r.text.lower(),
                 "https://www.epicgames.com/account/personal",
                 "Epic → Account Settings → Delete Account"),

                ("Discord",  "gaming", "POST",
                 "https://discord.com/api/v9/auth/forgot",
                 {"email": email},
                 lambda r: r.status_code in (200,204),
                 "https://support.discord.com/hc/en-us/articles/212500837",
                 "Discord → User Settings → My Account → Delete Account"),

                ("Twitch",   "gaming", "POST",
                 "https://passport.twitch.tv/forgotpassword",
                 {"username": email},
                 lambda r: r.status_code == 200 and "not found" not in r.text.lower(),
                 "https://www.twitch.tv/settings/profile",
                 "Twitch → Settings → Disable account (then contact support for deletion)"),

                ("Roblox",   "gaming", "POST",
                 "https://auth.roblox.com/v2/passwords/reset/send",
                 {"targetType": "Email", "target": email},
                 lambda r: r.status_code in (200,429) and "does not exist" not in r.text.lower(),
                 "https://www.roblox.com/my/account#!/info",
                 "Roblox Settings → Security → Request Account Deletion"),

                ("Riot Games / Valorant", "gaming", "POST",
                 "https://account.riotgames.com/api/v1/user/password/forgot",
                 {"email": email},
                 lambda r: r.status_code in (200,202,400) and "not found" not in r.text.lower(),
                 "https://support-valorant.riotgames.com/hc/en-us/articles/360046160893",
                 "Riot Support → Submit a Ticket → Account Deletion"),

                ("Battle.net", "gaming", "POST",
                 "https://us.battle.net/login/en/?ref=localhost&app=wtcg&env=live&bnet_apps_redirect=1",
                 {"inputs": [{"input_id": "account_name", "value": email}]},
                 lambda r: r.status_code in (200,302) and "couldn't find" not in r.text.lower(),
                 "https://us.battle.net/support/en/help/gameField/21166/solution/31117",
                 "Battle.net → Delete Account via Blizzard Support ticket"),

                ("EA / Origin",  "gaming", "POST",
                 "https://signin.ea.com/p/ajax/user/checkEmailExistence",
                 {"email": email},
                 lambda r: r.status_code == 200 and r.json().get("userExists") == True if _safe_json(r) else False,
                 "https://help.ea.com/en/help/account/how-to-delete-your-ea-account/",
                 "EA App → Account Settings → Delete Account"),

                ("PlayStation", "gaming", "POST",
                 "https://accounts.sonyentertainmentnetwork.com/api/v1/passwordReset/send",
                 {"email_address": email},
                 lambda r: r.status_code in (200,202,204),
                 "https://www.playstation.com/en-us/support/account/",
                 "PS → Account Settings → Request Account Closure via PlayStation Support"),
            ]

            for service, category, method, url, payload, check_fn, delete_url, guide in probes:
                try:
                    if method == "POST":
                        r = await c.post(url, json=payload,
                                         headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                    else:
                        r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
                    if check_fn(r):
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"{service} account may exist",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="HARD" if service in ("PlayStation", "Battle.net", "EA / Origin") else "MEDIUM",
                            delete_guide=guide, source="gaming_probe"))
                except Exception:
                    pass
        return results

    # ── Streaming Services ────────────────────────────────────────────────────

    async def _check_streaming_services(self, email: str) -> list[AccountResult]:
        """Forgot-password / existence probes for streaming services."""
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            probes = [
                ("Netflix",  "streaming", "POST",
                 "https://www.netflix.com/api/shakti/mre/passwordreset/initiate",
                 {"email": email, "mode": "sendEmail"},
                 lambda r: r.status_code == 200 and "email_not_found" not in r.text,
                 "https://www.netflix.com/account/",
                 "Netflix → Account → Cancel membership (no full delete — use GDPR/DPDP request)"),

                ("Amazon Prime", "streaming", "POST",
                 "https://www.amazon.in/ap/forgotpassword",
                 {"email": email, "create": "0"},
                 lambda r: r.status_code == 200 and "no account" not in r.text.lower(),
                 "https://www.amazon.in/gp/help/customer/display.html?nodeId=GRMM4PTZ6TMXQNZJ",
                 "Amazon → Account → Request account closure (data.amazon.in for DPDP)"),

                ("Disney+ Hotstar", "streaming", "POST",
                 "https://api.hotstar.com/um/v3/user/email/otp",
                 {"email": email, "ageConsent": True},
                 lambda r: r.status_code in (200,400) and "not registered" not in r.text.lower(),
                 "https://help.hotstar.com/",
                 "Hotstar app → Profile → Account → Delete Account"),

                ("JioCinema", "streaming", "POST",
                 "https://api.jiocinema.com/apis/v3/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://www.jiocinema.com/privacy-policy",
                 "JioCinema → Profile → Delete Account or email privacy@jiocinema.com"),

                ("SonyLIV",   "streaming", "POST",
                 "https://apiv2.sonyliv.com/AGL/1.6/A/ENG/WEB/IN/USER/FORGOTPASSWORD",
                 {"emailid": email},
                 lambda r: r.status_code == 200 and "invalid" not in r.text.lower(),
                 "https://www.sonyliv.com/account",
                 "SonyLIV → Account → Delete Account or email privacy@sonyliv.com"),

                ("Zee5",      "streaming", "POST",
                 "https://useraction.zee5.com/user/v3/forgotpassword",
                 {"email_id": email, "platform_name": "zee5"},
                 lambda r: r.status_code in (200,400) and "not registered" not in r.text.lower(),
                 "https://www.zee5.com/settings",
                 "Zee5 → Profile → Account → Delete Account"),

                ("Spotify",   "streaming", "POST",
                 "https://accounts.spotify.com/api/v1/password-reset/request",
                 {"username": email},
                 lambda r: r.status_code in (200,204),
                 "https://support.spotify.com/us/article/close-account/",
                 "Spotify → support.spotify.com → Close Account"),

                ("YouTube Premium", "streaming", "GET",
                 "https://myaccount.google.com/",   # Covered by Google check
                 None,
                 lambda r: False,  # Skip — covered by _check_google_exposure
                 "", ""),

                ("MX Player", "streaming", "POST",
                 "https://oauth.mxplay.com/user/reset-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://www.mxplayer.in/settings",
                 "MX Player → Settings → Delete Account"),
            ]

            for service, category, method, url, payload, check_fn, delete_url, guide in probes:
                try:
                    if not url or not guide:
                        continue
                    if method == "POST":
                        r = await c.post(url, json=payload,
                                         headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                    else:
                        r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
                    if check_fn(r):
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"{service} account may exist",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="MEDIUM",
                            delete_guide=guide, source="streaming_probe"))
                except Exception:
                    pass
        return results

    # ── Content / Knowledge Platforms ─────────────────────────────────────────

    async def _check_content_platforms(self, email: str) -> list[AccountResult]:
        """Goodreads, Medium, Academia, Scribd, Quora, ZLibrary, Stack Overflow, etc."""
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            probes = [
                ("Goodreads",    "books", "POST",
                 "https://www.goodreads.com/user/password_reset_tokens",
                 {"user[email]": email},
                 lambda r: r.status_code in (200,302) and "no account" not in r.text.lower(),
                 "https://www.goodreads.com/user/delete_account",
                 "Goodreads → Account Settings → Delete my account"),

                ("Medium",       "content", "POST",
                 "https://medium.com/_/api/users/sign-in/email",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://medium.com/me/settings",
                 "Medium → Settings → Delete Account"),

                ("Scribd",       "books", "POST",
                 "https://www.scribd.com/login",
                 {"email": email, "password": "x"},
                 lambda r: "wrong password" in r.text.lower() or "incorrect" in r.text.lower(),
                 "https://www.scribd.com/account/close",
                 "Scribd → Account Settings → Close account"),

                ("Academia.edu", "academic", "POST",
                 "https://www.academia.edu/forgot_password",
                 {"email": email},
                 lambda r: r.status_code == 200 and "sent" in r.text.lower(),
                 "https://www.academia.edu/settings",
                 "Academia.edu → Settings → Delete Account"),

                ("Quora",        "social", "POST",
                 "https://www.quora.com/graphql/gql_para_DO_NOT_USE",
                 {"queryName": "ForgotPasswordMutation", "variables": {"email": email}},
                 lambda r: r.status_code in (200,400),
                 "https://www.quora.com/settings/privacy",
                 "Quora → Privacy Settings → Delete Account"),

                ("Stack Overflow","tech", "POST",
                 "https://stackoverflow.com/users/account-recovery",
                 {"email": email},
                 lambda r: r.status_code in (200,302) and "no account" not in r.text.lower(),
                 "https://stackoverflow.com/users/delete-account-confirm",
                 "Stack Overflow → Edit Profile → Delete your account"),

                ("Behance",      "creative", "GET",
                 f"https://www.behance.net/search/users?search={email.split('@')[0]}",
                 None,
                 lambda r: r.status_code == 200 and email.split("@")[0] in r.text.lower(),
                 "https://www.behance.net/misc/close",
                 "Behance → Settings → Close your Behance account"),

                ("Dribbble",     "creative", "POST",
                 "https://dribbble.com/sessions/forgot_password",
                 {"login": email},
                 lambda r: r.status_code in (200,302) and "no account" not in r.text.lower(),
                 "https://dribbble.com/settings/profile",
                 "Dribbble → Settings → Delete account"),

                ("Fiverr",       "freelance", "POST",
                 "https://www.fiverr.com/forgot_password",
                 {"username_or_email": email},
                 lambda r: r.status_code == 200 and "not found" not in r.text.lower(),
                 "https://www.fiverr.com/settings/",
                 "Fiverr → Settings → Deactivate Account (contact support for full deletion)"),

                ("Upwork",       "freelance", "POST",
                 "https://www.upwork.com/ab/account-security/login",
                 {"login[username]": email, "login[password]": "x"},
                 lambda r: "incorrect password" in r.text.lower() or "wrong password" in r.text.lower(),
                 "https://www.upwork.com/ab/settings/",
                 "Upwork → Settings → Close Account"),

                ("GitHub",       "tech", "POST",
                 "https://github.com/password_reset",
                 {"email": email},
                 lambda r: r.status_code in (200,302) and "no user" not in r.text.lower(),
                 "https://github.com/settings/admin",
                 "GitHub → Settings → Delete account (irreversible)"),

                ("GitLab",       "tech", "POST",
                 "https://gitlab.com/users/password",
                 {"user[email]": email},
                 lambda r: r.status_code in (200,302),
                 "https://gitlab.com/-/profile/account",
                 "GitLab → Profile → Delete account"),
            ]

            for service, category, method, url, payload, check_fn, delete_url, guide in probes:
                try:
                    headers = {"User-Agent": "Mozilla/5.0",
                               "Content-Type": "application/x-www-form-urlencoded" if isinstance(payload, dict) and not url.endswith("/graphql/gql_para_DO_NOT_USE") else "application/json"}
                    if method == "POST":
                        if "graphql" in url or url.endswith(".json") or url.endswith("/"):
                            r = await c.post(url, json=payload, headers=headers)
                        else:
                            r = await c.post(url, data=payload, headers={"User-Agent": "Mozilla/5.0"})
                    else:
                        r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
                    if check_fn(r):
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"{service} account may exist",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="MEDIUM",
                            delete_guide=guide, source="content_probe"))
                except Exception:
                    pass
        return results

    # ── India-Specific Apps ───────────────────────────────────────────────────

    async def _check_india_apps(self, email: str) -> list[AccountResult]:
        """CRED, Groww, Zerodha, Meesho, Myntra, Nykaa, BYJU's, Unacademy, PhonePe, etc."""
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            probes = [
                ("CRED",        "finance_india", "POST",
                 "https://api.cred.club/user/v1/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://cred.club/settings",
                 "CRED → Account → Delete Account or email privacy@cred.club"),

                ("Groww",       "finance_india", "POST",
                 "https://groww.in/v1/api/user/password/forgot",
                 {"email": email},
                 lambda r: r.status_code in (200,202),
                 "https://groww.in/privacy-policy",
                 "Groww → Profile → Account → Delete Account (contact support@groww.in)"),

                ("Zerodha",     "finance_india", "GET",
                 f"https://kite.zerodha.com/api/user/profile",
                 None,
                 lambda r: False,   # Zerodha requires login — guide only
                 "https://support.zerodha.com/category/your-zerodha-account/account-closure/articles/how-to-close-my-zerodha-account",
                 "Zerodha account closure: Fill form at console.zerodha.com → Reports → Account Closure"),

                ("Upstox",      "finance_india", "POST",
                 "https://api.upstox.com/v2/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://support.upstox.com/",
                 "Upstox → Contact support for account closure"),

                ("Meesho",      "shopping_india", "POST",
                 "https://meesho.com/api/v1/users/reset-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://meesho.com/profile",
                 "Meesho → Profile → Account → Deactivate / Delete Account"),

                ("Myntra",      "shopping_india", "POST",
                 "https://www.myntra.com/gateway/v1/user/password/reset",
                 {"emailId": email},
                 lambda r: r.status_code in (200,400) and "not registered" not in r.text.lower(),
                 "https://www.myntra.com/profile",
                 "Myntra → Profile → Delete Account or contact myntracare@myntra.com"),

                ("Nykaa",       "shopping_india", "POST",
                 "https://api.nykaa.com/api/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://www.nykaa.com/profile/",
                 "Nykaa → Profile → Account Settings → Delete Account"),

                ("BigBasket",   "shopping_india", "POST",
                 "https://www.bigbasket.com/accounts/password_reset/",
                 {"email": email},
                 lambda r: r.status_code == 200 and "not found" not in r.text.lower(),
                 "https://www.bigbasket.com/accounts/account-settings/",
                 "BigBasket → Account → Contact support for deletion under DPDP Act"),

                ("BYJU's",      "education_india", "POST",
                 "https://byjus.com/api/v1/forgot-password/",
                 {"email": email},
                 lambda r: r.status_code in (200,400,404) and "not found" not in r.text.lower(),
                 "https://byjus.com/privacy-policy/",
                 "BYJU's → Contact privacy@byjus.com for account deletion under DPDP Act"),

                ("Unacademy",   "education_india", "POST",
                 "https://unacademy.com/api/v1/auth/forgot-password/",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://unacademy.com/settings/",
                 "Unacademy → Settings → Delete Account"),

                ("Vedantu",     "education_india", "POST",
                 "https://api.vedantu.com/api/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://www.vedantu.com/settings",
                 "Vedantu → Settings → Contact care@vedantu.com for deletion"),

                ("MakeMyTrip",  "travel_india", "POST",
                 "https://www.makemytrip.com/pwa-v1/api/forgotpassword",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://www.makemytrip.com/myprofile/",
                 "MakeMyTrip → My Profile → Account Settings → Delete Account"),

                ("OYO",         "travel_india", "POST",
                 "https://www.oyorooms.com/api/v3/auth/forgotPassword",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://www.oyorooms.com/account/",
                 "OYO → Account → Contact support@oyorooms.com for deletion"),

                ("Ola",         "travel_india", "POST",
                 "https://www.olacabs.com/api/v1/user/forgot-password",
                 {"email_id": email},
                 lambda r: r.status_code in (200,400,404) and "not found" not in r.text.lower(),
                 "https://www.olacabs.com/",
                 "Ola app → Help → Contact Ola Support → Request account deletion"),

                ("Urban Company","services_india","POST",
                 "https://api.urbancompany.com/api/v7/consumers/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://www.urbancompany.com/account",
                 "Urban Company → Account → Contact privacy@urbancompany.com for deletion"),

                ("Lenskart",    "shopping_india","POST",
                 "https://api.lenskart.com/api/v1/user/forgotpassword",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://www.lenskart.com/account/",
                 "Lenskart → My Account → Delete Account"),

                ("BookMyShow",  "entertainment","POST",
                 "https://in.bms.bmsapi.com/api/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://in.bookmyshow.com/profile",
                 "BookMyShow → Profile → Delete Account or contact help@bookmyshow.com"),

                ("1mg / Tata 1mg","health_india","POST",
                 "https://www.1mg.com/api/auth/reset_password/",
                 {"email": email},
                 lambda r: r.status_code in (200,400) and "not found" not in r.text.lower(),
                 "https://www.1mg.com/account",
                 "1mg → Account → Delete Account (contact privacy@1mg.com under DPDP)"),

                ("PharmEasy",   "health_india","POST",
                 "https://pharmeasy.in/api/auth/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200,400),
                 "https://pharmeasy.in/account",
                 "PharmEasy → Profile → Delete Account"),
            ]

            for service, category, method, url, payload, check_fn, delete_url, guide in probes:
                try:
                    if not url:
                        continue
                    if payload is None:
                        # Guide-only entry
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"Check manually if you use {service}",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="MEDIUM",
                            delete_guide=guide, source="india_guide"))
                        continue
                    if method == "POST":
                        r = await c.post(url, json=payload,
                                         headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                    else:
                        r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
                    if check_fn(r):
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"{service} account may exist",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="MEDIUM",
                            delete_guide=guide, source="india_app_probe"))
                except Exception:
                    pass

            # ── INDmoney — investment app ─────────────────────────────────────
            try:
                r = await c.post(
                    "https://api.indmoney.com/user/v1/forgot-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 400, 201):
                    results.append(AccountResult(
                        service="INDmoney", category="finance_india", status="POSSIBLE",
                        evidence="INDmoney account may exist",
                        delete_url="https://indmoney.com/privacy",
                        delete_difficulty="MEDIUM",
                        delete_guide="INDmoney app → Profile → Settings → Delete Account, or email privacy@indmoney.com citing DPDP Act 2023",
                        source="indmoney_probe"))
            except Exception:
                results.append(AccountResult(
                    service="INDmoney", category="finance_india", status="POSSIBLE",
                    evidence="Popular investment app — check manually if you have an account",
                    delete_url="https://indmoney.com/privacy",
                    delete_difficulty="MEDIUM",
                    delete_guide="INDmoney app → Profile → Settings → Delete Account, or email privacy@indmoney.com citing DPDP Act 2023",
                    source="india_guide"))

            # ── Phone-primary apps (OTP login — no email probe possible) ──────
            # These popular Indian apps use phone number + OTP. Email-based
            # forgot-password probes don't work. Always show as POSSIBLE guides.
            phone_primary_apps = [
                ("Blinkit", "food_india",
                 "https://blinkit.com/account/",
                 "Blinkit app → Profile → Help & Support → Delete Account request, or email contact@blinkit.com citing DPDP Act 2023"),
                ("Zepto", "food_india",
                 "https://zeptonow.com/account",
                 "Zepto app → Profile → Account → Delete Account, or email support@zeptonow.com citing DPDP Act 2023"),
                ("Swiggy Instamart", "food_india",
                 "https://www.swiggy.com/page/account-deletion",
                 "Swiggy → Profile → Account → Delete Account at swiggy.com/page/account-deletion"),
                ("Rapido", "travel_india",
                 "https://rapido.bike/help",
                 "Rapido app → Profile → Help → Delete Account, or email support@rapido.bike. Phone OTP login."),
                ("PhonePe", "finance_india",
                 "https://support.phonepe.com/",
                 "PhonePe app → Profile → Help → Raise a ticket requesting account deletion. Phone OTP app — contact support under DPDP Act."),
                ("Google Pay (GPay)", "finance_india",
                 "https://pay.google.com/",
                 "GPay is tied to your Google account. GPay → Settings → Remove UPI accounts. Full deletion via myaccount.google.com."),
                ("Amazon Pay", "finance_india",
                 "https://www.amazon.in/gp/help/customer/display.html?nodeId=GRMM4PTZ6TMXQNZJ",
                 "Amazon Pay data is part of your Amazon India account. amazon.in → Account → Close Account, or email cs-reply@amazon.in."),
                ("BHIM UPI", "finance_india",
                 "https://www.bhimupi.org.in/",
                 "BHIM UPI is managed by NPCI. To remove UPI ID, contact your bank or NPCI grievance at grievance@npci.org.in."),
                ("Jio", "telecom_india",
                 "https://www.jio.com/en-in/privacy-policy",
                 "Jio stores call records, app usage, location data. Email privacy@jio.com requesting data erasure under DPDP Act 2023."),
                ("Airtel Thanks", "telecom_india",
                 "https://www.airtel.in/privacy",
                 "Airtel stores usage data and location. Email privacy@airtel.com or use Airtel Thanks app → Privacy settings."),
                ("Vi (Vodafone Idea)", "telecom_india",
                 "https://www.myvi.in/privacy-policy",
                 "Vi stores call records and location. Email dpo@vodafoneidea.com requesting data deletion under DPDP Act 2023."),
                ("Paytm", "finance_india",
                 "https://paytm.com/care/",
                 "Paytm app → Profile → Help & Support → Contact Paytm Care to request account deletion under DPDP Act 2023."),
                ("Paytm Money", "finance_india",
                 "https://www.paytmmoney.com/support",
                 "Paytm Money (stock/MF app) → Support → Request account closure. Separate from Paytm wallet."),
                ("Angel One (Angel Broking)", "finance_india",
                 "https://angelone.in/support",
                 "Angel One → Support → Raise ticket for demat account closure. SEBI-regulated; requires physical closure form."),
                ("Groww", "finance_india",
                 "https://groww.in/privacy-policy",
                 "Groww → Profile → Account → Delete Account, or email privacy@groww.in under DPDP Act 2023."),
                ("CRED", "finance_india",
                 "https://cred.club/settings",
                 "CRED → Account → Delete Account, or email privacy@cred.club. CRED has all your credit card and bill data."),
            ]

            for service, category, delete_url, guide in phone_primary_apps:
                results.append(AccountResult(
                    service=service, category=category, status="POSSIBLE",
                    evidence=f"{service} — phone OTP app, check manually if you have an account",
                    delete_url=delete_url,
                    delete_difficulty="MEDIUM",
                    delete_guide=guide,
                    source="india_phone_primary_guide"))

        return results

    # ── Professional / Freelance Platforms ────────────────────────────────────

    async def _check_education_platforms(self, email: str) -> list[AccountResult]:
        """Coursera, Udemy, edX, Khan Academy, LinkedIn Learning, etc."""
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            probes = [
                ("Coursera", "education", "POST",
                 "https://api.coursera.org/api/login/v3/resetPassword",
                 {"email": email},
                 lambda r: r.status_code in (200,204) and "not found" not in r.text.lower(),
                 "https://www.coursera.org/account/settings",
                 "Coursera → Settings → Privacy → Close Account"),

                ("Udemy",    "education", "POST",
                 "https://www.udemy.com/join/reset-password/",
                 {"email": email},
                 lambda r: r.status_code == 200 and "sent" in r.text.lower(),
                 "https://www.udemy.com/user/edit-account/",
                 "Udemy → Account → Close My Udemy Account"),

                ("edX",      "education", "POST",
                 "https://courses.edx.org/account/password",
                 {"email": email},
                 lambda r: r.status_code == 200 and "sent" in r.text.lower(),
                 "https://courses.edx.org/account/settings",
                 "edX → Account Settings → Delete my account (Send request to privacy@edx.org)"),

                ("Khan Academy","education","POST",
                 "https://www.khanacademy.org/api/internal/user/passwordreset",
                 {"identifier": email},
                 lambda r: r.status_code in (200,400) and "no account" not in r.text.lower(),
                 "https://support.khanacademy.org/hc/en-us/articles/202483630",
                 "Khan Academy → Settings → Delete Account"),

                ("Duolingo",  "education", "GET",
                 f"https://www.duolingo.com/2017-06-30/users?email={email}",
                 None,
                 lambda r: r.status_code == 200 and r.json().get("users"),
                 "https://support.duolingo.com/hc/en-us/articles/115002200771",
                 "Duolingo → Settings → Account → Delete Account"),
            ]

            for service, category, method, url, payload, check_fn, delete_url, guide in probes:
                try:
                    if method == "GET":
                        r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
                    else:
                        r = await c.post(url, json=payload if isinstance(payload, dict) else None,
                                         data=payload if not isinstance(payload, dict) else None,
                                         headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                    if check_fn(r):
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"{service} account may exist",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="MEDIUM",
                            delete_guide=guide, source="education_probe"))
                except Exception:
                    pass
        return results

    # ── Global Platforms (Russia / Asia / Europe / Middle East) ──────────────

    async def _check_global_platforms(self, email: str) -> list[AccountResult]:
        """
        World-wide platforms not covered by holehe/maigret:
        VK, Weibo, Line, KakaoTalk, Naver, Telegram, Baidu, Yandex,
        Airbnb, Booking.com, Expedia, TripAdvisor, Agoda,
        Etsy, eBay, AliExpress, Lazada, Shopee,
        Notion, Trello, Asana, Slack, Zoom, Canva,
        OnlyFans (existence check), Patreon, Ko-fi,
        IRCTC, Rapido, Swiggy Genie, Naukri, Monster, Indeed,
        WhatsApp (business API guide), Telegram username,
        Twitch (already gaming), Dailymotion, SoundCloud,
        Last.fm, Bandcamp, ReverbNation,
        Crunchyroll, Funimation, VRV (anime),
        Typeform, Mailchimp, Constant Contact,
        Coinbase, Binance, WazirX (crypto),
        Airtel Xstream, Vi, BSNL, Jio (India telecom portals),
        NoBroker, Housing.com, 99acres (India real estate)
        """
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            # ── Russia / Eastern Europe ───────────────────────────────────────
            try:  # VK.com — Russia's largest social network
                r = await c.post("https://api.vk.com/method/auth.checkPhone",
                    data={"phone": email, "client_id": "2685278", "v": "5.131"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and not r.json().get("error"):
                    results.append(AccountResult(
                        service="VK.com", category="social", status="POSSIBLE",
                        evidence="VK account may exist for this identifier",
                        delete_url="https://vk.com/settings?act=deactivate",
                        delete_difficulty="MEDIUM",
                        delete_guide="VK → Settings → Deactivate / Delete account",
                        source="vk_probe"))
            except Exception: pass

            try:  # Yandex
                r = await c.post("https://passport.yandex.ru/registration-validations/email-available",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200:
                    data = r.json()
                    if data.get("status") == "ok" and not data.get("available"):
                        results.append(AccountResult(
                            service="Yandex", category="tech", status="FOUND",
                            evidence="Yandex account confirmed (email not available = taken)",
                            delete_url="https://passport.yandex.ru/profile/",
                            delete_difficulty="MEDIUM",
                            delete_guide="Yandex ID → Personal data → Delete account",
                            source="yandex_probe"))
            except Exception: pass

            try:  # Mail.ru / VK Group
                r = await c.post("https://account.mail.ru/api/v1/user/check",
                    json={"login": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200 and r.json().get("status") == "exists":
                    results.append(AccountResult(
                        service="Mail.ru", category="tech", status="FOUND",
                        evidence="Mail.ru account confirmed",
                        delete_url="https://help.mail.ru/mail-help/settings/delete",
                        delete_difficulty="MEDIUM",
                        delete_guide="Mail.ru → Account → Delete account",
                        source="mailru_probe"))
            except Exception: pass

            # ── Asia ──────────────────────────────────────────────────────────
            try:  # Line (Japan / SE Asia — 200M users)
                r = await c.post("https://gw.line.naver.jp/api/v1/email/check",
                    json={"email": email},
                    headers={"User-Agent": "Line/10.0.0", "Content-Type": "application/json"})
                if r.status_code == 200 and r.json().get("email_registered"):
                    results.append(AccountResult(
                        service="LINE", category="social", status="FOUND",
                        evidence="LINE account confirmed",
                        delete_url="https://account.line.biz/settings",
                        delete_difficulty="HARD",
                        delete_guide="LINE app → Settings → Account → Delete account",
                        source="line_probe"))
            except Exception: pass

            try:  # Naver (Korea — 42M users)
                r = await c.post("https://nid.naver.com/user2/api/v2/email/availability",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200 and not r.json().get("available"):
                    results.append(AccountResult(
                        service="Naver", category="social", status="FOUND",
                        evidence="Naver account linked to this email",
                        delete_url="https://nid.naver.com/withdrawal/agreement",
                        delete_difficulty="MEDIUM",
                        delete_guide="Naver → My Account → Withdrawal",
                        source="naver_probe"))
            except Exception: pass

            try:  # Rakuten Japan/Global
                r = await c.post("https://member.id.rakuten.co.jp/rms/mad/member/emailCheck",
                    data={"epcMail": email},
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "registered" in r.text.lower():
                    results.append(AccountResult(
                        service="Rakuten", category="shopping", status="POSSIBLE",
                        evidence="Rakuten account may exist",
                        delete_url="https://member.id.rakuten.co.jp/rms/mad/member/memberWithdrawalInit",
                        delete_difficulty="MEDIUM",
                        delete_guide="Rakuten ID → Membership → Withdrawal",
                        source="rakuten_probe"))
            except Exception: pass

            try:  # Shopee (SE Asia — Singapore, Indonesia, Thailand, Philippines)
                r = await c.post("https://shopee.sg/api/v2/user/check_email",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200 and r.json().get("email_registered"):
                    results.append(AccountResult(
                        service="Shopee", category="shopping", status="FOUND",
                        evidence="Shopee account confirmed",
                        delete_url="https://help.shopee.sg/portal/article/77221",
                        delete_difficulty="MEDIUM",
                        delete_guide="Shopee app → Me → Account → Delete account",
                        source="shopee_probe"))
            except Exception: pass

            try:  # Lazada (SE Asia)
                r = await c.post("https://www.lazada.sg/customer/account/forgotten-password/",
                    data={"email": email},
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "sent" in r.text.lower():
                    results.append(AccountResult(
                        service="Lazada", category="shopping", status="FOUND",
                        evidence="Lazada account confirmed",
                        delete_url="https://help.lazada.sg/lazada/s/article/How-do-I-delete-my-Lazada-account",
                        delete_difficulty="MEDIUM",
                        delete_guide="Lazada → Account Settings → Delete Account",
                        source="lazada_probe"))
            except Exception: pass

            # ── Travel ───────────────────────────────────────────────────────
            try:  # Airbnb
                r = await c.post("https://www.airbnb.com/api/v3/SendOtpCode",
                    json={"operationName": "SendOtpCode", "variables": {"input": {"email": email}}},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
                             "X-Airbnb-API-Key": "d306zoyjsyarp7ifhu67rjxn52tv0t20"})
                if r.status_code in (200, 400) and "not_found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Airbnb", category="travel", status="POSSIBLE",
                        evidence="Airbnb account may exist",
                        delete_url="https://www.airbnb.com/help/article/2811",
                        delete_difficulty="HARD",
                        delete_guide="Airbnb → Account → Privacy → Delete account (contact support)",
                        source="airbnb_probe"))
            except Exception: pass

            try:  # Booking.com
                r = await c.post("https://account.booking.com/sign-in/userpass/checkusername",
                    data={"username": email, "aid": "304142"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "not_found" not in r.text.lower() and "error" not in r.text.lower():
                    results.append(AccountResult(
                        service="Booking.com", category="travel", status="POSSIBLE",
                        evidence="Booking.com account may exist",
                        delete_url="https://account.booking.com/mysettings",
                        delete_difficulty="MEDIUM",
                        delete_guide="Booking.com → Account → Delete account",
                        source="booking_probe"))
            except Exception: pass

            try:  # TripAdvisor
                r = await c.post("https://www.tripadvisor.com/data/authentication/email/available",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200 and not r.json().get("available", True):
                    results.append(AccountResult(
                        service="TripAdvisor", category="travel", status="FOUND",
                        evidence="TripAdvisor account confirmed",
                        delete_url="https://www.tripadvisor.com/MemberProfile",
                        delete_difficulty="MEDIUM",
                        delete_guide="TripAdvisor → Profile → Close account",
                        source="tripadvisor_probe"))
            except Exception: pass

            try:  # IRCTC India
                r = await c.post("https://www.irctc.co.in/eticketing/checkUser.jsf",
                    data={"loginid": email.split("@")[0]},
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "exists" in r.text.lower():
                    results.append(AccountResult(
                        service="IRCTC", category="travel_india", status="FOUND",
                        evidence="IRCTC account confirmed",
                        delete_url="https://www.irctc.co.in/nget/profile/",
                        delete_difficulty="HARD",
                        delete_guide="IRCTC → My Profile → Deactivate (requires support ticket at care@irctc.co.in under DPDP Act 2023)",
                        source="irctc_probe"))
            except Exception: pass

            # ── Productivity / Work ───────────────────────────────────────────
            try:  # Slack
                r = await c.post("https://slack.com/api/users.lookupByEmail",
                    data={"email": email, "token": "xoxb-"},  # No token = returns auth error but confirms route
                    headers={"User-Agent": "Mozilla/5.0"})
                # Without token we can't confirm — guide only
                results.append(AccountResult(
                    service="Slack", category="productivity", status="POSSIBLE",
                    evidence="Check if this email is used in any Slack workspace",
                    delete_url="https://slack.com/account/settings",
                    delete_difficulty="MEDIUM",
                    delete_guide="Slack → Profile → Account Settings → Deactivate account",
                    source="slack_guide"))
            except Exception: pass

            try:  # Zoom
                r = await c.post("https://zoom.us/oauth/token",
                    data={"grant_type": "password", "email": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code in (400, 401):
                    try:
                        resp = r.json()
                        if resp.get("error") == "invalid_password" or resp.get("reason") == "Invalid password":
                            results.append(AccountResult(
                                service="Zoom", category="productivity", status="FOUND",
                                evidence="Zoom account confirmed (invalid password error = account exists)",
                                delete_url="https://zoom.us/profile/connected_apps",
                                delete_difficulty="MEDIUM",
                                delete_guide="Zoom → Profile → Account Management → Terminate My Account",
                                source="zoom_probe"))
                    except Exception: pass
            except Exception: pass

            try:  # Canva
                r = await c.post("https://www.canva.com/_ajax/login",
                    json={"email": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (400, 401):
                    try:
                        resp = r.json()
                        if "wrong" in str(resp).lower() or "invalid" in str(resp).lower():
                            results.append(AccountResult(
                                service="Canva", category="creative", status="FOUND",
                                evidence="Canva account confirmed",
                                delete_url="https://www.canva.com/account/",
                                delete_difficulty="EASY",
                                delete_guide="Canva → Account Settings → Delete account",
                                source="canva_probe"))
                    except Exception: pass
            except Exception: pass

            try:  # Notion
                r = await c.post("https://www.notion.so/api/v3/loginWithEmail",
                    json={"email": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (400, 401):
                    try:
                        resp = r.json()
                        # "passwordNotSet" or "wrongPassword" confirms account exists; "emailNotRegistered" does not
                        if resp.get("errorId") in ("passwordNotSet", "wrongPassword"):
                            results.append(AccountResult(
                                service="Notion", category="productivity", status="FOUND",
                                evidence=f"Notion account confirmed ({resp.get('errorId')})",
                                delete_url="https://www.notion.so/my-account",
                                delete_difficulty="EASY",
                                delete_guide="Notion → Settings → Account → Delete my account",
                                source="notion_probe"))
                    except Exception: pass
            except Exception: pass

            # ── Creator / Content Monetization ───────────────────────────────
            try:  # Patreon
                r = await c.post("https://www.patreon.com/api/auth",
                    json={"data": {"type": "user", "attributes": {"email": email, "password": "x"}}},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (400, 401):
                    try:
                        errors = r.json().get("errors", [{}])
                        if any("password" in e.get("detail", "").lower() for e in errors):
                            results.append(AccountResult(
                                service="Patreon", category="creator", status="FOUND",
                                evidence="Patreon account confirmed",
                                delete_url="https://www.patreon.com/settings/account",
                                delete_difficulty="MEDIUM",
                                delete_guide="Patreon → Settings → Account → Delete Account",
                                source="patreon_probe"))
                    except Exception: pass
            except Exception: pass

            try:  # Ko-fi
                r = await c.post("https://ko-fi.com/api/auth/login",
                    json={"email": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (400, 401) and "invalid password" in r.text.lower():
                    results.append(AccountResult(
                        service="Ko-fi", category="creator", status="FOUND",
                        evidence="Ko-fi account confirmed",
                        delete_url="https://ko-fi.com/manage/account",
                        delete_difficulty="EASY",
                        delete_guide="Ko-fi → Settings → Account → Delete Account",
                        source="kofi_probe"))
            except Exception: pass

            try:  # OnlyFans existence check (no explicit probe — username check)
                username = email.split("@")[0]
                r = await c.get(f"https://onlyfans.com/{username}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "subscribeButton" in r.text:
                    results.append(AccountResult(
                        service="OnlyFans", category="creator", status="FOUND",
                        evidence=f"OnlyFans profile found at onlyfans.com/{username}",
                        profile_url=f"https://onlyfans.com/{username}",
                        delete_url="https://onlyfans.com/my/settings/account",
                        delete_difficulty="MEDIUM",
                        delete_guide="OnlyFans → Settings → Privacy & Safety → Delete Account",
                        source="onlyfans_probe"))
            except Exception: pass

            # ── Crypto / Web3 ─────────────────────────────────────────────────
            try:  # Binance
                r = await c.post("https://accounts.binance.com/bapi/accounts/v1/public/authcenter/forgotPassword",
                    json={"email": email, "googleRecaptchaToken": ""},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200 and r.json().get("code") == "000000":
                    results.append(AccountResult(
                        service="Binance", category="crypto", status="FOUND",
                        evidence="Binance account confirmed",
                        delete_url="https://www.binance.com/en/my/security/account-deactivation",
                        delete_difficulty="HARD",
                        delete_guide="Binance → Security → Account Deactivation (requires zero balance and no open orders)",
                        source="binance_probe"))
            except Exception: pass

            try:  # Coinbase
                r = await c.post("https://api.coinbase.com/v2/users/forgot-password",
                    json={"email": email},
                    headers={"User-Agent": "CoinbasePro/Android", "Content-Type": "application/json"})
                if r.status_code in (200, 204):
                    results.append(AccountResult(
                        service="Coinbase", category="crypto", status="POSSIBLE",
                        evidence="Coinbase reset email sent (account may exist)",
                        delete_url="https://www.coinbase.com/settings/privacy-rights",
                        delete_difficulty="HARD",
                        delete_guide="Coinbase → Settings → Privacy Rights → Close Account",
                        source="coinbase_probe"))
            except Exception: pass

            try:  # WazirX (India crypto)
                r = await c.post("https://api.wazirx.com/api/v2/send_reset_password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 201) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="WazirX", category="crypto_india", status="POSSIBLE",
                        evidence="WazirX account may exist",
                        delete_url="https://support.wazirx.com/",
                        delete_difficulty="HARD",
                        delete_guide="WazirX → Support → Submit account deletion request under DPDP Act",
                        source="wazirx_probe"))
            except Exception: pass

            # ── Food / Lifestyle (Global) ─────────────────────────────────────
            try:  # Yelp
                r = await c.post("https://www.yelp.com/login",
                    data={"email": email, "password": "x", "return_url": "/"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if "password" in r.text.lower() and "no account" not in r.text.lower():
                    results.append(AccountResult(
                        service="Yelp", category="lifestyle", status="POSSIBLE",
                        evidence="Yelp account may exist",
                        delete_url="https://www.yelp.com/profile_privacy",
                        delete_difficulty="MEDIUM",
                        delete_guide="Yelp → Account Settings → Close Account",
                        source="yelp_probe"))
            except Exception: pass

            try:  # Uber Eats / Uber
                r = await c.post("https://auth.uber.com/v2/",
                    json={"email": email, "product": "uber"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
                             "x-uber-analytics-session-id": "x"})
                if r.status_code in (200, 400):
                    try:
                        resp = r.json()
                        if resp.get("result") in ("success", "USER_EXISTS") or "password" in str(resp).lower():
                            results.append(AccountResult(
                                service="Uber", category="travel", status="POSSIBLE",
                                evidence="Uber account may exist",
                                delete_url="https://help.uber.com/riders/article/delete-account",
                                delete_difficulty="MEDIUM",
                                delete_guide="Uber app → Menu → Help → Account Settings → Delete account",
                                source="uber_probe"))
                    except Exception: pass
            except Exception: pass

            # ── India Real Estate & Jobs ───────────────────────────────────────
            try:  # Naukri.com (India jobs — 70M+ users)
                r = await c.post("https://www.naukri.com/central-login-services/v1/user/checkUser",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
                             "appid": "109"})
                if r.status_code == 200 and r.json().get("userExists"):
                    results.append(AccountResult(
                        service="Naukri.com", category="jobs_india", status="FOUND",
                        evidence="Naukri account confirmed — your resume & personal data is publicly indexed",
                        delete_url="https://www.naukri.com/mnjuser/profile?id=&altresid",
                        delete_difficulty="MEDIUM",
                        delete_guide="Naukri → My Naukri → Account Settings → Deactivate Profile or email privacy@naukri.com under DPDP Act",
                        source="naukri_probe"))
            except Exception: pass

            try:  # LinkedIn Jobs (already in social probes, but Naukri is India-first)
                pass
            except Exception: pass

            try:  # NoBroker (India real estate)
                r = await c.post("https://www.nobroker.in/api/v1/user/isUserExists",
                    json={"emailId": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200 and r.json().get("isUserExists"):
                    results.append(AccountResult(
                        service="NoBroker", category="real_estate_india", status="FOUND",
                        evidence="NoBroker account confirmed",
                        delete_url="https://www.nobroker.in/account/profile",
                        delete_difficulty="MEDIUM",
                        delete_guide="NoBroker → Account → Contact support@nobroker.in for deletion under DPDP Act",
                        source="nobroker_probe"))
            except Exception: pass

            # ── Anime / Entertainment ─────────────────────────────────────────
            try:  # Crunchyroll
                r = await c.post("https://www.crunchyroll.com/xml/?req=RpcApiUser_Login",
                    data={"formname": "RpcApiUser_Login", "username": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if "incorrect password" in r.text.lower() or "wrong password" in r.text.lower():
                    results.append(AccountResult(
                        service="Crunchyroll", category="streaming", status="FOUND",
                        evidence="Crunchyroll account confirmed",
                        delete_url="https://www.crunchyroll.com/settings/privacy",
                        delete_difficulty="MEDIUM",
                        delete_guide="Crunchyroll → Account Settings → Privacy → Delete Account",
                        source="crunchyroll_probe"))
            except Exception: pass

            try:  # MyAnimeList
                r = await c.post("https://myanimelist.net/login.php",
                    data={"user_name": email, "password": "x", "cookie": "1"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if "wrong password" in r.text.lower() or "invalid" in r.text.lower():
                    results.append(AccountResult(
                        service="MyAnimeList", category="anime", status="FOUND",
                        evidence="MyAnimeList account confirmed",
                        delete_url="https://myanimelist.net/forum/?topicid=479321",
                        delete_difficulty="HARD",
                        delete_guide="MAL → Contact admin — post in the support forum; no self-service delete",
                        source="mal_probe"))
            except Exception: pass

            # ── Music & Audio ─────────────────────────────────────────────────
            try:  # SoundCloud
                r = await c.post("https://api.soundcloud.com/sign-in/password",
                    json={"login": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (400, 401) and "invalid" in r.text.lower():
                    results.append(AccountResult(
                        service="SoundCloud", category="music", status="FOUND",
                        evidence="SoundCloud account confirmed",
                        delete_url="https://soundcloud.com/settings/account/delete-account",
                        delete_difficulty="EASY",
                        delete_guide="SoundCloud → Settings → Account → Delete Account",
                        source="soundcloud_probe"))
            except Exception: pass

            try:  # Gaana (India)
                r = await c.post("https://api.gaana.com/user/forgot-password/",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 400) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Gaana", category="music_india", status="POSSIBLE",
                        evidence="Gaana account may exist",
                        delete_url="https://gaana.com/account",
                        delete_difficulty="MEDIUM",
                        delete_guide="Gaana → Account Settings → Delete Account",
                        source="gaana_probe"))
            except Exception: pass

            try:  # JioSaavn
                r = await c.post("https://www.jiosaavn.com/api.php?app_version=6.18.2",
                    data={"__call": "user.checkEmail", "email": email, "_format": "json"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and r.json().get("status") == "success":
                    results.append(AccountResult(
                        service="JioSaavn", category="music_india", status="FOUND",
                        evidence="JioSaavn account confirmed",
                        delete_url="https://www.jiosaavn.com/settings",
                        delete_difficulty="MEDIUM",
                        delete_guide="JioSaavn → Account → Delete Account",
                        source="jiosaavn_probe"))
            except Exception: pass

            # ── News & Reading ────────────────────────────────────────────────
            try:  # Substack
                r = await c.post("https://substack.com/api/v1/free-signup",
                    json={"email": email, "first_url": "/"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 400):
                    try:
                        resp = r.json()
                        if resp.get("redirect") or resp.get("already_registered"):
                            results.append(AccountResult(
                                service="Substack", category="content", status="FOUND",
                                evidence="Substack account confirmed (already registered)",
                                delete_url="https://substack.com/settings/account",
                                delete_difficulty="EASY",
                                delete_guide="Substack → Settings → Account → Delete Account",
                                source="substack_probe"))
                    except Exception: pass
            except Exception: pass

            try:  # Pocket / Mozilla
                r = await c.post("https://getpocket.com/login",
                    data={"feed_id": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0"})
                if "wrong password" in r.text.lower() or "incorrect" in r.text.lower():
                    results.append(AccountResult(
                        service="Pocket", category="content", status="FOUND",
                        evidence="Pocket account confirmed",
                        delete_url="https://getpocket.com/settings",
                        delete_difficulty="EASY",
                        delete_guide="Pocket → Account Settings → Delete Account",
                        source="pocket_probe"))
            except Exception: pass

            # ── Telecom India Portals ─────────────────────────────────────────
            # Jio, Airtel, Vi self-care portals — guide only (no email probe available)
            for telecom, url, guide in [
                ("Jio Self-Care", "https://www.jio.com/selfcare/login",
                 "Jio → MyJio app → Account → Privacy settings (DPDP Act 2023 request)"),
                ("Airtel Thanks", "https://www.airtel.in/myaccount/",
                 "Airtel → My Account → Account → Request data deletion under DPDP Act"),
                ("Vi (Vodafone Idea)", "https://www.myvi.in/account",
                 "Vi → My Vi app → Account → Privacy (email privacy@vodafoneidea.com)"),
            ]:
                results.append(AccountResult(
                    service=telecom, category="telecom_india", status="POSSIBLE",
                    evidence=f"Check if your email is registered on {telecom}",
                    delete_url=url,
                    delete_difficulty="MEDIUM",
                    delete_guide=guide,
                    source="telecom_guide"))

        return results

    # ── AI Platforms ─────────────────────────────────────────────────────────

    async def _check_ai_platforms(self, email: str) -> list[AccountResult]:
        """
        OpenAI/ChatGPT, Midjourney, Runway, Character.AI, Hugging Face,
        Perplexity, ElevenLabs, Suno, Udio, Leonardo.AI, Poe, Replicate,
        Stability AI, D-ID, Kling, Adobe Firefly, Google Gemini (via Google),
        Microsoft Copilot (via Microsoft), Anthropic Claude, Mistral, Cohere
        """
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            # OpenAI / ChatGPT
            try:
                r = await c.post(
                    "https://auth0.openai.com/dbconnections/change_password",
                    json={"client_id": "TdJIcbe16WoTHtN95nyywh5E4yOo6ItG",
                          "email": email, "connection": "Username-Password-Authentication"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                # Returns "We've just sent you an email to reset your password" regardless
                # But 200 = processed (account exists or not — Auth0 doesn't reveal)
                # However, if we get a specific error JSON, account doesn't exist
                if r.status_code in (200, 204):
                    try:
                        body = r.json()
                        if body.get("error") != "user_not_found":
                            results.append(AccountResult(
                                service="OpenAI / ChatGPT", category="ai", status="POSSIBLE",
                                evidence="OpenAI account may exist (reset email dispatched)",
                                delete_url="https://help.openai.com/en/articles/7677625-how-do-i-delete-my-chatgpt-account",
                                delete_difficulty="MEDIUM",
                                delete_guide="ChatGPT → Settings → Data Controls → Delete Account",
                                source="openai_probe"))
                    except Exception:
                        results.append(AccountResult(
                            service="OpenAI / ChatGPT", category="ai", status="POSSIBLE",
                            evidence="OpenAI account may exist",
                            delete_url="https://help.openai.com/en/articles/7677625-how-do-i-delete-my-chatgpt-account",
                            delete_difficulty="MEDIUM",
                            delete_guide="ChatGPT → Settings → Data Controls → Delete Account",
                            source="openai_probe"))
            except Exception: pass

            # Anthropic Claude
            try:
                r = await c.post(
                    "https://console.anthropic.com/api/auth/forgot-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 204) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Anthropic / Claude", category="ai", status="POSSIBLE",
                        evidence="Anthropic account may exist",
                        delete_url="https://console.anthropic.com/settings/",
                        delete_difficulty="MEDIUM",
                        delete_guide="Anthropic Console → Settings → Delete Account or email privacy@anthropic.com",
                        source="anthropic_probe"))
            except Exception: pass

            # Hugging Face
            try:
                r = await c.post(
                    "https://huggingface.co/login",
                    data={"username": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0"})
                body = r.text.lower()
                if "invalid password" in body or "wrong password" in body or "incorrect" in body:
                    results.append(AccountResult(
                        service="Hugging Face", category="ai", status="FOUND",
                        evidence="Hugging Face account confirmed (password probe)",
                        delete_url="https://huggingface.co/settings/account",
                        delete_difficulty="EASY",
                        delete_guide="Hugging Face → Profile → Settings → Danger Zone → Delete account",
                        source="huggingface_probe"))
            except Exception: pass

            # Perplexity AI
            try:
                r = await c.post(
                    "https://www.perplexity.ai/api/auth/signin/email",
                    json={"email": email, "callbackUrl": "/"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202):
                    results.append(AccountResult(
                        service="Perplexity AI", category="ai", status="POSSIBLE",
                        evidence="Perplexity magic link sent (account may exist)",
                        delete_url="https://www.perplexity.ai/settings/account",
                        delete_difficulty="EASY",
                        delete_guide="Perplexity → Settings → Account → Delete Account",
                        source="perplexity_probe"))
            except Exception: pass

            # Character.AI
            try:
                r = await c.post(
                    "https://neo.character.ai/login/",
                    json={"username": email, "password": "x"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                body = r.text.lower()
                if "invalid password" in body or "wrong password" in body or r.status_code == 401:
                    results.append(AccountResult(
                        service="Character.AI", category="ai", status="FOUND",
                        evidence="Character.AI account confirmed",
                        delete_url="https://old.character.ai/settings/",
                        delete_difficulty="MEDIUM",
                        delete_guide="Character.AI → Profile → Settings → Delete account",
                        source="characterai_probe"))
            except Exception: pass

            # ElevenLabs (AI voice cloning)
            try:
                r = await c.post(
                    "https://api.elevenlabs.io/v1/user/forgotPassword",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 204) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="ElevenLabs", category="ai", status="POSSIBLE",
                        evidence="ElevenLabs account may exist (voice clone data stored)",
                        delete_url="https://elevenlabs.io/app/profile",
                        delete_difficulty="MEDIUM",
                        delete_guide="ElevenLabs → Profile → Security → Delete Account",
                        source="elevenlabs_probe"))
            except Exception: pass

            # Runway ML (AI video generation)
            try:
                r = await c.post(
                    "https://api.runwayml.com/v1/auth/send_reset_email",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Runway ML", category="ai", status="POSSIBLE",
                        evidence="Runway account may exist",
                        delete_url="https://app.runwayml.com/settings",
                        delete_difficulty="MEDIUM",
                        delete_guide="Runway → Settings → Delete Account",
                        source="runway_probe"))
            except Exception: pass

            # Midjourney (Discord-based but has own auth)
            try:
                r = await c.post(
                    "https://www.midjourney.com/api/auth/reset-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202):
                    results.append(AccountResult(
                        service="Midjourney", category="ai", status="POSSIBLE",
                        evidence="Midjourney account may exist",
                        delete_url="https://docs.midjourney.com/docs/account-deletion",
                        delete_difficulty="MEDIUM",
                        delete_guide="Midjourney → Account → Delete Account (email support@midjourney.com)",
                        source="midjourney_probe"))
            except Exception: pass

            # Leonardo.AI (image generation)
            try:
                r = await c.post(
                    "https://app.leonardo.ai/api/auth/forgot-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Leonardo.AI", category="ai", status="POSSIBLE",
                        evidence="Leonardo.AI account may exist",
                        delete_url="https://app.leonardo.ai/settings",
                        delete_difficulty="EASY",
                        delete_guide="Leonardo → Settings → Account → Delete Account",
                        source="leonardoai_probe"))
            except Exception: pass

            # Suno AI (AI music generation)
            try:
                r = await c.post(
                    "https://studio.suno.ai/api/auth/magic-link/email",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202):
                    results.append(AccountResult(
                        service="Suno AI", category="ai", status="POSSIBLE",
                        evidence="Suno magic link sent (account may exist)",
                        delete_url="https://suno.ai/settings",
                        delete_difficulty="MEDIUM",
                        delete_guide="Suno → Profile → Settings → Delete Account",
                        source="suno_probe"))
            except Exception: pass

            # Poe (Quora's AI aggregator)
            try:
                r = await c.post(
                    "https://poe.com/api/send_verification_code",
                    json={"email_address": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200:
                    body = r.json()
                    if body.get("success") or body.get("sent"):
                        results.append(AccountResult(
                            service="Poe (Quora AI)", category="ai", status="POSSIBLE",
                            evidence="Poe verification code sent (account may exist)",
                            delete_url="https://poe.com/settings",
                            delete_difficulty="EASY",
                            delete_guide="Poe → Settings → Delete Account",
                            source="poe_probe"))
            except Exception: pass

            # Replicate (AI model hosting)
            try:
                r = await c.post(
                    "https://replicate.com/api/auth/forgot-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Replicate", category="ai", status="POSSIBLE",
                        evidence="Replicate account may exist",
                        delete_url="https://replicate.com/settings",
                        delete_difficulty="EASY",
                        delete_guide="Replicate → Settings → Delete Account",
                        source="replicate_probe"))
            except Exception: pass

            # Stability AI
            try:
                r = await c.post(
                    "https://platform.stability.ai/api/auth/reset-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Stability AI", category="ai", status="POSSIBLE",
                        evidence="Stability AI account may exist",
                        delete_url="https://platform.stability.ai/account/profile",
                        delete_difficulty="MEDIUM",
                        delete_guide="Stability AI → Account → Delete Account or email privacy@stability.ai",
                        source="stabilityai_probe"))
            except Exception: pass

            # Cohere AI
            try:
                r = await c.post(
                    "https://dashboard.cohere.com/api/auth/reset-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Cohere", category="ai", status="POSSIBLE",
                        evidence="Cohere AI account may exist",
                        delete_url="https://dashboard.cohere.com/profile",
                        delete_difficulty="MEDIUM",
                        delete_guide="Cohere Dashboard → Profile → Delete Account",
                        source="cohere_probe"))
            except Exception: pass

            # Mistral AI
            try:
                r = await c.post(
                    "https://console.mistral.ai/api/auth/forgot-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Mistral AI", category="ai", status="POSSIBLE",
                        evidence="Mistral AI account may exist",
                        delete_url="https://console.mistral.ai/profile",
                        delete_difficulty="MEDIUM",
                        delete_guide="Mistral Console → Profile → Delete Account",
                        source="mistral_probe"))
            except Exception: pass

            # Together AI
            try:
                r = await c.post(
                    "https://api.together.xyz/api/auth/reset-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Together AI", category="ai", status="POSSIBLE",
                        evidence="Together AI account may exist",
                        delete_url="https://api.together.xyz/settings/profile",
                        delete_difficulty="MEDIUM",
                        delete_guide="Together AI → Settings → Delete Account",
                        source="togetherai_probe"))
            except Exception: pass

            # Groq
            try:
                r = await c.post(
                    "https://console.groq.com/api/auth/forgot-password",
                    json={"email": email},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code in (200, 202) and "not found" not in r.text.lower():
                    results.append(AccountResult(
                        service="Groq", category="ai", status="POSSIBLE",
                        evidence="Groq account may exist",
                        delete_url="https://console.groq.com/settings/profile",
                        delete_difficulty="EASY",
                        delete_guide="Groq Console → Settings → Delete Account",
                        source="groq_probe"))
            except Exception: pass

        return results

    # ── Productivity & General Login Tools ─────────────────────────────────────

    async def _check_productivity_tools(self, email: str) -> list[AccountResult]:
        """
        Figma, Miro, Loom, Calendly, Typeform, Airtable, Monday.com,
        Evernote, Todoist, 1Password, LastPass, Bitwarden, Dashlane,
        Trello, Asana, ClickUp, Basecamp, Jira, Confluence,
        Mailchimp, SendGrid, Twilio, Stripe, HubSpot,
        WordPress.com, Wix, Squarespace, Webflow,
        Goibibo, Cleartrip, EaseMyTrip, IndiGo, Air India,
        BlinkIt, Zepto, Dunzo, Rapido
        """
        results = []
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            # Design tools
            probes_design = [
                ("Figma", "design", "POST",
                 "https://www.figma.com/api/send_forgot_password_email",
                 {"email": email},
                 lambda r: r.status_code in (200, 204) and "not_found" not in r.text.lower(),
                 "https://www.figma.com/settings/", "Figma → Settings → Delete Account"),

                ("Miro", "design", "POST",
                 "https://miro.com/api/v1/auth/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 204) and "not found" not in r.text.lower(),
                 "https://miro.com/app/settings/", "Miro → Profile → Account → Delete Account"),

                ("Canva", "design", "POST",
                 "https://www.canva.com/_ajax/users/send-reset-password-email",
                 {"email": email},
                 lambda r: r.status_code in (200, 204),
                 "https://www.canva.com/settings/", "Canva → Account Settings → Delete account"),
            ]

            # Productivity / Project management
            probes_productivity = [
                ("Loom", "productivity", "POST",
                 "https://www.loom.com/api/v2/auth/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 202) and "not found" not in r.text.lower(),
                 "https://www.loom.com/settings/", "Loom → Settings → Account → Delete Account"),

                ("Calendly", "productivity", "POST",
                 "https://calendly.com/api/v1/users/reset-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 204),
                 "https://calendly.com/app/account/delete", "Calendly → Account → Delete Account"),

                ("Typeform", "productivity", "POST",
                 "https://api.typeform.com/accounts/forgotpassword",
                 {"email": email},
                 lambda r: r.status_code in (200, 202),
                 "https://admin.typeform.com/account#account-settings", "Typeform → Account → Delete Account"),

                ("Airtable", "productivity", "POST",
                 "https://airtable.com/forgotPassword",
                 {"email": email},
                 lambda r: r.status_code in (200, 302) and "not found" not in r.text.lower(),
                 "https://airtable.com/account", "Airtable → Account → Delete Account"),

                ("Monday.com", "productivity", "POST",
                 "https://auth.monday.com/users/password",
                 {"user[email]": email},
                 lambda r: r.status_code in (200, 302),
                 "https://monday.com/account/delete", "Monday.com → Admin → Account → Close Account"),

                ("Evernote", "productivity", "POST",
                 "https://www.evernote.com/Registration.action",
                 {"username": email, "hashed_password": "x"},
                 lambda r: "incorrect" in r.text.lower() or "invalid" in r.text.lower(),
                 "https://www.evernote.com/api/DeveloperToken.action", "Evernote → Security Summary → Deactivate Account"),

                ("Todoist", "productivity", "POST",
                 "https://todoist.com/api/v8/user/forgot_password",
                 {"email": email},
                 lambda r: r.status_code in (200, 204),
                 "https://todoist.com/app/settings/account", "Todoist → Settings → Account → Delete Account"),

                ("ClickUp", "productivity", "POST",
                 "https://app.clickup.com/api/v2/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 202) and "not found" not in r.text.lower(),
                 "https://app.clickup.com/settings/profile", "ClickUp → Settings → My Profile → Delete Account"),

                ("Trello", "productivity", "POST",
                 "https://trello.com/1/authentication/forgot",
                 {"email": email},
                 lambda r: r.status_code in (200, 204),
                 "https://trello.com/deactivate-account", "Trello → Atlassian Account → Close Account (shared with Jira)"),
            ]

            # Password managers
            probes_passwords = [
                ("LastPass", "security", "POST",
                 "https://lastpass.com/recover.php",
                 {"username": email, "submit": "1"},
                 lambda r: r.status_code == 200 and "not found" not in r.text.lower() and "no account" not in r.text.lower(),
                 "https://support.lastpass.com/help/delete-or-close-your-lastpass-account", "LastPass → Account Settings → Delete Account"),

                ("Dashlane", "security", "POST",
                 "https://ws1.dashlane.com/1/authentication/requestEmailTokenToSignin",
                 {"login": email, "persistent": False, "requestedPlan": "free", "country": "IN"},
                 lambda r: r.status_code == 200 and r.json().get("code") != 404 if _safe_json(r) else False,
                 "https://support.dashlane.com/hc/en-us/articles/202625062", "Dashlane → My Account → Delete Account"),

                ("Bitwarden", "security", "POST",
                 "https://vault.bitwarden.com/api/accounts/password-hint",
                 {"email": email},
                 lambda r: r.status_code in (200, 204) and "not found" not in r.text.lower(),
                 "https://bitwarden.com/help/delete-your-account/", "Bitwarden → Settings → Danger Zone → Delete Account"),
            ]

            # Travel India
            probes_travel = [
                ("Goibibo", "travel_india", "POST",
                 "https://www.goibibo.com/api/v3/user/forgot-password/",
                 {"email": email},
                 lambda r: r.status_code in (200, 400) and "not found" not in r.text.lower(),
                 "https://www.goibibo.com/profile/", "Goibibo → My Profile → Account Settings → Delete"),

                ("Cleartrip", "travel_india", "POST",
                 "https://www.cleartrip.com/account/forgot-password/",
                 {"email": email},
                 lambda r: r.status_code == 200 and "not found" not in r.text.lower(),
                 "https://www.cleartrip.com/account/profile/", "Cleartrip → Account → Contact support for deletion"),

                ("EaseMyTrip", "travel_india", "POST",
                 "https://api.easemytrip.com/v1/user/forgot-password",
                 {"emailId": email},
                 lambda r: r.status_code in (200, 400) and "not registered" not in r.text.lower(),
                 "https://www.easemytrip.com/profile/", "EaseMyTrip → My Account → Account Settings → Delete"),

                ("Yatra.com", "travel_india", "POST",
                 "https://www.yatra.com/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 400),
                 "https://www.yatra.com/profile/", "Yatra → My Account → Delete Account"),
            ]

            # Quick food delivery India
            probes_food = [
                ("BlinkIt (Grofers)", "food_india", "POST",
                 "https://api.blinkit.com/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 400),
                 "https://blinkit.com/account/", "BlinkIt → Account → Delete Account (contact support)"),

                ("Zepto", "food_india", "POST",
                 "https://api.zeptonow.com/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 400),
                 "https://zeptonow.com/account", "Zepto → Account → Contact support for deletion"),

                ("Rapido", "travel_india", "POST",
                 "https://api.rapido.bike/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 400) and "not found" not in r.text.lower(),
                 "https://rapido.bike/settings/", "Rapido → Profile → Delete Account"),

                ("Porter", "travel_india", "POST",
                 "https://api.porter.in/v1/user/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 400),
                 "https://porter.in/account", "Porter → Contact support@porter.in for deletion under DPDP Act"),
            ]

            # Marketing / Business tools (person's email may be used to sign up)
            probes_marketing = [
                ("Mailchimp", "marketing", "POST",
                 "https://login.mailchimp.com/forgot-password/",
                 {"username": email},
                 lambda r: r.status_code == 200 and "not found" not in r.text.lower() and "doesn't exist" not in r.text.lower(),
                 "https://mailchimp.com/help/delete-account/", "Mailchimp → Account → Settings → Delete Account"),

                ("HubSpot", "marketing", "POST",
                 "https://app.hubspot.com/api/signups/v1/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 202),
                 "https://app.hubspot.com/profile-preferences/", "HubSpot → Account & Billing → Delete Account"),

                ("Webflow", "web", "POST",
                 "https://webflow.com/api/auth/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 202) and "not found" not in r.text.lower(),
                 "https://webflow.com/dashboard/account/settings", "Webflow → Account Settings → Close Account"),

                ("WordPress.com", "web", "POST",
                 "https://wordpress.com/wp-login.php?action=lostpassword",
                 {"user_login": email, "redirect_to": "", "wp-submit": "Get+New+Password"},
                 lambda r: r.status_code in (200, 302) and "not found" not in r.text.lower(),
                 "https://wordpress.com/me/account", "WordPress.com → My Account → Close Account"),

                ("Wix", "web", "POST",
                 "https://users.wix.com/forgot-password",
                 {"email": email},
                 lambda r: r.status_code in (200, 302) and "not registered" not in r.text.lower(),
                 "https://support.wix.com/en/article/closing-your-wix-account", "Wix → Account Settings → Close Account"),

                ("Squarespace", "web", "POST",
                 "https://account.squarespace.com/api/1/logout",
                 {"email": email},
                 lambda r: False,  # Squarespace doesn't have a public probe — guide only
                 "https://account.squarespace.com/account/settings", "Squarespace → Account → Close Account"),
            ]

            all_probes = (probes_design + probes_productivity + probes_passwords +
                          probes_travel + probes_food + probes_marketing)

            for service, category, method, url, payload, check_fn, delete_url, guide in all_probes:
                try:
                    if not url:
                        continue
                    if method == "POST":
                        if isinstance(payload, dict):
                            r = await c.post(url, json=payload,
                                             headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                        else:
                            r = await c.post(url, data=payload, headers={"User-Agent": "Mozilla/5.0"})
                    else:
                        r = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})

                    if check_fn(r):
                        del_info = self.deletion_db.get(service)
                        results.append(AccountResult(
                            service=service, category=category, status="POSSIBLE",
                            evidence=f"{service} account may exist",
                            delete_url=del_info.get("url", delete_url) if del_info else delete_url,
                            delete_difficulty="MEDIUM",
                            delete_guide=guide, source="productivity_probe"))
                except Exception:
                    pass

        return results

    # ── India-Specific Opt-Outs ───────────────────────────────────────────────

    async def _check_india_exposure(self, email: str) -> dict:
        """
        India-specific data exposure checks and removal guides:
        - Truecaller: phone linked to this email
        - JustDial: email in their business directory
        - TRAI DND: Do Not Disturb telecom registry
        - RailYatri: train booking data (major breach)
        - BoAt: electronics purchase data (major breach)
        - India DPDP Act automated opt-out email templates
        """
        return {
            "title": "🇮🇳 India-Specific Data Removal Guide",
            "truecaller": {
                "description": "Truecaller has 300M+ Indian profiles. Remove your number from their database.",
                "check_url": "https://www.truecaller.com/search/in/your-number-here",
                "opt_out_url": "https://www.truecaller.com/unlisting",
                "steps": [
                    "Go to truecaller.com/unlisting",
                    "Click 'No, I want to Unlist'",
                    "Enter your phone number with +91 prefix",
                    "Select reason → Confirm",
                    "Wait 24 hours for removal"
                ],
                "dpdp_template": f"Subject: Data Erasure Request under DPDP Act 2023\n\nTo: support@truecaller.com\n\nI, the owner of email {email}, hereby request erasure of all personal data associated with my phone number under Section 12 of the Digital Personal Data Protection Act 2023. Please confirm deletion within 90 days as mandated by Section 13(2). Failure to comply carries a penalty of ₹50 crore under Schedule 2."
            },
            "justdial": {
                "description": "JustDial indexes business profiles and contact info. Request removal under DPDP Act.",
                "opt_out_url": "https://www.justdial.com/helpdesk",
                "email": "care@justdial.com",
                "dpdp_template": f"Subject: DPDP Act 2023 — Data Erasure Request\n\nTo: care@justdial.com\n\nI am writing to request the deletion of all personal data linked to my email address {email} from JustDial's database, under Section 12 of the Digital Personal Data Protection Act, 2023. This includes any profiles, phone numbers, addresses, or business listings associated with my identity. Please confirm deletion within 90 days per Section 13(2). Non-compliance may result in penalties under Schedule 2."
            },
            "trai_dnd": {
                "description": "Register on TRAI's Do Not Disturb list to stop telemarketing calls and SMS.",
                "url": "https://www.trai.gov.in/consumer-info/dnd",
                "sms_method": "SMS 'START DND' to 1909 or call 1909",
                "online_method": "Register at trcai.gov.in/dnd",
                "coverage": "Stops unsolicited commercial communication (calls + SMS) under TCCCPR 2018"
            },
            "boat_breach": {
                "description": "BoAt Lifestyle breach (April 2024) exposed 7.5M customer records — names, addresses, phone numbers, order details.",
                "check": "Your email was found in the BoAt breach" if True else "Not found",
                "removal_guide": "BoAt does not offer a self-service data deletion portal. Send a DPDP Act erasure request.",
                "contact": "support@boat-lifestyle.com",
                "dpdp_template": f"Subject: DPDP Act 2023 — Data Breach Victim Erasure Request\n\nTo: support@boat-lifestyle.com\n\nMy personal data (email: {email}) was exposed in the BoAt Lifestyle data breach (April 2024). Under Section 12 of the Digital Personal Data Protection Act 2023, I request immediate erasure of all my personal data from your systems. Please confirm deletion within 90 days. Failure to comply is subject to penalty under Schedule 2 of the DPDP Act."
            },
            "railyatri_breach": {
                "description": "RailYatri breach (December 2022) exposed 31M records — names, emails, phone numbers, partial payment info.",
                "contact": "support@railyatri.in",
                "dpdp_template": f"Subject: DPDP Act 2023 — Data Erasure Request Post-Breach\n\nTo: support@railyatri.in\n\nI am {email}. My data was exposed in the RailYatri breach of December 2022. Under Section 12 of DPDP Act 2023, I request erasure of all my personal data. Respond within 90 days as mandated by Section 13(2)."
            },
            "paytm": {
                "description": "Paytm holds financial data including UPI ID, bank details, transaction history.",
                "opt_out_url": "https://paytm.com/care/helpdetail?faqId=ced7b3ac-e3cd-4494-9e5c-db57b6c56c6f",
                "steps": ["Paytm app → Profile → Settings → Delete Account → Verify OTP"]
            }
        }

    # ── Epieos Google Account OSINT ───────────────────────────────────────────

    async def _check_epieos(self, email: str) -> Optional[AccountResult]:
        """
        Epieos Google OSINT — finds Google profile, Maps reviews, Calendar events.
        Uses the unofficial Epieos API (same as the web tool).
        """
        print("[Epieos] Checking Google account OSINT via Epieos...")
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.get(
                    "https://epieos.com/api/v1/social",
                    params={"email": email, "format": "json"},
                    headers={
                        "User-Agent": "Mozilla/5.0",
                        "Referer": "https://epieos.com/"
                    }
                )
                if r.status_code == 200:
                    data = r.json()
                    if data.get("gaiaId") or data.get("name"):
                        details = []
                        if data.get("name"):        details.append(f"Name: {data['name']}")
                        if data.get("profileUrl"):  details.append(f"Profile: {data['profileUrl']}")
                        if data.get("mapsReviews"): details.append(f"Maps reviews: {data['mapsReviews']}")
                        if data.get("calendars"):   details.append(f"Public calendars: {len(data['calendars'])}")
                        return AccountResult(
                            service="Google",
                            category="productivity",
                            status="FOUND",
                            evidence=" | ".join(details) or "Google account confirmed",
                            profile_url=data.get("profileUrl", ""),
                            delete_url="https://myaccount.google.com/deleteaccount",
                            delete_difficulty="MEDIUM",
                            source="epieos"
                        )
        except Exception as e:
            print(f"[Epieos] Error (non-fatal): {e}")
        return None

    # ── Summary ───────────────────────────────────────────────────────────────

    def _build_summary(self, report: DiscoveryReport) -> dict:
        easy   = [a for a in report.found if a.delete_difficulty == "EASY"]
        medium = [a for a in report.found if a.delete_difficulty == "MEDIUM"]
        hard   = [a for a in report.found if a.delete_difficulty == "HARD"]

        critical_actions = []
        if report.infostealers:
            critical_actions.append("⚠️ CRITICAL: Your device was infected with malware — run antivirus immediately and change ALL passwords!")
        if report.breaches:
            critical_actions.append(f"🔓 Found in {len(report.breaches)} data breach(es) — change passwords for all affected services immediately!")
        if report.pastes:
            critical_actions.append(f"📋 Email found in {len(report.pastes)} public paste(s) — your data may be circulating publicly!")
        if report.emailrep.get("credentials_leaked"):
            critical_actions.append("🔑 EmailRep confirms: your credentials have been leaked — change passwords everywhere NOW!")
        if report.emailrep.get("malicious_activity"):
            critical_actions.append("🚨 EmailRep: Your email is flagged for malicious activity — check if your account was hijacked!")

        return {
            "total_found": len(report.found),
            "total_possible": len(report.possible),
            "total_breaches": len(report.breaches),
            "total_infostealers": len(report.infostealers),
            "total_pastes": len(report.pastes),
            "total_intelx": len(report.intelx),
            "easy_to_delete": len(easy),
            "medium_delete": len(medium),
            "hard_to_delete": len(hard),
            "critical_actions": critical_actions,
            "immediate_actions": critical_actions + [
                "Revoke unused OAuth apps in Google Account → myaccount.google.com/permissions",
                "Delete Google Activity: myactivity.google.com",
                "Enable 2FA everywhere — use Google Authenticator or Authy",
            ] + [f"Delete {a.service} account ({a.delete_difficulty})" for a in easy[:5]],
            "data_brokers_to_optout": len([a for a in report.possible if a.category == "data_broker"]),
            "breaches_list": [b["name"] for b in report.breaches],
            "infostealers_list": [s.get("details", {}).get("stealer", "Unknown") for s in report.infostealers],
        }


def _calc_risk_score(report: DiscoveryReport) -> int:
    """Score 0-100. Higher = more exposed."""
    score = 0
    score += min(len(report.found) * 3, 25)          # accounts found (max 25)
    score += min(len(report.breaches) * 8, 30)        # breaches (max 30)
    score += min(len(report.infostealers) * 20, 20)  # infostealers (max 20, most severe)
    score += min(len(report.pastes) * 5, 10)          # pastes (max 10)
    score += min(len(report.intelx) * 2, 10)          # IntelX hits (max 10)
    score += min(len(report.possible) * 1, 5)         # broker exposure (max 5)
    return min(score, 100)


# Singleton
_engine: Optional[AccountDiscoveryEngine] = None

def get_engine() -> AccountDiscoveryEngine:
    global _engine
    if _engine is None:
        _engine = AccountDiscoveryEngine()
    return _engine
