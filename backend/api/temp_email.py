"""Ephemeral email management via mail.tm API."""

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import random, string

router = APIRouter()
BASE = "https://api.mail.tm"


class CreateInboxRequest(BaseModel):
    prefix: str | None = None


@router.post("/create", summary="Create a new ephemeral inbox")
async def create_inbox(req: CreateInboxRequest):
    suffix = "".join(random.choices(string.digits, k=4))
    word = random.choice(["blue", "fast", "cool", "dark", "quick"])
    prefix = req.prefix or f"{word}{suffix}"

    async with httpx.AsyncClient(timeout=20) as client:
        # Get available domain
        domains = (await client.get(f"{BASE}/domains")).json()
        if not domains:
            raise HTTPException(503, "No mail.tm domains available")
        domain = domains[0]["domain"]
        address = f"{prefix}@{domain}"
        password = "".join(random.choices(string.ascii_letters + string.digits, k=16))

        # Register
        reg = await client.post(f"{BASE}/accounts", json={"address": address, "password": password})
        if reg.status_code not in (200, 201, 422):
            raise HTTPException(500, f"Registration failed: {reg.status_code}")

        # Authenticate
        auth = await client.post(f"{BASE}/token", json={"address": address, "password": password})
        data = auth.json()
        token = data.get("token", "")
        account_id = data.get("id", "")
        if not token:
            raise HTTPException(500, "Auth failed")

    return {"address": address, "token": token, "account_id": account_id,
            "expires_in_minutes": 30}


@router.get("/messages/{token}", summary="Fetch messages for a temp inbox")
async def get_messages(token: str):
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(f"{BASE}/messages",
                                headers={"Authorization": f"Bearer {token}"})
    if resp.status_code != 200:
        raise HTTPException(resp.status_code, "Failed to fetch messages")
    data = resp.json()
    members = data.get("hydra:member", [])
    return {
        "count": len(members),
        "messages": [{"id": m["id"], "from": m.get("from", {}).get("address", ""),
                      "subject": m.get("subject", ""), "intro": m.get("intro", ""),
                      "received_at": m.get("createdAt", "")} for m in members]
    }


@router.delete("/destroy/{account_id}", summary="Permanently destroy a temp inbox")
async def destroy_inbox(account_id: str, token: str):
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.delete(f"{BASE}/accounts/{account_id}",
                                   headers={"Authorization": f"Bearer {token}"})
    return {"destroyed": resp.status_code in (200, 204), "status": resp.status_code}
