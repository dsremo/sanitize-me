"""Breach monitoring API — HIBP integration + remediation workflow."""

import hashlib
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr

router = APIRouter()


class CheckEmailRequest(BaseModel):
    email: EmailStr
    hibp_api_key: str


class CheckPasswordRequest(BaseModel):
    password: str  # Never stored; checked via k-anonymity


@router.post("/check-email", summary="Check if email appears in known breaches")
async def check_email(req: CheckEmailRequest):
    """Uses HaveIBeenPwned API v3 to check for compromised email accounts."""
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            resp = await client.get(
                f"https://haveibeenpwned.com/api/v3/breachedaccount/{req.email}",
                headers={
                    "hibp-api-key": req.hibp_api_key,
                    "User-Agent": "SanitizeMe-Privacy-Tool"
                }
            )
            if resp.status_code == 404:
                return {"email": req.email, "breached": False, "breaches": []}
            if resp.status_code == 401:
                raise HTTPException(401, "Invalid HIBP API key")

            breaches = resp.json()
            return {
                "email": req.email,
                "breached": True,
                "breach_count": len(breaches),
                "breaches": [
                    {
                        "name": b["Name"],
                        "domain": b.get("Domain", ""),
                        "breach_date": b.get("BreachDate"),
                        "pwn_count": b.get("PwnCount", 0),
                        "data_classes": b.get("DataClasses", []),
                        "is_sensitive": b.get("IsSensitive", False)
                    }
                    for b in breaches
                ],
                "remediation": _build_remediation(breaches)
            }
        except httpx.RequestError as e:
            raise HTTPException(503, f"HIBP API unreachable: {e}")


@router.post("/check-password", summary="Check password via k-anonymity (safe — no full hash sent)")
async def check_password(req: CheckPasswordRequest):
    """
    K-anonymity check: only first 5 chars of SHA-1 hash sent to HIBP.
    Full hash never leaves the server.
    """
    sha1 = hashlib.sha1(req.password.encode()).hexdigest().upper()
    prefix, suffix = sha1[:5], sha1[5:]

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            f"https://api.pwnedpasswords.com/range/{prefix}",
            headers={"Add-Padding": "true"}
        )

    count = 0
    for line in resp.text.splitlines():
        parts = line.split(":")
        if parts[0].strip() == suffix:
            count = int(parts[1].strip())
            break

    return {
        "compromised": count > 0,
        "exposure_count": count,
        "recommendation": "Change this password immediately" if count > 0 else "Password not found in breach data"
    }


def _build_remediation(breaches: list) -> list[str]:
    actions = []
    data_types = set()
    for b in breaches:
        data_types.update(b.get("DataClasses", []))

    if "Passwords" in data_types:
        actions.append("ROTATE_PASSWORD_IMMEDIATELY")
    if "Credit cards" in data_types:
        actions.append("ALERT_BANK_MONITOR_TRANSACTIONS")
    if "Phone numbers" in data_types:
        actions.append("WATCH_FOR_SIM_SWAP_ATTACKS")
    if any(b.get("IsSensitive") for b in breaches):
        actions.append("REVOKE_ALL_ACTIVE_SESSIONS")
        actions.append("ENABLE_2FA_ON_ALL_ACCOUNTS")

    actions.append("GENERATE_NEW_EMAIL_ALIAS_FOR_FUTURE_SIGNUPS")
    actions.append("RUN_FULL_OPT_OUT_ON_DATA_BROKERS")
    return list(dict.fromkeys(actions))  # deduplicate preserving order
