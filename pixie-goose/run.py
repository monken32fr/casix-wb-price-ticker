# -*- coding: utf-8 -*-
"""Pixie Goose WB price policy entrypoint (runs inside public ticker)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from engine import run_policy


def resolve_token() -> str:
    env = (os.environ.get("PIXIE_WB_API_TOKEN") or os.environ.get("WB_API_TOKEN") or "").strip()
    if env:
        return env.split()[0]
    raise SystemExit("PIXIE_WB_API_TOKEN / WB_API_TOKEN not set")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--out", type=Path, default=Path("report.json"))
    args = ap.parse_args(argv)

    report = run_policy(resolve_token(), dry=args.dry, force=args.force)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    args.out.write_text(text, encoding="utf-8")

    c = report["counts"]
    summary = "\n".join(
        [
            f"PIXIE WB price policy {report['ts']}",
            f"dry={report['dry']} force={report['force']} promo_active={report['promo_active']}",
            f"promos={len(report['promos'])} week={report['week']}",
            f"goods={c.get('goods_total')} covered={c['total']} leave={c['leave']} fix={c['fix']} unclassified={c.get('unclassified', 0)}",
            f"by_role={c['by_role']}",
            f"by_action={c['by_action']}",
        ]
    )
    un = report.get("unclassified_prefixes") or []
    if un:
        summary += "\nunclassified_prefixes=" + ", ".join(f"{x['prefix']}:{x['n']}" for x in un[:15])
    for u in report.get("upload") or []:
        summary += f"\nupload id={u.get('uploadID')} ok={u.get('ok')} bad={u.get('bad')} {u.get('err_sample') or ''}"
    summary += "\n"
    print(summary, flush=True)
    Path("summary.txt").write_text(summary, encoding="utf-8")
    for u in report.get("upload") or []:
        if int(u.get("bad") or 0) > 0:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
