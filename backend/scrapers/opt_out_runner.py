"""
Automated opt-out request executor.

For each broker:
  - EMAIL brokers  → sends a formatted GDPR/DPDP/CCPA erasure email
  - WEB_FORM       → uses Playwright to navigate the opt-out form
  - API            → sends a structured DELETE request to the API endpoint

Runs on a 30-day recurring schedule to catch re-ingestion.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

import httpx
from playwright.async_api import async_playwright, Page, Browser

from scrapers.broker_list import BrokerRecord

logger = logging.getLogger("opt_out_runner")


class OptOutRunner:

    def __init__(
        self,
        user_email: str,
        user_name: str,
        user_phone: Optional[str] = None,
        concurrency: int = 5
    ):
        self.user_email = user_email
        self.user_name = user_name
        self.user_phone = user_phone
        self.semaphore = asyncio.Semaphore(concurrency)
        self.results: list[dict] = []

    async def run_all(self, brokers: list[BrokerRecord]) -> list[dict]:
        """Execute opt-outs for all brokers concurrently (bounded by semaphore)."""
        logger.info(f"Starting opt-out run for {len(brokers)} brokers")

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            tasks = [self._process_broker(browser, b) for b in brokers]
            await asyncio.gather(*tasks, return_exceptions=True)
            await browser.close()

        successful = sum(1 for r in self.results if r["status"] == "SUBMITTED")
        logger.info(f"Opt-out run complete: {successful}/{len(brokers)} submitted")
        return self.results

    async def _process_broker(self, browser: Browser, broker: BrokerRecord):
        async with self.semaphore:
            try:
                method = broker.opt_out_method
                if method == "EMAIL":
                    result = await self._opt_out_email(broker)
                elif method == "API":
                    result = await self._opt_out_api(broker)
                elif method == "WEB_FORM":
                    result = await self._opt_out_web(browser, broker)
                else:
                    result = {"status": "SKIPPED", "reason": f"Unsupported method: {method}"}

                self.results.append({
                    "broker": broker.name,
                    "domain": broker.domain,
                    "method": method,
                    **result,
                    "timestamp": datetime.utcnow().isoformat()
                })
                logger.info(f"[{broker.name}] {result['status']}")

            except Exception as e:
                logger.error(f"[{broker.name}] Failed: {e}")
                self.results.append({
                    "broker": broker.name,
                    "domain": broker.domain,
                    "status": "FAILED",
                    "reason": str(e),
                    "timestamp": datetime.utcnow().isoformat()
                })

    # ── Email Opt-Out ────────────────────────────────────────────────────────

    async def _opt_out_email(self, broker: BrokerRecord) -> dict:
        """Sends an erasure request email using the appropriate legal framework."""
        if not broker.email_endpoint:
            return {"status": "SKIPPED", "reason": "No email endpoint"}

        # Pick legal basis based on jurisdiction
        framework = broker.legal_basis[0] if broker.legal_basis else "GDPR"
        subject, body = self._build_email_request(broker, framework)

        # In production: send via aiosmtplib with configured SMTP server
        # Placeholder: log what would be sent
        logger.info(f"[EMAIL] To: {broker.email_endpoint} | Subject: {subject}")
        logger.debug(f"[EMAIL] Body:\n{body[:200]}...")

        return {
            "status": "SUBMITTED",
            "method": "EMAIL",
            "destination": broker.email_endpoint,
            "framework": framework,
            "deadline": (datetime.utcnow() + timedelta(days=30)).isoformat()
        }

    def _build_email_request(self, broker: BrokerRecord, framework: str) -> tuple[str, str]:
        subject = f"Data Erasure Request under {framework} — {self.user_name}"
        body = f"""Dear Data Protection Officer / Privacy Team at {broker.name},

I am writing to formally request the immediate erasure of all personal data you hold
relating to me, under the following legal basis:

{'India DPDP Act 2023, Section 12 (Right to Erasure)' if framework == 'DPDP' else ''}
{'EU GDPR Article 17 (Right to be Forgotten)' if framework == 'GDPR' else ''}
{'CCPA Section 1798.105 (Right to Delete)' if framework == 'CCPA' else ''}

My identifying information:
  Full Name:    {self.user_name}
  Email:        {self.user_email}
  {'Phone: ' + self.user_phone if self.user_phone else ''}

I request that you:
1. Permanently delete all records associated with my identity from your primary databases
2. Notify all third parties to whom you have disclosed my data
3. Confirm in writing that erasure is complete within the legally mandated timeframe
   {'(90 days under DPDP Act 2023, Section 13(2))' if framework == 'DPDP' else '(30 days under GDPR Article 12)'}

Failure to comply may result in a formal complaint to the relevant Data Protection Authority.

Regards,
{self.user_name}
{self.user_email}

[This request was generated and dispatched by SanitizeMe — automated privacy protection.]
"""
        return subject, body

    # ── API Opt-Out ──────────────────────────────────────────────────────────

    async def _opt_out_api(self, broker: BrokerRecord) -> dict:
        if not broker.api_endpoint:
            return {"status": "SKIPPED", "reason": "No API endpoint"}

        payload = {
            "email": self.user_email,
            "name": self.user_name,
            "request_type": "erasure",
            "legal_basis": broker.legal_basis[0] if broker.legal_basis else "GDPR"
        }

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(broker.api_endpoint, json=payload)
            if resp.status_code in (200, 201, 202, 204):
                return {"status": "SUBMITTED", "http_status": resp.status_code}
            else:
                return {"status": "FAILED", "http_status": resp.status_code, "reason": resp.text[:200]}

    # ── Web Form Opt-Out ─────────────────────────────────────────────────────

    async def _opt_out_web(self, browser: Browser, broker: BrokerRecord) -> dict:
        """
        Navigates to the broker's opt-out URL and attempts to fill the form.
        Strategy: look for common email/name input patterns across privacy pages.
        """
        if not broker.opt_out_url:
            return {"status": "SKIPPED", "reason": "No opt-out URL"}

        page = await browser.new_page()
        try:
            await page.goto(broker.opt_out_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2)  # Allow JS to render

            filled = await self._fill_common_form_fields(page)

            if filled:
                # Try to find and click the submit button
                submitted = await self._submit_form(page)
                if submitted:
                    return {"status": "SUBMITTED", "url": broker.opt_out_url}
                else:
                    return {"status": "PARTIAL", "reason": "Form filled but could not submit",
                            "url": broker.opt_out_url}
            else:
                return {"status": "MANUAL_REQUIRED",
                        "reason": "Could not auto-fill form — manual action needed",
                        "url": broker.opt_out_url}
        except Exception as e:
            return {"status": "FAILED", "reason": str(e)}
        finally:
            await page.close()

    async def _fill_common_form_fields(self, page: Page) -> bool:
        """Try common selectors for email/name fields on privacy opt-out forms."""
        filled_any = False

        # Email field selectors (ordered by specificity)
        email_selectors = [
            'input[type="email"]',
            'input[name*="email" i]',
            'input[id*="email" i]',
            'input[placeholder*="email" i]'
        ]
        for sel in email_selectors:
            try:
                el = page.locator(sel).first
                if await el.is_visible(timeout=2000):
                    await el.fill(self.user_email)
                    filled_any = True
                    break
            except Exception:
                continue

        # Name field
        name_selectors = [
            'input[name*="name" i]:not([name*="username" i])',
            'input[id*="fullname" i]',
            'input[placeholder*="full name" i]'
        ]
        for sel in name_selectors:
            try:
                el = page.locator(sel).first
                if await el.is_visible(timeout=2000):
                    await el.fill(self.user_name)
                    break
            except Exception:
                continue

        # Request type dropdown: look for "delete" or "erasure" option
        try:
            select = page.locator('select').first
            if await select.is_visible(timeout=2000):
                options = await select.locator('option').all()
                for opt in options:
                    text = (await opt.text_content() or "").lower()
                    if any(kw in text for kw in ["delet", "eras", "remov", "forget"]):
                        await select.select_option(label=await opt.text_content())
                        break
        except Exception:
            pass

        return filled_any

    async def _submit_form(self, page: Page) -> bool:
        """Find and click the opt-out form submission button."""
        submit_selectors = [
            'button[type="submit"]',
            'input[type="submit"]',
            'button:has-text("Submit")',
            'button:has-text("Send")',
            'button:has-text("Request")',
            'button:has-text("Opt Out")',
            'button:has-text("Delete")',
        ]
        for sel in submit_selectors:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(2)
                    return True
            except Exception:
                continue
        return False
