# Technical: can search engines and AI read the right pages?

| Check | Right | Usual fix |
|---|---|---|
| pages-read | Every page gives 200 | 401: give `SEO_CHECK_AUTH`. 5xx, 508, 429: the host is at its limit; run again later, slower (`--delay 6`). Bot protection: allow our address, or export the pages another way |
| redirects | http, https, www and bare name lead to one https address, by one 301 or 308 | One rule in the server or CDN, not in three plugins. Two permanent hops (http to https, then www) are fine for HSTS |
| missing-page | A made-up address answers 404 or 410 | A 200 or a redirect to the home page is a "soft 404". Fix the theme's 404 template, or the "redirect 404 to home" plugin |
| sitemap | Exactly the live, indexable pages, on this host | The SEO plugin's settings. A true `lastmod` or none; never the build time on every page |
| canonical | One absolute tag, to the page itself, in the HTML source | Two tags: the theme and a plugin both print one. Never change it by JavaScript |
| crawlers | robots.txt answers 200 or 404 and blocks no page, script or style | Block only admin and search pages. noindex works only on a page that robots.txt does not block |
| duplicate-page | One content, one address | A 301 from the copy, or a canonical when both must stay |
| hreflang | Full addresses, each version lists itself and all others | `en-gb`, not `en-uk`; `x-default` for the rest |
| mixed-content, staging-address | No http file and no test address in the code | Search and replace in the database (`wp search-replace --dry-run` first), then the cache and generated CSS |

## Hidden and old pages
Each live noindex page: still needed? A replaced page gets a 301 to its best match, never all to the home page. A page
with no match answers 410. Which page wins is SEO's choice.

**Merging or moving pages:** backup, move the content SEO names, 301, then fix links, menu, canonical and sitemap.
Keep the redirect for a year or longer.

## JavaScript
The text, title, canonical, robots tag, links and schema stand in the raw HTML. A menu item is an `<a href>`, not a
button with a script. "Only N words" in the report: open the page source. A JavaScript app needs server rendering or
prerendering. Compare raw and rendered once per template: title, canonical, robots tag, schema.

## Size and server
- HTML under 2 MB per page: Googlebot reads no further.
- 5xx and 429 slow the crawl; pages that keep failing drop out of the index.
- Certificate valid for www and the bare name, renewed by itself.

## Sources (read 2026-12-29)
developers.google.com/search/docs/crawling-indexing/ : block-indexing, 301-redirects, consolidate-duplicate-urls,
canonicalization, sitemaps/build-sitemap, troubleshoot-crawling-errors, javascript/javascript-seo-basics, googlebot,
site-move-with-url-changes. hreflang: developers.google.com/search/docs/specialty/international/localized-versions .
Server codes: developers.google.com/crawling/docs/troubleshooting/http-status-codes
