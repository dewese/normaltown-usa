# Normaltown USA: notes for Claude

Static site for https://www.normaltownusa.com ("money for normal people"). One Python script,
`build.py` (standard library only), turns `Posts/` and `site/` into `dist/`, and Cloudflare Pages
serves `dist/` from `main`. README.md has the full details on content format, theming and hosting.

## This project runs in the cloud

The owners work from their phones. Nothing should depend on a laptop.

- Don't ask them to run a local command, open a local file or preview on localhost. Do it in the
  session. For a visual change, share a screenshot, or push a branch for a Cloudflare preview.
- Don't rely on an absolute path such as `/Users/...`, or on files that exist only on one computer.
- Work isn't saved until it's pushed. Say what was pushed and where.
- Explain things in plain English. The owners aren't developers.

## This repo is public

Never commit traffic numbers, reports, roadmaps, research, reviewer or member names, keys or
credentials here. Those belong in the private companion repo, `dewese/normaltown-private`:

- `rules/`: content rules, wording lists and monthly plans
- `roadmap-content.md`, `roadmap-development.md`: what to do next
- `weekly/`, `reports/`: site checks and traffic
- `research/`: background research, never published

Before writing or editing posts, or planning work, read the files in the private repo's `rules/`.
Where two notes conflict, the newer one wins. If the session doesn't have that repo, ask the owners
to add it rather than guessing at the rules.

The scripts in `monitor/` expect the private repo at `monitor/private` (a git-ignored link).

## Publishing

- **Posts:** add `Posts/YYYY/MM/DD/` with `article.md`, `publish.md` and the image files, copying the
  structure of a recent post. Commit the post folder only, not `dist/`. The "Daily publish" GitHub
  Action rebuilds each day and releases posts whose date has arrived, so writing ahead is safe.
- **CrowdHealth offer card:** `build.py` adds it to CrowdHealth and Health posts, the homepage and the
  guide, so don't write one into `article.md`. Its words, 2027 prices and the posts that skip it are
  in the `OFFER_*` settings, and the homepage's popular questions are in `HOME_POPULAR`.
- **Site changes** (`build.py`, `site/`, `brand/`): run `python3 build.py`, check the result, and
  commit `dist/` along with the source. Build from a clone with full history
  (`git fetch --unshallow origin` if it's shallow), because "Updated" dates come from git history.
- Pushing to `main` changes the live site. Push there when the owners ask for the change to go
  live; otherwise use a branch.
- **Shared numbers live in `site/facts.txt`.** In posts, `publish.md` and pages, write `{{bills_funded}}`,
  `{{funded_rate}}`, `{{members}}` or `{{trustpilot_rating}}`, never the number itself. To change one
  everywhere, edit that file. Two pictures listed there need redrawing by hand.
- **CrowdHealth landing pages** (improve these instead of adding a competing post): pre-existing conditions, cancer
  (`cancer-a-few-months-after-joining`), `crowdhealth-review`, `crowdhealth-cost`, `crowdhealth-promo-code`,
  `crowdhealth-states`, pregnancy (`having-a-baby-on-crowdhealth`). Keep their slugs.
- `:::calculator` puts the price calculator on a page, once per page (`:::calculator 0 2` opens on two people 55 to 64; prices in `CALC_PRICES`). `/crowdhealth/questions/` builds
  itself from the `## Questions I get about this` section of every CrowdHealth post.
- CrowdHealth links keep `referral_code=NORMAL`. River signup links keep `r=EYL3QNCO`.

## Already automated

These run in the cloud, so don't build duplicates: the daily publish (GitHub Actions), and Claude
scheduled tasks for the daily site check, the Monday report and the Sunday writer. The daily
traffic pull is a GitHub Action in the private repo.
