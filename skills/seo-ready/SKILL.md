---
name: seo-ready
description: 'Checks a website''s developer side of SEO, AEO, GEO and AIO, and puts an SEO team''s work in exactly as given. Prevent mode: rules while building, then a scan before go-live (draft text, wrong facts, crawling, redirects, schema, links, images, tracking). Fix mode sorts an SEO audit sheet (.xlsx) and proves each fix. Use for "SEO check before go-live", "is this site SEO ready" or "do this SEO audit file". Not for keyword, wording or ranking advice.'
license: MIT
---

# seo-ready: the developer's side of SEO

We build and prove. The SEO team decides words, titles, keywords and which pages exist. This skill gives no advice,
score or opinion on those, and promises no ranking.

`S` below is this skill's `scripts/` folder. Python 3.9 or later, nothing to install. The scripts only read the site.

## Pick the mode
- A site or a template is being built, was changed, or is about to go live: **Prevent**.
- An SEO file, list or task arrived: **Fix**.
- A technical SEO audit is the task itself: Prevent, then every row of `references/dev-checklist.md`.

## Rules for both
1. **The script reads, the chat does not.** Never open page HTML, a workbook, `report.md` or `sorted.md` whole. Use the
   printed summary, then `show` for one check or one page.
2. **Fail** is proven: fix it. **Review**: look at the page, then fix it or accept it. **Not tested** is never a pass:
   test it another way, or name it in the report. **Report**: good to know.
3. SEO's words go in exactly as given. Say only a blocker, one line each, no opinion: leftover draft text, a missing
   piece, another client's name or number, two facts that disagree.
4. Never make up a fact, an author, a review, a date or a price. A missing fact is hidden on the page and asked for.
5. A live site is read slowly. Never raise the speed on a live site, and never point `--staging` at one.
6. Client facts and crawl folders stay in the project's private notes: never in a repo, a web folder or this skill.

## Prevent: right while building, then one check
Good templates make the last check short. It never takes longer than the build.

1. **Before the first template:** read `references/build-rules.md` and build it in. Start `facts.json`, the client's
   confirmed details (`references/facts.md`).
2. **First page of each template, and when a template changes:** only that page, minutes, not a full scan:
   `python S/seo_check.py run <address> --only /a-page/ --out <notes>/t-1 --facts <notes>/facts.json`
   Fix each Fail in the template or its field, `recheck` it (below), and only then copy it to more pages.
3. **Once before go-live:** the same command without `--only`, on the whole site, in a new folder. It should only confirm.
   - A staging site: `--staging`. WordPress: `--pages list.txt`, made with
     `wp post list --post_type=any --post_status=publish --field=url`, or a hidden page is missed.
   - One fix pass, then `python S/seo_check.py recheck <notes>/seo-1 --facts <notes>/facts.json` once: it reads the
     failing pages again. Still failing: stop, name the cause in one line, fix the cause. No third round, no extra reader.
   - A Review is listed once and never holds up go-live. Right as it is: under `accepted` in facts.json, with the reason.
   - The "By hand" rows of `references/dev-checklist.md`.
4. **After go-live**, once on the live domain: redirects, the 404 page, noindex and test addresses show only there.

A site that is already built, no facts yet: run it, then `python S/seo_check.py facts <folder> --out <notes>/facts.json`
drafts them from the site. A person confirms each value: what a site says about itself proves nothing.

Done: 0 Fail, each Review and Not tested named once, the run date and time in the report.

## Fix: an SEO file arrives
1. **Sort.** `python S/sort_sheet.py sort <files> --out <notes>/sheet`, then `show <notes>/sheet/sorted.json --bucket
   fix`, then `words` and `hand`. What the buckets mean and what the script can get wrong: `references/seo-sheet.md`.
2. **Plan** by page: ours (`fix`), exact words (`words`), and what waits (`client`, `pick`, `seo`). Rows that wait are
   listed, not done. Files that disagree: SEO picks, never us.
3. **Backup, then do it.** Copy words from `sorted.json`, never retype them.
4. **Prove** the task's pages only, never the whole site: `run --only <those pages>`, then
   `python S/sort_sheet.py verify <notes>/sheet/sorted.json <crawl folder>`: each text stands on its page exactly as
   given. The technical rows: the same run. One fix pass, one re-check.

Done: every row is done and proven, or listed with who it waits for. A row nobody can place is named, never dropped.

## References: open one, only when its row applies
| Checks | File |
|---|---|
| before the first template | `build-rules.md` |
| pages-read, redirects, missing-page, sitemap, canonical, crawlers, mixed-content, staging-address, hreflang, duplicate-page | `technical.md` |
| title-*, headings, links-*, page-basics, footer-year | `on-page.md` |
| schema-*, draft-schema, article-*, review-date | `schema.md` |
| AI answers: AEO, GEO, AIO | `ai-search.md` |
| facts-*, service-status, outside-contacts, a local business | `facts.md`, `local.md` |
| image-*, share-image, speed | `images-speed.md` |
| draft-text, identity, trackers, tracking-once, forms, phone-links, agency-badge | `trust.md` |
| Fix mode | `seo-sheet.md` |
| the whole developer audit, and what no script can check | `dev-checklist.md` |
