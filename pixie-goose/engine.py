# -*- coding: utf-8 -*-
"""Smart WB price policy: CORE keep target, TRAFFIC ride auto-promos above floor."""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent
LIST = "https://discounts-prices-api.wildberries.ru/api/v2/list/goods/filter"
SETU = "https://discounts-prices-api.wildberries.ru/api/v2/upload/task"
HIST = "https://discounts-prices-api.wildberries.ru/api/v2/history/goods/task"
CAL = "https://dp-calendar-api.wildberries.ru/api/v1/calendar/promotions"


@dataclass
class Decision:
    nmID: int
    sku: str
    cat: str
    role: str  # CORE | TRAFFIC
    action: str  # leave | restore_target | enforce_target
    reason: str
    got_buyer: float
    want_price: int
    want_discount: int
    want_buyer: float
    floor_buyer: float


def load_policy(path: Path | None = None) -> dict:
    p = path or (ROOT / "policy.json")
    return json.loads(p.read_text(encoding="utf-8"))


def cat_of(vc: str) -> str | None:
    """Pixie Goose articulation (not CASIX codes).

    CAM  ← iPhone camera stickers: I021_18PM, I083_17P, …
    BANK ← bank card stickers:     card001, card099, …
    AUTO ← door-pillar auto stickers: s001, s200, …
    AIR  ← none in this shop yet
    """
    vc = (vc or "").upper().strip()
    if re.match(r"^I\d+", vc):
        return "CAM"
    if vc.startswith("CARD"):
        return "BANK"
    if re.fullmatch(r"S\d+", vc):
        return "AUTO"
    # keep CASIX-shaped codes working if they ever appear
    if "-CAMI-" in vc or vc.startswith("CAMI-") or "-CAM-" in vc or vc.startswith("CAM-"):
        return "CAM"
    if vc.startswith("BANK-"):
        return "BANK"
    if any(vc.startswith(p) for p in ("AP3-", "AP4-", "PRO-", "PRO2-", "PRO3-")):
        return "AIR"
    return None


def price_for_buyer(target: float, disc: int) -> int:
    """Base price so buyer ≈ target at given seller discount %."""
    if disc <= 0:
        return int(round(target))
    if disc >= 100:
        return int(round(target))
    return max(1, round(target * 100 / (100 - disc)))


def sku_prefix(vc: str) -> str:
    parts = (vc or "").upper().split("-")
    if len(parts) >= 2 and parts[-1].isdigit():
        return "-".join(parts[:-1])
    return (vc or "").upper() or "(empty)"


class WbClient:
    def __init__(self, token: str):
        self.token = token.strip().split()[0]
        self.session = requests.Session()
        self.session.headers.update(
            {"Authorization": self.token, "Content-Type": "application/json"}
        )

    def call(self, method: str, url: str, **kw) -> requests.Response:
        kw.setdefault("timeout", 180)
        last_exc: Exception | None = None
        for attempt in range(16):
            try:
                r = self.session.request(method, url, **kw)
            except (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout, requests.exceptions.ConnectionError) as e:
                last_exc = e
                time.sleep(min(2 ** min(attempt, 5), 30))
                continue
            if r.status_code != 429:
                return r
            wait = float(r.headers.get("X-Ratelimit-Retry") or 2)
            time.sleep(min(max(wait, 1), 90))
        if last_exc:
            raise last_exc
        return r

    def fetch_all_goods(self) -> list[dict]:
        goods: list[dict] = []
        offset = 0
        while True:
            r = self.call("GET", LIST, params={"limit": 1000, "offset": offset})
            if r.status_code != 200:
                raise RuntimeError(f"list prices {r.status_code} {(r.text or '')[:300]}")
            chunk = (((r.json() or {}).get("data") or {}).get("listGoods")) or []
            if not chunk:
                break
            goods.extend(chunk)
            offset += len(chunk)
            if len(chunk) < 1000:
                break
            time.sleep(0.35)
        return goods

    def fetch_active_auto_promos(self, lookahead_hours: int = 6) -> list[dict]:
        now = datetime.now(timezone.utc)
        start = (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        end = (now + timedelta(days=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
        r = self.call(
            "GET",
            CAL,
            params={
                "startDateTime": start,
                "endDateTime": end,
                "allPromo": True,
                "limit": 100,
                "offset": 0,
            },
        )
        if r.status_code != 200:
            raise RuntimeError(f"calendar {r.status_code} {(r.text or '')[:300]}")
        promos = (((r.json() or {}).get("data") or {}).get("promotions")) or []
        horizon = now + timedelta(hours=lookahead_hours)
        active = []
        for p in promos:
            if p.get("type") != "auto":
                continue
            try:
                s = datetime.fromisoformat(str(p["startDateTime"]).replace("Z", "+00:00"))
                e = datetime.fromisoformat(str(p["endDateTime"]).replace("Z", "+00:00"))
            except Exception:
                continue
            # active now OR starting within lookahead
            if s <= horizon and e >= now:
                active.append(p)
        return active

    def upload(self, items: list[dict]) -> list[dict]:
        out = []
        for i in range(0, len(items), 1000):
            chunk = items[i : i + 1000]
            r = self.call("POST", SETU, json={"data": chunk})
            body: dict[str, Any]
            try:
                body = r.json() or {}
            except Exception:
                body = {"raw": (r.text or "")[:400]}
            tid = (body.get("data") or {}).get("id")
            rec: dict[str, Any] = {
                "status": r.status_code,
                "n": len(chunk),
                "uploadID": tid,
            }
            if tid:
                time.sleep(3)
                h = self.call(
                    "GET", HIST, params={"uploadID": int(tid), "limit": 1000, "offset": 0}
                )
                hist = (((h.json() or {}).get("data") or {}).get("historyGoods")) or []
                errs = [x for x in hist if x.get("errorText")]
                rec["ok"] = len(hist) - len(errs)
                rec["bad"] = len(errs)
                rec["err_sample"] = (errs[0].get("errorText") if errs else "")[:220]
            out.append(rec)
            time.sleep(1.2)
        return out


def week_key(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    iso = dt.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def role_for(
    nm_id: int,
    policy: dict,
    *,
    force_traffic: bool = False,
) -> str:
    allow = set(int(x) for x in (policy.get("allowlist_nmIDs") or []))
    deny = set(int(x) for x in (policy.get("denylist_nmIDs") or []))
    if nm_id in deny:
        return "CORE"
    if nm_id in allow or force_traffic:
        return "TRAFFIC"
    share = float(policy.get("traffic_share_pct") or 15) / 100.0
    digest = hashlib.sha1(f"{nm_id}:{week_key()}".encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) / 0xFFFFFFFF
    return "TRAFFIC" if bucket < share else "CORE"


def parse_good(g: dict) -> tuple[int, str, int, int, float]:
    nm = int(g["nmID"])
    sku = str(g.get("vendorCode") or "")
    sizes = g.get("sizes") or [{}]
    price = int(sizes[0].get("price") or 0)
    disc = int(g.get("discount") or 0)
    buyer = float(sizes[0].get("discountedPrice") or price * (1 - disc / 100))
    return nm, sku, price, disc, buyer


def decide_one(
    g: dict,
    policy: dict,
    *,
    promo_active: bool,
) -> Decision | None:
    sku = str(g.get("vendorCode") or "")
    c = cat_of(sku)
    if not c or c not in policy["categories"]:
        return None
    for pref in policy.get("denylist_vendor_prefixes") or []:
        if sku.upper().startswith(str(pref).upper()):
            return None

    cfg = policy["categories"][c]
    nm, sku, got_p, got_d, got_b = parse_good(g)
    want_b = float(cfg["buyer"])
    floor_b = float(cfg["floor_buyer"])
    tol = float(policy.get("buyer_tolerance_rub") or 5)
    preserve = bool(cfg.get("preserve_discount"))
    if preserve:
        # Keep seller discount %; recompute base so buyer hits target.
        want_d = int(got_d)
        want_p = price_for_buyer(want_b, want_d)
        # Tight buyer match when floor == target (e.g. AUTO 529).
        match_tol = float(cfg.get("buyer_tolerance_rub") or min(tol, 1.5))
    else:
        want_p = int(cfg["price"])
        want_d = int(cfg["discount"])
        match_tol = max(tol, 5)
    role = role_for(nm, policy)

    base = dict(
        nmID=nm,
        sku=sku,
        cat=c,
        role=role,
        got_buyer=round(got_b, 2),
        want_price=want_p,
        want_discount=want_d,
        want_buyer=want_b,
        floor_buyer=floor_b,
    )

    # Absolute floor — never sell below margin floor
    # preserve_discount: allow tiny rub-rounding under target (e.g. 528.96 vs 529)
    floor_slack = match_tol if preserve else 0.01
    if got_b + floor_slack < floor_b:
        return Decision(
            action="restore_target",
            reason="below_floor",
            **base,
        )

    if preserve:
        on_target = abs(got_b - want_b) <= match_tol and got_d == want_d
    else:
        on_target = (
            got_p == want_p
            and got_d == want_d
            and abs(got_b - want_b) <= match_tol
        )

    if role == "CORE" or not promo_active:
        if on_target:
            return Decision(action="leave", reason="on_target", **base)
        return Decision(
            action="enforce_target",
            reason="core_or_no_promo" if role == "CORE" else "promo_inactive",
            **base,
        )

    # TRAFFIC + active auto-promo: allow band [floor, target]
    if got_b <= want_b + tol and got_b >= floor_b - 0.01:
        return Decision(
            action="leave",
            reason="traffic_in_promo_band",
            **base,
        )
    # above target oddly — normalize
    if got_b > want_b + tol:
        return Decision(
            action="enforce_target",
            reason="traffic_above_target",
            **base,
        )
    return Decision(action="leave", reason="traffic_ok", **base)


def run_policy(
    token: str,
    *,
    dry: bool = False,
    force: bool = False,
    policy_path: Path | None = None,
) -> dict:
    policy = load_policy(policy_path)
    client = WbClient(token)
    look = int(policy.get("promo_lookahead_hours") or 6)
    promos = client.fetch_active_auto_promos(look)
    promo_active = len(promos) > 0
    goods = client.fetch_all_goods()

    decisions: list[Decision] = []
    unclass_prefixes: dict[str, int] = defaultdict(int)
    for g in goods:
        d = decide_one(g, policy, promo_active=promo_active)
        if d:
            decisions.append(d)
        else:
            unclass_prefixes[sku_prefix(str(g.get("vendorCode") or ""))] += 1

    if force:
        for d in decisions:
            if d.action == "leave":
                d.action = "enforce_target"
                d.reason = "force"

    to_fix = [
        d for d in decisions if d.action in ("restore_target", "enforce_target")
    ]
    leave = [d for d in decisions if d.action == "leave"]

    by_role = defaultdict(lambda: defaultdict(int))
    by_action = defaultdict(int)
    for d in decisions:
        by_role[d.role][d.cat] += 1
        by_action[d.action] += 1

    upload_resp: list[dict] = []
    if to_fix and not dry:
        items = [
            {
                "nmID": d.nmID,
                "price": d.want_price,
                "discount": d.want_discount,
            }
            for d in to_fix
        ]
        # de-dupe nmID
        seen: set[int] = set()
        uniq = []
        for it in items:
            if it["nmID"] in seen:
                continue
            seen.add(it["nmID"])
            uniq.append(it)
        upload_resp = client.upload(uniq)

    unclass_sorted = sorted(unclass_prefixes.items(), key=lambda x: (-x[1], x[0]))
    report = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "dry": dry,
        "force": force,
        "week": week_key(),
        "promo_active": promo_active,
        "promos": [
            {
                "id": p.get("id"),
                "name": p.get("name"),
                "start": p.get("startDateTime"),
                "end": p.get("endDateTime"),
            }
            for p in promos
        ],
        "counts": {
            "goods_total": len(goods),
            "total": len(decisions),
            "leave": len(leave),
            "fix": len(to_fix),
            "unclassified": sum(unclass_prefixes.values()),
            "by_action": dict(by_action),
            "by_role": {r: dict(c) for r, c in by_role.items()},
        },
        "unclassified_prefixes": [
            {"prefix": p, "n": n} for p, n in unclass_sorted[:40]
        ],
        "fix_samples": [asdict(d) for d in to_fix[:12]],
        "leave_traffic_samples": [
            asdict(d) for d in leave if d.role == "TRAFFIC"
        ][:12],
        "upload": upload_resp,
    }
    return report
