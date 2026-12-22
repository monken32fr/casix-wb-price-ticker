# -*- coding: utf-8 -*-
"""Pixie Goose Ozon price guard: keep price=min_price from policy CSV."""
from __future__ import annotations

import csv
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent
PRICES_INFO = "https://api-seller.ozon.ru/v5/product/info/prices"
PRICES_IMPORT = "https://api-seller.ozon.ru/v1/product/import/prices"
DEFAULT_POLICY = ROOT / "policy.csv"


def is_protected_pillar(offer_id: str) -> bool:
    """s### pillars are written only by the dedicated 979 guard."""
    oid = (offer_id or "").strip().lower()
    return len(oid) >= 2 and oid[0] == "s" and oid[1:].isdigit()


@dataclass
class Decision:
    offer_id: str
    group: str
    action: str  # leave | restore
    reason: str
    got_price: float
    got_min_price: float
    want_price: float
    want_min_price: float
    product_id: int | None = None


def load_policy(path: Path | None = None) -> dict[str, dict]:
    p = path or DEFAULT_POLICY
    out: dict[str, dict] = {}
    with p.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            oid = (r.get("offer_id") or "").strip()
            if not oid:
                continue
            out[oid] = {
                "offer_id": oid,
                "group": (r.get("group") or "").strip(),
                "target_price": float(r["target_price"]),
                "floor_price": float(r["floor_price"]),
                "test": str(r.get("test") or "").lower() == "true",
            }
    return out


class OzonClient:
    def __init__(self, client_id: str, api_key: str):
        self.s = requests.Session()
        self.s.headers.update(
            {
                "Client-Id": str(client_id).strip(),
                "Api-Key": str(api_key).strip(),
                "Content-Type": "application/json",
            }
        )

    def call(self, url: str, body: dict, tries: int = 14) -> dict:
        last: Exception | None = None
        for i in range(tries):
            try:
                r = self.s.post(url, json=body, timeout=180)
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
                last = e
                time.sleep(min(2 ** min(i, 5), 30))
                continue
            if r.status_code == 429:
                time.sleep(float(r.headers.get("Retry-After") or 2))
                continue
            if r.status_code >= 500:
                time.sleep(2)
                continue
            if r.status_code != 200:
                raise RuntimeError(f"{url} {r.status_code} {(r.text or '')[:400]}")
            return r.json() or {}
        if last:
            raise last
        raise RuntimeError(f"failed {url}")

    def fetch_all_prices(self) -> list[dict]:
        items: list[dict] = []
        cursor = ""
        while True:
            data = self.call(
                PRICES_INFO,
                {
                    "cursor": cursor,
                    "filter": {"offer_id": [], "product_id": [], "visibility": "ALL"},
                    "limit": 1000,
                },
            )
            chunk = data.get("items") or []
            items.extend(chunk)
            cursor = data.get("cursor") or ""
            if not cursor or not chunk:
                break
            time.sleep(0.3)
        return items

    def import_prices(self, prices: list[dict]) -> list[dict]:
        safe = [p for p in prices if not is_protected_pillar(str(p.get("offer_id") or ""))]
        skipped = len(prices) - len(safe)
        out = []
        if skipped:
            out.append({"n": 0, "skipped_protected_pillars": skipped})
        for i in range(0, len(safe), 1000):
            chunk = safe[i : i + 1000]
            data = self.call(PRICES_IMPORT, {"prices": chunk})
            out.append({"n": len(chunk), "response": data})
            time.sleep(0.7)
        return out


def parse_item(it: dict) -> dict:
    p = it.get("price") or {}
    return {
        "offer_id": str(it.get("offer_id") or ""),
        "product_id": it.get("product_id"),
        "price": float(p.get("price") or 0),
        "min_price": float(p.get("min_price") or 0),
    }


def decide(
    live: dict[str, dict],
    policy: dict[str, dict],
    *,
    tol: float = 1.0,
) -> list[Decision]:
    decisions: list[Decision] = []
    for oid, pol in policy.items():
        cur = live.get(oid)
        want = float(pol["target_price"])
        floor = float(pol["floor_price"])
        if not cur:
            continue
        got_p = float(cur["price"])
        got_m = float(cur["min_price"])
        base = dict(
            offer_id=oid,
            group=pol.get("group") or "",
            got_price=got_p,
            got_min_price=got_m,
            want_price=want,
            want_min_price=floor,
            product_id=cur.get("product_id"),
        )
        if abs(got_p - want) <= tol and abs(got_m - floor) <= tol:
            decisions.append(Decision(action="leave", reason="on_target", **base))
        else:
            decisions.append(Decision(action="restore", reason="off_target", **base))
    return decisions


def run_policy(
    client_id: str,
    api_key: str,
    *,
    dry: bool = False,
    policy_path: Path | None = None,
    tol: float = 1.0,
) -> dict[str, Any]:
    policy = load_policy(policy_path)
    client = OzonClient(client_id, api_key)
    items = client.fetch_all_prices()
    live = {parse_item(x)["offer_id"]: parse_item(x) for x in items}
    decisions = decide(live, policy, tol=tol)
    skipped_pillars = [d for d in decisions if is_protected_pillar(d.offer_id)]
    to_fix = [d for d in decisions if d.action == "restore" and not is_protected_pillar(d.offer_id)]
    leave = [d for d in decisions if d.action == "leave" and not is_protected_pillar(d.offer_id)]

    upload: list[dict] = []
    if to_fix and not dry:
        payload = [
            {
                "auto_action_enabled": "DISABLED",
                "auto_add_to_ozon_actions_list_enabled": "DISABLED",
                "currency_code": "RUB",
                "min_price": str(int(d.want_min_price)),
                "offer_id": d.offer_id,
                "old_price": "0",
                "price": str(int(d.want_price)),
            }
            for d in to_fix
        ]
        upload = client.import_prices(payload)

    by_group: dict[str, dict[str, int]] = {}
    for d in decisions:
        by_group.setdefault(d.group or "?", {"leave": 0, "restore": 0})
        by_group[d.group or "?"][d.action] += 1

    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "dry": dry,
        "counts": {
            "policy": len(policy),
            "live": len(live),
            "covered": len(decisions),
            "leave": len(leave),
            "fix": len(to_fix),
            "unclassified_live": len(set(live) - set(policy)),
            "missing_on_ozon": len(set(policy) - set(live)),
            "skipped_protected_pillars": len(skipped_pillars),
            "by_group": by_group,
        },
        "fix_samples": [asdict(d) for d in to_fix[:20]],
        "upload": upload,
    }
