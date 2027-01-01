#!/usr/bin/env python3
"""
Normaltown USA - static site generator (zero dependencies, Python 3 stdlib only).

The "machine": reads finished posts from Posts/<YYYY>/<MM>/<DD>/ and the site
copy in site/, then writes a complete static website to dist/.

Publishing a new post = drop its folder in Posts/ (article.md + publish.md
+ one .png), run `python3 build.py`, commit, push. Cloudflare Pages serves dist/.

SEO / GEO features (all automatic, driven by the post files):
  * JSON-LD on every page: WebSite + Organization, BlogPosting + BreadcrumbList
    on posts, FAQPage wherever a post (or the FAQ page) has question headings,
    Person on the About page, CollectionPage on topic hubs.
  * "In short" answer box: a `> ` blockquote right after the title in article.md.
  * FAQ: a `## Questions ...` section in article.md whose `### ` headings are the
    questions; each becomes visible content AND FAQPage schema.
  * Topic hubs (/money/, /health/, /bitcoin/), related posts, prev/next links,
    author box, visible published + updated dates, reading time, heading anchors.
  * llms.txt + llms-full.txt, RSS with full text, sitemap with lastmod,
    Cloudflare `_headers`, 404 page, absolute internal links normalised.

Brand (locked): canvas #0F0F0F (never #000), text #FFFFFF, accent teal #4FC7B4,
Manrope for body/UI type. Logo = the SVG lockup in brand/logo/ (Montserrat ExtraBold,
outlined to paths, so no logo font is loaded). Visualize-Value aesthetic: one idea,
lots of negative space.
"""

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "Posts"
SITE_DIR = ROOT / "site"
LOGO_DIR = ROOT / "brand" / "logo"   # SVG logo lockup + icon; copied to dist/assets/
PARTNER_LOGO_DIR = ROOT / "brand" / "partners"   # square partner logos; copied to dist/assets/partners/
DIST = ROOT / "dist"

SITE_NAME = "Normaltown USA"
SITE_TAGLINE = "Keep more of your paycheck, and pay less for health care"
SITE_URL = "https://www.normaltownusa.com"
HOME_TITLE = "Normaltown USA: Plain-English Money and Health Help for Regular People"
HOME_DESC = ("Keep more of your paycheck and pay less for health care. Plain-English help "
             "with money, medical bills, health insurance, health sharing, and bitcoin.")
AUTHOR = "David Dewese"
AUTHOR_FIRST = "David"
AUTHOR_URL = f"{SITE_URL}/about/"
AUTHOR_BIO = ("Normal guy with a full-time job, wife, and kids. Spent twenty years pursuing "
              "music and creative ventures before starting a family. Sharing tips and tricks "
              "on how to thrive while living on an artist's income. Not a financial advisor.")
# The referral links, recorded here for reference; the pages that use them link directly.
AFFILIATE_URL = "https://www.joincrowdhealth.com/?referral_code=NORMAL"
RIVER_URL = "https://river.com/signup?r=EYL3QNCO"
# Any outbound link to one of these hosts is marked rel="nofollow sponsored"
# and names the company in the page's "mentions" schema.
AFFILIATE_PARTNERS = (("joincrowdhealth.com", "CrowdHealth", "https://www.joincrowdhealth.com/"),
                      ("river.com", "River", "https://river.com/"))
AFFILIATE_HOSTS = tuple(h for h, _, _ in AFFILIATE_PARTNERS)
CONTACT_EMAIL = "normaltownusa@gmail.com"
GA_ID = "G-8MJ82YYL8M"   # Google Analytics 4 measurement ID; set to "" to drop the tag
KEAK_ID = "3464"         # Keak A/B testing + conversion pixel (keak.com); set to "" to drop it

# "Updated" dates: a commit that touches more than this many articles at once is a
# site-wide edit (a template or wording pass), not a content update, and is ignored.
MASS_EDIT_FILES = 3

MONTHS = ["", "January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

# Date-gated publishing: a post whose folder date is in the future is written
# but NOT published until that day. Rebuild (or the daily cron) to release it.
# Use Eastern time so posts release on the brand's clock, not the CI server's UTC.
try:
    from zoneinfo import ZoneInfo
    TODAY = datetime.now(ZoneInfo("America/New_York")).date()
except Exception:
    TODAY = date.today()

# Topic hubs. Key = category slug; "name" is the pill label on cards.
CATEGORIES = {
    "money": {
        "name": "Money",
        "title": "Money for Normal People",
        "blurb": "Why you feel broke on a decent income, where it leaks out, and small moves that actually help.",
        "page_title": "Money for Normal People: Budgets, Raises, Debt, and Leaks Explained Plainly",
        "description": ("Plain-English money help for working families: why you feel broke on a good income, money leaks, credit card interest, simple budgets, and your raise."),
        "intro": ("You work hard, you pay your bills, and the account still looks the same at the "
                  "end of the month. These posts explain why, in normal words, and give you one "
                  "small move at a time. No spreadsheets, no shame."),
    },
    "health": {
        "name": "Health",
        "title": "Health Insurance, Medical Bills, and Health Sharing",
        "blurb": "Why medical bills surprise you, how to pay less for care, and an honest look at health sharing.",
        "page_title": "Medical Bills, Health Insurance, and Health Sharing Explained in Plain English",
        "description": ("Why insurance still leaves big bills, how deductibles and HSAs work, how to get a cash price or negotiate a hospital bill, and an honest look at CrowdHealth."),
        "intro": ("A medical bill is the biggest money leak most families have. It's a money problem "
                  "wearing a lab coat. These posts explain how the system actually works, how to pay "
                  "less for care, and what health sharing is (my family of four uses CrowdHealth, "
                  "and I'll always tell you its honest limits)."),
    },
    "bitcoin": {
        "name": "Bitcoin",
        "title": "Bitcoin and the Dollar, Explained Calmly",
        "blurb": "Why the dollar loses value and where bitcoin fits as savings, not gambling.",
        "page_title": "Bitcoin for Normal People: Saving, Not Gambling, Explained Calmly",
        "description": ("Plain-English bitcoin for families: why the dollar loses value, where bitcoin fits as savings, buying your first $20, wallets, keys, and price swings."),
        "intro": ("This is the quiet corner of the internet on bitcoin. No hype, no price predictions. "
                  "Just why money loses value over time, why something hard to make holds its value, "
                  "and how a normal family can save a small amount in bitcoin without losing sleep."),
    },
}

# Slugs that belong in the Bitcoin hub even if publish.md still says "Money".
BITCOIN_SLUGS = {
    "is-bitcoin-saving-or-gambling", "what-scarce-means-for-your-money",
    "your-first-20-in-bitcoin", "the-dollars-slow-leak",
    "why-hard-to-make-money-holds-its-value", "a-little-each-week-beats-betting-it-all",
    "why-i-dont-try-to-time-the-price", "bitcoins-wild-price-swings-explained-calmly",
    "who-gets-the-new-money-first", "not-your-keys-what-it-means",
    "what-is-a-bitcoin-wallet", "how-much-is-too-much-sizing-a-small-bet",
}

# The /crowdhealth/ hub lists every live CrowdHealth post, grouped by the question a
# reader came with (Search Console brief, Nov 2026). A CrowdHealth post missing from
# these lists still shows up, under the last heading, so new posts never fall off.
CH_HUB_GROUPS = [
    ("What it costs", [
        "crowdhealth-cost", "the-real-monthly-cost-of-health-sharing", "the-all-in-yearly-cost-side-by-side",
        "a-healthy-familys-year-on-health-sharing", "the-500-you-pay-vs-the-deductible-you-dont",
        "high-deductible-plan-vs-health-sharing", "health-sharing-vs-cobra", "health-sharing-for-early-retirees",
        "health-sharing-for-the-self-employed", "where-the-crowds-money-goes",
        "why-the-crowdhealth-bill-climbs-at-year-end", "crowdhealth-longevity-discount", "crowdhealth-2027-changes",
        "crowdhealth-black-swan", "why-my-500-cushion-lives-in-cash", "crowdhealth-fold-bitcoin-savings",
        "open-enrollment-before-you-auto-renew", "crowdhealth-vs-obamacare-aca-subsidy",
        "crowdhealth-promo-code", "how-does-crowdhealth-make-money", "crowdhealth-member-commitment",
        "crowdhealth-hsa", "crowdhealth-taxes-1095"]),
    ("Pre-existing conditions and what's eligible", [
        "crowdhealth-pre-existing-conditions", "pre-existing-conditions-and-health-sharing",
        "what-crowdhealth-doesnt-cover", "crowdhealth-dental", "six-routine-visits-one-covered",
        "the-fine-print-that-catches-new-members", "health-sharing-and-prescriptions",
        "having-a-baby-on-crowdhealth", "crowdhealth-therapy",
        "crowdhealth-annual-wellness", "crowdhealth-diabetes",
        "crowdhealth-physical-therapy", "crowdhealth-prescriptions"]),
    ("Real member stories", [
        "cancer-a-few-months-after-joining", "his-heart-stopped-for-four-minutes", "the-240000-nicu-bill",
        "one-heart-procedure-three-prices", "toddler-medevac-30000-in-bills", "the-freak-accident",
        "the-35000-appendix-that-cost-500", "kidney-stones-funded-in-under-two-weeks",
        "two-hernia-surgeries-two-different-stories", "a-new-hip-for-500", "the-48000-quote-that-became-9190",
        "the-10000-bill-the-crowd-never-saw", "broken-bones-on-crowdhealth", "torn-knees-and-sprained-ankles",
        "tonsils-ear-tubes-and-other-kid-surgeries", "the-mri-that-took-two-weeks",
        "blood-work-262-last-year-36-this-year", "sick-on-a-sunday", "what-a-month-of-member-stories-taught-me"]),
    ("Bills, negotiation, and collections", [
        "how-one-health-event-gets-paid", "how-a-big-hospital-bill-gets-paid-without-insurance",
        "how-members-vote-to-fund-bills", "what-a-care-advocate-actually-does", "health-sharing-and-the-er",
        "the-er-bill-one-phone-call", "when-the-hospital-wont-negotiate", "the-paperwork-is-real",
        "when-the-bill-is-under-500", "crowdhealth-member-tools", "sick-season-on-crowdhealth",
        "hurt-over-the-holidays", "crowdhealth-year-end-checklist",
        "crowdhealth-serious-diagnosis", "crowdhealth-app", "crowdhealth-urgent-care"]),
    ("Is it legit, and is it right for you?", [
        "crowdhealth-review", "is-crowdhealth-legit", "what-the-critics-say-about-crowdhealth",
        "what-is-health-sharing", "is-health-sharing-legit", "health-sharing-myths-vs-facts",
        "health-sharing-vs-insurance-honest-trade-offs", "can-you-trust-health-sharing-with-a-big-bill",
        "what-if-the-crowd-doesnt-fund-your-bill", "what-the-health-sharing-numbers-say",
        "switching-to-health-sharing-first-90-days", "why-bitcoiners-like-crowdhealth",
        "crowdhealth-states", "crowdhealth-and-insurance-at-the-same-time", "how-to-cancel-crowdhealth",
        "crowdhealth-at-65-medicare", "is-crowdhealth-christian", "crowdhealth-requirements",
        "crowdhealth-open-enrollment", "crowdhealth-pros-and-cons",
        "health-insurance-alternatives", "crowdhealth-alternatives"]),
]
CH_HUB_MARKER = "<!-- crowdhealth-index -->"
CH_QUESTIONS_MARKER = "<!-- crowdhealth-questions -->"


def is_crowdhealth_post(title, body_md):
    return (title + body_md).count("CrowdHealth") >= 3


def crowdhealth_questions_md(posts):
    """Every question answered in a live CrowdHealth post, linked to its answer, for
    /crowdhealth/questions/. New posts add theirs by themselves; repeats show once."""
    by_slug = {p["slug"]: p for p in posts if p["is_ch"]}
    grouped = {s for _, ss in CH_HUB_GROUPS for s in ss}
    groups = [(h, [by_slug[s] for s in ss if s in by_slug]) for h, ss in CH_HUB_GROUPS]
    groups.append(("More questions", [p for p in posts if p["is_ch"] and p["slug"] not in grouped]))
    seen, out = set(), []
    for heading, items in groups:
        rows = []
        for p in items:
            ids = {plain_text(re.sub(r"<[^>]+>", "", html.unescape(t))): i
                   for i, t in re.findall(r'<h3 id="([^"]+)">(.*?)</h3>', p["body_html"])}
            for q, _ in p["faqs"]:
                key = re.sub(r"[^a-z0-9 ]", "", q.lower())
                if key in seen or q not in ids:
                    continue
                seen.add(key)
                rows.append(f"- [{q}](/p/{p['slug']}/#{ids[q]})")
        if rows:
            out += [f"## {heading}", ""] + rows + [""]
    return "\n".join(out)


def crowdhealth_index_md(posts):
    """Markdown for the grouped list of every live CrowdHealth post on /crowdhealth/."""
    by_slug = {p["slug"]: p for p in posts}
    listed, out = set(), []
    for i, (heading, slugs) in enumerate(CH_HUB_GROUPS):
        items = [by_slug[s] for s in slugs if s in by_slug]
        if i == len(CH_HUB_GROUPS) - 1:
            items += [p for p in posts if p["is_ch"] and p["slug"] not in listed
                      and p["slug"] not in {s for _, ss in CH_HUB_GROUPS for s in ss}]
        if not items:
            continue
        listed.update(p["slug"] for p in items)
        out += [f"### {heading}", ""] + [f"- [{p['title']}](/p/{p['slug']}/)" for p in items] + [""]
    return "\n".join(out)

# ----------------------------------------------------------------------------
# Minimal, controlled Markdown -> HTML (only the subset our articles use).
# ----------------------------------------------------------------------------

INTERNAL_ABS = re.compile(r'https?://(?:www\.)?normaltownusa\.com(/[^\s)"]*)?')

# Slugs of posts that exist but aren't published yet (future-dated). Links to
# them are rendered as plain text until the post goes live, so nothing 404s.
UNPUBLISHED = set()


def normalise_url(url):
    """Absolute links to our own site become root-relative, with a trailing slash
    on directory URLs (avoids a redirect hop on Cloudflare)."""
    m = INTERNAL_ABS.fullmatch(url.strip())
    if m:
        path = m.group(1) or "/"
        if not path.endswith("/") and "." not in path.rsplit("/", 1)[-1] and "#" not in path:
            path += "/"
        return path
    return url


NEW_TAB = '<span class="sr-only"> (opens in a new tab)</span>'


def _inline(text):
    """Escape HTML, then apply inline markdown: links, bold, italic, code."""
    text = html.escape(text, quote=False)

    def link(m):
        label, url = m.group(1), normalise_url(m.group(2))
        um = re.match(r'^/p/([^/#?]+)/?', url)
        if um and um.group(1) in UNPUBLISHED:
            return label
        safe_url = html.escape(url, quote=True)
        attrs = ""
        if url.startswith("http"):
            rel = ("noopener nofollow sponsored" if any(h in url for h in AFFILIATE_HOSTS)
                   else "noopener")
            attrs = f' target="_blank" rel="{rel}"'
        if attrs:
            label += NEW_TAB
        return f'<a href="{safe_url}"{attrs}>{label}</a>'
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', link, text)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    text = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'(?<![*\w])\*([^*\n]+)\*(?![*\w])', r'<em>\1</em>', text)
    return text


def plain_text(md):
    """Markdown -> plain text (for schema answers, descriptions, llms-full)."""
    t = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', md)
    t = re.sub(r'[*`_]', '', t)
    t = re.sub(r'\s+', ' ', t)
    return t.strip()


def slugify(title):
    s = title.lower()
    s = re.sub(r'&', ' and ', s)
    s = re.sub(r'[^a-z0-9]+', '-', s)
    return s.strip('-')


def heading_id(text, used):
    base = slugify(plain_text(text))[:60].strip('-') or "section"
    hid, n = base, 2
    while hid in used:
        hid, n = f"{base}-{n}", n + 1
    used.add(hid)
    return hid


def strip_email_cta(md):
    """Drop a trailing email-style CTA block: a final '---' followed by inbox/list copy."""
    lines = md.split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip() == "---":
            tail = "\n".join(lines[i + 1:]).lower()
            if any(k in tail for k in ("inbox", "normaltown usa list", "join the")):
                lines = lines[:i]
            break
    return "\n".join(lines)


def md_to_html(md, drop_email_cta=True, ids=None):
    """Convert an article body (title line already removed) to HTML blocks."""
    if drop_email_cta:
        md = strip_email_cta(md)
    lines = md.split("\n")
    used = ids if ids is not None else set()

    blocks = []
    buf = []

    def flush_para():
        if buf:
            joined = " ".join(l.strip() for l in buf).strip()
            if joined:
                blocks.append(f"<p>{_inline(joined)}</p>")
            buf.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush_para()
        elif stripped == "---":
            flush_para()
            blocks.append('<hr class="rule">')
        elif CTA_BLOCK.match(stripped):
            flush_para()
            blocks.append(cta_block(CTA_BLOCK.match(stripped).group(1)))
        elif CALC_LINE.match(stripped):
            flush_para()
            blocks.append(calculator_block(*[int(n) for n in CALC_LINE.match(stripped).groups() if n]))
        elif stripped.startswith(":::filter "):
            flush_para()
            blocks.append(filter_block(stripped[10:].strip()))
        elif PARTNER_OPEN.match(stripped):
            flush_para()
            header = PARTNER_OPEN.match(stripped).group(1)
            inner, i = [], i + 1
            while i < len(lines) and lines[i].strip() != ":::":
                inner.append(lines[i])
                i += 1
            blocks.append(partner_block(header, "\n".join(inner), used))
            i += 1
            continue
        elif stripped.startswith("### "):
            flush_para()
            t = stripped[4:].strip()
            blocks.append(f'<h3 id="{heading_id(t, used)}">{_inline(t)}</h3>')
        elif stripped.startswith("## ") or stripped.startswith("# "):
            flush_para()
            t = stripped.split(" ", 1)[1].strip()
            blocks.append(f'<h2 id="{heading_id(t, used)}">{_inline(t)}</h2>')
        elif stripped.startswith("> "):
            flush_para()
            q = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q.append(lines[i].strip().lstrip(">").strip())
                i += 1
            blocks.append(f"<blockquote><p>{_inline(' '.join(q))}</p></blockquote>")
            continue
        elif TABLE_ROW.match(stripped) and i + 1 < len(lines) and TABLE_RULE.match(lines[i + 1].strip()):
            flush_para()
            head = split_row(stripped)
            align = [cell_align(c) for c in split_row(lines[i + 1].strip())]
            i += 2
            body = []
            while i < len(lines) and TABLE_ROW.match(lines[i].strip()):
                body.append(split_row(lines[i].strip()))
                i += 1
            blocks.append(table_block(head, align, body))
            continue
        elif re.match(r'^[-*] ', stripped):
            flush_para()
            items = []
            while i < len(lines) and re.match(r'^[-*] ', lines[i].strip()):
                items.append(f"<li>{_inline(lines[i].strip()[2:].strip())}</li>")
                i += 1
            blocks.append("<ul>" + "".join(items) + "</ul>")
            continue
        elif re.match(r'^\d+\. ', stripped):
            flush_para()
            items = []
            while i < len(lines) and re.match(r'^\d+\. ', lines[i].strip()):
                item_text = re.sub(r'^\d+\. ', '', lines[i].strip())
                items.append(f"<li>{_inline(item_text)}</li>")
                i += 1
            blocks.append("<ol>" + "".join(items) + "</ol>")
            continue
        else:
            buf.append(line)
        i += 1
    flush_para()
    return "\n".join(blocks)


PARTNER_OPEN = re.compile(r'^:::partner\s+(.+)$')

# Comparison tables. The whole point of the site is putting two options side by side, so
# a pipe table has to render as a table and not as a row of stray pipes.
TABLE_ROW = re.compile(r'^\|.*\|$')
TABLE_RULE = re.compile(r'^\|[\s:|-]+\|$')


def split_row(line):
    """Cells of a pipe row, without the leading and trailing pipe."""
    return [c.strip() for c in line.strip().strip("|").split("|")]


def cell_align(rule):
    """`:---`, `---:` and `:---:` in the divider row become a text-align."""
    left, right = rule.startswith(":"), rule.endswith(":")
    if left and right:
        return "center"
    if right:
        return "right"
    return ""


def table_block(head, align, body):
    def cells(row, tag):
        out = []
        for n, cell in enumerate(row):
            a = align[n] if n < len(align) else ""
            style = f' style="text-align:{a}"' if a else ""
            out.append(f"<{tag}{style}>{_inline(cell)}</{tag}>")
        return "".join(out)

    rows = "".join(f"<tr>{cells(r, 'td')}</tr>" for r in body)
    return ('<div class="table-wrap"><table>'
            f"<thead><tr>{cells(head, 'th')}</tr></thead>"
            f"<tbody>{rows}</tbody></table></div>")


def partner_block(header, inner_md, ids):
    """Render one `:::partner` block on the Resources page as a card.

    Fields: `Name | Kind | logo file | url | button label | disclosure line`.

    Layout notes worth keeping: the kind sits *above* the logo, so the card reads as our
    note about them rather than as their ad. The logo is deliberately NOT a link -- one
    affiliate link per card, at the bottom, so nobody reaches the offer without passing
    the honest limits first. Logos are sized per file (see `.mark-*` in the CSS) because
    matching two wordmarks on box height leaves their letters different sizes.
    """
    parts = [x.strip() for x in header.split("|")]
    while len(parts) < 6:
        parts.append("")
    name, kind, logo, url, cta, note = parts[:6]

    rel = ("noopener nofollow sponsored" if any(h in url for h in AFFILIATE_HOSTS)
           else "noopener")
    safe_url = html.escape(url, quote=True)

    logo_path = PARTNER_LOGO_DIR / logo if logo else None
    if logo_path and logo_path.exists() and logo_path.suffix == ".svg":
        # Inlined, not <img>: the wordmark's text is `currentColor`, so it flips with the
        # theme instead of needing a second file per logo per theme.
        mark = inline_svg(logo_path, cls=f"partner-mark mark-{logo_path.stem}", label=name)
    else:
        mark = html.escape(name)

    kind_html = f'<p class="partner-kind">{html.escape(kind)}</p>' if kind else ""
    head = (f'<div class="partner-head">{kind_html}'
            f'<h3 id="{heading_id(name, ids)}">{mark}</h3></div>')

    foot = ""
    if url and cta:
        # The disclosure sits ABOVE the button on purpose. The FTC asks for it to be
        # unavoidable *before* the click, and a reader who has already clicked has not
        # really been told. It reads more honest to a human for the same reason.
        foot = (f'<div class="partner-cta">'
                + (f'<p class="partner-note">{_inline(note)}</p>' if note else "")
                + f'<a class="btn" href="{safe_url}" target="_blank" rel="{rel}">'
                f'{html.escape(cta)}{NEW_TAB}</a>'
                + "</div>")
    return f'<div class="partner">{head}{honest_sections(inner_md, ids)}{foot}</div>'


def inline_svg(path, cls="", label=None, extra=""):
    """Drop an SVG straight into the HTML so `currentColor` works.

    The logos carry `fill="currentColor"` for their text and `var(--brand-mark)` for
    their accent, which is how one file serves both the light and the dark theme. Neither
    resolves through `<img src>`, because an external SVG has no access to the page's
    colours, so these have to be inlined.
    """
    svg = path.read_text(encoding="utf-8").strip()
    svg = re.sub(r'<\?xml[^>]*\?>\s*', '', svg)
    attrs = []
    if cls:
        attrs.append(f'class="{html.escape(cls, quote=True)}"')
    if label:
        attrs.append(f'role="img" aria-label="{html.escape(label, quote=True)}"')
    else:
        attrs.append('aria-hidden="true" focusable="false"')
    if extra:
        attrs.append(extra)
    return svg.replace("<svg", "<svg " + " ".join(attrs), 1)


def svg_size(path):
    """`width`/`height` attributes off an SVG, so the browser reserves the space.

    Without them the mark renders 0px wide until it loads and pops in sideways, and these
    two are the page's conversion imagery.
    """
    head = path.read_text(encoding="utf-8")[:400]
    w = re.search(r'\bwidth="(\d+(?:\.\d+)?)"', head)
    h = re.search(r'\bheight="(\d+(?:\.\d+)?)"', head)
    return f'width="{w.group(1)}" height="{h.group(1)}"' if w and h else ""


def honest_sections(inner_md, ids):
    """Body of a partner card, with a `### Label` section pulled out as the honest block.

    The honest limits are the reason the page is trustworthy, so they get a label and a
    rule instead of reading as one more paragraph in a wall of them.
    """
    head, _, tail = inner_md.partition("\n### ")
    body = md_to_html(head, drop_email_cta=False, ids=ids)
    if not tail:
        return body
    label, _, rest = tail.partition("\n")
    return (body + f'<div class="partner-honest">'
            f'<p class="partner-honest-label">{html.escape(label.strip())}</p>'
            f'{md_to_html(rest, drop_email_cta=False, ids=ids)}</div>')


# CrowdHealth's published 2027 prices, used by `:::calculator`. Check them with OFFER_POINTS.
# The crowd limits are per member under 55, per member 55 to 64, and for any household of 4 or more.
CALC_LINE = re.compile(r'^:::calculator(?: (\d) (\d))?$')
CALC_PRICES = {"fee": 65, "under55": 140, "over55": 280, "family4": 420, "promo": 99}


def calculator_block(under55=4, over55=0):
    """`:::calculator`, or `:::calculator 0 2` to open on 0 people under 55 and 2 over -- works out a household's monthly CrowdHealth cost in the browser."""
    opts = lambda n: "".join(f'<option value="{i}"{" selected" if i == n else ""}>{i}</option>' for i in range(9))
    data = " ".join(f'data-{k}="{v}"' for k, v in CALC_PRICES.items())
    return f"""<div class="calc" role="group" aria-labelledby="calc-title" {data}>
        <p class="calc-title" id="calc-title">What would your family pay?</p>
        <noscript><p>Turn on JavaScript to use the calculator, or use the prices on this page.</p></noscript>
        <div class="calc-in">
          <label for="calc-a">People under 55, kids included</label><select id="calc-a">{opts(under55)}</select>
          <label for="calc-b">People 55 to 64</label><select id="calc-b">{opts(over55)}</select>
          <label for="calc-i">What you pay for insurance now, each month (optional)</label>
          <span class="calc-money"><span aria-hidden="true">$</span><input id="calc-i" type="text" inputmode="numeric" autocomplete="off"></span>
        </div>
        <div class="calc-out" aria-live="polite"></div>
        <p class="calc-note">2027 prices, before a small transaction fee. You also pay the first $500 of each health event ($3,000 for a pregnancy). It&rsquo;s not insurance, and funding isn&rsquo;t guaranteed.</p>
        <p class="calc-go"><a class="btn" href="{html.escape(OFFER_URL, quote=True)}" target="_blank" rel="noopener nofollow sponsored">{html.escape(OFFER_BUTTON)}{NEW_TAB}</a> <span>Paid link. I earn $250 per person who joins and stays 3 months.</span></p>
      </div>
      <script>(function(){{var c=document.querySelector('.calc');if(!c)return;var d=c.dataset,q=function(s){{return c.querySelector(s)}},m=function(n){{return '$'+Math.round(n).toLocaleString('en-US')}};
      function go(){{var a=+q('#calc-a').value,b=+q('#calc-b').value,n=a+b,o=q('.calc-out');if(!n){{o.innerHTML='<p>Pick at least one person.</p>';return}}
      var fee=n*d.fee,crowd=n>=4?+d.family4:a*d.under55+b*d.over55,max=fee+crowd,ins=parseFloat(q('#calc-i').value.replace(/[^0-9.]/g,''))||0;
      var h='<p><span>First 3 months with code NORMAL ($'+d.promo+' each)</span><strong>'+m(n*d.promo)+' a month</strong></p><p><span>After that, the most any month can be</span><strong>'+m(max)+'</strong></p><p class="calc-small">That&rsquo;s '+m(fee)+' in fees, plus up to '+m(crowd)+' for other members&rsquo; bills. Many months come in lower.</p>';
      if(ins){{var s=(ins-max)*12;h+=s>0?'<p class="calc-save">Even if every month hit the limit, that&rsquo;s '+m(s)+' a year less than your insurance bill.</p>':'<p class="calc-save">At the monthly limit, this wouldn&rsquo;t beat your insurance bill. Insurance may be the better deal for you.</p>'}}
      o.innerHTML=h}}
      c.addEventListener('input',go);c.addEventListener('change',go);go()}})();</script>"""


def filter_block(label):
    """`:::filter Label` -- a search box that narrows the list items below it on the page."""
    return f"""<div class="qfilter"><label for="qf">{html.escape(label)}</label><input id="qf" type="search" autocomplete="off"><p class="qf-count" role="status"></p></div>
      <script>(function(){{var i=document.getElementById('qf'),b=document.querySelector('.qfilter'),out=b.querySelector('.qf-count');
      function go(){{var w=i.value.toLowerCase().split(/\\s+/).filter(Boolean),n=0,all=b.parentNode.querySelectorAll('li');
      all.forEach(function(l){{var t=l.textContent.toLowerCase(),ok=w.every(function(x){{return t.indexOf(x)>-1}});l.hidden=!ok;if(ok)n++}});
      b.parentNode.querySelectorAll('ul').forEach(function(u){{var any=u.querySelector('li:not([hidden])');u.hidden=!any;var h=u.previousElementSibling;if(h&&h.tagName==='H2')h.hidden=!any}});
      out.textContent=w.length?(n?n+(n===1?' question':' questions')+' found':'Nothing matches. Try a shorter word, or send me your question.'):all.length+' questions answered so far'}}
      document.addEventListener('DOMContentLoaded',go);i.addEventListener('input',go)}})();</script>"""


CTA_BLOCK = re.compile(r'^:::cta\s+(.+)$')


def cta_block(spec):
    """`:::cta /contact/ | Label` -- the outline button for our own offers.

    The filled accent button is reserved for the partner links, so our own asks read as a second tier
    instead of competing with them.
    """
    parts = [x.strip() for x in spec.split("|")]
    url = parts[0] if parts else ""
    label = parts[1] if len(parts) > 1 else ""
    if not url or not label:
        return ""
    return (f'<p class="own-cta"><a class="btn-ghost" href="{html.escape(url, quote=True)}">'
            f'{html.escape(label)}</a></p>')


def extract_short_answer(body_md):
    """A `> ` blockquote right after the title (before any heading) is the
    'In short' answer. Returns (answer_markdown or None, body_without_it)."""
    lines = body_md.split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and lines[i].strip().startswith("> "):
        q = []
        j = i
        while j < len(lines) and lines[j].strip().startswith(">"):
            q.append(lines[j].strip().lstrip(">").strip())
            j += 1
        rest = lines[:i] + lines[j:]
        return " ".join(q).strip(), "\n".join(rest)
    return None, body_md


SOURCES_HEADING = re.compile(r'^##\s+(sources|where i checked|references|further reading)\b', re.IGNORECASE)
SOURCE_ITEM = re.compile(r'^[-*]\s+(?:\[([^\]]+)\]\((https?://[^)\s]+)\)|<?(https?://\S+?)>?)\s*[:.,\u2014-]*\s*(.*)$')


def extract_sources(md):
    """A `## Sources` section whose items are `- [Label](url): note` is pulled out of
    the body and rendered as its own Sources box (and as `citation` in the schema).
    Returns ([(label, url, note)], body_without_the_section)."""
    sources, out, in_section = [], [], False
    for line in md.split("\n"):
        s = line.strip()
        if s.startswith("## ") or s.startswith("# "):
            in_section = bool(SOURCES_HEADING.match(s))
            if in_section:
                continue
        if in_section:
            if s == "---":          # the trailing disclaimer rule ends the section
                in_section = False
                out.append(line)
                continue
            m = SOURCE_ITEM.match(s)
            if m:
                url = m.group(2) or m.group(3)
                label = (m.group(1) or re.sub(r'^https?://(www\.)?', '', url).rstrip('/')).strip()
                sources.append((label, url.strip(), m.group(4).strip().rstrip('.')))
            continue                # intro sentences inside the section are not rendered
        out.append(line)
    return sources, "\n".join(out)


FAQ_HEADING = re.compile(r'^##\s+.*(question|faq|people ask)', re.IGNORECASE)


def extract_faqs(md, every_h3=False):
    """Return [(question, answer_plain_text)] from `### ` headings.
    By default only inside a `## Questions ...` style section; with every_h3
    the whole document's ### headings count (used for the FAQ page)."""
    faqs = []
    in_section = every_h3
    q, ans = None, []

    def close():
        nonlocal q, ans
        if q and ans:
            faqs.append((plain_text(q), plain_text(" ".join(ans))))
        q, ans = None, []

    for line in md.split("\n"):
        s = line.strip()
        if s.startswith("## ") or s.startswith("# "):
            close()
            in_section = every_h3 or bool(FAQ_HEADING.match(s))
        elif s.startswith("### "):
            close()
            if in_section:
                q = s[4:].strip()
        elif q is not None:
            if s == "---":
                close()
            elif s:
                ans.append(s)
    close()
    return faqs


# ----------------------------------------------------------------------------
# Parsing posts
# ----------------------------------------------------------------------------

def _row_value(text, label):
    """Pull a value cell from a markdown table row whose first cell matches label."""
    pat = re.compile(r'^\|[^|]*' + re.escape(label) + r'[^|]*\|\s*(.+?)\s*\|',
                     re.IGNORECASE | re.MULTILINE)
    m = pat.search(text)
    if not m:
        return None
    val = m.group(1).strip()
    bt = re.search(r'`([^`]+)`', val)
    val = bt.group(1) if bt else val.strip("`")
    val = re.sub(r'\*?\(\s*\d+\s*chars?\s*\)\*?', '', val)
    val = re.sub(r'\*\*(.+?)\*\*', r'\1', val)
    val = val.strip().strip("`").strip()
    return val or None


def classify(pub_category, title, slug):
    if slug in BITCOIN_SLUGS:
        return "bitcoin"
    c = (pub_category or "").strip().lower()
    if c in CATEGORIES:
        return c
    text = (title + " " + slug).lower()
    if "bitcoin" in text:
        return "bitcoin"
    health = ("health", "insur", "deductible", "hsa", "sharing", "medical",
              "blood test", "crowd", "bill", "hospital", "advocate", "cobra", "er")
    if any(k in text for k in health):
        return "health"
    return "money"


def git_modified(path):
    """Date of the last commit touching path, or None (no git / shallow clone)."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", str(path)],
                             capture_output=True, text=True, cwd=ROOT, timeout=10).stdout.strip()
        return date.fromisoformat(out) if out else None
    except Exception:
        return None


_ARTICLE_HISTORY = None


def load_facts():
    """site/facts.txt: `name: value` lines, the numbers shared across the whole site."""
    facts = {}
    for line in (SITE_DIR / "facts.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            name, _, value = line.partition(":")
            if not value.strip():
                raise SystemExit(f"site/facts.txt: no value on the line: {line}")
            facts[name.strip()] = value.strip()
    return facts


_FACTS = None


def read_md(path):
    """Read a post or page, swapping each {{name}} for its value in site/facts.txt.
    An unknown name stops the build, so a typo never reaches the live site."""
    global _FACTS
    if _FACTS is None:
        _FACTS = load_facts()

    def value(m):
        if m.group(1) not in _FACTS:
            raise SystemExit(f"{path}: {m.group(0)} is not in site/facts.txt")
        return _FACTS[m.group(1)]
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", value, path.read_text(encoding="utf-8"))


def article_history():
    """{repo-relative article path: [(commit date, was_created_here, n_articles_in_commit), ...]}
    newest first, from a single git call. Empty when git/history is unavailable."""
    global _ARTICLE_HISTORY
    if _ARTICLE_HISTORY is not None:
        return _ARTICLE_HISTORY
    _ARTICLE_HISTORY = {}
    try:
        out = subprocess.run(["git", "log", "--format=%x00%cs", "--name-status", "--", "Posts/*/article.md"],
                             capture_output=True, text=True, cwd=ROOT, timeout=20).stdout
    except Exception:
        return _ARTICLE_HISTORY
    for chunk in out.split("\x00")[1:]:
        lines = [l for l in chunk.split("\n") if l.strip()]
        if not lines:
            continue
        try:
            d = date.fromisoformat(lines[0].strip())
        except ValueError:
            continue
        files = []
        for l in lines[1:]:
            cells = l.split("\t")
            if len(cells) >= 2:
                files.append((cells[-1], cells[0].startswith("A")))
        for path, added in files:
            _ARTICLE_HISTORY.setdefault(path, []).append((d, added, len(files)))
    return _ARTICLE_HISTORY


def article_modified(article, pub, pub_date):
    """When a post was last substantively updated. An explicit `| Updated | YYYY-MM-DD |`
    row in publish.md wins. Otherwise: the newest commit that edited this article on its
    own, skipping the commit that created it and any commit touching many articles at
    once (a site-wide wording or template pass). Falls back to the publish date."""
    explicit = _row_value(pub, "Updated")
    if explicit:
        try:
            return max(date.fromisoformat(explicit.strip()[:10]), pub_date)
        except ValueError:
            pass
    rel = article.relative_to(ROOT).as_posix()
    for d, added, n in article_history().get(rel, []):
        if added or n > MASS_EDIT_FILES:
            continue
        return max(d, pub_date)
    return pub_date


def load_posts(include_future=False):
    posts = []
    # First pass: which slugs are written ahead but not yet live?
    UNPUBLISHED.clear()
    for article in POSTS_DIR.glob("*/*/*/article.md"):
        parts = article.parent.parts
        if date(int(parts[-3]), int(parts[-2]), int(parts[-1])) > TODAY and not include_future:
            pub_file = article.parent / "publish.md"
            pub = read_md(pub_file) if pub_file.exists() else ""
            UNPUBLISHED.add(_row_value(pub, "slug") or "")
    for article in sorted(POSTS_DIR.glob("*/*/*/article.md")):
        folder = article.parent
        parts = folder.parts
        y, m, d = int(parts[-3]), int(parts[-2]), int(parts[-1])
        pub_date = date(y, m, d)
        if pub_date > TODAY and not include_future:
            continue  # future-dated: written ahead, not published yet
        raw = read_md(article)

        title = folder.name
        body_md = raw
        for idx, line in enumerate(raw.split("\n")):
            if line.startswith("# "):
                title = line[2:].strip()
                body_md = "\n".join(raw.split("\n")[idx + 1:])
                break
        body_md = strip_email_cta(body_md)

        pub_file = folder / "publish.md"
        pub = read_md(pub_file) if pub_file.exists() else ""

        slug = _row_value(pub, "slug") or slugify(title)
        subtitle = _row_value(pub, "Subtitle")
        meta = _row_value(pub, "Meta description")
        title_tag = _row_value(pub, "Title tag")
        if title_tag and title_tag.strip().lower() == title.strip().lower():
            title_tag = None

        short, body_md = extract_short_answer(body_md)
        sources, body_md = extract_sources(body_md)

        first_para = ""
        for para in body_md.split("\n\n"):
            p = para.strip()
            if p and not p.startswith("#") and p != "---" and not p.startswith(">"):
                first_para = re.sub(r'\s+', ' ', p)
                break
        if not meta:
            src = plain_text(short or first_para)
            meta = (src[:157] + "...") if len(src) > 160 else src

        alt = None
        am = re.search(r'[Aa]lt text[:*\s]+`?([^`\n|]+)`?', pub)
        if am:
            alt = am.group(1).strip().strip("`").strip()
        if not alt:
            alt = title

        png = next(iter(sorted(folder.glob("*.png"))), None)
        # The vector twin of the hero carries its own light/dark stylesheet, so it is what
        # the page shows. The PNG stays behind as the share image, where an SVG would not
        # be accepted. brand/theme-hero-svgs.py redraws it in the light palette.
        svg = next(iter(sorted(folder.glob("*.svg"))), None)
        ids = set()
        body_html = md_to_html(body_md, drop_email_cta=False, ids=ids)
        words = len(plain_text(body_md).split())
        modified = article_modified(article, pub, pub_date)
        # dict.fromkeys, not set: dedupes but keeps the order the links appear in
        # the article, so related_posts() is stable across builds (set iteration
        # order varies per process with Python's hash randomisation).
        links = list(dict.fromkeys(
            re.findall(r'\]\((?:https?://(?:www\.)?normaltownusa\.com)?/p/([^/)#]+)', body_md)))

        posts.append({
            "date": pub_date,
            "modified": modified,
            "title": title,
            "title_tag": title_tag,
            "slug": slug,
            "url": f"{SITE_URL}/p/{slug}/",
            "subtitle": subtitle,
            "meta": meta,
            "short": short,
            "sources": sources,
            "preview": first_para,
            "alt": alt,
            "png": png,
            "png_name": png.name if png else None,
            "svg": svg,
            "svg_name": svg.name if svg else None,
            "body_md": body_md,
            "body_html": body_html,
            "faqs": extract_faqs(body_md),
            "words": words,
            "minutes": max(1, round(words / 220)),
            "links": links,
            "is_ch": is_crowdhealth_post(title, body_md),
            "category": classify(_row_value(pub, "Category"), title, slug),
        })
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts


# ----------------------------------------------------------------------------
# Templates
# ----------------------------------------------------------------------------

CSS = """
:root{
  /* Pale water, brand green, and its blue-side neighbours (2026-12-31). Every text pair is
     checked against WCAG 2.1 AA on its own background; the accessibility statement promises
     AA, so nothing here is by eye. brand/theme-hero-svgs.py carries the same values for the
     illustrations: change both together. */
  --canvas:#F4FAFA; --ink:#0B2F35; --accent:#0E6F63; --accent-hover:#0B5F55;
  --accent-ink:#FFFFFF; --warm:#225F88; --brand-mark:#0E6F63;
  --muted:#43626A; --faint:rgba(11,47,53,.16);
  --panel:#DCEEEE; --measure:40rem;
  --band:#0E6F63; --band-2:#0F697C; --band-3:#225F88; --foot:#0A3630;
  --aqua:#9ADDE0; --shadow:rgba(6,40,44,.5); --pill:#FFFFFF; --bar:4.75rem;
  --serif:Fraunces,Georgia,'Times New Roman',serif;
  color-scheme:light dark;
}
/* Dark theme: the same colours at night. */
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    --canvas:#0A1C20; --ink:#EAF6F6; --accent:#4FC7B4; --accent-hover:#6FD8C7;
    --accent-ink:#0A1C20; --warm:#8CC4EA; --brand-mark:#4FC7B4;
    --muted:#A3BFC2; --faint:rgba(234,246,246,.16);
    --panel:#12292F; --band:#0B4A44; --foot:#071417; --shadow:rgba(0,0,0,.6); --pill:#17343B;
  }
}
:root[data-theme="dark"]{
  --canvas:#0A1C20; --ink:#EAF6F6; --accent:#4FC7B4; --accent-hover:#6FD8C7;
  --accent-ink:#0A1C20; --warm:#8CC4EA; --brand-mark:#4FC7B4;
  --muted:#A3BFC2; --faint:rgba(234,246,246,.16);
  --panel:#12292F; --band:#0B4A44; --foot:#071417; --shadow:rgba(0,0,0,.6); --pill:#17343B;
}
/* Coloured areas (home hero, topic cards, footer) re-point the same variables, so
   the logo, links, buttons and focus rings inside them follow without rules of their own. */
.home-hero,.home-ask li a,.home-letter,.site-foot{
  --ink:#F0F9F9; --muted:#DCEFEE; --accent:#BDEBED; --accent-hover:#F0F9F9; --accent-ink:#0A3630;
  --warm:#BDEBED; --brand-mark:var(--aqua); --faint:rgba(240,249,249,.24); color:var(--ink)}
.home-hero,.home-letter{background:var(--band)}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%; scroll-padding-top:calc(var(--bar) + 1rem)}
@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}
@media (prefers-reduced-motion:reduce){*{transition:none !important}}
body{
  margin:0; background:var(--canvas); color:var(--ink);
  font-family:Manrope,'Helvetica Neue',Arial,sans-serif;
  font-size:18px; line-height:1.7; font-weight:400;
  -webkit-font-smoothing:antialiased;
}
a{color:var(--accent); text-decoration:none}
a:hover{text-decoration:underline}
/* links inside running text get an underline so color is not the only cue (WCAG 1.4.1) */
.body a,.short-answer a,.hub-link a,.hero p a,.lede a,.post-cta a,.tile p a,.author-box a,.sources a,.toc a,
.contact-form .fine a,.site-foot .disclaimer a{text-decoration:underline; text-underline-offset:.15em}
:focus-visible{outline:2px solid var(--accent); outline-offset:2px}
.sr-only{position:absolute; width:1px; height:1px; padding:0; margin:-1px; overflow:hidden; clip:rect(0,0,0,0); white-space:nowrap; border:0}
img{max-width:100%; height:auto; display:block}
.wrap{width:100%; max-width:64rem; margin:0 auto; padding:0 1.5rem}
.skip{position:absolute; left:-999px; top:0; background:var(--accent); color:var(--accent-ink); padding:.5rem 1rem}
.skip:focus{left:1rem; z-index:30}

/* header: a floating pill that stays put while the page scrolls under it. The header is a
   see-through strip of fixed height (--bar); the .wrap inside is the pill, and the phone
   menu grows out of it over the page instead of pushing the page down. */
.site-head{position:sticky; top:0; z-index:20; height:var(--bar); padding:.75rem 1rem 0; pointer-events:none}
.site-head .wrap{display:flex; align-items:center; justify-content:space-between; gap:0 1rem;
  min-height:3.75rem; max-width:61rem; padding:.4rem .7rem .4rem 1.5rem; pointer-events:auto;
  background:var(--pill); border:1px solid var(--faint); border-radius:1.875rem;
  box-shadow:0 14px 30px -14px var(--shadow)}
.brand{display:flex; align-items:center; flex:none}
.brand:hover{text-decoration:none}
.brand .brand-logo{height:28px; width:auto; display:block; color:var(--ink)}
/* Headline serif. A geometric sans in every slot reads like a product; a warm serif on
   the headlines reads like a person wrote it, which is the whole positioning. */
.hero h1,.page h1,.article-head h1,.body h2,.body h3,.post-card h2,.post-card h3,
.tile h2,.tile h3,.topic h3,.post-cta h2,.contact-form h2{
  font-family:var(--serif); font-weight:600; font-variation-settings:"SOFT" 8,"WONK" 1}
.hero h1,.page h1,.article-head h1{font-weight:700}
nav.main{display:flex; gap:.1rem; font-size:.95rem; font-weight:600}
nav.main a{color:var(--muted); padding:.4rem .75rem; border-radius:999px; white-space:nowrap}
nav.main a:hover,nav.main a[aria-current]{color:var(--ink); background:var(--panel); text-decoration:none}
.menu-btn{display:none; background:none; border:0; border-radius:999px;
  color:var(--ink); padding:.7rem; cursor:pointer; line-height:0}
.menu-btn svg{width:24px; height:24px; display:block}
.menu-btn .x{display:none}
.site-head.open .menu-btn .bars{display:none}
.site-head.open .menu-btn .x{display:block}
@media (max-width:920px){
  .menu-btn{display:block}
  nav.main{display:none; flex-basis:100%; flex-direction:column; padding:.4rem 0 .5rem;
    margin-left:-.8rem; max-height:calc(100vh - 6rem); overflow-y:auto}
  nav.main a{padding:.55rem .8rem; font-size:1.05rem}
  .site-head.open .wrap{flex-wrap:wrap}
  .site-head.open nav.main{display:flex}
  /* no JavaScript: the menu is always open, so it scrolls away with the page */
  .menu-btn[hidden]{display:none}
  .menu-btn[hidden]~nav.main{display:flex; max-height:none}
  .site-head:has(.menu-btn[hidden]){position:static; height:auto}
  .site-head:has(.menu-btn[hidden]) .wrap{flex-wrap:wrap}
}

/* hero */
.hero{padding:4.5rem 0 2.5rem; border-bottom:1px solid var(--faint)}
.hero h1{font-size:clamp(2rem,5vw,3.1rem); line-height:1.08; letter-spacing:-.03em;
  font-weight:800; margin:0 0 1rem; max-width:22ch}
.hero p{font-size:1.2rem; color:var(--muted); margin:0 0 .8rem; max-width:52ch}
.hero p.promise{color:var(--ink); font-size:1.05rem; max-width:60ch}
.hero .accent{color:var(--accent)}
.hero.has-photo .wrap{display:grid; grid-template-columns:minmax(0,1fr) 16rem; gap:3rem; align-items:center}
.hero-photo{margin:0; width:16rem; justify-self:end; isolation:isolate}
.hero-photo img{display:block; width:100%; height:auto; border-radius:14px; background:var(--panel);
  border:1px solid var(--faint);
  box-shadow:12px 12px 0 -1px var(--canvas), 12px 12px 0 0 var(--accent)}
.hero-photo figcaption{margin:1.6rem 0 0; color:var(--muted); font-size:.9rem;
  line-height:1.5; display:flex; gap:.6rem; align-items:baseline}
.hero-photo figcaption::before{content:""; flex:none; width:.5rem; height:.5rem;
  border-radius:50%; background:var(--accent); transform:translateY(-.05rem)}
@media (max-width:820px){
  .hero.has-photo .wrap{grid-template-columns:1fr; gap:1.6rem}
  .hero-photo{width:11rem; justify-self:start; order:-1}
  .hero-photo img{box-shadow:9px 9px 0 -1px var(--canvas), 9px 9px 0 0 var(--accent)}
  .hero-photo figcaption{margin-top:1.2rem}
}

/* section headings + topic tiles */
.section-title{font-size:1.15rem; color:var(--ink); font-weight:600; letter-spacing:-.01em;
  margin:0 0 1rem}
.featured{padding:2.5rem 0 1rem}
.tiles{display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1rem; margin:0 0 1rem}
.tile{display:block; padding:1.2rem 1.3rem; border:1px solid transparent; border-radius:18px;
  background:var(--panel); color:var(--ink)}
.tile:hover{text-decoration:none; border-color:var(--accent)}
.tile h2,.tile h3{margin:0 0 .3rem; font-size:1.15rem; font-weight:800; letter-spacing:-.01em}
.tile p{margin:0; color:var(--muted); font-size:.95rem}
.tile .count{color:var(--accent); font-size:.88rem; font-weight:600; }
.tile h2 a,.tile h3 a{color:var(--ink)}
.tile h2 a:hover,.tile h3 a:hover{color:var(--accent); text-decoration:none}
.tile .start{margin:.9rem 0 0; padding-top:.8rem; border-top:1px solid var(--faint); font-size:.92rem}
.tile .start span{display:block; color:var(--muted); font-size:.85rem; font-weight:600;
  margin-bottom:.15rem}
.tile .start a{color:var(--ink); font-weight:700}
.tile .start a:hover{color:var(--accent); text-decoration:none}
@media (max-width:720px){.tiles{grid-template-columns:1fr}}
.topics-title{font-size:1.15rem; font-weight:600; color:var(--ink); margin:0 0 1rem; letter-spacing:-.01em}
.topics{display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1rem; margin:0 0 1rem}
.topic{padding:1.1rem 1.3rem 1.2rem; border-radius:14px; background:var(--panel); border-top:3px solid var(--accent)}
.topic h3{margin:0 0 .45rem; font-size:1.12rem; font-weight:800; letter-spacing:-.01em; line-height:1.3}
.topic h3 a{color:var(--ink)}
.topic h3 a:hover{color:var(--accent); text-decoration:none}
.topic p{margin:0; color:var(--muted); font-size:.92rem; line-height:1.5}
.topic p a{color:var(--ink); font-weight:600; text-decoration:underline; text-underline-offset:.18em; text-decoration-color:var(--accent)}
.topic p a:hover{color:var(--accent)}
@media (max-width:720px){.topics{grid-template-columns:1fr}}

/* homepage: "kitchen table" layout. --hand is loaded on the homepage only (HOME_FONT). */
.home{--hand:'Gochi Hand','Segoe Print','Bradley Hand',cursive}
/* the home hero's green runs up behind the floating header */
.home .site-head{margin-bottom:calc(-1 * var(--bar))}
.home-hero{border-top:var(--bar) solid var(--band)}
.home :is(.home-popular,.home-ask,.home-us,.home-latest,.home-letter) h2{font-family:var(--serif); font-weight:600; font-variation-settings:"SOFT" 50,"WONK" 1;
  font-size:clamp(1.75rem,3.8vw,2.6rem); line-height:1.12; letter-spacing:-.02em; margin:0 0 .7rem; text-wrap:balance}
.home-lede{font-size:1.12rem; line-height:1.6; color:var(--muted); margin:0 0 1.9rem; max-width:44ch}
.btn-soft{display:inline-block; font-weight:700; color:var(--accent-ink); background:var(--aqua); border:1.5px solid var(--aqua);
  border-radius:999px; padding:.8rem 1.6rem; line-height:1.2}
.btn-soft:hover{background:var(--ink); border-color:var(--ink); color:var(--accent-ink); text-decoration:none}

.home-hero{padding:2.5rem 0 0; overflow:hidden}
.home-hero .wrap{display:grid; grid-template-columns:minmax(0,1.25fr) minmax(0,1fr); gap:3rem; align-items:end}
.home-copy{padding-bottom:3.5rem}
.home-hero .hello{font-family:var(--hand); font-size:2.4rem; line-height:1; color:var(--warm); margin:0 0 .8rem}
.home-hero h1{font-family:var(--serif); font-weight:600; font-variation-settings:"SOFT" 50,"WONK" 1;
  font-size:clamp(2.2rem,5vw,3.5rem); line-height:1.06; letter-spacing:-.02em; margin:0 0 1.2rem; text-wrap:balance}
.home-hero h1 .accent{color:var(--accent)}
.home-copy>p:not(.hello){font-size:1.12rem; line-height:1.6; color:var(--muted); margin:0 0 1.7rem; max-width:48ch}
.home-copy>.home-actions:not(.hello){display:flex; gap:1rem 1.5rem; align-items:center; flex-wrap:wrap; margin:0}
.home-actions .quiet{color:var(--ink); font-weight:600; text-decoration:underline; text-underline-offset:.2em; padding:.6rem 0}
.home-face{position:relative; width:100%; max-width:24rem; margin:0 auto}
.home-face::before{content:""; position:absolute; left:4%; right:4%; bottom:0; aspect-ratio:1/1.06;
  background:var(--aqua); border-radius:999px 999px 0 0}
.home-face img{position:relative; display:block; width:88%; height:auto; margin:0 auto}

.home-ask{padding:4.5rem 0}
.home-ask ul{list-style:none; margin:0; padding:0; display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1.1rem}
.home-ask li{display:flex}
.home-ask li a{display:flex; flex-direction:column; justify-content:space-between; gap:2.4rem; width:100%;
  background:var(--band); border-radius:20px; padding:1.6rem 1.5rem 1.5rem}
.home-ask li:nth-child(2) a{background:var(--band-2)}
.home-ask li:nth-child(3) a{background:var(--band-3)}
.home-ask li a:hover{text-decoration:none; box-shadow:0 14px 28px -14px var(--shadow)}
.home-ask .q{font-family:var(--serif); font-weight:600; font-size:1.6rem; line-height:1.18; letter-spacing:-.01em}
.home-ask .go{font-size:1rem; line-height:1.45; color:var(--muted)}
.home-ask .go u{color:var(--ink); font-weight:600; text-underline-offset:.18em}
.home-ask .hubs{margin:1.4rem 0 0; color:var(--muted)}
.home-ask .hubs a,.home-more a{background:none; color:var(--accent); font-weight:600; text-decoration:underline; text-underline-offset:.2em}

.home-us{background:var(--panel); padding:4.5rem 0 5rem}
.home-prints{display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:2rem; margin-top:2.4rem}
.home-us.one .wrap{display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:3.5rem; align-items:center}
.home-us.one .home-prints{display:block; margin:0 auto; width:100%; max-width:24rem}
.home-us.two .home-prints{grid-template-columns:repeat(2,minmax(0,22rem))}
.print{margin:0; background:#fff; color:#0B2F35; padding:.75rem .75rem 1rem; box-shadow:0 10px 26px -12px var(--shadow); transform:rotate(-1.6deg)}
.print:nth-child(2),.one .print{transform:rotate(1.2deg)}
.print:nth-child(3){transform:rotate(-.9deg)}
.print img,.print .slot{display:block; width:100%; height:auto; aspect-ratio:4/5; object-fit:cover}
.print .slot{display:grid; place-items:center; padding:1.2rem; text-align:center; background:#C2DFE1; font-weight:600}
.print figcaption{font-family:var(--hand); font-size:1.5rem; line-height:1.15; text-align:center; margin-top:.8rem}

.home-latest{padding:4.5rem 0}
.home-latest ul{list-style:none; margin:1.4rem 0 0; padding:0}
.home-latest li a{display:flex; flex-wrap:wrap; align-items:baseline; justify-content:space-between; gap:.2rem 2rem;
  padding:1.15rem 0; border-top:1px solid var(--faint); color:var(--ink)}
.home-latest .t{flex:1 1 24rem; font-family:var(--serif); font-weight:600; font-size:1.35rem; line-height:1.25}
.home-latest li a:hover{text-decoration:none}
.home-latest li a:hover .t{color:var(--accent); text-decoration:underline; text-underline-offset:.18em}
.home-latest .when{color:var(--muted); font-size:.95rem}
.home-more{margin:1.4rem 0 0}

.home-letter{padding:3.5rem 0 0; overflow:hidden}
.home-letter .wrap{display:grid; grid-template-columns:17rem minmax(0,1fr); gap:3.5rem; align-items:end}
.home-letter img{display:block; width:100%; height:auto}
.home-letter .say{padding-bottom:3.5rem}
.home-letter .home-lede{max-width:52ch}
.home-letter .bye{font-family:var(--hand); font-size:2.1rem; line-height:1.1; margin:1.5rem 0 0}
@media (max-width:820px){
  .home-hero .wrap,.home-us.one .wrap,.home-letter .wrap{grid-template-columns:minmax(0,1fr); gap:2rem}
  .home-copy,.home-letter .say{padding-bottom:0}
  .home-face{max-width:19rem}
  .home-ask,.home-latest{padding:3.2rem 0}
  .home-us{padding:3.2rem 0 3.6rem}
  .home-ask ul{grid-template-columns:minmax(0,1fr)}
  .home-ask li a{gap:1.4rem}
  .home-prints,.home-us.two .home-prints{grid-template-columns:minmax(0,1fr); max-width:21rem; margin:2rem auto 0}
  .home-letter img{order:2; width:15rem; margin:0 auto}
}

/* post list */
.list{padding:2rem 0 4rem}
.post-card{display:block; padding:1.6rem 0; border-bottom:1px solid var(--faint);
  color:var(--ink)}
.post-card:hover{text-decoration:none}
.post-card:hover h2,.post-card:hover h3{color:var(--accent)}
.post-card .meta{font-size:.88rem; color:var(--muted); font-weight:500; margin-bottom:.5rem;
  display:flex; gap:.7rem; align-items:center; flex-wrap:wrap}
/* Bitcoin pages use the same teal accent as the rest of the site (David, 2026-11-02). */
.table-wrap{overflow-x:auto; margin:1.6rem 0; -webkit-overflow-scrolling:touch}
.body table{border-collapse:collapse; width:100%; font-size:.95rem; line-height:1.5}
.body table th,.body table td{padding:.6rem .8rem; text-align:left; vertical-align:top;
  border-bottom:1px solid var(--faint)}
.body table thead th{font-size:.72rem; color:var(--muted); font-weight:700; border-bottom:2px solid var(--faint)}
.body table tbody tr:last-child td{border-bottom:none}
.body table tbody tr:nth-child(even){background:var(--panel)}
.tag{color:var(--accent); border:1px solid var(--faint); border-radius:999px;
  padding:.1rem .65rem; font-size:.8rem; font-weight:600}
a.tag:hover{border-color:var(--accent); text-decoration:none}
.post-card h2,.post-card h3{font-size:1.5rem; line-height:1.2; letter-spacing:-.02em;
  font-weight:800; margin:0 0 .35rem; transition:color .15s}
.post-card p{margin:0; color:var(--muted); font-size:1rem; max-width:60ch}

.more{margin:1.5rem 0 0; font-weight:700}
.page .tiles{margin-top:.2rem}

/* article */
.article{padding:2.5rem 0 4rem}
.crumbs{margin:0 0 1.4rem; font-size:.82rem; color:var(--muted)}
.crumbs ol{list-style:none; margin:0; padding:0; display:flex; gap:.5rem; flex-wrap:wrap}
.crumbs li+li::before{content:"\\203A"; content:"\\203A" / ""; margin-right:.5rem; color:var(--muted)}
.crumbs a{color:var(--muted)}
.crumbs a:hover{color:var(--ink)}
.article-head{max-width:var(--measure); margin:0 auto 2rem}
.article-head .meta{font-size:.9rem; color:var(--muted); font-weight:500; margin-bottom:.9rem;
  display:flex; gap:.7rem; align-items:center; flex-wrap:wrap}
.article-head .meta a{color:var(--muted)}
.article-head .meta a:hover{color:var(--ink)}
.article-head h1{font-size:clamp(1.9rem,4.5vw,2.7rem); line-height:1.12;
  letter-spacing:-.03em; font-weight:800; margin:0 0 .6rem}
.article-head .subtitle{font-size:1.25rem; color:var(--muted); margin:0}
.hub-link{max-width:var(--measure); margin:0 auto 1rem; font-size:.95rem; color:var(--muted)}
.short-answer{max-width:var(--measure); margin:0 auto 2rem; padding:1.2rem 1.4rem;
  border-left:3px solid var(--accent); background:var(--panel); border-radius:0 14px 14px 0}
.short-answer .label{display:flex; align-items:center; gap:.6rem; font-family:var(--serif); font-style:italic; font-size:1.05rem; font-weight:600;
  color:var(--accent); margin-bottom:.5rem}
.short-answer .avatar{width:36px; height:36px; border-radius:50%; border:2px solid var(--accent); flex:none}
.short-answer p{margin:0; font-size:1.05rem}
.hero-img{max-width:var(--measure); margin:0 auto 2.5rem; border-radius:14px;
  overflow:hidden; background:var(--panel); border:1px solid var(--faint)}
.body{max-width:var(--measure); margin:0 auto}
.body h2{font-size:1.45rem; letter-spacing:-.02em; font-weight:800;
  margin:2.4rem 0 .6rem; line-height:1.25}
.body h3{font-size:1.15rem; font-weight:700; margin:1.8rem 0 .4rem}
.body p{margin:0 0 1.15rem}
.body ul,.body ol{margin:0 0 1.15rem; padding-left:1.2rem}
.body li{margin:.3rem 0}
.body strong{font-weight:700}
.body code{background:var(--panel); padding:.1rem .35rem; border-radius:5px;
  font-size:.9em}
.body blockquote{margin:0 0 1.15rem; padding:.2rem 0 .2rem 1.1rem; border-left:3px solid var(--accent);
  color:var(--muted)}
.body blockquote p{margin:0}
.body hr.rule{border:none; height:1px; background:var(--faint); margin:2.2rem 0}
.body h2:target,.body h3:target{color:var(--accent)}

/* partner cards + CTAs on the Resources page */
.partner{max-width:var(--measure); margin:0 0 1.25rem; padding:1.75rem;
  border:1px solid var(--faint); border-radius:16px; background:var(--panel)}
.partner-head{margin:0 0 1.5rem}
.body .partner-kind{margin:0 0 .6rem; font-size:.8rem; color:var(--muted); font-weight:700}
/* the logo row is a fixed height and each mark is sized to match the other's cap
   height, so both cards' text starts at the same place and neither brand shouts */
.body .partner h3{margin:0; height:28px; display:flex; align-items:center;
  font-size:1.15rem; font-weight:800; line-height:1}
.partner-mark{display:block; height:auto; width:auto; max-width:100%}
.mark-crowdhealth-wordmark{height:18px}
.mark-river-wordmark{height:26px}
.body .partner-head + p{font-size:1.2rem; font-weight:600; line-height:1.5}
.body .partner p:last-of-type{margin-bottom:0}
.partner-honest{border-left:2px solid var(--faint); padding-left:1.1rem; margin:1.6rem 0 0}
.body .partner-honest-label{margin:0 0 .4rem; font-size:.8rem; color:var(--muted); font-weight:700}
.partner-cta{border-top:1px solid var(--faint); margin:1.6rem 0 0; padding-top:1.4rem}
.body .partner-cta a.btn{display:inline-block; font-weight:800; font-size:1rem;
  color:var(--accent-ink); background:var(--accent); border:1px solid var(--accent);
  border-radius:999px; padding:.85rem 1.6rem; text-decoration:none; line-height:1.2}
.body .partner-cta a.btn:hover{background:var(--accent-hover); border-color:var(--accent-hover); text-decoration:none}
.body .partner-note{margin:0 0 .9rem; font-size:.8rem; line-height:1.45; color:var(--muted)}
.body .own-cta{margin:1.4rem 0 0}
.body .own-cta a.btn-ghost{display:inline-block; font-weight:800; font-size:1rem;
  color:var(--accent); border:1px solid var(--accent); border-radius:999px;
  padding:.85rem 1.6rem; text-decoration:none; line-height:1.2}
.body .own-cta a.btn-ghost:hover{background:var(--accent); color:var(--accent-ink); text-decoration:none}
/* on the Resources page a section break has to beat a card break, so rule the headings */
.page-resources .body h2{margin-top:3.5rem}
.page-resources .body h2::before{content:""; display:block; height:1px;
  background:var(--faint); margin:0 0 1.6rem}
.page-resources .body h2:first-of-type{margin-top:2.4rem}
.page-resources .body h2:first-of-type::before{display:none}
@media (max-width:560px){
  .partner{padding:1.4rem 1.3rem}
  .body .partner h3{height:25px}
  .mark-crowdhealth-wordmark{height:16px}
  .mark-river-wordmark{height:23px}
}
@media (max-width:440px){
  .body .partner-cta a.btn,.body .own-cta a.btn-ghost{display:block; text-align:center;
    max-width:22rem}
}

/* the CrowdHealth offer card, its short repeat, and the homepage list */
.offer{max-width:var(--measure); margin:2.4rem 0; padding:1.6rem 1.7rem 1.7rem; border-radius:18px;
  background:var(--panel); border:2px solid var(--accent)}
.offer-head{display:flex; align-items:center; gap:.9rem; margin:0 0 .8rem}
.offer .avatar{width:48px; height:48px; border-radius:50%; border:2px solid var(--accent); flex:none}
.offer .offer-head h2{font-family:var(--serif); font-weight:600; font-variation-settings:"SOFT" 8,"WONK" 1;
  font-size:1.4rem; line-height:1.2; letter-spacing:-.02em; margin:0}
.offer p{margin:0 0 .9rem; font-size:1rem; line-height:1.6}
.offer p.offer-deal{font-size:1.15rem; line-height:1.45}
.offer ul{margin:0 0 1.1rem; padding-left:1.15rem; font-size:.97rem; line-height:1.55}
.offer li{margin:.4rem 0}
.offer p.offer-note,.offer-end p.offer-note{margin:0 0 .8rem; font-size:.85rem; line-height:1.45; color:var(--muted)}
.offer p.offer-go,.offer-end p.offer-go{margin:0; display:flex; flex-wrap:wrap; align-items:center; gap:.9rem 1.3rem}
.offer .offer-go a.btn,.offer-end .offer-go a.btn{display:inline-block; font-weight:800; font-size:1.05rem;
  color:var(--accent-ink); background:var(--accent); border:1px solid var(--accent); border-radius:999px;
  padding:.9rem 1.7rem; text-decoration:none; line-height:1.2; text-align:center}
.offer .offer-go a.btn:hover,.offer-end .offer-go a.btn:hover{background:var(--accent-hover); border-color:var(--accent-hover)}
.offer .offer-go a.quiet{font-size:.95rem; font-weight:600; text-decoration:underline; text-underline-offset:.2em}
.offer-end{max-width:var(--measure); margin:2.2rem 0; padding:1.3rem 1.5rem 1.4rem; border-radius:14px; background:var(--panel)}
.offer-end p{margin:0 0 .6rem; font-size:1rem; line-height:1.55}
.body .offer-line{margin:2rem 0 0; padding-top:1.2rem; border-top:1px solid var(--faint)}
.calc{max-width:var(--measure); margin:2rem 0; padding:1.4rem 1.5rem 1.5rem; border-radius:18px; background:var(--panel)}
.body .calc p{margin:0 0 .7rem}
.body .calc .calc-title{font-family:var(--serif); font-weight:600; font-size:1.4rem; line-height:1.2}
.calc-in{display:grid; grid-template-columns:1fr auto; gap:.8rem 1rem; align-items:center; margin:0 0 1rem}
.calc label,.qfilter label{font-weight:600; font-size:1rem; line-height:1.4}
.calc select,.calc input,.qfilter input{font:inherit; color:var(--ink); background:var(--canvas); border:1.5px solid var(--muted);
  border-radius:10px; padding:.55rem .7rem; min-height:44px}
.calc select{min-width:5rem}
.calc-money{display:flex; align-items:center; gap:.3rem}
.calc-money input{width:6rem}
.calc-out{padding:1rem 1.1rem .4rem; border-radius:12px; background:var(--canvas); margin:0 0 1rem}
.body .calc-out p{display:flex; flex-wrap:wrap; justify-content:space-between; gap:.1rem 1rem}
.calc-out strong{font-size:1.2rem; color:var(--accent)}
.body .calc .calc-small,.body .calc .calc-note{font-size:.9rem; line-height:1.5; color:var(--muted)}
.body .calc .calc-save{font-weight:700}
.body .calc .calc-go{margin:0; display:flex; flex-wrap:wrap; align-items:center; gap:.7rem 1.2rem}
.calc-go span{font-size:.85rem; color:var(--muted); line-height:1.4}
.body .calc-go a.btn{display:inline-block; font-weight:800; font-size:1.05rem; color:var(--accent-ink); background:var(--accent);
  border-radius:999px; padding:.9rem 1.7rem; text-decoration:none; line-height:1.2; text-align:center}
.body .calc-go a.btn:hover{background:var(--accent-hover)}
.body .calc-go a.btn span{color:inherit}
.qfilter{margin:1.5rem 0; display:grid; gap:.5rem; max-width:var(--measure)}
.qfilter input{width:100%; font-size:1.1rem}
.body .qf-count{margin:0; font-size:.95rem; color:var(--muted)}
.body [hidden]{display:none}
.home-popular{padding:3rem 0 1rem}
.home-popular ul{list-style:none; margin:0; padding:0; max-width:46rem}
.home-popular li{padding:.95rem 0; border-top:1px solid var(--faint)}
.home-popular li:last-child{border-bottom:1px solid var(--faint)}
.home-popular li a{font-family:var(--serif); font-weight:600; font-size:1.25rem; line-height:1.3; color:var(--ink)}
.home-popular li a:hover{color:var(--accent)}
.home-popular li span{display:block; margin-top:.2rem; color:var(--muted); font-size:.98rem; line-height:1.5}
.home-offer{padding:1rem 0 0}
.home-offer .offer{max-width:46rem; margin:1.4rem 0}
@media (max-width:560px){
  .offer{padding:1.3rem 1.2rem 1.4rem}
  .offer .offer-go a.btn,.offer-end .offer-go a.btn{display:block; width:100%}
}

/* table of contents (FAQ page) */
.toc{max-width:var(--measure); margin:0 0 2rem; padding:1rem 1.3rem; border:1px solid var(--faint); border-radius:14px;
  background:var(--panel); font-size:.95rem}
.toc strong{display:block; margin-bottom:.4rem; font-size:.78rem; color:var(--muted)}
.toc ol{margin:0; padding-left:1.2rem}
.toc li{margin:.15rem 0}

/* author box, related, pager, CTA */
.author-box{max-width:var(--measure); margin:2.5rem auto 0; padding:1.4rem 1.6rem;
  border:1px solid var(--faint); border-radius:14px; display:flex; gap:1.2rem; align-items:flex-start}
.author-box img{width:72px; height:72px; border-radius:50%; object-fit:cover; object-position:center 35%;
  flex:none; background:var(--faint); border:1px solid var(--faint)}
.author-box .name{font-weight:800; margin:0 0 .2rem; font-size:1rem}
.author-box p{margin:0; color:var(--muted); font-size:.95rem}
.related{max-width:var(--measure); margin:2.5rem auto 0}
.related h2{font-size:1.15rem; color:var(--ink); font-weight:600; letter-spacing:-.01em;
  margin:0 0 .6rem}
.related ul{list-style:none; margin:0; padding:0}
.related li{padding:.7rem 0; border-top:1px solid var(--faint)}
.related li:last-child{border-bottom:1px solid var(--faint)}
.related a{font-weight:700; color:var(--ink)}
.related a:hover{color:var(--accent); text-decoration:none}
.related span{display:block; color:var(--muted); font-size:.92rem}
.sources{max-width:var(--measure); margin:2.5rem auto 0}
.sources h2{font-size:1.15rem; color:var(--ink); font-weight:600; letter-spacing:-.01em;
  margin:0 0 .4rem}
.sources > p{margin:0 0 .6rem; color:var(--muted); font-size:.92rem}
.sources ol{margin:0; padding-left:1.25rem; font-size:.95rem}
.sources li{padding:.3rem 0; color:var(--muted)}
.sources a{font-weight:700; color:var(--ink)}
.sources a:hover{color:var(--accent)}
.pager{max-width:var(--measure); margin:2rem auto 0; display:flex; justify-content:space-between;
  gap:1rem; font-size:.95rem}
.pager a{color:var(--muted); max-width:48%}
.pager a:hover{color:var(--ink)}
.pager small{display:block; font-size:.85rem; }
.post-cta{max-width:var(--measure); margin:2.5rem auto 0; padding:1.8rem;
  border:1px solid var(--faint); border-radius:14px; background:var(--panel)}
.post-cta h2{margin:0 0 .4rem; font-size:1.2rem; font-weight:800; letter-spacing:-.01em}
.post-cta p{margin:0; color:var(--muted); font-size:1rem}

/* generic page */
.page{padding:3rem 0 4rem}
.page .body{max-width:var(--measure); margin-left:0; margin-right:0}
.page h1{font-size:clamp(1.9rem,4.5vw,2.6rem); letter-spacing:-.03em; font-weight:800;
  margin:0 0 1.4rem}
.page .lede{font-size:1.2rem; color:var(--muted); max-width:var(--measure); margin:-.6rem 0 1.8rem}

/* contact form */
.contact-form{max-width:var(--measure); margin:2rem 0 0; padding:1.6rem; border:1px solid var(--faint);
  border-radius:14px; background:var(--panel)}
.contact-form h2{margin:0 0 1rem; font-size:1.2rem; font-weight:800; letter-spacing:-.01em}
.contact-form label{display:block; font-size:.85rem; font-weight:700; color:var(--muted); margin:1rem 0 .35rem}
.contact-form label:first-of-type{margin-top:0}
.contact-form input,.contact-form select,.contact-form textarea{width:100%; font:inherit; color:var(--ink);
  background:var(--canvas); border:1px solid var(--faint); border-radius:10px; padding:.7rem .85rem}
.contact-form input:focus,.contact-form select:focus,.contact-form textarea:focus{outline:2px solid var(--accent); outline-offset:2px; border-color:var(--accent)}
.contact-form .required-note{margin:0 0 .4rem; font-size:.85rem; color:var(--muted)}
.contact-form textarea{min-height:9rem; resize:vertical}
.contact-form select{appearance:none; -webkit-appearance:none; background-image:linear-gradient(45deg,transparent 50%,var(--muted) 50%),linear-gradient(135deg,var(--muted) 50%,transparent 50%);
  background-position:calc(100% - 20px) 50%,calc(100% - 14px) 50%; background-size:6px 6px; background-repeat:no-repeat; padding-right:2.4rem}
.contact-form .hp{position:absolute; left:-9999px; width:1px; height:1px; overflow:hidden}
.contact-form button{margin-top:1.3rem; font:inherit; font-weight:800; color:var(--accent-ink); background:var(--accent);
  border:none; border-radius:999px; padding:.8rem 1.6rem; cursor:pointer}
.contact-form button:hover{filter:brightness(1.08)}
.contact-form .fine{margin:.9rem 0 0; font-size:.85rem; color:var(--muted)}

/* about page: text + family photo */
.about .wrap, .has-art .wrap{display:grid; grid-template-columns:minmax(0,1fr) 21rem; gap:3.5rem;
  align-items:start}
.about .body, .has-art .body{max-width:var(--measure)}
.about-photo{margin:.4rem 0 0; isolation:isolate}
.about-photo img{width:100%; border-radius:22px; background:var(--panel);
  transform:rotate(1.5deg); box-shadow:0 18px 40px -18px var(--shadow)}
.about-photo figcaption{margin:1.2rem 0 0; color:var(--muted); font-family:var(--serif);
  font-style:italic; font-size:1rem; line-height:1.5; text-align:center}
/* page art (Start Here, CrowdHealth, Resources, FAQ, Contact) uses the same frame */
.page-art{position:sticky; top:calc(var(--bar) + 1.5rem)}
.page-art figcaption .partner-mark{margin:.55rem auto 0}

@media (max-width:820px){
  .about .wrap, .has-art .wrap{grid-template-columns:1fr; gap:2.2rem}
  .about-photo{order:-1; max-width:20rem}
  .page-art{position:static; max-width:11rem}
  .about-photo figcaption{margin-top:1rem}
}

/* footer */
.site-foot{background:var(--foot); border-top:1px solid var(--faint); padding:2.5rem 0; color:var(--muted);
  font-size:.9rem}
.site-foot .wrap{display:flex; justify-content:space-between; gap:1rem; flex-wrap:wrap}
.site-foot a{color:var(--muted)}
.site-foot a:hover{color:var(--ink)}
.site-foot .disclaimer{width:100%; font-size:.82rem}

@media (max-width:640px){
  body{font-size:17px}
  .hero{padding:3rem 0 1.6rem}
  .brand .brand-logo{height:26px}
  .author-box{flex-direction:column}
}
@media (max-width:360px){.brand .brand-logo{height:22px}}
"""

MENU_SCRIPT = """<script>
(function(){var h=document.querySelector('.site-head'),b=h.querySelector('.menu-btn');if(!b)return;b.hidden=false;
function set(o){h.classList.toggle('open',o);b.setAttribute('aria-expanded',o);b.setAttribute('aria-label',o?'Close menu':'Open menu');}
b.addEventListener('click',function(){set(!h.classList.contains('open'));});
h.addEventListener('keydown',function(e){if(e.key==='Escape'&&h.classList.contains('open')){set(false);b.focus();}});
document.addEventListener('click',function(e){if(!e.target.closest('.site-head .wrap'))set(false);});})();
</script>"""

CSS_VERSION = hashlib.md5(CSS.encode("utf-8")).hexdigest()[:8]


def photo_v(filename):
    """`?v=<content hash>` for a photo in site/, or '' if it is not there.

    The photos keep stable filenames on purpose (/about/family.jpg and friends), and
    `_headers` tells browsers to hold anything under /about/ for 30 days. That combination
    means replacing a photo keeps serving the old one to every returning reader until the
    month is up. It is exactly what happened when the black-and-white portraits were
    swapped for colour: the stylesheet is versioned so the new palette appeared at once,
    the photos were not, so they stayed grey. Versioning by content makes a swap take
    effect immediately and costs nothing when nothing changed.
    """
    return file_v(SITE_DIR / filename)


def file_v(path):
    """`?v=<content hash>` for any file on disk, or '' if it is not there."""
    if not path or not path.exists():
        return ""
    return "?v=" + hashlib.md5(path.read_bytes()).hexdigest()[:8]

NAV = [("/start-here/", "Start Here"), ("/crowdhealth/", "CrowdHealth"), ("/blog/", "Blog"), ("/resources/", "Resources"),
       ("/faq/", "FAQ"), ("/about/", "About"), ("/contact/", "Contact")]


def fmt_date(d):
    return f'{MONTHS[d.month]} {d.day}, {d.year}'


def json_ld(data):
    txt = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{txt}</script>'


def org_schema():
    return {
        "@type": "Organization",
        "@id": f"{SITE_URL}/#organization",
        "name": SITE_NAME,
        "url": SITE_URL + "/",
        "logo": {"@type": "ImageObject", "url": f"{SITE_URL}/assets/og-default.png",
                 "width": 1200, "height": 630},
        "founder": {"@id": f"{SITE_URL}/#david"},
        "description": HOME_DESC,
        "contactPoint": {"@type": "ContactPoint", "contactType": "customer support",
                         "url": f"{SITE_URL}/contact/", "availableLanguage": "English"},
    }


def person_schema(full=False):
    p = {
        "@type": "Person",
        "@id": f"{SITE_URL}/#david",
        "name": AUTHOR,
        "url": AUTHOR_URL,
        "jobTitle": "Writer and founder, Normaltown USA",
        "description": AUTHOR_BIO,
        "image": f"{SITE_URL}/about/david-dewese-round.png",
        "worksFor": {"@id": f"{SITE_URL}/#organization"},
        "knowsAbout": ["personal finance for families", "medical bills", "health insurance",
                       "health sharing", "CrowdHealth", "cash prices for medical care",
                       "bitcoin as savings", "inflation"],
    }
    if full:
        p["mainEntityOfPage"] = AUTHOR_URL
    return p


def website_schema():
    return {
        "@type": "WebSite",
        "@id": f"{SITE_URL}/#website",
        "url": SITE_URL + "/",
        "name": SITE_NAME,
        "description": HOME_DESC,
        "publisher": {"@id": f"{SITE_URL}/#organization"},
        "inLanguage": "en-US",
    }


def keak_tag():
    """Keak pixel (A/B tests and conversion tracking), as Keak supplies it, before </head>."""
    if not KEAK_ID:
        return ""
    return (f'<script id="keak-script" src="https://script.keak.com/v1/{KEAK_ID}" '
            f'type="text/javascript" data-domain="{KEAK_ID}"></script>\n')


def ga_tag():
    """Google Analytics 4. Loads on every page; only reports from the real hostname so
    local previews don't show up as visits. Devices that opened /not-me/ carry a
    localStorage flag (nt_notrack) and never load the tag at all, so David's own
    computers and phone don't count as visits."""
    if not GA_ID:
        return ""
    return ("<script>(function(){var off=false;try{off=localStorage.getItem('nt_notrack')==='1';}catch(e){}"
            "if(off||/^(localhost|127\\.0\\.0\\.1)$/.test(location.hostname)||location.pathname.indexOf('/not-me/')===0)return;"
            "var s=document.createElement('script');s.async=true;"
            "s.src='https://www.googletagmanager.com/gtag/js?id=" + GA_ID + "';document.head.appendChild(s);"
            "window.dataLayer=window.dataLayer||[];window.gtag=function(){dataLayer.push(arguments);};"
            "gtag('js',new Date());gtag('config','" + GA_ID + "');})();</script>\n")


def click_tag():
    """Referral-click tracking. Every click on a CrowdHealth or River link records the
    partner, the spot on the page (in_text = before the --- rule, end_cta / disclaimer = after it,
    offer = the full offer card, calculator = the price calculator, offer_end = its short repeat, short_answer, sources,
    hub_link, author, site) and the page path, two ways:
      1. a GA4 event `referral_click` (when the GA tag is on), and
      2. a GET of /c/<partner>/<spot>/<page path>.gif. _redirects serves the 1x1 /c.gif for
         all of them. The request itself shows up in Cloudflare's request analytics, so clicks
         can be counted by partner, spot and page (the plan hides query strings, not paths) without a Google login (monitor/clicks.md explains the query).
    Skips local previews and devices that opened /not-me/, like the GA tag."""
    return ("<script>(function(){var off=false;try{off=localStorage.getItem('nt_notrack')==='1';}catch(e){}"
            "if(off||/^(localhost|127\\.0\\.0\\.1)$/.test(location.hostname))return;"
            "var spots=[['.offer','offer'],['.offer-end','offer_end'],['.calc','calculator'],['.short-answer','short_answer'],['.post-cta','end_cta'],['.sources','sources'],"
            "['.disclaimer','disclaimer'],['.hub-link','hub_link'],['.author-box','author'],"
            "['.body','in_text'],['.site-head','site'],['.site-foot','site']];"
            "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href]');if(!a)return;"
            "var h=a.hostname||'',p=/joincrowdhealth\\.com$/.test(h)?'crowdhealth':/(^|\\.)river\\.com$/.test(h)?'river':'';if(!p)return;"
            "var pos='page';for(var i=0;i<spots.length;i++){if(a.closest(spots[i][0])){pos=spots[i][1];break;}}"
            "if(pos==='in_text'){var hr=a.closest('.body').querySelector('hr.rule');"
            "if(hr&&(hr.compareDocumentPosition(a)&4))pos=a.closest('em')?'disclaimer':'end_cta';}"
            "var from=location.pathname;"
            "try{if(window.gtag)gtag('event','referral_click',{partner:p,link_position:pos,link_url:a.href,page_path:from});}catch(x){}"
            "try{fetch('/c/'+p+'/'+pos+(from.replace(/\\/+$/,'')||'/home')+'.gif',{keepalive:true,cache:'no-store'});}catch(x){}"
            "},true);})();</script>\n")


BRAND_LOGO = inline_svg(LOGO_DIR / "normaltown-logo.svg", cls="brand-logo",
                        label=SITE_NAME) if (LOGO_DIR / "normaltown-logo.svg").exists() else SITE_NAME


def layout(title, description, body, canonical, og_image=None, og_type="article",
           schema=None, current=None, extra_head="", og_size=None, page_title=None,
           section=None, body_class=""):
    desc = html.escape(description or SITE_TAGLINE, quote=True)
    ga = ga_tag() + click_tag()
    if page_title is None:
        page_title = title if title == SITE_NAME else f"{title} | {SITE_NAME}"
    og_image = og_image or f"{SITE_URL}/assets/og-default.png{file_v(SITE_DIR / 'og-default.png')}"
    w, h = og_size or ((1200, 630) if og_image.endswith("og-default.png") else (1200, 1200))
    og_img = html.escape(og_image, quote=True)
    nav_items = []
    for href, label in NAV:
        cur = ' aria-current="page"' if href == current else (' aria-current="true"' if href == section else "")
        nav_items.append(f'    <a href="{href}"{cur}>{label}</a>')
    nav = "\n".join(nav_items)
    graph = {"@context": "https://schema.org", "@graph": schema} if schema else None
    # The browser's own bar takes the colour at the top of the page: green on the home hero, canvas elsewhere.
    bar_light, bar_dark = ("#0E6F63", "#0B4A44") if "home" in body_class.split() else ("#F4FAFA", "#0A1C20")
    BODY_CLASS = f' class="{html.escape(body_class, quote=True)}"' if body_class else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script>if(/^[^.]+\.(workers|pages)\.dev$/.test(location.hostname)||location.hostname==="normaltownusa.com")location.replace("{SITE_URL}"+location.pathname+location.search+location.hash);</script>
{ga}<title>{html.escape(page_title)}</title>
<meta name="description" content="{desc}">
<meta name="author" content="{AUTHOR}">
<meta name="theme-color" content="{bar_light}" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="{bar_dark}" media="(prefers-color-scheme: dark)">
<link rel="canonical" href="{canonical}">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{html.escape(title, quote=True)}">
<meta property="og:description" content="{desc}">
<meta property="og:type" content="{og_type}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{og_img}">
<meta property="og:image:width" content="{w}">
<meta property="og:image:height" content="{h}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{html.escape(title, quote=True)}">
<meta name="twitter:description" content="{desc}">
<meta name="twitter:image" content="{og_img}">
{extra_head}<link rel="icon" type="image/svg+xml" href="/assets/normaltown-icon.svg{file_v(LOGO_DIR / "normaltown-icon.svg")}">
<link rel="alternate" type="application/rss+xml" title="{SITE_NAME}" href="/rss.xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Manrope:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/styles.css?v={CSS_VERSION}">
{json_ld(graph) if graph else ""}
{keak_tag()}</head>
<body{BODY_CLASS}>
<a class="skip" href="#main">Skip to content</a>
<header class="site-head"><div class="wrap">
  <a class="brand" href="/" aria-label="{SITE_NAME} home">{BRAND_LOGO}</a>
  <button class="menu-btn" type="button" aria-label="Open menu" aria-expanded="false" aria-controls="main-nav" hidden>
    <svg class="bars" aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
    <svg class="x" aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
  </button>
  <nav class="main" id="main-nav" aria-label="Main">
{nav}
  </nav>
</div></header>
<main id="main" tabindex="-1">
{body}
</main>
<footer class="site-foot"><div class="wrap">
  <span>&copy; {TODAY.year} {SITE_NAME}. {SITE_TAGLINE}.</span>
  <span><a href="/blog/">All posts</a> &middot; <a href="/money/">Money</a> &middot; <a href="/health/">Health</a> &middot; <a href="/bitcoin/">Bitcoin</a> &middot; <a href="/start-here/">Start Here</a> &middot; <a href="/resources/">Resources</a> &middot; <a href="/faq/">FAQ</a> &middot; <a href="/about/">About</a> &middot; <a href="/what-i-earn/">What I Earn</a> &middot; <a href="/how-i-keep-this-accurate/">Accuracy</a> &middot; <a href="/contact/">Contact</a> &middot; <a href="/accessibility/">Accessibility</a> &middot; <a href="/rss.xml">RSS</a></span>
  <p class="disclaimer">Written by {AUTHOR}. Nothing here is financial, medical, tax, or legal advice. <strong>Normaltown USA is not affiliated with, endorsed by, sponsored by, or employed by CrowdHealth, River, or anyone else named on this site.</strong> Some links pay me a referral bonus at no extra cost to you, and I publish <a href="/what-i-earn/">exactly what I earn</a>. CrowdHealth is not insurance, and nobody is legally required to pay your medical bill.</p>
</div></footer>
{MENU_SCRIPT}
</body>
</html>"""


POST_CTA = """<div class="post-cta">
  <h2>New here?</h2>
  <p>I&rsquo;m David, a dad of two little girls who spent twenty-five years making music and learned to thrive on an artist&rsquo;s income. Normaltown USA is how I help you keep more of your paycheck and pay less for health care, in plain English. <a href="/start-here/">Start here</a>, or read the <a href="/faq/">FAQ</a>.</p>
</div>"""


# ----------------------------------------------------------------------------
# The CrowdHealth offer card. Added when a page is rendered, never written into article.md.
#   CrowdHealth posts: full card after the main answer, and a short repeat at the end
#   other Health posts, the homepage, the /crowdhealth/ guide: full card once
#   Money posts: one line pointing at the guide.  Bitcoin posts: nothing (they end with River)
# Prices live here and only here; check them whenever CrowdHealth changes its pricing page.
# ----------------------------------------------------------------------------
OFFER_URL = "https://www.joincrowdhealth.com/?referral_code=NORMAL"
OFFER_BUTTON = "Get 3 months at $99"
OFFER_NOTE = ("**Paid link.** I earn $250 for each person who joins and stays 3 months. "
              "It costs you nothing extra.")
OFFER_POINTS = [
    "**After that,** the most a month can cost is $205 a person under 55, $345 from 55 to 64, or $680 for "
    "a family of four under 55 (2027 prices, before a small transaction fee).",
    "**When you need care,** you pay the first $500 of each health event. Having a baby is $3,000.",
    "**The catch:** it's not insurance, and nobody is legally required to pay your bill. Most "
    "conditions from the five years before you join get no funding for two years.",
]
OFFER_DEFAULT = ("Thinking about leaving health insurance?",
                 "My family of four has used CrowdHealth since 2022. It's a membership where people chip in "
                 "to pay each other's medical bills.")
# Opening lines by CH_HUB_GROUPS heading, then by post. (heading, line)
OFFER_BY_GROUP = {
    "What it costs": ("Do the numbers work for you?",
                      "My family of four has used CrowdHealth since 2022, and the price is a big part of why."),
    "Pre-existing conditions and what's eligible": (
        "Read the rules and still think it fits?",
        "My family of four has used CrowdHealth since 2022. Knowing the limits before we joined is why we're still here."),
    "Real member stories": ("Wondering if it would work for your family?",
                            "Mine has used CrowdHealth since 2022. One member's story isn't a promise, so read the catch below too."),
    "Bills, negotiation, and collections": (
        "Want some help with the next big bill?",
        "My family of four has used CrowdHealth since 2022. Members get a Care Advocate to guide them and a team that negotiates the bigger bills."),
    "Is it legit, and is it right for you?": (
        "Want to take a closer look?",
        "My family of four has used CrowdHealth since 2022. I like it, and I still think some people should skip it."),
}
_JOIN_BEFORE_BABY = ("Planning a baby, not expecting one yet?",
                     "Timing decides this one. Your due date has to be at least 300 days after you join, "
                     "and a pregnancy that has already started isn't eligible.")
OFFER_BY_SLUG = {
    "crowdhealth-promo-code": ("Ready to use the code?",
                               "My family of four has used CrowdHealth since 2022. The button opens CrowdHealth's "
                               "site with code NORMAL already in the link."),
    "crowdhealth-pre-existing-conditions": (
        "Nothing in your chart from the last five years?",
        "Then CrowdHealth may fit, and my family of four has used it since 2022. If something is in there, "
        "don't drop the insurance you have until you've read the rest of this page."),
    "cancer-a-few-months-after-joining": (
        "Healthy now, and weighing your options?",
        "New illnesses are eligible from day one. But if you already have cancer, or symptoms of it, "
        "this isn't the time to leave your insurance."),
    "crowdhealth-2027-changes": ("Still worth it at the new price?",
                                 "For my family of four, yes. We've used CrowdHealth since 2022."),
    "crowdhealth-states": ("Found your state?",
                           "If yours has a penalty for going without insurance, add that to your math first. "
                           "My family of four has used CrowdHealth since 2022."),
    "crowdhealth-black-swan": ("Is $15,000 more than you'd want to pay?",
                               "The Original membership asks you for the first $500 instead. It's the one this "
                               "offer and these prices are for."),
    "what-the-critics-say-about-crowdhealth": (
        "Heard the critics and still interested?",
        "My family of four has used CrowdHealth since 2022, and I agree with some of what they say."),
    "having-a-baby-on-crowdhealth": _JOIN_BEFORE_BABY,
}
# Posts for readers who are leaving, can't join, or shouldn't. No card on these.
OFFER_SKIP = {"who-health-sharing-is-wrong-for", "how-to-cancel-crowdhealth",
              "crowdhealth-at-65-medicare", "crowdhealth-diabetes"}
# How many <h2> sections to show before the card, where the usual rule picks a bad spot.
# Mostly numbered or list-style posts, where the card should follow the list, not split it.
OFFER_AFTER = {
    "cancer-a-few-months-after-joining": 4, "crowdhealth-pre-existing-conditions": 5,
    "having-a-baby-on-crowdhealth": 3, "crowdhealth-review": 4, "crowdhealth-states": 2,
    "crowdhealth-promo-code": 1,
    "crowdhealth-serious-diagnosis": 6, "what-the-critics-say-about-crowdhealth": 3,
    "crowdhealth-alternatives": 8, "health-insurance-alternatives": 6, "crowdhealth-year-end-checklist": 7,
    "crowdhealth-member-tools": 8, "sick-season-on-crowdhealth": 6, "health-sharing-myths-vs-facts": 6,
    "why-bitcoiners-like-crowdhealth": 5, "switching-to-health-sharing-first-90-days": 5, "crowdhealth-app": 6,
    "how-a-big-hospital-bill-gets-paid-without-insurance": 5, "nobody-gets-paid-to-make-you-well": 7,
    "should-you-switch-a-5-question-guide": 6, "what-to-ask-before-you-switch": 5,
    "the-diy-healthcare-safety-net": 3, "what-is-an-hsa": 4, "how-to-negotiate-a-hospital-bill-yourself": 5,
    "why-you-got-a-big-bill-with-insurance": 6, "letting-go-of-the-what-if": 4,
}


def offer_button():
    return (f'<a class="btn" href="{html.escape(OFFER_URL, quote=True)}" target="_blank" '
            f'rel="noopener nofollow sponsored">{html.escape(OFFER_BUTTON)}{NEW_TAB}</a>')


def offer_card(heading, line):
    """The full card. The paid-link note sits above the button so it is read before the click."""
    face = ""
    if HOME_HEADSHOT_XS.exists():
        face = (f'<img class="avatar" src="/about/david-dewese-round-96.png{photo_v("home-headshot-96.png")}" '
                f'alt="" width="48" height="48" loading="lazy">')
    points = "".join(f"<li>{_inline(x)}</li>" for x in OFFER_POINTS)
    return f"""<aside class="offer" aria-labelledby="offer-title">
        <div class="offer-head">{face}<h2 id="offer-title">{html.escape(heading, quote=False)}</h2></div>
        <p>{_inline(line)}</p>
        <p class="offer-deal">With code NORMAL, your first 3 months are <strong>$99 a month per member</strong>.</p>
        <ul>{points}</ul>
        <p class="offer-note">{_inline(OFFER_NOTE)}</p>
        <p class="offer-go">{offer_button()} <a class="quiet" href="/p/who-health-sharing-is-wrong-for/">Not sure? See who it&rsquo;s wrong for</a></p>
      </aside>"""


def offer_repeat():
    return f"""<aside class="offer-end" aria-label="CrowdHealth offer">
        <p><strong>If it fits your family:</strong> code NORMAL makes your first 3 months of CrowdHealth $99 a month per member. It&rsquo;s not insurance.</p>
        <p class="offer-note">{_inline(OFFER_NOTE)}</p>
        <p class="offer-go">{offer_button()}</p>
      </aside>"""


def insert_after_sections(body_html, n, block):
    """Put `block` after the first n <h2> sections, but always ahead of the reader questions.
    If the paragraph right before it is the old one-line version of the same offer, the card
    takes that paragraph's place."""
    parts = re.split(r'(?=<h2)', body_html)
    faq = next((i for i, x in enumerate(parts) if x.startswith("<h2") and "Questions I get" in x), len(parts))
    at = min(n + 1, faq)
    before, after = "".join(parts[:at]).rstrip(), "".join(parts[at:])
    start = before.rfind("<p>")
    last = before[start:] if start >= 0 else ""
    if last.endswith("</p>") and last.count("</p>") == 1 and "joincrowdhealth.com" in last and "$99" in last:
        before = before[:start]
    return f"{before}\n{block}\n{after}"


def add_offer(p):
    """Return the post's body with the right CrowdHealth offer for its topic."""
    body, slug = p["body_html"], p["slug"]
    if slug in OFFER_SKIP or p["category"] == "bitcoin":
        return body
    if not p["is_ch"]:
        if p["category"] == "health":
            return insert_after_sections(body, OFFER_AFTER.get(slug, 2), offer_card(*OFFER_DEFAULT))
        if RIVER_URL in p["body_md"]:
            return body
        return body + ('\n<p class="offer-line">Is health insurance one of your biggest bills? Here&rsquo;s '
                       '<a href="/crowdhealth/">what my family of four does instead, and who shouldn&rsquo;t</a>.</p>')
    group = next((h for h, slugs in CH_HUB_GROUPS if slug in slugs), None)
    words = OFFER_BY_SLUG.get(slug) or OFFER_BY_GROUP.get(group) or OFFER_DEFAULT
    # A section called "the honest part" holds the limits, so the card waits for it in
    # member stories, and anywhere it comes early enough.
    heads = re.findall(r'<h2[^>]*>(.*?)</h2>', body)
    honest = next((i for i, h in enumerate(heads, 1) if "honest" in h.lower()), 0)
    n = OFFER_AFTER.get(slug) or (max(2, honest) if group == "Real member stories" or honest <= 4 else 2)
    body = insert_after_sections(body, n, offer_card(*words))
    # the short repeat goes above the closing sign-off and disclaimer
    cut = body.rfind('<hr class="rule"')
    if cut < 0:
        cut = body.rfind("<p><em>")
        if cut < 0 or "joincrowdhealth.com" not in body[cut:]:
            cut = len(body)
    return f"{body[:cut]}{offer_repeat()}\n{body[cut:]}"


def post_card(p, heading="h2"):
    cat = CATEGORIES[p["category"]]
    return f"""<a class="post-card" href="/p/{p['slug']}/">
          <div class="meta"><span class="tag">{cat['name']}</span><span>{fmt_date(p['date'])}</span><span>{p['minutes']} min read</span></div>
          <{heading}>{html.escape(p['title'])}</{heading}>
          <p>{html.escape(p['meta'] or '')}</p>
        </a>"""


def by_slug(posts):
    return {p["slug"]: p for p in posts}


START_HERE_SLUGS = ["nobody-gets-paid-to-make-you-well", "why-you-feel-broke-on-a-good-income",
                    "is-bitcoin-saving-or-gambling"]


# The homepage's topic cards: something a reader would say, per category.
HOME_ASKS = {"health": "How is this bill real?",
             "money": "I make decent money. Where does it go?",
             "bitcoin": "Okay, what\u2019s the deal with bitcoin?"}

HOME_FONT = ('<link href="https://fonts.googleapis.com/css2?family=Gochi+Hand&display=swap" '
             'rel="stylesheet">\n')

# Photos on the homepage beside the family one. Each appears once its file is in site/;
# until then the page simply leaves it out. NT_PHOTO_SLOTS=1 shows a labelled space
# instead, for previews only.
HOME_PRINTS = [
    ("home-stage.jpg", "Twelve albums, five continents.", "David Dewese playing music on stage.",
     "Photo of David on stage or with a guitar"),
    ("about-family-700.jpg", None, None, ""),
    ("home-table.jpg", "Where these posts get written.", "A laptop on the family kitchen table.",
     "Photo of your real kitchen table"),
]


def home_prints():
    prints = []
    for name, caption, alt, wanted in HOME_PRINTS:
        if (SITE_DIR / name).exists():
            family = name.startswith("about-family")
            src = "/about/family-700.jpg" if family else f"/assets/{name}"
            inner = (f'<img src="{src}{photo_v(name)}" width="700" height="875" loading="lazy" '
                     f'alt="{html.escape(alt or ABOUT_PHOTO_ALT, quote=True)}">')
        elif os.environ.get("NT_PHOTO_SLOTS"):
            inner = f'<div class="slot">{wanted}</div>'
        else:
            continue
        prints.append(f'<figure class="print">{inner}<figcaption>{html.escape(caption or ABOUT_PHOTO_CAPTION)}</figcaption></figure>')
    return prints


# The homepage's short list: the questions that bring the most readers in from search,
# each with a one-line answer. (slug, question, answer). Review it when the search data changes.
HOME_POPULAR = [
    ("crowdhealth-pre-existing-conditions", "Does CrowdHealth take pre-existing conditions?",
     "You can join, but there's no funding for them in the first two years. High blood pressure and high cholesterol are exempt."),
    ("cancer-a-few-months-after-joining", "What if you get cancer?",
     "A new cancer can be funded after your first $500. One you already have is different, and some drugs aren't eligible."),
    ("crowdhealth-review", "Is CrowdHealth any good?",
     "My review after joining in 2022: what works, what members complain about, and who should skip it."),
    ("having-a-baby-on-crowdhealth", "What does having a baby cost?",
     "The first $3,000, if your due date is at least 300 days after you join."),
    ("crowdhealth-2027-changes", "What changed for 2027?",
     "The monthly fee went from $60 to $65, and some of the rules got tighter."),
    ("crowdhealth-states", "Can I join in my state?",
     "The guide doesn't list a state where you can't, but a few charge a penalty for going without insurance. See yours."),
    ("what-the-critics-say-about-crowdhealth", "What do the critics say?",
     "Payment isn't guaranteed, and no regulator can step in. I agree with several of their points."),
]


def render_home(posts):
    lookup = by_slug(posts)
    face = f"/assets/{HOME_FACE.name}{photo_v(HOME_FACE.name)}"
    hero = f"""<section class="home-hero"><div class="wrap">
      <div class="home-copy">
      <p class="hello">Hi, I&rsquo;m David.</p>
      <h1>Keep more of your paycheck, and <span class="accent">pay less for health care</span>.</h1>
      <p>I&rsquo;m a normal guy with a full-time job, a wife, and two little girls. Before we started a family, I spent twenty-five years making music and chasing creative work, and I learned how to thrive on an artist&rsquo;s income. Here I share the tips and tricks that still work. I&rsquo;m not a financial advisor.</p>
      <p class="home-actions"><a class="btn-soft" href="/start-here/">Start here</a> <a class="quiet" href="/about/">More about me</a></p>
      </div>
      <div class="home-face"><img src="{face}" alt="David Dewese, smiling, in a t-shirt" width="595" height="773" fetchpriority="high"></div>
    </div></section>"""
    popular = "".join(
        f'<li><a href="/p/{slug}/">{html.escape(q, quote=False)}</a><span>{html.escape(a, quote=False)}</span></li>'
        for slug, q, a in HOME_POPULAR if slug in lookup)
    popular = ('<section class="home-popular"><div class="wrap"><h2 class="topics-title">What most people come here to find out</h2>'
               f'<ul>{popular}</ul><p class="home-more"><a href="/crowdhealth/questions/">See every CrowdHealth question I&rsquo;ve answered</a></p><p class="home-more"><a href="/crowdhealth/">Read my whole CrowdHealth guide</a></p></div></section>')
    offer = f'<section class="home-offer"><div class="wrap">{offer_card(*OFFER_DEFAULT)}</div></section>'
    # One card per category, linking to that topic's cornerstone post (START_HERE_SLUGS).
    # The hub links (keyword anchor text) sit in the line below the cards.
    start_with = {lookup[s]["category"]: lookup[s] for s in START_HERE_SLUGS if s in lookup}
    asks = "".join(
        f'<li><a href="/p/{start_with[k]["slug"]}/"><span class="q">&ldquo;{html.escape(q)}&rdquo;</span>'
        f'<span class="go">Start with <u>{html.escape(start_with[k]["title"])}</u></span></a></li>'
        for k, q in HOME_ASKS.items() if k in start_with)
    hubs = " &middot; ".join(f'<a href="/{k}/">{html.escape(c["title"])}</a>' for k, c in CATEGORIES.items())
    ask = f"""<section class="home-ask"><div class="wrap">
      <h2>What&rsquo;s on your mind?</h2>
      <p class="home-lede">Pick the one that sounds like something you&rsquo;d say.</p>
      <ul>{asks}</ul>
      <p class="hubs">Or see everything on a topic: {hubs}</p>
    </div></section>"""
    prints = home_prints()
    size = {1: " one", 2: " two"}.get(len(prints), "")
    us = f"""<section class="home-us{size}"><div class="wrap">
      <div><h2>Who&rsquo;s doing the homework</h2>
      <p class="home-lede">I use the stuff I write about. My family of four has been on CrowdHealth since 2022, and I write about what we actually do, not what a brochure says.</p></div>
      <div class="home-prints">{"".join(prints)}</div>
    </div></section>"""
    rows = "".join(
        f'<li><a href="/p/{p["slug"]}/"><span class="t">{html.escape(p["title"])}</span> '
        f'<span class="when">{CATEGORIES[p["category"]]["name"]} &middot; {fmt_date(p["date"])}</span></a></li>'
        for p in posts[:3])
    latest = f"""<section class="home-latest"><div class="wrap">
      <h2>Fresh off the kitchen table</h2>
      <ul>{rows}</ul>
      <p class="home-more"><a href="/blog/">See all {len(posts)} posts</a></p>
    </div></section>"""
    letter = f"""<section class="home-letter"><div class="wrap">
      <img src="{face}" alt="" width="595" height="773" loading="lazy">
      <div class="say"><h2>There&rsquo;s a real person on the other end of this.</h2>
      <p class="home-lede">If something here helped, or I got something wrong, or you&rsquo;re staring at a bill that makes no sense, write to me. I read every message myself and answer the ones I can.</p>
      <a class="btn-soft" href="/contact/">Write to David</a>
      <p class="bye">Talk soon, David</p></div>
    </div></section>"""
    body = hero + popular + offer + ask + us + latest + letter
    schema = [website_schema(), org_schema(), person_schema(),
              {"@type": "CollectionPage", "@id": f"{SITE_URL}/#home", "url": SITE_URL + "/",
               "name": HOME_TITLE, "description": HOME_DESC,
               "isPartOf": {"@id": f"{SITE_URL}/#website"},
               "hasPart": [{"@type": "BlogPosting", "headline": p["title"], "url": p["url"],
                            "datePublished": p["date"].isoformat()} for p in posts[:20]]}]
    return layout(SITE_NAME, HOME_DESC, body, SITE_URL + "/", og_type="website",
                  schema=schema, current="/", page_title=HOME_TITLE, body_class="home",
                  extra_head=HOME_FONT)


BLOG_TITLE = "All Posts: Plain-English Money, Medical Bills, Health Sharing, and Bitcoin"
BLOG_DESC = ("Every Normaltown USA post, newest first: money for normal people, medical bills and "
             "health sharing, and bitcoin as savings. Short, first-person, one idea each.")


def render_blog(posts):
    counts = {k: sum(1 for p in posts if p["category"] == k) for k in CATEGORIES}
    tiles = '<h2 class="section-title">Pick a topic</h2><div class="tiles">' + "".join(
        f'<a class="tile" href="/{k}/"><span class="count">{counts[k]} posts</span><h3>{html.escape(c["title"])}</h3><p>{html.escape(c["description"].split(":")[0] if ":" in c["description"] else c["description"])}</p></a>'
        for k, c in CATEGORIES.items()) + '</div>'
    cards = "\n".join(post_card(p, heading="h3") for p in posts)
    body = f"""<section class="page"><div class="wrap">
      <nav class="crumbs" aria-label="Breadcrumb"><ol><li><a href="/">Home</a></li><li aria-current="page">Blog</li></ol></nav>
      <h1>All posts</h1>
      <p class="lede">One idea per post, short enough to read with your coffee. Newest first, or pick a topic.</p>
      {tiles}
      <h2 class="section-title" style="margin-top:2rem">{len(posts)} posts, newest first</h2>
      {cards}
    </div></section>"""
    schema = [website_schema(), org_schema(),
              {"@type": "CollectionPage", "@id": f"{SITE_URL}/blog/#page", "url": f"{SITE_URL}/blog/",
               "name": BLOG_TITLE, "description": BLOG_DESC,
               "isPartOf": {"@id": f"{SITE_URL}/#website"},
               "hasPart": [{"@type": "BlogPosting", "headline": p["title"], "url": p["url"],
                            "datePublished": p["date"].isoformat()} for p in posts]}]
    return layout("Blog", BLOG_DESC, body, f"{SITE_URL}/blog/", og_type="website",
                  schema=schema, current="/blog/", page_title=f"{BLOG_TITLE} | {SITE_NAME}")


def render_hub(key, posts):
    c = CATEGORIES[key]
    mine = [p for p in posts if p["category"] == key]
    cards = "\n".join(post_card(p, heading="h3") for p in mine)
    body = f"""<section class="page"><div class="wrap">
      <nav class="crumbs" aria-label="Breadcrumb"><ol><li><a href="/">Home</a></li><li aria-current="page">{c['name']}</li></ol></nav>
      <h1>{html.escape(c['title'])}</h1>
      <p class="lede">{html.escape(c['intro'])}</p>
      <h2 class="section-title">{len(mine)} posts, newest first</h2>
      {cards}
    </div></section>"""
    schema = [website_schema(), org_schema(),
              {"@type": "CollectionPage", "@id": f"{SITE_URL}/{key}/#page", "url": f"{SITE_URL}/{key}/",
               "name": c["page_title"], "description": c["description"],
               "isPartOf": {"@id": f"{SITE_URL}/#website"},
               "breadcrumb": {"@id": f"{SITE_URL}/{key}/#crumbs"},
               "hasPart": [{"@type": "BlogPosting", "headline": p["title"], "url": p["url"],
                            "datePublished": p["date"].isoformat()} for p in mine]},
              {"@type": "BreadcrumbList", "@id": f"{SITE_URL}/{key}/#crumbs", "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL + "/"},
                  {"@type": "ListItem", "position": 2, "name": c["name"], "item": f"{SITE_URL}/{key}/"}]}]
    return layout(c["title"], c["description"], body, f"{SITE_URL}/{key}/", og_type="website",
                  schema=schema, section="/blog/", body_class=f"cat-{key}",
                  page_title=f"{c['page_title']} | {SITE_NAME}")


def related_posts(p, posts, n=3):
    lookup = by_slug(posts)
    picks = []
    for s in p["links"]:
        if s in lookup and s != p["slug"] and lookup[s] not in picks:
            picks.append(lookup[s])
    same = [q for q in posts if q["category"] == p["category"] and q["slug"] != p["slug"] and q not in picks]
    same.sort(key=lambda q: abs((q["date"] - p["date"]).days))
    picks += same
    if len(picks) < n:
        picks += [q for q in posts if q["slug"] != p["slug"] and q not in picks]
    return picks[:n]


def render_post(p, posts):
    canonical = p["url"]
    cat = CATEGORIES[p["category"]]
    subtitle = f'<p class="subtitle">{html.escape(p["subtitle"])}</p>' if p["subtitle"] else ""
    hero_img, og_image = "", None
    if p["png_name"]:
        hero_src = p["svg_name"] or p["png_name"]
        hero_img = f'<figure class="hero-img"><img src="{hero_src}" alt="{html.escape(p["alt"], quote=True)}" width="1200" height="1200" fetchpriority="high"></figure>'
        og_image = f"{canonical}{p['png_name']}{file_v(p['png'])}"
    short = ""
    if p["short"]:
        avatar = (f'<img class="avatar" src="/about/david-dewese-round-96.png{photo_v("home-headshot-96.png")}" alt="" width="36" height="36">'
                  if HOME_HEADSHOT_XS.exists() else "")
        short = f'<div class="short-answer"><span class="label">{avatar}In short</span><p>{_inline(p["short"])}</p></div>'
    hub_link = ""
    if p["is_ch"]:
        hub_link = ('<p class="hub-link">New to CrowdHealth? <a href="/crowdhealth/">Start with my '
                    'CrowdHealth guide and every post, grouped by question</a>.</p>')
    updated = ""
    if p["modified"] > p["date"]:
        updated = f'<span>Updated <time datetime="{p["modified"].isoformat()}">{fmt_date(p["modified"])}</time></span>'

    sources_html = ""
    if p["sources"]:
        items = "".join(
            f'<li><a href="{html.escape(u, quote=True)}" target="_blank" rel="noopener">{html.escape(l)}{NEW_TAB}</a>'
            + (f' <span>{html.escape(n)}.</span>' if n else "") + "</li>"
            for l, u, n in p["sources"])
        sources_html = (f'<section class="sources" id="sources"><h2>Sources</h2>'
                        f'<p>Where I checked the numbers and claims in this post.</p><ol>{items}</ol></section>')

    rel = related_posts(p, posts)
    related = ""
    if rel:
        related = '<section class="related"><h2>Read next</h2><ul>' + "".join(
            f'<li><a href="/p/{q["slug"]}/">{html.escape(q["title"])}</a><span>{html.escape(q["meta"] or "")}</span></li>'
            for q in rel) + '</ul></section>'

    # prev = older, next = newer (posts is newest-first)
    idx = next(i for i, q in enumerate(posts) if q["slug"] == p["slug"])
    older = posts[idx + 1] if idx + 1 < len(posts) else None
    newer = posts[idx - 1] if idx > 0 else None
    pager = ""
    if older or newer:
        o = f'<a href="/p/{older["slug"]}/" rel="prev"><small>Older</small>{html.escape(older["title"])}</a>' if older else "<span></span>"
        nw = f'<a href="/p/{newer["slug"]}/" rel="next" style="text-align:right"><small>Newer</small>{html.escape(newer["title"])}</a>' if newer else "<span></span>"
        pager = f'<nav class="pager" aria-label="Older and newer posts">{o}{nw}</nav>'

    author_box = f"""<div class="author-box">
        <img src="/about/david-dewese-240.png{photo_v('author-headshot-240.png')}" alt="" width="72" height="72" loading="lazy">
        <div><p class="name">Written by <a href="/about/">{AUTHOR}</a></p>
        <p>{html.escape(AUTHOR_BIO)} <a href="/about/">More about me</a>.</p></div>
      </div>"""

    body = f"""<article class="article"><div class="wrap">
      <nav class="crumbs" aria-label="Breadcrumb"><ol><li><a href="/">Home</a></li><li><a href="/{p['category']}/">{cat['name']}</a></li><li aria-current="page">{html.escape(p['title'])}</li></ol></nav>
      <div class="article-head">
        <div class="meta"><a class="tag" href="/{p['category']}/">{cat['name']}</a><span><time datetime="{p['date'].isoformat()}">{fmt_date(p['date'])}</time></span>{updated}<span>by <a href="/about/" rel="author">{AUTHOR}</a></span><span>{p['minutes']} min read</span></div>
        <h1>{html.escape(p['title'])}</h1>
        {subtitle}
      </div>
      {hub_link}
      {short}
      {hero_img}
      <div class="body">{add_offer(p)}</div>
      {sources_html}
      {author_box}
      {related}
      {pager}
      {POST_CTA}
    </div></article>"""

    article = {
        "@type": "BlogPosting",
        "@id": f"{canonical}#article",
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
        "url": canonical,
        "headline": p["title"],
        "description": p["meta"],
        "datePublished": f"{p['date'].isoformat()}T09:00:00-04:00",
        "dateModified": f"{p['modified'].isoformat()}T09:00:00-04:00",
        "author": {"@id": f"{SITE_URL}/#david"},
        "publisher": {"@id": f"{SITE_URL}/#organization"},
        "isPartOf": {"@id": f"{SITE_URL}/#website"},
        "articleSection": cat["name"],
        "inLanguage": "en-US",
        "wordCount": p["words"],
        "isAccessibleForFree": True,
    }
    if p["short"]:
        article["abstract"] = plain_text(p["short"])
    if og_image:
        article["image"] = {"@type": "ImageObject", "url": og_image, "width": 1200, "height": 1200}
    if p["subtitle"]:
        article["alternativeHeadline"] = p["subtitle"]
    mentions = [{"@type": "Organization", "name": name, "url": url}
                for host, name, url in AFFILIATE_PARTNERS if host in p["body_md"]]
    if mentions:
        article["mentions"] = mentions[0] if len(mentions) == 1 else mentions
    if p["sources"]:
        article["citation"] = [{"@type": "CreativeWork", "name": l, "url": u} for l, u, _ in p["sources"]]
    schema = [article, person_schema(), org_schema(), website_schema(),
              {"@type": "BreadcrumbList", "@id": f"{canonical}#crumbs", "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL + "/"},
                  {"@type": "ListItem", "position": 2, "name": cat["name"], "item": f"{SITE_URL}/{p['category']}/"},
                  {"@type": "ListItem", "position": 3, "name": p["title"], "item": canonical}]}]
    if p["faqs"]:
        schema.append({"@type": "FAQPage", "@id": f"{canonical}#faq", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in p["faqs"]]})
    extra = (f'<meta property="article:published_time" content="{p["date"].isoformat()}">\n'
             f'<meta property="article:modified_time" content="{p["modified"].isoformat()}">\n'
             f'<meta property="article:author" content="{AUTHOR_URL}">\n'
             f'<meta property="article:section" content="{cat["name"]}">\n')
    if older:
        extra += f'<link rel="prev" href="{older["url"]}">\n'
    if newer:
        extra += f'<link rel="next" href="{newer["url"]}">\n'
    page_title = f"{p['title_tag'] or p['title']} | {SITE_NAME}"
    return layout(p["title"], p["meta"], body, canonical, og_image=og_image, schema=schema,
                  section="/blog/", extra_head=extra, body_class=f"cat-{p['category']}",
                  page_title=page_title)


def contact_form():
    """Static form posted to FormSubmit (free, no account): the first submission
    triggers a one-time activation email to CONTACT_EMAIL; after that, messages
    land in that inbox with the sender's address as reply-to."""
    import base64
    target = base64.b64encode(f"https://formsubmit.co/{CONTACT_EMAIL}".encode()).decode()
    return f"""<form class="contact-form" method="POST" data-t="{target}">
        <h2>Send a message</h2>
        <p class="required-note">Every field is required except the topic.</p>
        <noscript><p class="fine">Turn on JavaScript to send this form.</p></noscript>
        <input type="hidden" name="_subject" value="Normaltown USA contact form">
        <input type="hidden" name="_template" value="table">
        <input type="hidden" name="_captcha" value="false">
        <input type="hidden" name="_next" value="{SITE_URL}/contact/thanks/">
        <div class="hp" aria-hidden="true"><label for="_honey">Leave this empty</label><input type="text" id="_honey" name="_honey" tabindex="-1" autocomplete="off"></div>
        <label for="c-name">Your name</label>
        <input type="text" id="c-name" name="name" required autocomplete="name">
        <label for="c-email">Your email</label>
        <input type="email" id="c-email" name="email" required autocomplete="email">
        <label for="c-topic">What's this about?</label>
        <select id="c-topic" name="topic">
          <option>A question</option>
          <option>A medical bill or health sharing question</option>
          <option>One-on-one help</option>
          <option>Something I got wrong</option>
          <option>Something else</option>
        </select>
        <label for="c-message">Your message</label>
        <textarea id="c-message" name="message" required></textarea>
        <button type="submit">Send it</button>
        <p class="fine">Goes straight to my inbox. I never share your email with anyone, and I don't have a list to add you to.</p>
      </form>
      <script>(function(){{var f=document.querySelector('.contact-form');if(f)f.action=atob(f.getAttribute('data-t'));}})();</script>"""


def toc_html(md):
    """Jump links for a long page: one entry per ## heading."""
    used = set()
    items = []
    for line in md.split("\n"):
        s = line.strip()
        if s.startswith("### "):
            heading_id(s[4:].strip(), used)
        elif s.startswith("## "):
            t = s[3:].strip()
            items.append(f'<li><a href="#{heading_id(t, used)}">{_inline(t)}</a></li>')
    if not items:
        return ""
    return '<nav class="toc" aria-label="On this page"><strong>On this page</strong><ol>' + "".join(items) + '</ol></nav>'


def render_page(title, md_body, slug, description, figure="", page_class="", og_image=None,
                schema=None, toc=False, page_title=None, lede=None, after="", extra_head=""):
    body_html = md_to_html(md_body, drop_email_cta=False)
    if slug == "crowdhealth":
        body_html = insert_after_sections(body_html, 1, offer_card(*OFFER_DEFAULT))
    cls = f"page {page_class}".strip()
    lede_html = f'<p class="lede">{_inline(lede)}</p>' if lede else ""
    body = f"""<section class="{cls}"><div class="wrap">
      <div>
        <nav class="crumbs" aria-label="Breadcrumb"><ol><li><a href="/">Home</a></li><li aria-current="page">{html.escape(title)}</li></ol></nav>
        <h1>{html.escape(title)}</h1>
        {lede_html}
        {toc_html(md_body) if toc else ""}
        <div class="body">{body_html}</div>
        {after}
      </div>
      {figure}
    </div></section>"""
    og_size = (1400, 1750) if og_image and og_image.endswith("family.jpg") else None
    current = "/contact/" if slug.startswith("contact") else f"/{slug}/"
    return layout(title, description, body, f"{SITE_URL}/{slug}/", og_image=og_image,
                  og_type="website", schema=schema, current=current, og_size=og_size,
                  page_title=page_title, extra_head=extra_head)


# About page photo: colour family portrait, 4:5, two sizes for srcset.
ABOUT_PHOTO = SITE_DIR / "about-family.jpg"          # 1400x1750
ABOUT_PHOTO_SM = SITE_DIR / "about-family-700.jpg"   # 700x875
AUTHOR_HEADSHOT = SITE_DIR / "author-headshot.png"        # transparent colour cutout, 595x793 (Person schema image)
AUTHOR_HEADSHOT_SM = SITE_DIR / "author-headshot-240.png"  # 180x240 copy for the round author-box avatar
HOME_HEADSHOT = SITE_DIR / "home-headshot.png"            # 850x850 round colour headshot, Person schema image
HOME_HEADSHOT_XS = SITE_DIR / "home-headshot-96.png"      # 96x96 copy for the tiny avatar beside "In short"
HOME_FACE = SITE_DIR / "home-david.webp"                   # 595x773 cutout, homepage (from author-headshot.png)
HOME_HERO = SITE_DIR / "home-hero.jpg"                    # 659x850 colour portrait, homepage hero
HOME_HERO_SM = SITE_DIR / "home-hero-400.jpg"             # 400x516 copy for the hero at 1x/2x
HOME_HEADSHOT_ALT = "David Dewese smiling at the camera, in a black t-shirt against a warm cream wall."
HOME_HEADSHOT_CAPTION = "Hi, I'm David!"
ABOUT_PHOTO_ALT = ("David Dewese kneeling with his wife and their two daughters, all four "
                   "laughing, in front of giant fringed paper letters in bright colours.")
ABOUT_PHOTO_CAPTION = "The whole reason I do the homework."


def about_figure():
    """Return the <figure> for the About page, or '' if the photo isn't there."""
    if not ABOUT_PHOTO.exists():
        return ""
    fv, fv_sm = photo_v("about-family.jpg"), photo_v("about-family-700.jpg")
    srcset = f"family.jpg{fv} 1400w"
    if ABOUT_PHOTO_SM.exists():
        srcset = f"family-700.jpg{fv_sm} 700w, " + srcset
    return f"""<figure class="about-photo">
        <img src="family.jpg{fv}" srcset="{srcset}" sizes="(max-width:820px) 20rem, 21rem"
             alt="{html.escape(ABOUT_PHOTO_ALT, quote=True)}" width="1400" height="1750" loading="eager">
        <figcaption>{html.escape(ABOUT_PHOTO_CAPTION)}</figcaption>
      </figure>"""



# Art beside the Start Here / CrowdHealth / Resources / FAQ / Contact pages, in the same
# spot as the About photo. Drawn in the three hero colours in site/page-art/, then themed
# by brand/theme-hero-svgs.py; copied to /assets/page-art/. slug -> (file, alt, caption);
# a caption of None on crowdhealth gets the CrowdHealth wordmark instead.
PAGE_ART_DIR = SITE_DIR / "page-art"
PAGE_ART = {
    "start-here": ("start-here.svg",
                   "A dot marked You are here, on one line that branches to three circles: "
                   "Money, Health and Bitcoin.",
                   "One plain-English path, three topics."),
    "crowdhealth": ("crowdhealth.svg",
                    "Rows of small circles, each with a thin line running down to one large "
                    "filled circle labelled One bill.",
                    None),
    "resources": ("resources.svg",
                  "Two shelves holding blocks of different sizes, one of them filled in.",
                  "Only what earns a spot on the shelf."),
    "faq": ("faq.svg",
            "A question mark in a circle, an arrow straight down, and a filled circle with a check mark.",
            "Plain questions, plain answers."),
    "contact": ("contact.svg",
                "Two circles, You and Me. An arrow carries a dot from You to Me, and a dashed "
                "arrow comes back.",
                "You write. I read it myself and write back."),
}


def page_art_figure(slug):
    """Return the art <figure> for a page in PAGE_ART, or '' if it has none."""
    if slug not in PAGE_ART:
        return ""
    fname, alt, caption = PAGE_ART[slug]
    path = PAGE_ART_DIR / fname
    if not path.exists():
        return ""
    if caption is None:
        mark = inline_svg(PARTNER_LOGO_DIR / "crowdhealth-wordmark.svg",
                          cls="partner-mark mark-crowdhealth-wordmark", label="CrowdHealth")
        cap = f'<span>An independent member&rsquo;s guide to</span>{mark}'
    else:
        cap = html.escape(caption)
    return f"""<figure class="about-photo page-art">
        <img src="/assets/page-art/{fname}{file_v(path)}" alt="{html.escape(alt, quote=True)}"
             width="1000" height="1250" loading="eager">
        <figcaption>{cap}</figcaption>
      </figure>"""


def load_page_md(filename):
    """Read a site/*.md file; return (title, body_without_title)."""
    path = SITE_DIR / filename
    if not path.exists():
        return None, None
    raw = read_md(path)
    title = filename.replace(".md", "").replace("-", " ").title()
    body = raw
    for idx, line in enumerate(raw.split("\n")):
        if line.startswith("# "):
            title = line[2:].strip()
            body = "\n".join(raw.split("\n")[idx + 1:])
            break
    return title, body


# ----------------------------------------------------------------------------
# Feeds, llms.txt, sitemap, static extras
# ----------------------------------------------------------------------------

def render_rss(posts):
    items = []
    for p in posts[:30]:
        pub = p["date"].strftime("%a, %d %b %Y 09:00:00 -0400")
        content = re.sub(r'<div class="calc".*?</script>', "", p["body_html"], flags=re.S)  # needs the site's own JS
        if p["short"]:
            content = f"<p><strong>In short:</strong> {_inline(p['short'])}</p>" + content
        for name in (p["svg_name"], p["png_name"]):
            if name:
                content = content.replace(f'src="{name}', f'src="{p["url"]}{name}')
        content = re.sub(r'href="/', f'href="{SITE_URL}/', content)
        items.append(f"""<item>
      <title>{html.escape(p['title'])}</title>
      <link>{p['url']}</link>
      <guid isPermaLink="true">{p['url']}</guid>
      <pubDate>{pub}</pubDate>
      <dc:creator>{AUTHOR}</dc:creator>
      <category>{CATEGORIES[p['category']]['name']}</category>
      <description>{html.escape(p['meta'] or '')}</description>
      <content:encoded><![CDATA[{content}]]></content:encoded>
    </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
    <title>{SITE_NAME}</title>
    <link>{SITE_URL}/</link>
    <atom:link href="{SITE_URL}/rss.xml" rel="self" type="application/rss+xml"/>
    <description>{html.escape(HOME_DESC)}</description>
    <language>en-us</language>
    <lastBuildDate>{TODAY.strftime("%a, %d %b %Y 09:00:00 -0400")}</lastBuildDate>
    {"".join(items)}
</channel></rss>"""


def render_sitemap(posts, pages):
    """pages = [(url, lastmod_date)]"""
    entries = []
    for url, mod in pages:
        entries.append(f"<url><loc>{url}</loc><lastmod>{mod.isoformat()}</lastmod></url>")
    for p in posts:
        entries.append(f"<url><loc>{p['url']}</loc><lastmod>{p['modified'].isoformat()}</lastmod></url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(entries) + '</urlset>')


def render_llms(posts):
    lookup = by_slug(posts)
    out = [f"# {SITE_NAME}", "",
           f"> Plain-English help with money, medical bills, health insurance, health sharing, and "
           f"saving in bitcoin, written by {AUTHOR}: a regular guy with a full-time job and a family of "
           f"four who uses these things himself (his family left health insurance for CrowdHealth, a "
           f"health sharing service). Not a financial advisor. Every post is short, first-person, and "
           f"explains one idea with a plain analogy. No jargon, no hype.", "",
           "Site: " + SITE_URL + "/. Every page is free and has no paywall. Posts live at /p/<slug>/. "
           "Full text of every post is in /llms-full.txt. Categories: Money, Health (medical bills, "
           "insurance, health sharing), Bitcoin (saving, not gambling).", "",
           "## Start here", "",
           f"- [Start Here]({SITE_URL}/start-here/): the reading paths and the three posts to read first.",
           f"- [Resources]({SITE_URL}/resources/): the tools David's family pays for and uses, the free guides, and the disclosed referral links.",
           f"- [FAQ]({SITE_URL}/faq/): short answers to the most common money, medical bill, health sharing, and bitcoin questions.",
           f"- [About David Dewese]({SITE_URL}/about/): who writes this, how he researches, how the site makes money.",
           f"- [What I Earn]({SITE_URL}/what-i-earn/): every referral on the site in dollars, what gets turned down, and the conflict of interest stated plainly.",
           f"- [How I Keep This Accurate]({SITE_URL}/how-i-keep-this-accurate/): the sourcing standard, the monthly CrowdHealth fact re-check, and the corrections policy.",
           f"- [Blog]({SITE_URL}/blog/): every post, newest first, grouped by topic.",
           f"- [CrowdHealth questions]({SITE_URL}/crowdhealth/questions/): every CrowdHealth question answered on the site, linked to its answer.",
           f"- [Contact]({SITE_URL}/contact/): send a question or ask about one-on-one help.", ""]
    for s in START_HERE_SLUGS:
        if s in lookup:
            p = lookup[s]
            out.append(f"- [{p['title']}]({p['url']}): {p['meta']}")
    for key, c in CATEGORIES.items():
        out += ["", f"## {c['title']}", "", f"Hub: {SITE_URL}/{key}/", ""]
        for p in posts:
            if p["category"] == key:
                out.append(f"- [{p['title']}]({p['url']}): {p['meta']}")
    out += ["", "## Optional", "",
            f"- [Full text of every post]({SITE_URL}/llms-full.txt)",
            f"- [RSS feed]({SITE_URL}/rss.xml)",
            f"- [Sitemap]({SITE_URL}/sitemap.xml)", ""]
    return "\n".join(out)


def render_llms_full(posts):
    out = [f"# {SITE_NAME}: full text of every post", "",
           f"> {HOME_DESC}", "",
           f"Author: {AUTHOR} ({AUTHOR_URL}). Site: {SITE_URL}/. Each post below starts with its URL, "
           "publish date, and category.", ""]
    for p in posts:
        out += ["", "---", "", f"# {p['title']}", "",
                f"URL: {p['url']}", f"Published: {p['date'].isoformat()}",
                f"Updated: {p['modified'].isoformat()}", f"Category: {CATEGORIES[p['category']]['name']}",
                f"Author: {AUTHOR}", ""]
        if p["subtitle"]:
            out += [f"*{p['subtitle']}*", ""]
        if p["short"]:
            out += [f"**In short:** {p['short']}", ""]
        body = re.sub(r'\]\((/p/[^)]+)\)', lambda m: f"]({SITE_URL}{m.group(1)})",
                      re.sub(r'\]\(https?://(?:www\.)?normaltownusa\.com(/p/[^)]+?)/?\)',
                             lambda m: f"]({SITE_URL}{m.group(1)}/)", re.sub(r"(?m)^:::calculator.*\n+", "", p["body_md"])))
        out += [body.strip(), ""]
        if p["sources"]:
            out += ["Sources:"] + [f"- {l}: {u}" for l, u, _ in p["sources"]] + [""]
    return "\n".join(out)


# Old beehiiv URLs that Search Console still crawls and reports as 404. Cloudflare's
# static assets read _redirects; the query string (?page=2 etc.) is carried over.
# The last line serves the click beacon for every /c/<partner>/<spot>/<page>.gif (see click_tag).
REDIRECTS = """/subscribe / 301
/subscribed / 301
/subscribed/ / 301
/upgrade / 301
/publications / 301
/forms / 301
/forms/* / 301
/archive /blog/ 301
/p/maternity-on-health-sharing /p/having-a-baby-on-crowdhealth/ 301
/p/maternity-on-health-sharing/ /p/having-a-baby-on-crowdhealth/ 301
/p/why-im-a-crowdhealth-fanboy /p/crowdhealth-review/ 301
/p/why-im-a-crowdhealth-fanboy/ /p/crowdhealth-review/ 301
/c/* /c.gif 200
"""


HEADERS = """# Cloudflare Pages headers (https://developers.cloudflare.com/pages/configuration/headers/)
/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: SAMEORIGIN
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()

/assets/*
  Cache-Control: public, max-age=31536000, immutable

/styles.css
  Cache-Control: public, max-age=31536000, immutable

/p/*.png
  Cache-Control: public, max-age=2592000

/about/*.jpg
  Cache-Control: public, max-age=2592000

/about/*.png
  Cache-Control: public, max-age=2592000

/llms.txt
  Content-Type: text/plain; charset=utf-8

/llms-full.txt
  Content-Type: text/plain; charset=utf-8
"""


def render_404():
    body = """<section class="page"><div class="wrap"><div>
      <h1>That page isn't here.</h1>
      <div class="body"><p>Maybe the link was old, or maybe I moved something. Either way, no harm done.</p>
      <p>Try the <a href="/">home page</a>, the <a href="/start-here/">Start Here</a> page, or the <a href="/faq/">FAQ</a>.</p></div>
    </div></div></section>"""
    return layout("Page not found", "That page isn't here. Try the home page or Start Here.",
                  body, SITE_URL + "/404.html", og_type="website",
                  extra_head='<meta name="robots" content="noindex">\n')


def render_not_me():
    """Private switch at /not-me/: opening it on a device turns Google Analytics off for
    that browser (localStorage flag read by ga_tag). Not linked anywhere, noindex,
    left out of the sitemap."""
    body = """<section class="page"><div class="wrap"><div>
      <h1>Analytics on this device</h1>
      <div class="body">
      <p id="nt-status" role="status">Checking&hellip;</p>
      <p>This only affects this browser on this device. Private windows, other browsers,
      and clearing site data start counting again, so open this page there too.</p>
      <p><button type="button" class="btn" id="nt-off">Don't count my visits</button>
      <button type="button" class="btn" id="nt-on">Count my visits again</button></p>
      </div>
    </div></div></section>
<script>(function(){var st=document.getElementById('nt-status');
function show(){var off=false;try{off=localStorage.getItem('nt_notrack')==='1';}catch(e){st.textContent='This browser is blocking site storage, so the switch can\\'t be saved here.';return;}
st.textContent=off?'Your visits from this browser are NOT counted in Google Analytics.':'Your visits from this browser ARE counted in Google Analytics.';}
function set(v){try{localStorage.setItem('nt_notrack',v?'1':'0');}catch(e){}show();}
document.getElementById('nt-off').onclick=function(){set(true);};
document.getElementById('nt-on').onclick=function(){set(false);};
try{if(localStorage.getItem('nt_notrack')===null)localStorage.setItem('nt_notrack','1');}catch(e){}
show();})();</script>"""
    return layout("Analytics on this device", "Private switch for the site owner.",
                  body, SITE_URL + "/not-me/", og_type="website",
                  extra_head='<meta name="robots" content="noindex, nofollow">\n')


# ----------------------------------------------------------------------------
# Build
# ----------------------------------------------------------------------------

# Every link to CrowdHealth carries David's referral code (CrowdHealth confirmed the
# code works on any joincrowdhealth.com page), even if an article forgets it.
CROWDHEALTH_HREF = re.compile(r'href="(https?://(?:www\.)?joincrowdhealth\.com[^"]*)"')


def add_referral_code(html):
    def fix(m):
        url = m.group(1)
        if "referral_code=" in url:
            return m.group(0)
        base, hash_, frag = url.partition("#")
        sep = "&amp;" if "?" in base else "?"
        return f'href="{base}{sep}referral_code=NORMAL{hash_}{frag}"'
    return CROWDHEALTH_HREF.sub(fix, html)


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".html":
        content = add_referral_code(content)
    path.write_text(content, encoding="utf-8")


def check_links(posts, page_slugs):
    """Warn about internal links that point nowhere."""
    valid = {f"/p/{p['slug']}/" for p in posts} | {f"/{s}/" for s in page_slugs} | {"/", "/rss.xml", "/llms.txt"}
    valid |= {f"/p/{s}/" for s in UNPUBLISHED}
    valid |= {f"/{k}/" for k in CATEGORIES}
    problems = []
    for p in posts:
        for m in re.finditer(r'\]\(([^)]+)\)', p["body_md"]):
            url = normalise_url(m.group(1)).split("#")[0]
            if url.startswith("/") and url not in valid:
                problems.append((p["slug"], url))
    for m in re.finditer(r'\]\(([^)]+)\)', "\n".join((SITE_DIR / f).read_text(encoding="utf-8") for f in ("start-here.md", "faqs.md", "author-bio.md", "resources.md") if (SITE_DIR / f).exists())):
        url = normalise_url(m.group(1)).split("#")[0]
        if url.startswith("/") and url not in valid:
            problems.append(("site page", url))
    for slug, url in problems:
        print(f"  WARNING: /p/{slug}/ links to missing page {url}")
    return problems


def main(preview=False):
    """Build the site. `preview=True` also renders future-dated posts, into preview/.

    Scheduled posts are deliberately invisible until their day, so there is normally no
    way to see one before it goes live. The preview build renders them to a separate,
    gitignored directory, which keeps them out of dist/ and therefore out of the deploy.
    """
    global DIST
    if preview:
        DIST = ROOT / "preview"
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    posts = load_posts(include_future=preview)

    write(DIST / "styles.css", CSS)
    shutil.copytree(LOGO_DIR, DIST / "assets")
    if PAGE_ART_DIR.exists():
        shutil.copytree(PAGE_ART_DIR, DIST / "assets" / "page-art", dirs_exist_ok=True)
    if PARTNER_LOGO_DIR.exists():
        # only the finished marks ship; the color originals and the recolor script stay put
        shutil.copytree(PARTNER_LOGO_DIR, DIST / "assets" / "partners",
                        ignore=shutil.ignore_patterns("*-orig.*", "*.py"))
    og_default = SITE_DIR / "og-default.png"
    if og_default.exists():
        shutil.copy(og_default, DIST / "assets" / "og-default.png")
    for name in [HOME_FACE.name] + [n for n, *_ in HOME_PRINTS if n.startswith("home-")]:
        if (SITE_DIR / name).exists():
            shutil.copy(SITE_DIR / name, DIST / "assets" / name)

    write(DIST / "index.html", render_home(posts))
    write(DIST / "blog" / "index.html", render_blog(posts))
    for key in CATEGORIES:
        write(DIST / key / "index.html", render_hub(key, posts))

    for p in posts:
        write(DIST / "p" / p["slug"] / "index.html", render_post(p, posts))
        if p["png"]:
            shutil.copy(p["png"], DIST / "p" / p["slug"] / p["png_name"])
        if p["svg"]:
            shutil.copy(p["svg"], DIST / "p" / p["slug"] / p["svg_name"])

    # static pages from site/*.md
    page_map = {
        "start-here.md": {
            "slug": "start-here",
            "desc": ("New to Normaltown USA? Here's who it's for, what I write about, the three posts "
                     "to read first, and where my family actually landed on health insurance."),
            "page_title": "Start Here: Plain-English Money and Health Help, and Where to Begin",
        },
        "crowdhealth.md": {
            "slug": "crowdhealth",
            "desc": ("How CrowdHealth works, from a family of four, members since 2022: what it costs, how bills get paid, what isn't eligible, and who shouldn't join."),
            "page_title": "CrowdHealth Guide 2027: Cost, How It Works, and Honest Limits",
            "toc": True,
        },
        "resources.md": {
            "slug": "resources",
            "desc": ("The tools my family actually uses (CrowdHealth for medical bills, River for bitcoin), the free guides on this site, and every referral link disclosed."),
            "page_title": "Resources: The Money and Health Tools My Family Actually Uses",
        },
        "crowdhealth-questions.md": {
            "slug": "crowdhealth/questions",
            "desc": ("Every CrowdHealth question answered by a member since 2022: cost, pre-existing conditions, "
                     "pregnancy, cancer, bills, canceling, and more. Search the list."),
            "page_title": "CrowdHealth Questions Answered by a Real Member",
        },
        "faqs.md": {
            "slug": "faq",
            "desc": ("Plain-English answers to the questions I get most: big bills with insurance, what CrowdHealth costs and who it's wrong for, and how to start with bitcoin."),
            "page_title": "FAQ: Money, Medical Bills, Health Sharing, and Bitcoin Questions Answered Plainly",
            "toc": True,
        },
        "author-bio.md": {
            "slug": "about",
            "desc": (f"About {AUTHOR}: a dad with a full-time job who explains money, medical bills, CrowdHealth, and bitcoin in plain English, and how this site makes money."),
            "page_title": f"About {AUTHOR} and Normaltown USA",
        },
        "contact.md": {
            "slug": "contact",
            "desc": ("Ask a question, send a medical bill that doesn't make sense, or ask about "
                     f"one-on-one help. Messages go straight to {AUTHOR}'s inbox."),
            "page_title": "Contact David Dewese",
        },
        "what-i-earn.md": {
            "slug": "what-i-earn",
            "desc": ("Exactly what Normaltown USA gets paid: $250 per new CrowdHealth member after three months (code NORMAL), River's split bonus, and what I turn down."),
            "page_title": "What I Earn: Every Referral on This Site, in Dollars",
        },
        "how-i-keep-this-accurate.md": {
            "slug": "how-i-keep-this-accurate",
            "desc": ("How facts on Normaltown USA get checked: primary sources only, a monthly re-check of the CrowdHealth numbers, honest Updated dates, and no silent edits."),
            "page_title": "How I Keep This Accurate: Sources, Checks, and Corrections",
        },
        "accessibility.md": {
            "slug": "accessibility",
            "desc": ("Normaltown USA aims to meet WCAG 2.1 AA. What that means, what's been done, "
                     "and how to tell me if something doesn't work for you."),
            "page_title": "Accessibility Statement",
        },
        "contact-thanks.md": {
            "slug": "contact/thanks",
            "desc": "Your message is in my inbox. I'll write back as soon as I can.",
            "page_title": "Got it, thanks",
            "noindex": True,
        },
    }
    page_slugs, sitemap_pages = [], [(SITE_URL + "/", TODAY)]
    for fname, cfg in page_map.items():
        slug = cfg["slug"]
        title, body = load_page_md(fname)
        if title is None:
            continue
        if slug == "crowdhealth":
            body = body.replace(CH_HUB_MARKER, crowdhealth_index_md(posts))
        body = body.replace(CH_QUESTIONS_MARKER, crowdhealth_questions_md(posts)) if CH_QUESTIONS_MARKER in body else body
        figure, og_image = "", None
        page_class = f"page-{slug}" if slug == "resources" else ""
        if slug in PAGE_ART:
            figure = page_art_figure(slug)
            if figure:
                page_class = (page_class + " has-art").strip()
        schema = [website_schema(), org_schema()]
        page_url = f"{SITE_URL}/{slug}/"
        if slug == "about" and ABOUT_PHOTO.exists():
            figure, page_class = about_figure(), "about"
            og_image = f"{SITE_URL}/about/family.jpg{photo_v('about-family.jpg')}"
            (DIST / slug).mkdir(parents=True, exist_ok=True)
            shutil.copy(ABOUT_PHOTO, DIST / slug / "family.jpg")
            if ABOUT_PHOTO_SM.exists():
                shutil.copy(ABOUT_PHOTO_SM, DIST / slug / "family-700.jpg")
            if AUTHOR_HEADSHOT.exists():
                shutil.copy(AUTHOR_HEADSHOT, DIST / slug / "david-dewese.png")
            if AUTHOR_HEADSHOT_SM.exists():
                shutil.copy(AUTHOR_HEADSHOT_SM, DIST / slug / "david-dewese-240.png")
            if HOME_HEADSHOT.exists():
                shutil.copy(HOME_HEADSHOT, DIST / slug / "david-dewese-round.png")
            if HOME_HEADSHOT_XS.exists():
                shutil.copy(HOME_HEADSHOT_XS, DIST / slug / "david-dewese-round-96.png")
            if HOME_HERO.exists():
                shutil.copy(HOME_HERO, DIST / slug / "david-dewese-hero.jpg")
            if HOME_HERO_SM.exists():
                shutil.copy(HOME_HERO_SM, DIST / slug / "david-dewese-hero-400.jpg")
            schema.append(person_schema(full=True))
            schema.append({"@type": "AboutPage", "@id": page_url + "#page", "url": page_url,
                           "name": cfg["page_title"], "description": cfg["desc"],
                           "mainEntity": {"@id": f"{SITE_URL}/#david"},
                           "isPartOf": {"@id": f"{SITE_URL}/#website"}})
        elif slug == "crowdhealth":
            faqs = extract_faqs(body)
            if faqs:
                schema.append({"@type": "FAQPage", "@id": page_url + "#faq", "url": page_url,
                               "name": cfg["page_title"], "description": cfg["desc"],
                               "isPartOf": {"@id": f"{SITE_URL}/#website"},
                               "author": {"@id": f"{SITE_URL}/#david"},
                               "mainEntity": [{"@type": "Question", "name": q,
                                               "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]})
        elif slug == "faq":
            faqs = extract_faqs(body, every_h3=True)
            schema.append({"@type": "FAQPage", "@id": page_url + "#faq", "url": page_url,
                           "name": cfg["page_title"], "description": cfg["desc"],
                           "isPartOf": {"@id": f"{SITE_URL}/#website"},
                           "author": {"@id": f"{SITE_URL}/#david"},
                           "mainEntity": [{"@type": "Question", "name": q,
                                           "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]})
        elif slug == "contact":
            schema.append({"@type": "ContactPage", "@id": page_url + "#page", "url": page_url,
                           "name": cfg["page_title"], "description": cfg["desc"],
                           "isPartOf": {"@id": f"{SITE_URL}/#website"},
                           "about": {"@id": f"{SITE_URL}/#organization"}})
        else:
            schema.append({"@type": "WebPage", "@id": page_url + "#page", "url": page_url,
                           "name": cfg["page_title"], "description": cfg["desc"],
                           "isPartOf": {"@id": f"{SITE_URL}/#website"},
                           "author": {"@id": f"{SITE_URL}/#david"}})
        write(DIST / slug / "index.html",
              render_page(title, body, slug, cfg["desc"], figure=figure, page_class=page_class,
                          og_image=og_image, schema=schema, toc=cfg.get("toc", False),
                          page_title=f"{cfg['page_title']} | {SITE_NAME}",
                          after=contact_form() if slug == "contact" else "",
                          extra_head='<meta name="robots" content="noindex">\n' if cfg.get("noindex") else ""))
        page_slugs.append(slug)
        if not cfg.get("noindex"):
            sitemap_pages.append((page_url, git_modified(SITE_DIR / fname) or TODAY))
    sitemap_pages.append((f"{SITE_URL}/blog/", max([p["modified"] for p in posts] or [TODAY])))
    for key in CATEGORIES:
        sitemap_pages.append((f"{SITE_URL}/{key}/", max([p["modified"] for p in posts if p["category"] == key] or [TODAY])))

    # feeds, llms.txt, robots, headers, 404
    write(DIST / "rss.xml", render_rss(posts))
    write(DIST / "sitemap.xml", render_sitemap(posts, sitemap_pages))
    write(DIST / "llms.txt", render_llms(posts))
    write(DIST / "llms-full.txt", render_llms_full(posts))
    write(DIST / "_headers", HEADERS)
    write(DIST / "_redirects", REDIRECTS)
    (DIST / "c.gif").write_bytes(b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")  # click beacon (see click_tag)
    write(DIST / "404.html", render_404())
    write(DIST / "not-me" / "index.html", render_not_me())
    indexnow_key = SITE_DIR / "indexnow-key.txt"
    if indexnow_key.exists():   # IndexNow ownership file, see indexnow.py
        k = indexnow_key.read_text(encoding="utf-8").strip()
        write(DIST / f"{k}.txt", k)
    bing_auth = SITE_DIR / "BingSiteAuth.xml"
    if bing_auth.exists():      # Bing Webmaster Tools ownership file, served at the site root
        write(DIST / "BingSiteAuth.xml", bing_auth.read_text(encoding="utf-8"))
    robots = SITE_DIR / "robots.txt"
    robots_txt = robots.read_text(encoding="utf-8") if robots.exists() else "User-agent: *\nAllow: /\n"
    if "Sitemap:" not in robots_txt:
        robots_txt = robots_txt.rstrip() + f"\n\nSitemap: {SITE_URL}/sitemap.xml\n"
    write(DIST / "robots.txt", robots_txt)

    problems = check_links(posts, page_slugs)
    no_short = [p["slug"] for p in posts if not p["short"]]
    no_faq = [p["slug"] for p in posts if not p["faqs"]]
    print(f"Built {len(posts)} posts + {len(page_slugs)} pages + {len(CATEGORIES)} hubs -> {DIST}")
    print("Latest:", posts[0]["title"] if posts else "(none)")
    if no_short:
        print(f"  {len(no_short)} posts without an 'In short' blockquote: {', '.join(no_short[:5])}{'...' if len(no_short) > 5 else ''}")
    if no_faq:
        print(f"  {len(no_faq)} posts without a Questions section: {', '.join(no_faq[:5])}{'...' if len(no_faq) > 5 else ''}")
    if problems:
        print(f"  {len(problems)} broken internal links (see warnings above)")


if __name__ == "__main__":
    main(preview="--preview" in sys.argv)
