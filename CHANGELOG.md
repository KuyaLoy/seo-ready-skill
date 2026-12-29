# Changelog

Semantic Versioning: fix = patch, new rule or check = minor, changed workflow = major.

## [Unreleased]

## [0.1.0] - 2026-12-29

First version.

- **While building:** `references/build-rules.md` says what each template must have before it is copied, and
  `seo_check.py run --only /a-page/` checks the first page of each template. What needs the whole site says "Not
  tested" there, never a pass.
- **Prevent mode, once before go-live:** `seo_check.py run` reads a whole site (sitemap, every internal link,
  WordPress's own list, a list you give) and runs its checks on the saved copy: draft text, one version of every fact,
  crawling, redirects, canonicals, sitemap, structured data, headings, links, images, authors and dates, phones,
  forms, trackers. It prints 40 lines at most. Live sites are read slowly, local and staging sites several pages at a
  time.
- **Fix mode:** `sort_sheet.py` sorts an SEO team's .xlsx or .csv by who can act on each row, holds what waits for the
  client, never files an instruction or a note ("TBD") as words to paste, takes the final column over the draft, and
  proves that each supplied text stands on its page exactly.
- `facts.json`: one confirmed version of every fact, kept in the project's private notes.
- One final run, one fix pass, one re-check of what failed: no QA loop.
- Eleven short references, a developer's audit checklist among them. Each rule about a search engine names the official
  page it was checked against.
- The structure (a short SKILL.md, one reference per area, a proof per step) follows
  [usmansharjeel619/seo-aeo-geo-skill](https://github.com/usmansharjeel619/seo-aeo-geo-skill) (MIT). No code was copied.
