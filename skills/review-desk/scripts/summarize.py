#!/usr/bin/env python3
"""queue.json をレーンごとに1件1行で出す。deferred は区分ごとの件数と1行一覧。"""
import json
import os
import sys
from pathlib import Path

if any(a in ("-h", "--help") for a in sys.argv[1:]):
    print("使い方: summarize.py [queue.json のパス]（省略時は $REVIEW_QUEUE_DATA_DIR か ~/.claude/data/review-desk の queue.json）")
    raise SystemExit(0)

DATA_DIR = Path(os.environ.get("REVIEW_QUEUE_DATA_DIR", Path.home() / ".claude/data/review-desk"))
path = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA_DIR / "queue.json"
q = json.loads(path.read_text())
print("generated_at", q.get("generated_at"))


def line(p):
    extra = []
    for k in ("ci", "ci_failed", "reviewers", "requested", "parent_title", "follow", "approved_by"):
        v = p.get(k)
        if v not in (None, [], "", {}):
            extra.append(f"{k}={v}")
    return (
        f"- {p.get('repo')}#{p.get('number')} [{p.get('title')}] "
        f"+{p.get('additions')}/-{p.get('deletions')} draft={p.get('draft')} "
        f"reason={p.get('reason')} {' '.join(extra)} {p.get('url')}"
    )


for lane, items in q.get("lanes", {}).items():
    print(f"\n## {lane} {len(items)}")
    for p in items:
        if isinstance(p, dict) and "number" in p:
            print(line(p))
        else:
            print("-", json.dumps(p, ensure_ascii=False)[:300])

d = q.get("deferred", {})
print("\n## deferred")
if isinstance(d, dict):
    for k, items in d.items():
        print(f"### {k} {len(items)}")
        for p in items:
            if isinstance(p, dict) and "number" in p:
                print(line(p))
elif isinstance(d, list):
    for p in d:
        print(f"- [{p.get('category')}] " + line(p))
