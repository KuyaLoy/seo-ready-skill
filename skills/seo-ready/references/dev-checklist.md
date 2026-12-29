# The whole developer audit

Run the script first, then the "By hand" rows. One line per area in the report: the result, the proof, what is left.

| Area | Script checks | By hand (tool or eye) |
|---|---|---|
| Crawling and indexing | pages-read, crawlers, links-orphan | Search Console's own reports, only when the task includes access |
| Status codes and redirects | redirects, missing-page, links-internal | After a move: 20 old addresses with `curl -sI` |
| Canonicals and duplicates | canonical, duplicate-page, title-unique | An address with `?utm_source=x` has the clean canonical |
| Sitemap | sitemap | |
| Site structure and links | links-internal, links-hidden, links-orphan, links-outbound | Main pages within three clicks |
| Titles, descriptions, robots tags | title-present, title-brand, title-place | |
| Structured data | schema-valid, schema-breadcrumb, draft-schema | Rich Results Test, validator.schema.org, one page per template |
| Core Web Vitals and speed | image-size | Lighthouse mobile, three runs per template (`images-speed.md`) |
| Semantic HTML | headings, page-basics | validator.w3.org; Tab key through a page: focus shows, menu and FAQ open |
| JavaScript | crawlers ("only N words") | Raw against rendered: title, canonical, robots tag, schema, text |
| Mobile first | page-basics | 390 px by eye. Mobile and desktop send the same text, tags and schema |
| Images and media | image-alt, image-labels, image-size, share-image | Video has a poster, captions, no autoplay with sound |
| Trust and author signals | draft-text, facts-*, identity, article-*, review-date, agency-badge, service-status | Legal pages signed off |
| Tracking and analytics | tracking-once, trackers | Tag Assistant; one test lead per form (`trust.md`) |
| Server and security | mixed-content, staging-address | Certificate dates; compression and caching headers with `curl -sI`; security headers at securityheaders.com; no `.env`, `.git`, backup or debug log answers 200 |
| Code quality | page-basics | Console without errors on each template; no unused plugin or library |
| More languages or countries | hreflang | |
| Online shop | schema-valid (offers) | Product: name, image, price, currency, stock as shown. Filter addresses blocked or canonical; an empty filter answers 404 |
| AI answers | crawlers, facts-*, draft-schema | `ai-search.md`; firewall lets the search bots in |
| Local business | facts-*, phone-links | `local.md`; profile compared by eye |

## By hand on every go-live
1. Contrast, zoom and keyboard on the main template. Buttons on photos: look, no script sees that.
2. Each form: one test lead, the mail arrives, one event.
3. Staging's noindex and password are off on live, and on for staging.
4. The old site's addresses that had visitors lead somewhere useful.
5. `robots.txt` and the sitemap open in a browser, on the live domain.

Not in it: keywords, wording, content depth, backlinks and strategy. Those are the SEO team's.
