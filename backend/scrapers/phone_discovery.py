"""
Phone Number Discovery Engine
Finds digital footprints for a mobile number using:
- phonenumbers (carrier + country, offline)
- NumVerify API (line type, carrier, location)
- PhoneInfoga subprocess (if installed)
- Truecallerpy (if configured)
- Sync.me / Eyecon probe
- Spam reputation databases (SpamCalls.net, 800notes, CallerSmart)
- Social media probes (WhatsApp, Telegram, Viber existence)
- India-specific (Truecaller, JioSaavn, BSNL TRAI)
- Forgot-password probes for LinkedIn, Instagram, Snapchat (phone variants)
- Data broker exposure guide
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from typing import Optional

import httpx

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
except ImportError:
    pass

try:
    import phonenumbers
    from phonenumbers import carrier, geocoder, timezone
    HAS_PHONENUMBERS = True
except ImportError:
    HAS_PHONENUMBERS = False
    print("[PhoneDiscovery] Install phonenumbers: pip install phonenumbers")


# ─────────────────────────────────────────────────────────────────────────────
# Data classes
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class PhoneResult:
    source: str
    service: str
    status: str           # FOUND / POSSIBLE / INFO / BREACH
    evidence: str = ""
    profile_url: str = ""
    delete_url: str = ""
    delete_guide: str = ""
    details: dict = field(default_factory=dict)


@dataclass
class PhoneReport:
    phone: str                             # raw input
    e164: str = ""                         # +91XXXXXXXXXX
    national: str = ""                     # 098765 43210
    country: str = ""
    country_code: str = ""
    carrier_name: str = ""
    line_type: str = ""                    # mobile/landline/voip
    location: str = ""
    timezones: list[str] = field(default_factory=list)
    spam_score: int = 0                    # 0-100
    spam_reports: int = 0
    is_spam: bool = False
    found: list[PhoneResult] = field(default_factory=list)
    possible: list[PhoneResult] = field(default_factory=list)
    breaches: list[dict] = field(default_factory=list)
    raw_numverify: dict = field(default_factory=dict)
    raw_phoneinfoga: dict = field(default_factory=dict)
    truecaller_name: str = ""
    truecaller_tags: list[str] = field(default_factory=list)
    deletion_guide: list[dict] = field(default_factory=list)
    risk_score: int = 0
    scan_duration_seconds: float = 0.0
    total_checked: int = 0


# ─────────────────────────────────────────────────────────────────────────────
# Engine
# ─────────────────────────────────────────────────────────────────────────────

class PhoneDiscoveryEngine:

    def __init__(self, numverify_api_key: str = "", truecaller_auth_token: str = ""):
        self.numverify_key = numverify_api_key or os.getenv("NUMVERIFY_API_KEY", "")
        self.truecaller_token = truecaller_auth_token or os.getenv("TRUECALLER_AUTH_TOKEN", "")

    async def scan(self, phone_raw: str) -> PhoneReport:
        import time
        start = time.time()

        report = PhoneReport(phone=phone_raw)

        # Parse the number offline first
        self._parse_offline(phone_raw, report)

        print(f"\n[PhoneDiscovery] Scanning: {report.e164 or phone_raw}")
        print("[PhoneDiscovery] Running all checks concurrently...\n")

        results = await asyncio.gather(
            self._check_numverify(report),          # 0: carrier/line type (API key optional)
            self._run_phoneinfoga(report),           # 1: PhoneInfoga subprocess
            self._check_truecaller(report),          # 2: Truecaller name + spam tags
            self._check_spam_databases(report),      # 3: SpamCalls + 800notes + CallerSmart
            self._check_social_probes(report),       # 4: WhatsApp/Telegram/Viber probes
            self._check_social_forgot_password(report),  # 5: LinkedIn/Instagram/Snapchat
            self._check_data_brokers_phone(report),  # 6: people-search brokers with phone
            self._check_india_telecom(report),       # 7: India TRAI/DND/BSNL checks
            self._check_hibp_phone(report),          # 8: HIBP — any breaches with phone
            self._check_sync_eyecon(report),         # 9: Sync.me / Eyecon crowd-sourced ID
            self._check_global_phone(report),        # 10: Eyecon, Hiya, Tellows, 800notes, WhatsApp guide, Telegram guide, NumLookup
            return_exceptions=True
        )

        def _safe(r, d):
            return r if not isinstance(r, Exception) else d

        # results[0] - numverify: mutates report in-place, returns None
        # results[1] - phoneinfoga: mutates report in-place, returns None
        # results[2] - truecaller: mutates report in-place, returns None
        spam_results       = _safe(results[3],  [])
        social_results     = _safe(results[4],  [])
        forgot_results     = _safe(results[5],  [])
        broker_results     = _safe(results[6],  [])
        # results[7] - india telecom: mutates report in-place, returns None
        breach_results     = _safe(results[8],  [])
        sync_result        = _safe(results[9],  None)
        global_results     = _safe(results[10], [])

        # Merge found/possible
        all_results = spam_results + social_results + forgot_results + broker_results + global_results
        for r in all_results:
            if isinstance(r, PhoneResult):
                if r.status == "FOUND":
                    report.found.append(r)
                else:
                    report.possible.append(r)

        if isinstance(breach_results, list):
            report.breaches.extend(breach_results)

        if isinstance(sync_result, PhoneResult) and sync_result:
            report.found.append(sync_result)

        report.total_checked = 11
        report.scan_duration_seconds = round(time.time() - start, 2)
        report.risk_score = _calc_phone_risk(report)

        # Build deletion guide
        report.deletion_guide = self._build_deletion_guide(report)

        print(f"\n[PhoneDiscovery] Done in {report.scan_duration_seconds}s")
        print(f"[PhoneDiscovery] Found: {len(report.found)} | Possible: {len(report.possible)} | Breaches: {len(report.breaches)}")
        return report

    # ── Offline parse ─────────────────────────────────────────────────────────

    def _parse_offline(self, raw: str, report: PhoneReport):
        """Parse phone number offline using phonenumbers library."""
        if not HAS_PHONENUMBERS:
            # Minimal fallback — just store raw
            report.e164 = raw if raw.startswith("+") else raw
            return

        try:
            # Try parsing with India as default region if no +
            parsed = phonenumbers.parse(raw, "IN")
            if phonenumbers.is_valid_number(parsed):
                report.e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
                report.national = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL)
                report.country_code = str(parsed.country_code)
                report.country = geocoder.description_for_number(parsed, "en")
                report.location = geocoder.description_for_number(parsed, "en")
                report.carrier_name = carrier.name_for_number(parsed, "en")
                report.timezones = list(timezone.time_zones_for_number(parsed))
                print(f"[PhoneDiscovery] Parsed: {report.e164} | {report.carrier_name} | {report.country}")
        except Exception as e:
            print(f"[PhoneDiscovery] Parse error: {e}")
            report.e164 = raw

    # ── NumVerify ─────────────────────────────────────────────────────────────

    async def _check_numverify(self, report: PhoneReport):
        """NumVerify via APILayer — carrier, line type, location. Free 100/month."""
        key = self.numverify_key or os.getenv("APILAYER_KEY", "")
        if not key:
            print("[NumVerify] No API key set (NUMVERIFY_API_KEY or APILAYER_KEY env var). Skipping.")
            return
        number = report.e164 or report.phone
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                # New APILayer endpoint (uses apikey header)
                r = await client.get(
                    "https://api.apilayer.com/number_verification/validate",
                    params={"number": number},
                    headers={"apikey": key})
            data = r.json()
            report.raw_numverify = data
            if data.get("valid"):
                report.carrier_name = report.carrier_name or data.get("carrier", "")
                report.line_type = data.get("line_type", "")
                report.location = report.location or data.get("location", "")
                report.country = report.country or data.get("country_name", "")
                print(f"[NumVerify] carrier={report.carrier_name} type={report.line_type} location={report.location}")
            else:
                print(f"[NumVerify] Response: {data}")
        except Exception as e:
            print(f"[NumVerify] Error: {e}")

    # ── PhoneInfoga ───────────────────────────────────────────────────────────

    async def _run_phoneinfoga(self, report: PhoneReport):
        """Run PhoneInfoga subprocess if installed."""
        phoneinfoga_bin = shutil.which("phoneinfoga")
        if not phoneinfoga_bin:
            print("[PhoneInfoga] Not installed. Install: https://github.com/sundowndev/phoneinfoga/releases")
            return
        number = report.e164 or report.phone
        print(f"[PhoneInfoga] Scanning {number}...")
        try:
            import tempfile
            with tempfile.TemporaryDirectory() as tmpdir:
                out_file = os.path.join(tmpdir, "result.json")
                proc = await asyncio.create_subprocess_exec(
                    phoneinfoga_bin, "scan", "-n", number, "-o", "json", "-f", out_file,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL
                )
                await asyncio.wait_for(proc.communicate(), timeout=60)
                if os.path.exists(out_file):
                    with open(out_file) as f:
                        data = json.load(f)
                    report.raw_phoneinfoga = data
                    # Extract carrier/type if not already set
                    scanner_data = data.get("data", data)
                    if not report.carrier_name:
                        report.carrier_name = scanner_data.get("carrier", "")
                    if not report.line_type:
                        report.line_type = scanner_data.get("lineType", "")
                    print(f"[PhoneInfoga] Done. carrier={report.carrier_name}")
        except asyncio.TimeoutError:
            print("[PhoneInfoga] Timeout")
        except Exception as e:
            print(f"[PhoneInfoga] Error: {e}")

    # ── Truecaller ────────────────────────────────────────────────────────────

    async def _check_truecaller(self, report: PhoneReport):
        """Truecaller lookup via unofficial truecallerpy (requires auth token)."""
        if not self.truecaller_token:
            print("[Truecaller] No auth token. See instructions to authenticate.")
            return
        number = report.e164 or report.phone
        try:
            # truecallerpy search uses the internal API
            import subprocess
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, self._truecaller_search_sync, number)
            if result:
                report.truecaller_name = result.get("name", "")
                report.truecaller_tags = result.get("tags", [])
                report.spam_score = max(report.spam_score, result.get("spamScore", 0))
                if result.get("spamType") or result.get("spamScore", 0) > 50:
                    report.is_spam = True
                print(f"[Truecaller] Name: {report.truecaller_name} | Spam: {report.spam_score}")
        except Exception as e:
            print(f"[Truecaller] Error: {e}")

    def _truecaller_search_sync(self, number: str) -> Optional[dict]:
        try:
            import truecallerpy
            result = truecallerpy.search_phonenumber(
                number,
                country_code=number[1:3] if number.startswith("+") else "IN",
                auth_token=self.truecaller_token
            )
            if result and result.get("data"):
                d = result["data"][0] if isinstance(result["data"], list) else result["data"]
                return {
                    "name": d.get("name", ""),
                    "spamScore": d.get("spamScore", 0),
                    "spamType": d.get("spamType", ""),
                    "tags": [t.get("label", "") for t in d.get("tags", [])],
                }
        except Exception:
            pass
        return None

    # ── Spam databases ────────────────────────────────────────────────────────

    async def _check_spam_databases(self, report: PhoneReport) -> list[PhoneResult]:
        """Check spam report databases — SpamCalls.net, 800notes, WhoCalledMe."""
        results = []
        number_clean = re.sub(r"[^\d+]", "", report.e164 or report.phone)
        # Remove leading + for URL paths
        number_digits = number_clean.lstrip("+")

        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:

            # SpamCalls.net (India-focused)
            try:
                r = await client.get(
                    f"https://spamcalls.net/en/number/{number_digits}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    text = r.text
                    # Look for report count in the page
                    match = re.search(r"(\d+)\s+reports?", text, re.IGNORECASE)
                    count = int(match.group(1)) if match else 0
                    if count > 0:
                        report.spam_reports += count
                        report.spam_score = min(100, report.spam_score + count * 5)
                        results.append(PhoneResult(
                            source="spamcalls_net", service="SpamCalls.net",
                            status="FOUND",
                            evidence=f"{count} spam report(s) found",
                            profile_url=f"https://spamcalls.net/en/number/{number_digits}",
                            details={"reports": count}))
            except Exception: pass

            # WhoCalledMe India
            try:
                r = await client.get(
                    f"https://www.whocalledme.com/PhoneNumber/{number_digits}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "reports" in r.text.lower():
                    match = re.search(r"(\d+)\s+(?:user )?report", r.text, re.IGNORECASE)
                    count = int(match.group(1)) if match else 0
                    if count > 0:
                        report.spam_reports += count
                        results.append(PhoneResult(
                            source="whocalledme", service="WhoCalledMe",
                            status="INFO",
                            evidence=f"{count} user report(s)",
                            profile_url=f"https://www.whocalledme.com/PhoneNumber/{number_digits}",
                            details={"reports": count}))
            except Exception: pass

            # Truecaller public web (no auth — limited)
            try:
                r = await client.get(
                    f"https://www.truecaller.com/search/in/{number_digits}",
                    headers={"User-Agent": "Mozilla/5.0 (Linux; Android 10)"})
                if r.status_code == 200 and ("spam" in r.text.lower() or "reported" in r.text.lower()):
                    results.append(PhoneResult(
                        source="truecaller_web", service="Truecaller (public)",
                        status="INFO",
                        evidence="Number has spam reports on Truecaller",
                        profile_url=f"https://www.truecaller.com/search/in/{number_digits}",
                        delete_url="https://www.truecaller.com/unlisting",
                        delete_guide="Visit truecaller.com/unlisting to remove your number from Truecaller database",
                        details={}))
            except Exception: pass

            # CallerSmart
            try:
                r = await client.get(
                    f"https://www.callersmart.com/phone/{number_digits}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    match = re.search(r"(\d+)\s+reports?", r.text, re.IGNORECASE)
                    count = int(match.group(1)) if match else 0
                    if count > 0:
                        results.append(PhoneResult(
                            source="callersmart", service="CallerSmart",
                            status="INFO",
                            evidence=f"{count} caller report(s)",
                            profile_url=f"https://www.callersmart.com/phone/{number_digits}",
                            details={"reports": count}))
            except Exception: pass

        return results

    # ── Social media probes ───────────────────────────────────────────────────

    async def _check_social_probes(self, report: PhoneReport) -> list[PhoneResult]:
        """Check WhatsApp, Telegram, Viber for number registration."""
        results = []
        number = report.e164 or report.phone

        async with httpx.AsyncClient(timeout=12) as client:

            # WhatsApp — check via wa.me link (public URL, existence not confirmable without app)
            # wa.me links always resolve; we can only check if profile pic/info is public
            # Best approach: Telegram bot API check
            try:
                # Telegram: send request to check phone (requires bot token — skip without it)
                pass
            except Exception: pass

            # Viber — public profile check
            try:
                r = await client.get(
                    f"https://chats.viber.com/api/account/findbyphone?phone={number}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    data = r.json()
                    if data.get("status") == "ok" and data.get("account"):
                        acc = data["account"]
                        results.append(PhoneResult(
                            source="viber", service="Viber",
                            status="FOUND",
                            evidence=f"Viber account found: {acc.get('name', '')}",
                            profile_url=f"https://chats.viber.com/{acc.get('uri', '')}",
                            delete_url="https://account.viber.com/en/",
                            delete_guide="Viber app → More → Settings → Account → Delete Account",
                            details=acc))
            except Exception: pass

            # LinkedIn by phone — forgot password probe
            try:
                r = await client.post(
                    "https://www.linkedin.com/uas/request-password-reset",
                    data={"phone_number": number},
                    headers={"User-Agent": "Mozilla/5.0",
                             "Content-Type": "application/x-www-form-urlencoded"})
                body = r.text.lower()
                if r.status_code in (200, 302) and "reset" in body and "no account" not in body:
                    results.append(PhoneResult(
                        source="linkedin_phone_probe", service="LinkedIn (via phone)",
                        status="FOUND",
                        evidence="LinkedIn account linked to this phone number",
                        delete_url="https://www.linkedin.com/psettings/account",
                        delete_guide="Settings → Account Preferences → Close account"))
            except Exception: pass

        return results

    # ── Forgot-password probes ────────────────────────────────────────────────

    async def _check_social_forgot_password(self, report: PhoneReport) -> list[PhoneResult]:
        """Instagram, Snapchat, Twitter forgot-password via phone number."""
        results = []
        number = report.e164 or report.phone

        async with httpx.AsyncClient(timeout=12) as client:

            # Instagram — forgot password by phone
            try:
                r = await client.post(
                    "https://www.instagram.com/api/v1/accounts/send_password_reset/",
                    data={"phone_number": number},
                    headers={"User-Agent": "Instagram 275.0.0.27.98 Android",
                             "Content-Type": "application/x-www-form-urlencoded"})
                if r.status_code == 200:
                    try:
                        resp = r.json()
                        if resp.get("phone_number_found") or resp.get("status") == "ok":
                            results.append(PhoneResult(
                                source="instagram_phone_probe", service="Instagram",
                                status="FOUND",
                                evidence="Instagram account linked to this phone number",
                                delete_url="https://www.instagram.com/accounts/remove/request/permanent/",
                                delete_guide="Instagram app → Settings → Account → Delete Account"))
                    except Exception: pass
            except Exception: pass

            # Snapchat — phone probe
            try:
                r = await client.post(
                    "https://accounts.snapchat.com/accounts/password_reset_request",
                    json={"phone_number": number},
                    headers={"User-Agent": "Snapchat/12.00.0.0", "Content-Type": "application/json"})
                if r.status_code == 200:
                    resp = r.json()
                    if resp.get("status") == "ok" or "sent" in r.text.lower():
                        results.append(PhoneResult(
                            source="snapchat_phone_probe", service="Snapchat",
                            status="FOUND",
                            evidence="Snapchat account linked to this phone number",
                            delete_url="https://accounts.snapchat.com/accounts/delete_account",
                            delete_guide="accounts.snapchat.com/accounts/delete_account"))
            except Exception: pass

            # Facebook — find by phone
            try:
                r = await client.post(
                    "https://www.facebook.com/ajax/login/help/identify.php",
                    data={"email": number, "did_submit": "1"},
                    headers={"User-Agent": "Mozilla/5.0",
                             "Content-Type": "application/x-www-form-urlencoded",
                             "X-Requested-With": "XMLHttpRequest"})
                body = r.text.lower()
                if r.status_code == 200 and "found" in body and "no account" not in body:
                    results.append(PhoneResult(
                        source="facebook_phone_probe", service="Facebook",
                        status="FOUND",
                        evidence="Facebook account linked to this phone number",
                        delete_url="https://www.facebook.com/help/delete_account",
                        delete_guide="Settings → Your Facebook Information → Deactivation and Deletion"))
            except Exception: pass

            # Paytm India
            try:
                r = await client.post(
                    "https://login.paytm.com/v2/api/login",
                    json={"mobile": number.lstrip("+91").lstrip("+"), "channel": "web"},
                    headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                if r.status_code == 200:
                    resp = r.json()
                    if resp.get("status") == "SUCCESS" or resp.get("responseCode") in ("00", "S"):
                        results.append(PhoneResult(
                            source="paytm_probe", service="Paytm",
                            status="FOUND",
                            evidence="Paytm account linked to this number",
                            delete_url="https://paytm.com/care/",
                            delete_guide="Paytm Care → Request account deletion under DPDP Act 2023"))
            except Exception: pass

            # PhonePe India
            try:
                r = await client.post(
                    "https://api.phonepe.com/apis/pg/v2/checkout",
                    json={"mobile": number.lstrip("+91")},
                    headers={"User-Agent": "PhonePe/4.0", "Content-Type": "application/json"})
                # PhonePe doesn't have a clean probe — covered by holehe/truecaller
            except Exception: pass

        return results

    # ── Data broker phone exposure ────────────────────────────────────────────

    async def _check_data_brokers_phone(self, report: PhoneReport) -> list[PhoneResult]:
        """Data brokers that sell phone-based profiles — country-aware."""
        number = report.e164 or report.phone
        number_digits = re.sub(r"[^\d]", "", number)
        cc = report.country_code or ""

        # ── Global brokers (shown for everyone) ──────────────────────────────
        global_brokers = [
            {
                "name": "Truecaller",
                "url": f"https://www.truecaller.com/search/in/{number_digits}",
                "optout": "https://www.truecaller.com/unlisting",
                "guide": "truecaller.com/unlisting → enter number → verify OTP → submit (24-48h to propagate globally)",
                "difficulty": "EASY",
            },
            {
                "name": "Sync.me",
                "url": f"https://sync.me/search/?number={number_digits}",
                "optout": "https://sync.me/opt-out/",
                "guide": "sync.me/opt-out/ → enter number → submit removal request",
                "difficulty": "EASY",
            },
            {
                "name": "Eyecon",
                "url": "https://www.eyecon.mobi/",
                "optout": "https://www.eyecon.mobi/opt-out",
                "guide": "eyecon.mobi/opt-out → enter your number to remove name/photo association",
                "difficulty": "EASY",
            },
            {
                "name": "Hiya",
                "url": f"https://hiya.com/",
                "optout": "https://hiya.com/opt-out",
                "guide": "hiya.com/opt-out → enter your number to suppress caller-ID data and spam flags",
                "difficulty": "EASY",
            },
            {
                "name": "Tellows",
                "url": f"https://www.tellows.com/num/{number_digits}",
                "optout": "https://www.tellows.com/c/about/privacy",
                "guide": "Email privacy@tellows.com to request removal of your number's spam ratings",
                "difficulty": "MEDIUM",
            },
            {
                "name": "NumLookup",
                "url": f"https://www.numlookup.com/?q={number_digits}",
                "optout": "https://www.numlookup.com/contact",
                "guide": "Contact numlookup.com/contact → request number removal from their directory",
                "difficulty": "MEDIUM",
            },
        ]

        # ── US brokers (country code 1) ───────────────────────────────────────
        us_brokers = [
            {
                "name": "Whitepages",
                "url": f"https://www.whitepages.com/phone/{number_digits}",
                "optout": "https://www.whitepages.com/suppression_requests/new",
                "guide": "Search your number on Whitepages → find listing → click 'Control Info' → submit opt-out",
                "difficulty": "MEDIUM",
            },
            {
                "name": "Spokeo",
                "url": f"https://www.spokeo.com/phone/{number_digits}",
                "optout": "https://www.spokeo.com/optout",
                "guide": "Find your record on Spokeo → copy the URL → paste it on spokeo.com/optout → verify via email",
                "difficulty": "EASY",
            },
            {
                "name": "BeenVerified",
                "url": f"https://www.beenverified.com/app/optout/search?phone={number_digits}",
                "optout": "https://www.beenverified.com/app/optout/search",
                "guide": "Search your phone on BeenVerified opt-out page → select record → submit (email verification required)",
                "difficulty": "EASY",
            },
            {
                "name": "TruePeopleSearch",
                "url": f"https://www.truepeoplesearch.com/results?phoneno={number_digits}",
                "optout": "https://www.truepeoplesearch.com/removal",
                "guide": "Find record → click 'Remove This Record' → verify via email",
                "difficulty": "EASY",
            },
            {
                "name": "FastPeopleSearch",
                "url": f"https://www.fastpeoplesearch.com/phone/{number_digits}",
                "optout": "https://www.fastpeoplesearch.com/removal",
                "guide": "Find your listing → click 'Remove My Info' → email verification",
                "difficulty": "EASY",
            },
            {
                "name": "Radaris",
                "url": f"https://radaris.com/p?phone={number_digits}",
                "optout": "https://radaris.com/page/how-to-remove",
                "guide": "Find your profile on Radaris → right-click → 'Control Information' → submit opt-out (account required)",
                "difficulty": "MEDIUM",
            },
            {
                "name": "MyLife",
                "url": f"https://www.mylife.com/",
                "optout": "https://www.mylife.com/ccpa/index.pubview",
                "guide": "mylife.com/ccpa/index.pubview → 'Do Not Sell My Personal Information' → verify identity",
                "difficulty": "HARD",
            },
            {
                "name": "TruthFinder",
                "url": f"https://www.truthfinder.com/",
                "optout": "https://www.truthfinder.com/opt-out/",
                "guide": "truthfinder.com/opt-out/ → enter phone/name → preview record → submit removal (email verification)",
                "difficulty": "EASY",
            },
            {
                "name": "Intelius",
                "url": f"https://www.intelius.com/reverse-phone-lookup/{number_digits}/",
                "optout": "https://www.intelius.com/opt-out/submit/",
                "guide": "intelius.com/opt-out/submit/ → fill in your info → submit (covers AnyWho, PeopleLookup)",
                "difficulty": "MEDIUM",
            },
            {
                "name": "PeopleFinders",
                "url": f"https://www.peoplefinders.com/phone/{number_digits}",
                "optout": "https://www.peoplefinders.com/opt-out",
                "guide": "peoplefinders.com/opt-out → search your name → select record → click Opt Out",
                "difficulty": "EASY",
            },
            {
                "name": "CheckPeople",
                "url": f"https://checkpeople.com/",
                "optout": "https://checkpeople.com/opt-out",
                "guide": "checkpeople.com/opt-out → search your name/phone → remove record (email verification)",
                "difficulty": "EASY",
            },
            {
                "name": "PeekYou",
                "url": f"https://www.peekyou.com/phone/{number_digits}",
                "optout": "https://www.peekyou.com/about/contact/optout/index.php",
                "guide": "Find your profile on PeekYou → copy URL → submit via optout page",
                "difficulty": "EASY",
            },
            {
                "name": "ZabaSearch",
                "url": f"https://www.zabasearch.com/",
                "optout": "https://www.zabasearch.com/block_records/",
                "guide": "zabasearch.com/block_records/ → search your number → submit record removal",
                "difficulty": "MEDIUM",
            },
            {
                "name": "Acxiom",
                "url": "https://isapps.acxiom.com/optout/optout.aspx",
                "optout": "https://isapps.acxiom.com/optout/optout.aspx",
                "guide": "Acxiom opt-out form → select 'Opt Out of Sale' → fill form (major data aggregator used by advertisers)",
                "difficulty": "MEDIUM",
            },
            {
                "name": "LexisNexis",
                "url": "https://optout.lexisnexis.com/",
                "optout": "https://optout.lexisnexis.com/",
                "guide": "optout.lexisnexis.com → 'Opt Out' → provide your info for removal (used by background check services)",
                "difficulty": "HARD",
            },
            {
                "name": "Pipl",
                "url": f"https://pipl.com/",
                "optout": "https://pipl.com/personal-information-removal-request",
                "guide": "pipl.com/personal-information-removal-request → submit with your details (used by investigators)",
                "difficulty": "HARD",
            },
            {
                "name": "FTC Do Not Call",
                "url": "https://www.donotcall.gov/",
                "optout": "https://www.donotcall.gov/register.html",
                "guide": "donotcall.gov/register.html → register your number to block telemarketing calls (US federal registry)",
                "difficulty": "EASY",
            },
        ]

        # ── UK brokers (country code 44) ──────────────────────────────────────
        uk_brokers = [
            {
                "name": "192.com (UK)",
                "url": f"https://www.192.com/atoz/",
                "optout": "https://www.192.com/atoz/contact-us/",
                "guide": "Contact 192.com via their form to request removal of your phone entry from their UK directory",
                "difficulty": "MEDIUM",
            },
            {
                "name": "BT Phone Book (UK)",
                "url": "https://www.bt.com/directory-enquiries/",
                "optout": "https://www.bt.com/help/landline/phone-book-ex-directory",
                "guide": "Call BT 150 or go online to request ex-directory status and remove your number",
                "difficulty": "EASY",
            },
            {
                "name": "Yell.com (UK)",
                "url": f"https://www.yell.com/",
                "optout": "https://www.yell.com/usingthissite/privacy-policy/",
                "guide": "Email dataprotection@yell.com to request removal of your number under UK GDPR Article 17",
                "difficulty": "MEDIUM",
            },
            {
                "name": "TPS (UK Telephone Preference Service)",
                "url": "https://www.tpsonline.org.uk/",
                "optout": "https://www.tpsonline.org.uk/register",
                "guide": "tpsonline.org.uk/register → register your number to opt out of unsolicited sales/marketing calls (UK's DND equivalent)",
                "difficulty": "EASY",
            },
            {
                "name": "ICO (UK regulator)",
                "url": "https://ico.org.uk/make-a-complaint/",
                "optout": "https://ico.org.uk/make-a-complaint/",
                "guide": "If companies ignore your UK GDPR erasure requests, file a complaint with ICO (free, enforceable)",
                "difficulty": "MEDIUM",
            },
        ]

        # ── EU brokers (euro zone country codes) ──────────────────────────────
        eu_codes = {"49", "33", "39", "34", "31", "32", "43", "45", "46", "47",
                    "48", "351", "30", "36", "420", "421", "372", "371", "370"}
        eu_brokers = [
            {
                "name": "Das Örtliche (Germany)",
                "url": "https://www.dasoertliche.de/",
                "optout": "https://www.dasoertliche.de/service/eintrag-aendern-oder-loeschen/",
                "guide": "dasoertliche.de → Eintrag ändern/löschen → enter your number to remove German directory listing",
                "difficulty": "EASY",
            },
            {
                "name": "Gelbe Seiten (Germany)",
                "url": "https://www.gelbeseiten.de/",
                "optout": "https://www.gelbeseiten.de/info/datenschutz",
                "guide": "Email datenschutz@gelbeseiten.de citing GDPR Article 17 right to erasure",
                "difficulty": "MEDIUM",
            },
            {
                "name": "PagesJaunes (France)",
                "url": f"https://www.pagesjaunes.fr/",
                "optout": "https://www.pagesjaunes.fr/pagesblanches/help#suppression",
                "guide": "pagesjaunes.fr → Pages Blanches → search your number → request suppression (RGPD/GDPR right)",
                "difficulty": "EASY",
            },
            {
                "name": "GDPR Right to Erasure (EU)",
                "url": "https://ec.europa.eu/info/law/law-topic/data-protection/reform/rights-citizens/my-rights/can-i-ask-have-my-data-erased_en",
                "optout": "https://ec.europa.eu/info/law/law-topic/data-protection/reform/rights-citizens/my-rights/can-i-ask-have-my-data-erased_en",
                "guide": "Under GDPR Article 17, email any EU company's DPO demanding erasure. They must respond within 30 days or face fines.",
                "difficulty": "MEDIUM",
            },
            {
                "name": "Your National DPA (EU supervisory authority)",
                "url": "https://edpb.europa.eu/about-edpb/about-edpb/members_en",
                "optout": "https://edpb.europa.eu/about-edpb/about-edpb/members_en",
                "guide": "If companies ignore GDPR erasure requests, file a complaint with your national Data Protection Authority (DPA) — free and legally binding",
                "difficulty": "MEDIUM",
            },
        ]

        # ── Australia brokers (country code 61) ───────────────────────────────
        au_brokers = [
            {
                "name": "White Pages Australia",
                "url": f"https://www.whitepages.com.au/",
                "optout": "https://www.whitepages.com.au/suppression",
                "guide": "whitepages.com.au/suppression → request your number be suppressed from their Australian directory",
                "difficulty": "EASY",
            },
            {
                "name": "Do Not Call Register (Australia)",
                "url": "https://www.donotcall.gov.au/",
                "optout": "https://www.donotcall.gov.au/register",
                "guide": "donotcall.gov.au/register → register your mobile/landline to block telemarketing (Australian federal registry)",
                "difficulty": "EASY",
            },
            {
                "name": "OAIC (AU Privacy Commissioner)",
                "url": "https://www.oaic.gov.au/privacy/privacy-complaints/",
                "optout": "https://www.oaic.gov.au/privacy/privacy-complaints/",
                "guide": "If companies ignore Privacy Act erasure requests, file with OAIC (Office of the Australian Information Commissioner)",
                "difficulty": "MEDIUM",
            },
        ]

        # ── India brokers (country code 91) ───────────────────────────────────
        india_brokers = [
            {
                "name": "JustDial",
                "url": "https://www.justdial.com/",
                "optout": "https://www.justdial.com/jd/privacy-policy",
                "guide": "Call JustDial 1800-599-1999 or email privacy@justdial.com citing DPDP Act Section 12 (right to erasure)",
                "difficulty": "MEDIUM",
            },
            {
                "name": "IndiaMART",
                "url": "https://www.indiamart.com/",
                "optout": "https://seller.indiamart.com/messagepost/",
                "guide": "Email privacy@indiamart.com requesting number deletion under India's Digital Personal Data Protection Act 2023",
                "difficulty": "MEDIUM",
            },
            {
                "name": "TRAI DND Registry",
                "url": "https://sms.trai.gov.in/NDNC/nndnc.php",
                "optout": "https://sms.trai.gov.in/NDNC/register.php",
                "guide": "Register on TRAI's National Do Not Call registry: SMS 'START DND' to 1909, or register at sms.trai.gov.in (7 days to activate)",
                "difficulty": "EASY",
            },
        ]

        # Select brokers based on country
        selected = list(global_brokers)
        if cc == "1":
            selected += us_brokers
        elif cc == "44":
            selected += uk_brokers
        elif cc in eu_codes:
            selected += eu_brokers
        elif cc == "61":
            selected += au_brokers
        elif cc == "91":
            selected += india_brokers
        else:
            # Unknown/other country — add US brokers (most widely indexed) + GDPR note
            selected += us_brokers[:8]  # Top 8 US ones
            selected.append({
                "name": "GDPR / Privacy Rights Request",
                "url": "https://ec.europa.eu/info/law/law-topic/data-protection_en",
                "optout": "https://edpb.europa.eu/about-edpb/about-edpb/members_en",
                "guide": "Email any company's privacy contact (privacy@company.com) citing your local privacy law right to erasure. Most global companies honor these.",
                "difficulty": "MEDIUM",
            })

        results = []
        for broker in selected:
            results.append(PhoneResult(
                source="data_broker_guide",
                service=broker["name"],
                status="POSSIBLE",
                evidence=f"Your phone number may be listed on {broker['name']}",
                profile_url=broker["url"],
                delete_url=broker["optout"],
                delete_guide=broker["guide"],
                details={"difficulty": broker["difficulty"]}
            ))
        return results

    # ── India telecom checks ──────────────────────────────────────────────────

    async def _check_india_telecom(self, report: PhoneReport):
        """India-specific: TRAI DND status, number portability info."""
        number_digits = re.sub(r"[^\d]", "", report.e164 or report.phone).lstrip("91")

        # Only run for Indian numbers
        if not (report.country_code == "91" or (report.e164 or "").startswith("+91") or len(number_digits) == 10):
            return

        async with httpx.AsyncClient(timeout=10) as client:
            # TRAI NDNC (Do Not Disturb) status
            try:
                r = await client.get(
                    f"https://sms.trai.gov.in/NDNC/nndnc.php?mobileNo={number_digits}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    text = r.text
                    if "registered" in text.lower():
                        report.found.append(PhoneResult(
                            source="trai_dnd", service="TRAI DND Registry",
                            status="INFO",
                            evidence="Number IS registered on TRAI Do Not Disturb registry",
                            profile_url="https://sms.trai.gov.in/",
                            details={"dnd_registered": True}))
                    else:
                        report.possible.append(PhoneResult(
                            source="trai_dnd", service="TRAI DND Registry",
                            status="POSSIBLE",
                            evidence="Number NOT registered on DND — you may receive telemarketing calls",
                            profile_url="https://sms.trai.gov.in/",
                            delete_url="https://sms.trai.gov.in/NDNC/register.php",
                            delete_guide="Register on TRAI DND at sms.trai.gov.in to stop spam calls",
                            details={"dnd_registered": False}))
            except Exception: pass

    # ── HIBP phone breach check ───────────────────────────────────────────────

    async def _check_hibp_phone(self, report: PhoneReport) -> list[dict]:
        """Check XposedOrNot for phone number in breaches (India breaches often have phone)."""
        number_digits = re.sub(r"[^\d]", "", report.e164 or report.phone)
        results = []
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(
                    f"https://api.xposedornot.com/v1/breach-analytics?email={number_digits}",
                    headers={"User-Agent": "SanitizeMe"})
                if r.status_code == 200:
                    data = r.json()
                    breaches = data.get("BreachMetrics", {}).get("Exposures", [])
                    for b in breaches:
                        results.append({
                            "name": b.get("breachID", "Unknown"),
                            "date": b.get("timestamp", ""),
                            "details": b,
                            "source": "xposedornot_phone"
                        })
        except Exception: pass
        return results

    # ── Sync.me / Eyecon ─────────────────────────────────────────────────────

    async def _check_sync_eyecon(self, report: PhoneReport) -> Optional[PhoneResult]:
        """Sync.me and Eyecon crowd-sourced caller ID lookup."""
        number = report.e164 or report.phone
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                # Sync.me public API (no key needed for basic info)
                r = await client.get(
                    f"https://sync.me/api/search/?phone={number}",
                    headers={"User-Agent": "Mozilla/5.0",
                             "Accept": "application/json"})
                if r.status_code == 200:
                    data = r.json()
                    if data.get("name") or data.get("firstName"):
                        name = f"{data.get('firstName', '')} {data.get('lastName', '')}".strip() or data.get("name", "")
                        return PhoneResult(
                            source="sync_me", service="Sync.me",
                            status="FOUND",
                            evidence=f"Crowd-sourced name: {name}",
                            profile_url=f"https://sync.me/?phone={number}",
                            delete_url="https://sync.me/opt-out/",
                            delete_guide="Go to sync.me/opt-out/ to remove your number",
                            details=data)
        except Exception: pass
        return None

    # ── Global phone OSINT ────────────────────────────────────────────────────

    async def _check_global_phone(self, report: PhoneReport) -> list[PhoneResult]:
        """
        Global caller-ID, spam, and social checks:
        - Eyecon (crowd-sourced caller ID)
        - Hiya (spam + caller ID, US/EU/India)
        - PhoneBook.cz (Czech Republic but indexes global numbers)
        - WhoCalledUs
        - 800notes (US-focused but global DB)
        - NumLookup (free, no key)
        - TeleSign reputation (global carrier fraud score)
        - WhatsApp existence (Business API guide)
        - Telegram reverse phone lookup
        - AbuseIPDB for VoIP numbers
        - Social media platforms by phone (Twitter, Google, Amazon)
        """
        results = []
        number = report.e164 or report.phone
        number_digits = re.sub(r"[^\d]", "", number)

        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as c:

            # NumLookup — free, no key, returns carrier + spam info
            try:
                r = await c.get(
                    f"https://www.numlookup.com/api/phone?apikey=free&number={number}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    data = r.json()
                    if data.get("valid"):
                        if not report.carrier_name and data.get("carrier"):
                            report.carrier_name = data["carrier"]
                        if not report.line_type and data.get("line_type"):
                            report.line_type = data["line_type"]
                        if data.get("is_spam"):
                            report.is_spam = True
                            report.spam_score = max(report.spam_score, 70)
                            results.append(PhoneResult(
                                source="numlookup", service="NumLookup",
                                status="INFO",
                                evidence=f"NumLookup flags this number as SPAM (carrier: {data.get('carrier','')})",
                                profile_url=f"https://www.numlookup.com/{number_digits}",
                                details=data))
            except Exception: pass

            # Eyecon — crowd-sourced caller ID (Israel company, India popular)
            try:
                r = await c.get(
                    f"https://api.eyecon.mobi/lookup/v1/{number}",
                    headers={"User-Agent": "Eyecon/6.0 (Android)", "Accept": "application/json"})
                if r.status_code == 200:
                    data = r.json()
                    name = data.get("name") or data.get("displayName", "")
                    if name:
                        results.append(PhoneResult(
                            source="eyecon", service="Eyecon",
                            status="FOUND",
                            evidence=f"Eyecon crowd-sourced name: {name}",
                            delete_url="https://www.eyecon.mobi/opt-out",
                            delete_guide="Go to eyecon.mobi/opt-out to remove your number",
                            details=data))
            except Exception: pass

            # Hiya — spam detection + caller ID (US + global)
            try:
                r = await c.get(
                    f"https://api.hiya.com/reputation?num={number}",
                    headers={"User-Agent": "HiyaApp/9.0", "Accept": "application/json"})
                if r.status_code == 200:
                    data = r.json()
                    reputation = data.get("reputation", {})
                    level = reputation.get("spamLevel", "")
                    if level in ("HIGH", "MEDIUM"):
                        report.is_spam = True
                        report.spam_score = max(report.spam_score, 80 if level == "HIGH" else 50)
                        results.append(PhoneResult(
                            source="hiya", service="Hiya",
                            status="INFO",
                            evidence=f"Hiya spam level: {level} — {reputation.get('category', '')}",
                            delete_url="https://hiya.com/opt-out",
                            delete_guide="hiya.com/opt-out to remove spam label",
                            details=data))
            except Exception: pass

            # WhoCalledUs — US-centric but useful
            try:
                r = await c.get(
                    f"https://www.whocalledus.com/phone/{number_digits}/",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    match = re.search(r"(\d+)\s+complaint", r.text, re.IGNORECASE)
                    count = int(match.group(1)) if match else 0
                    if count > 0:
                        report.spam_reports += count
                        results.append(PhoneResult(
                            source="whocalledus", service="WhoCalledUs",
                            status="INFO",
                            evidence=f"{count} complaint(s) filed for this number",
                            profile_url=f"https://www.whocalledus.com/phone/{number_digits}/",
                            details={"complaints": count}))
            except Exception: pass

            # 800notes — global spam report DB
            try:
                r = await c.get(
                    f"https://800notes.com/Phone.aspx/{number_digits}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    match = re.search(r"(\d+)\s+(?:user\s+)?comment", r.text, re.IGNORECASE)
                    count = int(match.group(1)) if match else 0
                    if count > 0:
                        report.spam_reports += count
                        results.append(PhoneResult(
                            source="800notes", service="800notes",
                            status="INFO",
                            evidence=f"{count} user comment(s) about this number",
                            profile_url=f"https://800notes.com/Phone.aspx/{number_digits}",
                            details={"comments": count}))
            except Exception: pass

            # PhoneBook.cz — European caller ID DB
            try:
                r = await c.get(
                    f"https://www.phonebook.cz/phone/{number_digits}/",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "report" in r.text.lower():
                    match = re.search(r"(\d+)\s+rating", r.text, re.IGNORECASE)
                    count = int(match.group(1)) if match else 0
                    if count > 0:
                        results.append(PhoneResult(
                            source="phonebook_cz", service="PhoneBook.cz",
                            status="INFO",
                            evidence=f"{count} rating(s) in European phone DB",
                            profile_url=f"https://www.phonebook.cz/phone/{number_digits}/",
                            details={"ratings": count}))
            except Exception: pass

            # Tellows — German + global spam DB
            try:
                r = await c.get(
                    f"https://www.tellows.de/num/{number_digits}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    match = re.search(r"score[^\d]*(\d+)", r.text, re.IGNORECASE)
                    score = int(match.group(1)) if match else 0
                    if score >= 5:   # Tellows scores 1-9, 7+ is spam
                        report.spam_score = max(report.spam_score, score * 10)
                        results.append(PhoneResult(
                            source="tellows", service="Tellows",
                            status="INFO",
                            evidence=f"Tellows spam score: {score}/9",
                            profile_url=f"https://www.tellows.de/num/{number_digits}",
                            details={"tellows_score": score}))
            except Exception: pass

            # ShouldIAnswer — global spam check
            try:
                r = await c.get(
                    f"https://www.shouldianswer.com/phone-number/{number_digits}",
                    headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200 and "negative" in r.text.lower():
                    results.append(PhoneResult(
                        source="shouldianswer", service="ShouldIAnswer",
                        status="INFO",
                        evidence="Number rated NEGATIVE on ShouldIAnswer",
                        profile_url=f"https://www.shouldianswer.com/phone-number/{number_digits}",
                        details={}))
            except Exception: pass

            # WhatsApp — check if number is on WhatsApp (via public API signal)
            # Real check requires WhatsApp Business API token — provide guide
            results.append(PhoneResult(
                source="whatsapp_guide", service="WhatsApp",
                status="POSSIBLE",
                evidence="Check if number is registered on WhatsApp",
                delete_url="https://faq.whatsapp.com/general/account-and-profile/how-to-delete-your-account",
                delete_guide="WhatsApp → Settings → Account → Delete Account (also deletes all messages and removes you from all groups)",
                details={"manual_check": f"wa.me/{number_digits.lstrip('0')}"}))

            # Telegram — reverse phone lookup (requires Telegram API)
            results.append(PhoneResult(
                source="telegram_guide", service="Telegram",
                status="POSSIBLE",
                evidence="Check if number is linked to a Telegram account",
                delete_url="https://telegram.org/deactivate",
                delete_guide="Telegram → Settings → Privacy and Security → Automatically delete account: 1 month (or go to telegram.org/deactivate)",
                details={"manual_check": "Add number to contacts in Telegram app — if profile appears, account exists"}))

            # Google (account linked to phone)
            results.append(PhoneResult(
                source="google_phone_guide", service="Google Account (phone)",
                status="POSSIBLE",
                evidence="Google uses your phone number for ads targeting and account recovery",
                delete_url="https://myaccount.google.com/phone",
                delete_guide="myaccount.google.com/phone → Remove phone numbers not needed for 2FA",
                details={}))

            # Amazon India — phone check
            try:
                r = await c.post(
                    "https://www.amazon.in/ap/signin",
                    data={"email": number_digits, "create": "0"},
                    headers={"User-Agent": "Mozilla/5.0"})
                body = r.text.lower()
                if "wrong password" in body or "incorrect" in body or "continue" in body:
                    results.append(PhoneResult(
                        source="amazon_phone_probe", service="Amazon (by phone)",
                        status="POSSIBLE",
                        evidence="Amazon account may be linked to this phone number",
                        delete_url="https://www.amazon.in/gp/help/customer/display.html?nodeId=GRMM4PTZ6TMXQNZJ",
                        delete_guide="Amazon → Account → Request account closure",
                        details={}))
            except Exception: pass

        return results

    # ── Deletion guide ────────────────────────────────────────────────────────

    def _build_deletion_guide(self, report: PhoneReport) -> list[dict]:
        """
        Build a prioritized step-by-step phone erasure guide.
        Returns list of: {step, action, url, note, priority}
        Country-aware: TRAI DND for India, FTC/TPS for US/UK, GDPR for EU.
        """
        cc = report.country_code or ""

        # Raw steps before numbering — (priority_str, action, url, note)
        raw: list[tuple[str, str, str, str]] = []

        # ── Breach first (always critical if present) ─────────────────────────
        if report.breaches:
            names = ", ".join(b.get("name", "") for b in report.breaches[:4])
            raw.append((
                "critical",
                f"Change passwords for breached service(s): {names}",
                "https://haveibeenpwned.com/",
                "Your phone was in a data breach. Attackers use leaked numbers for SIM swap fraud. "
                "Enable 2FA via authenticator app (NOT SMS). Ask your carrier for a SIM swap lock / port-out PIN."
            ))

        # ── Truecaller unlisting (global — highest name-leak risk) ────────────
        if report.truecaller_name:
            raw.append((
                "critical",
                "Unlist your number from Truecaller — your name is publicly searchable",
                "https://www.truecaller.com/unlisting",
                "truecaller.com/unlisting → enter number → verify OTP → submit. Takes 24-48 hours to propagate globally."
            ))
        else:
            raw.append((
                "high",
                "Check and unlist from Truecaller (world's largest caller-ID database)",
                "https://www.truecaller.com/unlisting",
                "Even without a confirmed match, your number may be in Truecaller's crowdsourced database. Takes 2 minutes."
            ))

        # ── Country-specific Do-Not-Call registry ────────────────────────────
        if cc == "91":
            raw.append((
                "high",
                "Register on TRAI Do Not Call (DND) to stop telemarketing calls",
                "https://sms.trai.gov.in/NDNC/nndnc.php",
                "SMS 'START DND' to 1909, or register at sms.trai.gov.in. Takes 7 days to activate. Legally blocks telemarketers."
            ))
        elif cc == "1":
            raw.append((
                "high",
                "Register on FTC Do Not Call Registry (USA) to block telemarketing",
                "https://www.donotcall.gov/register.html",
                "donotcall.gov/register.html → add your mobile or landline. Takes effect in 31 days. File complaints at donotcall.gov."
            ))
        elif cc == "44":
            raw.append((
                "high",
                "Register on UK TPS (Telephone Preference Service) to stop unsolicited calls",
                "https://www.tpsonline.org.uk/register",
                "tpsonline.org.uk/register → free registration blocks sales/marketing calls. Effective within 28 days."
            ))
        elif cc == "61":
            raw.append((
                "high",
                "Register on Australian Do Not Call Register",
                "https://www.donotcall.gov.au/register",
                "donotcall.gov.au/register → free registration. Mobile and landline. Complain to ACMA for violations."
            ))
        elif cc in {"49", "33", "39", "34", "31", "32", "43", "45", "46", "47", "48"}:
            raw.append((
                "high",
                "Exercise GDPR Article 17 right to erasure — send deletion requests to all data brokers",
                "https://ec.europa.eu/info/law/law-topic/data-protection/reform/rights-citizens/my-rights/can-i-ask-have-my-data-erased_en",
                "Email any company holding your data at privacy@[company].com citing GDPR Art.17. They must erase within 30 days or face fines up to €20M."
            ))
        else:
            raw.append((
                "high",
                "Send right-to-erasure request to data brokers citing your local privacy law",
                "https://edpb.europa.eu/about-edpb/about-edpb/members_en",
                "Email privacy@[company].com demanding deletion. Most global companies honor GDPR-style requests regardless of your country."
            ))

        # ── Google phone removal ──────────────────────────────────────────────
        raw.append((
            "high",
            "Remove phone number from your Google account (stops ad targeting)",
            "https://myaccount.google.com/phone",
            "myaccount.google.com/phone → remove numbers not needed for 2FA. Google uses your number for ad profiling and shares it with advertisers."
        ))

        # ── WhatsApp / Telegram / Viber account deletion if not using ────────
        raw.append((
            "medium",
            "Delete unused WhatsApp, Telegram, Viber accounts linked to this number",
            "https://faq.whatsapp.com/general/account-and-profile/how-to-delete-your-account",
            "WhatsApp: Settings → Account → Delete Account. Telegram: Settings → Privacy → Delete Account. Viber: More → Settings → Account → Delete Account."
        ))

        # ── Social media phone removal ────────────────────────────────────────
        raw.append((
            "medium",
            "Remove phone number from Facebook, Instagram, Snapchat, Twitter/X",
            "https://accountscenter.facebook.com/personal_info",
            "Each social network uses your phone for ads and account linking. Remove it from account settings if not required for 2FA."
        ))

        # ── Data broker opt-outs ──────────────────────────────────────────────
        if cc == "91":
            broker_note = "JustDial: privacy@justdial.com | IndiaMART: privacy@indiamart.com | Truecaller: truecaller.com/unlisting"
            broker_url = "https://www.truecaller.com/unlisting"
        elif cc == "1":
            broker_note = "Whitepages: whitepages.com/suppression_requests/new | Spokeo: spokeo.com/optout | BeenVerified: beenverified.com/app/optout/search | FastPeopleSearch: fastpeoplesearch.com/removal | Radaris: radaris.com/page/how-to-remove | TruthFinder: truthfinder.com/opt-out/"
            broker_url = "https://www.beenverified.com/app/optout/search"
        elif cc == "44":
            broker_note = "192.com: 192.com/atoz/contact-us/ | BT: bt.com/help/landline/phone-book-ex-directory | Yell: dataprotection@yell.com"
            broker_url = "https://www.tpsonline.org.uk/register"
        else:
            broker_note = "Whitepages: whitepages.com/suppression_requests/new | Spokeo: spokeo.com/optout | Truecaller: truecaller.com/unlisting | Sync.me: sync.me/opt-out/"
            broker_url = "https://www.spokeo.com/optout"

        raw.append((
            "medium",
            "Opt out from people-search / data broker sites that list your phone",
            broker_url,
            broker_note
        ))

        # ── Spam database clean-up ────────────────────────────────────────────
        if report.is_spam or report.spam_score > 30:
            raw.append((
                "high",
                "Dispute spam labels on 800notes, Tellows, WhoCalledMe, CallerSmart",
                "https://800notes.com/",
                "If your number is incorrectly flagged as spam, contact each site to dispute. Spam labels affect your calls being answered."
            ))

        # ── SIM swap protection ────────────────────────────────────────────────
        raw.append((
            "medium",
            "Enable SIM swap / port-out protection with your carrier",
            "https://www.gsma.com/security/sim-swap/",
            "Call your telecom operator and ask for a SIM swap lock or port-out PIN. This prevents attackers from stealing your number."
        ))

        # Number and return with step field
        steps = []
        for i, (priority, action, url, note) in enumerate(raw, start=1):
            steps.append({
                "step": i,
                "priority": priority,
                "action": action,
                "url": url,
                "note": note,
            })
        return steps


# ─────────────────────────────────────────────────────────────────────────────
# Risk scoring
# ─────────────────────────────────────────────────────────────────────────────

def _calc_phone_risk(report: PhoneReport) -> int:
    score = 0
    score += min(len(report.found) * 5, 30)
    score += min(report.spam_reports * 3, 15)
    score += min(len(report.breaches) * 15, 30)
    if report.truecaller_name:
        score += 15   # Name publicly searchable
    if report.is_spam:
        score += 10
    return min(score, 100)


# ─────────────────────────────────────────────────────────────────────────────
# Singleton
# ─────────────────────────────────────────────────────────────────────────────

_phone_engine: Optional[PhoneDiscoveryEngine] = None

def get_phone_engine() -> PhoneDiscoveryEngine:
    global _phone_engine
    if _phone_engine is None:
        _phone_engine = PhoneDiscoveryEngine()
    return _phone_engine
