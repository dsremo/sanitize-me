"""Show the actual Common Crawl URLs where the email was found, and generate opt-out."""
import asyncio, httpx, json

TARGET_EMAIL = "ndndnfsvb@gmail.com"

async def main():
    encoded = TARGET_EMAIL.replace("@", "%40")

    print(f"Finding Common Crawl URLs containing: {TARGET_EMAIL}\n")

    async with httpx.AsyncClient(timeout=30) as client:
        # Check multiple recent CC indexes
        indexes = ["CC-MAIN-2024-10", "CC-MAIN-2023-50", "CC-MAIN-2025-05"]
        all_urls = []

        for idx in indexes:
            try:
                url = f"https://index.commoncrawl.org/{idx}-index?url=*{encoded}*&output=json&limit=10"
                resp = await client.get(url)
                if resp.status_code == 200 and resp.text.strip():
                    for line in resp.text.strip().split("\n"):
                        try:
                            r = json.loads(line)
                            all_urls.append({"url": r.get("url",""), "index": idx,
                                             "timestamp": r.get("timestamp",""),
                                             "status": r.get("status","")})
                        except Exception:
                            pass
                print(f"  [{idx}] found {len([l for l in resp.text.strip().split(chr(10)) if l])} records")
            except Exception as e:
                print(f"  [{idx}] error: {e}")

    print(f"\nURLs found ({len(all_urls)} total):")
    for u in all_urls:
        print(f"  [{u['index']}] {u['url']}")
        print(f"             Status: {u['status']} | Timestamp: {u['timestamp']}")

    # Generate opt-out submission
    print(f"\n{'='*60}")
    print("COMMON CRAWL OPT-OUT ACTION")
    print(f"{'='*60}")
    print("Submit to: https://commoncrawl.org/blog/common-crawl-foundation-opt-out-registry")
    print(f"Email: info@commoncrawl.org")
    print(f"Subject: Opt-Out Registry Request — {TARGET_EMAIL}")
    print()
    print("Body:")
    print(f"""Dear Common Crawl Foundation,

I am requesting that the following URLs containing my personal email address
({TARGET_EMAIL}) be removed from the Common Crawl index and excluded from
all future crawls:
""")
    for u in all_urls:
        print(f"  {u['url']}")
    print(f"""
Additionally, please add {TARGET_EMAIL} and any URLs containing it to your
opt-out registry to prevent inclusion in future crawl datasets.

This data is used to train Large Language Models, and I am asserting my
right to be excluded from such training corpora under applicable data protection laws.

Thank you.""")

    # Also generate robots.txt
    print(f"\n{'='*60}")
    print("ROBOTS.TXT TO ADD (blocks future crawling):")
    print(f"{'='*60}")
    print("""User-agent: CCBot
Disallow: /

User-agent: GPTBot
Disallow: /

User-agent: ClaudeBot
Disallow: /""")

if __name__ == "__main__":
    asyncio.run(main())
