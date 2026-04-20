#!/usr/bin/env python3
"""
Scrape champion win rates from Lolalytics and store them in SQLite.

The win rate is embedded in plain text on the champion's build page:
  "Aatrox top has a 49.61% win rate in Emerald+ on Patch 16.8"

Run after each patch to refresh the data (re-running is safe — rows are upserted).

Usage (from the backend/ directory):
    python data/fetch_winrates.py --dry-run          # test one champion, no DB write
    python data/fetch_winrates.py --champ Aatrox     # single champion
    python data/fetch_winrates.py                    # all 172 champions (~90 s)
"""

import json
import re
import sys
import time
import argparse
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

# Make backend/ importable so we can use db.py
sys.path.insert(0, str(Path(__file__).parent.parent))
import db  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────

BASE_URL = "https://lolalytics.com/lol/{slug}/build/"
DELAY    = 0.5   # seconds between requests

DATA_DIR    = Path(__file__).parent
CHAMPS_FILE = DATA_DIR / "champions.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept":          "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}

# DDragon ID → Lolalytics URL slug overrides
ID_TO_URL_SLUG = {
    "MonkeyKing": "wukong",
}

# Role words that appear in the page text → canonical role key
ROLE_MAP = {
    "top":     "top",
    "jungle":  "jungle",
    "mid":     "mid",
    "adc":     "adc",
    "bot":     "adc",
    "support": "support",
    "sup":     "support",
}

# ── Regex patterns ────────────────────────────────────────────────────────────

# First <span> inside the QW_3 paragraph — contains the win-rate sentence
FIRST_SPAN_RE = re.compile(
    r'q:key="QW_3"><span>(.*?)</span>', re.DOTALL
)

# Extracts role, win rate, and patch from plain text like:
#   "Aatrox top has a 49.61% win rate in Emerald+ on Patch 16.8"
WR_RE = re.compile(
    r'\b(\w+)\s+has a ([\d.]+)% win rate\b.*?Patch\s+([\d.]+)',
    re.IGNORECASE,
)

# ── Helpers ───────────────────────────────────────────────────────────────────

def to_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def strip_tags(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html)


def fetch_page(slug: str) -> str:
    url = BASE_URL.format(slug=slug)
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_winrate(html: str) -> tuple[str, float, str] | None:
    """
    Returns (role, winrate, patch) parsed from the first span in QW_3.
    Returns None if the pattern isn't found.
    """
    m = FIRST_SPAN_RE.search(html)
    if not m:
        return None

    text = strip_tags(m.group(1))
    m2   = WR_RE.search(text)
    if not m2:
        return None

    role_raw = m2.group(1).lower()
    role     = ROLE_MAP.get(role_raw)
    if not role:
        return None

    winrate = float(m2.group(2))
    patch   = m2.group(3)
    return role, winrate, patch


# ── Main ──────────────────────────────────────────────────────────────────────

def load_champion_ids() -> list[str]:
    with CHAMPS_FILE.open() as f:
        return list(json.load(f)["champions"].keys())


def main():
    parser = argparse.ArgumentParser(
        description="Fetch Lolalytics win rates into SQLite"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Fetch Aatrox only, print result without writing to DB",
    )
    parser.add_argument(
        "--champ", metavar="NAME",
        help="Fetch a single champion by DDragon ID (e.g. --champ Aatrox)",
    )
    args = parser.parse_args()

    db.init_db()

    all_ids = load_champion_ids()

    # ── Dry run ──────────────────────────────────────────────────────────────
    if args.dry_run:
        print("Dry run: fetching Aatrox ...")
        html   = fetch_page("aatrox")
        result = parse_winrate(html)
        if result:
            role, winrate, patch = result
            print(f"  role={role}  winrate={winrate}%  patch={patch}")
        else:
            print("  (no win rate data found — check regex)")
        return

    # ── Single champion ───────────────────────────────────────────────────────
    targets = [args.champ] if args.champ else all_ids
    total   = len(targets)
    saved   = 0

    for i, champ_id in enumerate(targets, 1):
        if champ_id not in all_ids:
            print(f"Unknown champion: {champ_id}")
            continue

        url_slug = ID_TO_URL_SLUG.get(champ_id, to_slug(champ_id))
        print(f"[{i}/{total}] {champ_id} ... ", end="", flush=True)

        try:
            html   = fetch_page(url_slug)
            result = parse_winrate(html)
            if result:
                role, winrate, patch = result
                db.upsert_winrate(champ_id, role, patch, winrate)
                print(f"{role}  {winrate}%  patch {patch}")
                saved += 1
            else:
                print("no win rate data found")
        except HTTPError as e:
            print(f"HTTP {e.code} -- skipped")
        except Exception as e:
            print(f"ERROR: {e} -- skipped")

        time.sleep(DELAY)

        if i % 20 == 0:
            print(f"  checkpoint ({i}/{total})")

    print(f"\nDone. {saved}/{total} win rates saved to winrates.db")


if __name__ == "__main__":
    main()
