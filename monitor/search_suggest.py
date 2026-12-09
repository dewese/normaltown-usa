#!/usr/bin/env python3
"""Credential-free search demand: Google autocomplete for our topics, checked against our posts.

Stands in for Search Console until the Google setup is done. Google's public autocomplete
endpoint shows what people actually type; this expands a few seed phrases (seed, seed + a..z,
question prefixes), then flags each suggestion as covered or a gap by comparing its words with
our post titles and slugs.

Standard library only. Run from the repo root:
    python3 monitor/search_suggest.py            # writes monitor/private/reports/search-suggest-<date>.md
    python3 monitor/search_suggest.py --print    # also prints the gap list
"""
import datetime
import json
import pathlib
import re
import string
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "monitor" / "private" / "reports"

SEEDS = {
    "crowdhealth": ["crowdhealth", "crowd health", "is crowdhealth", "does crowdhealth", "crowdhealth vs",
                    "can crowdhealth", "how does crowdhealth"],
    "health costs": ["health sharing", "health insurance alternatives", "aca subsidy", "cash price for",
                     "how to negotiate a hospital bill", "hsa", "fsa"],
    "bitcoin": ["river bitcoin", "how to buy bitcoin", "is bitcoin", "bitcoin for beginners",
                "bitcoin savings", "bitcoin self custody"],
}
EXPAND_ALPHA = {"crowdhealth", "crowd health"}  # only the core brand gets the a..z sweep
STOP = set("a an and the to of for in on is it vs does do can how what with my i you your are be at or by from".split())
# Navigational searches we never need a post for.
SKIP = re.compile(r"\b(login|log in|careers|jobs|phone number|customer service|address|located|app download|stock price)\b")


def suggest(q):
    url = "https://suggestqueries.google.com/complete/search?client=firefox&q=" + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) normaltown-monitor"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))[1]
    except Exception:
        return []


def our_posts():
    posts = []
    for pub in sorted(ROOT.glob("Posts/*/*/*/publish.md")):
        t = pub.read_text(encoding="utf-8")
        slug = re.search(r"URL slug\*\*\s*\|\s*`([^`]+)`", t)
        title = re.search(r"Title tag\*\*\s*\|\s*`([^`]+)`", t)
        date = "/".join(pub.parts[-4:-1])
        posts.append({"date": date, "slug": slug.group(1) if slug else "",
                      "title": title.group(1) if title else t.splitlines()[0]})
    return posts


def words(s):
    s = s.lower().replace("crowd health", "crowdhealth").replace("-", " ")
    return {w for w in re.findall(r"[a-z0-9$]+", s) if w not in STOP}


def best_match(query, posts):
    q = words(query)
    if not q:
        return None, 0.0
    best, score = None, 0.0
    for p in posts:
        pw = words(p["title"] + " " + p["slug"])
        s = len(q & pw) / len(q)
        if s > score:
            best, score = p, s
    return best, score


def main():
    today = datetime.date.today().isoformat()
    posts = our_posts()
    found = {}
    for topic, seeds in SEEDS.items():
        for seed in seeds:
            queries = [seed] + ([f"{seed} {c}" for c in string.ascii_lowercase] if seed in EXPAND_ALPHA else [])
            for q in queries:
                for s in suggest(q):
                    s = s.strip().lower()
                    if s and not SKIP.search(s):
                        found.setdefault(s, topic)
                time.sleep(0.3)
    rows = []
    for q, topic in sorted(found.items(), key=lambda kv: (kv[1], kv[0])):
        p, score = best_match(q, posts)
        rows.append((topic, q, score, p))
    gaps = [r for r in rows if r[2] < 0.75]
    lines = [f"# Search suggestions — {today}", "",
             "Google autocomplete for our topics (no login needed). **Gap** = no post title/slug shares at "
             "least 3/4 of the words. Autocomplete shows what people type, not how many; treat it as demand "
             "direction, and pick the gaps that fit the site.", "",
             f"{len(rows)} suggestions, {len(gaps)} gaps, {len(posts)} posts checked.", ""]
    for topic in SEEDS:
        lines += [f"## {topic.title()}", "", "| Search | Status | Closest post |", "|---|---|---|"]
        for t, q, score, p in rows:
            if t != topic:
                continue
            status = "covered" if score >= 0.75 else "**gap**"
            closest = f"/p/{p['slug']}/ ({p['date']})" if p and score > 0 else "none"
            lines.append(f"| {q} | {status} | {closest} |")
        lines.append("")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"search-suggest-{today}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}: {len(rows)} suggestions, {len(gaps)} gaps")
    if "--print" in sys.argv:
        for t, q, score, p in gaps:
            print(f"  [{t}] {q}")


if __name__ == "__main__":
    main()
