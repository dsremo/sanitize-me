"""Archive removal — Wayback Machine + Common Crawl opt-out."""

import httpx
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class ArchiveRemovalRequest(BaseModel):
    urls: list[str]
    contact_email: str
    reason: str = "Personal data protection"


@router.post("/wayback", summary="Submit Wayback Machine exclusion request")
async def wayback_removal(req: ArchiveRemovalRequest):
    """
    Submits an exclusion request to the Internet Archive.
    The Archive processes removals manually; this generates the formatted request.
    Send to: info@archive.org with subject: 'Wayback Machine: exclusion request'
    """
    url_list = "\n".join(f"  - {u}" for u in req.urls)
    email_body = f"""To: info@archive.org
Subject: Wayback Machine Exclusion Request — Personal Data

Dear Internet Archive Team,

I am requesting exclusion of the following URLs from the Wayback Machine
on personal data protection grounds.

URLs to exclude:
{url_list}

Reason: {req.reason}
Contact: {req.contact_email}

I request that:
1. The specified URLs be excluded from the Wayback Machine index
2. Snapshots be made inaccessible to the public
3. The exclusion be applied retroactively to all archived snapshots

Please confirm exclusion at {req.contact_email}.

Regards,
[Submitter]
"""
    return {
        "action": "SEND_EMAIL",
        "to": "info@archive.org",
        "subject": "Wayback Machine Exclusion Request — Personal Data",
        "body": email_body,
        "note": "The Internet Archive processes requests manually. Follow up if no response in 2 weeks."
    }


@router.post("/common-crawl", summary="Submit Common Crawl opt-out registry request")
async def common_crawl_removal(req: ArchiveRemovalRequest):
    """
    Checks if URLs are indexed in Common Crawl and generates opt-out registry submission.
    Common Crawl cannot delete existing WARC files but will:
    - Remove URLs from future crawls
    - Strip them from the CDX index API
    """
    indexed_urls = []

    async with httpx.AsyncClient(timeout=30) as client:
        for url in req.urls[:20]:  # Limit to 20 per call
            try:
                # Query CDX API to check if URL is indexed
                encoded = httpx.URL(url)
                cdx_url = f"https://index.commoncrawl.org/CC-MAIN-2024-10-index?url={url}&output=json&limit=1"
                resp = await client.get(cdx_url)
                if resp.status_code == 200 and resp.text.strip():
                    indexed_urls.append(url)
            except Exception:
                pass

    return {
        "urls_checked": len(req.urls),
        "indexed_in_common_crawl": len(indexed_urls),
        "indexed_urls": indexed_urls,
        "opt_out_endpoint": "https://commoncrawl.org/blog/common-crawl-foundation-opt-out-registry",
        "robots_txt_directive": _generate_robots_txt(req.urls),
        "note": "Add robots.txt directives to prevent future crawling. Submit indexed URLs to the opt-out registry."
    }


@router.get("/robots-txt", summary="Generate robots.txt to block AI crawlers")
async def generate_robots_txt():
    """Generate a comprehensive robots.txt to block all major AI training crawlers."""
    return {
        "content": _generate_full_robots_txt(),
        "instructions": "Place this at the root of your domain: https://yourdomain.com/robots.txt"
    }


def _generate_robots_txt(urls: list[str]) -> str:
    paths = "\n".join(f"Disallow: {u.split('/', 3)[-1] if '/' in u else '/'}" for u in urls[:10])
    return f"""# Block all AI training crawlers
User-agent: GPTBot
Disallow: /

User-agent: CCBot
Disallow: /

User-agent: ClaudeBot
Disallow: /

User-agent: anthropic-ai
Disallow: /

User-agent: PerplexityBot
Disallow: /

User-agent: Google-Extended
Disallow: /

User-agent: Bytespider
Disallow: /

# Specific paths to protect:
User-agent: *
{paths}
"""


def _generate_full_robots_txt() -> str:
    return """# ============================================================
# SanitizeMe — AI Crawler Exclusion robots.txt
# Blocks all known AI training and scraping bots
# ============================================================

# OpenAI
User-agent: GPTBot
Disallow: /

User-agent: ChatGPT-User
Disallow: /

# Anthropic
User-agent: ClaudeBot
Disallow: /

User-agent: anthropic-ai
Disallow: /

User-agent: Claude-Web
Disallow: /

# Google AI
User-agent: Google-Extended
Disallow: /

User-agent: Googlebot-Extended
Disallow: /

# Common Crawl (used to train most open-source LLMs)
User-agent: CCBot
Disallow: /

# Perplexity
User-agent: PerplexityBot
Disallow: /

# Cohere
User-agent: cohere-ai
Disallow: /

# ByteDance / TikTok
User-agent: Bytespider
Disallow: /

# Amazon
User-agent: Amazonbot
Disallow: /

# Apple
User-agent: Applebot-Extended
Disallow: /

# Meta
User-agent: FacebookBot
Disallow: /

# Diffbot
User-agent: Diffbot
Disallow: /

# DataForSEO
User-agent: DataForSeoBot
Disallow: /

# ImagesiftBot
User-agent: ImagesiftBot
Disallow: /

# ============================================================
# Allow all legitimate search engine crawlers
# ============================================================
User-agent: Googlebot
Allow: /

User-agent: Bingbot
Allow: /
"""
