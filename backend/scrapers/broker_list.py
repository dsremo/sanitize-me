"""
Parses and merges data broker opt-out directories from:
  - SimpleOptOut (troy/simpleoptout)
  - JustVanish (AnalogJ/justvanish)
  - Big-Ass Data Broker Opt-Out List (yaelwrites)
  - Optery open-source directory

Each broker entry is normalized into BrokerRecord.
"""

import json
import csv
import httpx
import asyncio
from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"


@dataclass
class BrokerRecord:
    name: str
    domain: str
    opt_out_url: str
    opt_out_method: str      # WEB_FORM, EMAIL, PHONE, MAIL, API
    difficulty: str          # EASY, MEDIUM, HARD, VERY_HARD
    requires_id: bool = False
    requires_account: bool = False
    email_endpoint: Optional[str] = None
    api_endpoint: Optional[str] = None
    legal_basis: list[str] = field(default_factory=list)   # ["GDPR", "CCPA", "DPDP"]
    notes: str = ""
    region: str = "GLOBAL"   # GLOBAL, US, EU, IN, etc.
    sector: str = "data_broker"  # social_media, dating, gaming, streaming, ecommerce, etc.


class BrokerListParser:

    REMOTE_SOURCES = {
        "simpleoptout": "https://raw.githubusercontent.com/troy/simpleoptout/master/_data/companies.json",
        "justvanish":   "https://raw.githubusercontent.com/AnalogJ/justvanish/main/websites.json",
        "optery":       "https://raw.githubusercontent.com/optery/optery-data-brokers-directory/main/brokers.json",
    }

    def __init__(self):
        self._brokers: dict[str, BrokerRecord] = {}

    async def load_all(self) -> list[BrokerRecord]:
        """Load bundled + remote broker lists, merge deduplicated."""
        self._load_bundled()
        await self._load_remote()
        return list(self._brokers.values())

    def _load_bundled(self):
        """Load the local brokers.json bundled with the app."""
        bundled = DATA_DIR / "brokers.json"
        if not bundled.exists():
            return
        with open(bundled) as f:
            data = json.load(f)
        for entry in data:
            record = self._normalize_generic(entry)
            if record:
                self._brokers[record.domain] = record

    async def _load_remote(self):
        async with httpx.AsyncClient(timeout=30) as client:
            tasks = [self._fetch_source(client, name, url)
                     for name, url in self.REMOTE_SOURCES.items()]
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _fetch_source(self, client: httpx.AsyncClient, name: str, url: str):
        try:
            resp = await client.get(url)
            data = resp.json()

            if name == "simpleoptout":
                self._parse_simpleoptout(data)
            elif name == "justvanish":
                self._parse_justvanish(data)
            elif name == "optery":
                self._parse_optery(data)

            print(f"[broker_list] Loaded {name}: {len(data)} entries")
        except Exception as e:
            print(f"[broker_list] Failed to load {name}: {e}")

    def _parse_simpleoptout(self, data: list):
        for entry in data:
            domain = entry.get("url", "").replace("https://", "").replace("http://", "").strip("/")
            record = BrokerRecord(
                name=entry.get("name", domain),
                domain=domain,
                opt_out_url=entry.get("optOutUrl", entry.get("url", "")),
                opt_out_method=self._infer_method(entry),
                difficulty=entry.get("difficulty", "MEDIUM").upper(),
                requires_id="id" in entry.get("notes", "").lower(),
                notes=entry.get("notes", ""),
                legal_basis=["CCPA"]
            )
            self._brokers[domain] = record

    def _parse_justvanish(self, data: list):
        for entry in data:
            domain = entry.get("domain", "")
            record = BrokerRecord(
                name=entry.get("name", domain),
                domain=domain,
                opt_out_url=entry.get("optOutUrl", f"https://{domain}/privacy"),
                opt_out_method=entry.get("optOutMethod", "WEB_FORM").upper(),
                difficulty=entry.get("difficulty", "MEDIUM").upper(),
                requires_id=entry.get("requiresId", False),
                requires_account=entry.get("requiresAccount", False),
                email_endpoint=entry.get("email"),
                api_endpoint=entry.get("apiEndpoint"),
                legal_basis=entry.get("legalBasis", ["CCPA", "GDPR"]),
                notes=entry.get("notes", "")
            )
            self._brokers[domain] = record

    def _parse_optery(self, data: list):
        for entry in data:
            domain = entry.get("website", "").replace("https://", "").strip("/")
            record = BrokerRecord(
                name=entry.get("name", domain),
                domain=domain,
                opt_out_url=entry.get("opt_out_url", f"https://{domain}/privacy"),
                opt_out_method="WEB_FORM",
                difficulty=self._map_optery_difficulty(entry.get("opt_out_difficulty")),
                notes=entry.get("opt_out_notes", ""),
                region="IN" if entry.get("region") == "India" else "GLOBAL"
            )
            self._brokers[domain] = record

    def _normalize_generic(self, entry: dict) -> Optional[BrokerRecord]:
        domain = entry.get("domain", entry.get("url", ""))
        if not domain:
            return None
        return BrokerRecord(
            name=entry.get("name", domain),
            domain=domain.replace("https://", "").strip("/"),
            opt_out_url=entry.get("opt_out_url", entry.get("optOutUrl", "")),
            opt_out_method=entry.get("opt_out_method", "WEB_FORM"),
            difficulty=entry.get("difficulty", "MEDIUM"),
            requires_id=entry.get("requires_id", False),
            requires_account=entry.get("requires_account", False),
            email_endpoint=entry.get("email_endpoint"),
            api_endpoint=entry.get("api_endpoint"),
            legal_basis=entry.get("legal_basis", ["GDPR", "CCPA"]),
            notes=entry.get("notes", ""),
            region=entry.get("region", "GLOBAL"),
            sector=entry.get("sector", "data_broker")
        )

    def _infer_method(self, entry: dict) -> str:
        notes = (entry.get("notes", "") + entry.get("optOutUrl", "")).lower()
        if "email" in notes:  return "EMAIL"
        if "phone" in notes:  return "PHONE"
        if "mail"  in notes:  return "MAIL"
        if "api"   in notes:  return "API"
        return "WEB_FORM"

    def _map_optery_difficulty(self, d) -> str:
        mapping = {1: "EASY", 2: "MEDIUM", 3: "HARD", 4: "VERY_HARD", 5: "VERY_HARD"}
        return mapping.get(d, "MEDIUM")
