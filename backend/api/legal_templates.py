"""
Legal erasure request generator.

Generates jurisdiction-specific, legally formatted data erasure letters
for DPDP Act 2023 (India), GDPR (EU), and CCPA (California).

Each letter is ready to send to:
  - Data Fiduciaries / Data Controllers
  - Data Protection Board of India (DPBI) — for escalation
  - EU Data Protection Authorities
"""

from datetime import datetime, timedelta
from fastapi import APIRouter
from pydantic import BaseModel, EmailStr

router = APIRouter()


class IdentityInfo(BaseModel):
    full_name: str
    email: EmailStr
    phone: str | None = None
    address: str | None = None
    account_id: str | None = None    # If known account ID at the fiduciary


class ErasureRequestParams(BaseModel):
    identity: IdentityInfo
    fiduciary_name: str              # e.g. "Meta Platforms Inc."
    fiduciary_email: str             # e.g. "privacy@meta.com"
    fiduciary_address: str | None = None
    framework: str = "DPDP"         # DPDP | GDPR | CCPA
    include_escalation: bool = False # Also generate DPA escalation letter


@router.post("/generate", summary="Generate legal erasure request letters")
async def generate_erasure_request(params: ErasureRequestParams):
    """
    Returns ready-to-send legal request letters in plain text.
    Cite correct sections, deadlines, and penalties for maximum compliance pressure.
    """
    letters = {}

    if params.framework == "DPDP":
        letters["primary"] = _generate_dpdp_letter(params)
        if params.include_escalation:
            letters["escalation"] = _generate_dpbi_escalation(params)

    elif params.framework == "GDPR":
        letters["primary"] = _generate_gdpr_letter(params)
        if params.include_escalation:
            letters["escalation"] = _generate_dpa_escalation(params)

    elif params.framework == "CCPA":
        letters["primary"] = _generate_ccpa_letter(params)

    else:
        return {"error": f"Unknown framework: {params.framework}"}

    return {
        "framework": params.framework,
        "fiduciary": params.fiduciary_name,
        "generated_at": datetime.utcnow().isoformat(),
        "letters": letters,
        "deadline": _get_deadline(params.framework),
        "penalty_exposure": _get_penalties(params.framework)
    }


def _generate_dpdp_letter(p: ErasureRequestParams) -> dict:
    """India Digital Personal Data Protection Act 2023 — Section 12 Erasure Request."""
    date_str = datetime.utcnow().strftime("%d %B %Y")
    deadline = (datetime.utcnow() + timedelta(days=90)).strftime("%d %B %Y")

    text = f"""Date: {date_str}

To,
The Data Protection Officer / Grievance Officer
{p.fiduciary_name}
{p.fiduciary_email}
{p.fiduciary_address or ''}

Subject: Formal Request for Erasure of Personal Data under the Digital Personal Data
         Protection Act, 2023 (No. 22 of 2023) — Section 12

Dear Data Protection Officer,

I, {p.identity.full_name}, am writing to formally exercise my statutory right to
erasure of my personal digital data, as guaranteed under Section 12 of the Digital
Personal Data Protection (DPDP) Act, 2023.

IDENTIFICATION
--------------
Full Name:    {p.identity.full_name}
Email:        {p.identity.email}
{'Phone:       ' + p.identity.phone if p.identity.phone else ''}
{'Account ID:  ' + p.identity.account_id if p.identity.account_id else ''}

LEGAL BASIS
-----------
Under Section 12 of the DPDP Act 2023, I, as a Data Principal, am entitled to:
  (a) Correction and erasure of my personal data retained by your organisation
  (b) A grievance mechanism (Section 13) to enforce this right

The personal data I request to be erased includes, but is not limited to:
  - All profile information, including name, email address, and phone number
  - Behavioural and usage data collected during my use of your platform
  - Location data, device identifiers, and advertising identifiers
  - Any inferences derived from the above data
  - Data shared with third-party processors or sub-processors

TIMELINE AND COMPLIANCE
-----------------------
Per Section 13(2) of the DPDP Act, you are legally obligated to acknowledge and
respond to this grievance within 90 (ninety) days, by {deadline}.

Non-compliance, including failure to acknowledge, erase, or confirm erasure, may
result in financial penalties of up to ₹50,00,00,000 (fifty crore rupees) under
the DPDP Act's penalty framework.

CONFIRMATION REQUIRED
---------------------
I formally request written confirmation via email to {p.identity.email} that:
  1. All personal data has been permanently erased from your primary systems
  2. Erasure instructions have been cascaded to all data processors and sub-processors
  3. Backup systems containing my data will be purged at the next scheduled cycle

Should you require additional verification of my identity, I am available to provide
appropriate documentation, consistent with Section 15(e) of the Act.

Yours sincerely,
{p.identity.full_name}
{p.identity.email}
{p.identity.phone or ''}
Date: {date_str}

[This request is protected by law. Failure to respond constitutes a violation of the
DPDP Act 2023 and will be reported to the Data Protection Board of India (DPBI).]
"""
    return {"to": p.fiduciary_email, "subject": f"DPDP Act 2023 — Data Erasure Request — {p.identity.full_name}", "body": text}


def _generate_gdpr_letter(p: ErasureRequestParams) -> dict:
    """EU GDPR Article 17 Right to Erasure (Right to Be Forgotten)."""
    date_str = datetime.utcnow().strftime("%d %B %Y")
    deadline = (datetime.utcnow() + timedelta(days=30)).strftime("%d %B %Y")

    text = f"""Date: {date_str}

To,
The Data Protection Officer
{p.fiduciary_name}
{p.fiduciary_email}

Subject: Request for Erasure of Personal Data — GDPR Article 17 (Right to be Forgotten)

Dear Data Protection Officer,

I am writing to request erasure of my personal data held by {p.fiduciary_name},
pursuant to Article 17 of the General Data Protection Regulation (GDPR) 2016/679.

DATA SUBJECT IDENTIFICATION
---------------------------
Full Name: {p.identity.full_name}
Email:     {p.identity.email}
{'Phone:    ' + p.identity.phone if p.identity.phone else ''}

GROUNDS FOR ERASURE (Article 17(1))
------------------------------------
The personal data is no longer necessary in relation to the purposes for which it
was collected (Article 17(1)(a)), and I hereby withdraw any previously given consent
(Article 17(1)(b)).

REQUEST SCOPE
-------------
I request erasure of all personal data including: profile data, behavioural analytics,
location history, advertising identifiers, purchase history, and any derived inferences.

TIMELINE
--------
Per Article 12(3) GDPR, you must respond without undue delay, and within one month
(by {deadline}), extendable by two further months only with notification and cause.

Failure to comply may result in supervisory authority complaint and fines up to
€20,000,000 or 4% of annual global turnover, whichever is higher (Article 83(5)).

Yours sincerely,
{p.identity.full_name}
{p.identity.email}
Date: {date_str}
"""
    return {"to": p.fiduciary_email, "subject": f"GDPR Article 17 — Right to Erasure — {p.identity.full_name}", "body": text}


def _generate_ccpa_letter(p: ErasureRequestParams) -> dict:
    """California Consumer Privacy Act — Section 1798.105 Right to Delete."""
    date_str = datetime.utcnow().strftime("%d %B %Y")

    text = f"""Date: {date_str}

To: {p.fiduciary_name} — {p.fiduciary_email}

Subject: CCPA Section 1798.105 — Request to Delete Personal Information

Dear Privacy Team,

Pursuant to the California Consumer Privacy Act (CCPA), Cal. Civ. Code § 1798.105,
I request that {p.fiduciary_name} delete all personal information it has collected
about me and direct any service providers to delete my personal information.

Consumer: {p.identity.full_name} | {p.identity.email}
{'Account: ' + p.identity.account_id if p.identity.account_id else ''}

You must acknowledge this request within 10 business days and complete the deletion
within 45 days. Failure to comply may result in a complaint to the California
Attorney General and civil penalties of $2,500 per unintentional and $7,500 per
intentional violation.

{p.identity.full_name}
{p.identity.email}
Date: {date_str}
"""
    return {"to": p.fiduciary_email, "subject": f"CCPA § 1798.105 — Request to Delete — {p.identity.full_name}", "body": text}


def _generate_dpbi_escalation(p: ErasureRequestParams) -> dict:
    """Escalation letter to the Data Protection Board of India."""
    return {
        "to": "complaints@dpboard.gov.in",
        "subject": f"Formal Complaint — Non-compliance with DPDP Act 2023 — {p.fiduciary_name}",
        "body": f"""To the Data Protection Board of India,

I wish to file a formal complaint against {p.fiduciary_name} ({p.fiduciary_email})
for failing to honour my erasure request submitted under Section 12 of the DPDP Act 2023.

Data Principal: {p.identity.full_name} | {p.identity.email}
Original Request Date: {datetime.utcnow().strftime('%d %B %Y')}
Fiduciary: {p.fiduciary_name}
Violation: Failure to respond within the 90-day statutory deadline (Section 13(2))

I request the Board to investigate and impose appropriate penalties under the Act's
penalty framework (up to ₹50 crore).

Attached: Original erasure request and evidence of non-response.

{p.identity.full_name}
{p.identity.email}
"""
    }


def _generate_dpa_escalation(p: ErasureRequestParams) -> dict:
    return {
        "to": "See your national DPA: https://edpb.europa.eu/about-edpb/about-edpb/members_en",
        "subject": f"GDPR Complaint — {p.fiduciary_name} non-compliance with Article 17",
        "body": f"Formal GDPR complaint against {p.fiduciary_name} for failure to honour Right to Erasure request by {p.identity.full_name}."
    }


def _get_deadline(framework: str) -> str:
    days = {"DPDP": 90, "GDPR": 30, "CCPA": 45}.get(framework, 30)
    return (datetime.utcnow() + timedelta(days=days)).strftime("%Y-%m-%d")


def _get_penalties(framework: str) -> str:
    return {
        "DPDP": "Up to ₹50 crore per violation (DPDP Act 2023)",
        "GDPR": "Up to €20M or 4% of global annual turnover",
        "CCPA": "$2,500–$7,500 per violation (California AG)"
    }.get(framework, "Varies")
