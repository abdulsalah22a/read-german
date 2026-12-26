#!/usr/bin/env python3
"""Create the next content/day-NN.json template (3 empty texts) with the right date.

Usage:
    python3 scripts/new_day.py            # tomorrow's day file
    python3 scripts/new_day.py 2026-12-28 # a specific date
"""
import datetime
import glob
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"


def main():
    files = sorted(glob.glob(str(CONTENT / "day-*.json")))
    last = json.load(open(files[-1], encoding="utf-8")) if files else {"day": 0, "date": "2026-12-23"}
    day_no = last["day"] + 1
    date = sys.argv[1] if len(sys.argv) > 1 else str(
        datetime.date.fromisoformat(last["date"]) + datetime.timedelta(days=1))
    path = CONTENT / ("day-%02d.json" % day_no)
    if path.exists():
        sys.exit("%s already exists" % path)
    template = {
        "day": day_no,
        "date": date,
        "texts": [
            {"title": "", "paragraphs": ["", "", ""], "woerter": [["", ""]] * 6}
            for _ in range(3)
        ],
    }
    path.write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("created", path, "for", date)
    print("fill in 3 texts (~170 words each) and 6 vocabulary pairs per text, then run:")
    print("  ./scripts/publish.sh 'Tag %d'" % day_no)


if __name__ == "__main__":
    main()
