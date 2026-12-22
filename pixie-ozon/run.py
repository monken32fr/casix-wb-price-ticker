# -*- coding: utf-8 -*-
"""CLI / Actions entrypoint for Pixie Goose Ozon price guard."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from engine import run_policy

ROOT = Path(__file__).resolve().parent
TOKEN_FILE = Path(r"C:\Users\MSI\Desktop\Personal\токены\пикси гусь токены.txt")
LOCAL_LOG = Path(r"C:\Users\MSI\Desktop\макеты\Б_разовые_прогоны\2026-12-07__pixie__ozon_price_guard\logs")


def load_creds() -> tuple[str, str]:
    cid = (
        os.environ.get("PIXIE_OZON_MONITOR_CLIENT_ID")
        or os.environ.get("OZON_CLIENT_ID")
        or os.environ.get("PIXIE_OZON_CLIENT_ID")
        or ""
    ).strip()
    key = (
        os.environ.get("PIXIE_OZON_MONITOR_API_KEY")
        or os.environ.get("OZON_API_KEY")
        or os.environ.get("PIXIE_OZON_API_KEY")
        or ""
    ).strip()
    if cid and key:
        return cid, key
    if TOKEN_FILE.exists():
        c = k = ""
        for line in TOKEN_FILE.read_text(encoding="utf-8").splitlines():
            if "Client-Id:" in line:
                c = line.split(":", 1)[1].strip()
            if "Api-Key:" in line:
                k = line.split(":", 1)[1].strip()
        if c and k:
            return c, k
    raise SystemExit("Ozon Client-Id / Api-Key not set")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--out", type=Path, default=Path("report.json"))
    ap.add_argument("--policy", type=Path, default=None)
    args = ap.parse_args(argv)

    cid, key = load_creds()
    report = run_policy(cid, key, dry=args.dry, policy_path=args.policy)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    args.out.write_text(text, encoding="utf-8")

    c = report["counts"]
    summary = "\n".join(
        [
            f"PIXIE OZON price policy {report['ts']}",
            f"dry={report['dry']}",
            f"policy={c['policy']} live={c['live']} covered={c['covered']} leave={c['leave']} fix={c['fix']}",
            f"missing_on_ozon={c['missing_on_ozon']} unclassified_live={c['unclassified_live']}",
            f"by_group={c['by_group']}",
        ]
    )
    for u in report.get("upload") or []:
        summary += f"\nupload n={u.get('n')}"
    summary += "\n"
    print(summary, flush=True)
    Path("summary.txt").write_text(summary, encoding="utf-8")

    try:
        LOCAL_LOG.mkdir(parents=True, exist_ok=True)
        from datetime import datetime

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        (LOCAL_LOG / f"ozon_policy_{stamp}.json").write_text(text, encoding="utf-8")
        (LOCAL_LOG / "LATEST.txt").write_text(summary, encoding="utf-8")
    except Exception:
        pass

    if int(c.get("fix") or 0) and not report.get("dry") and not (report.get("upload") or []):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
