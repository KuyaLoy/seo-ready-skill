# On-page: tags, headings and links

SEO writes titles, descriptions and headings. We print them once, in the right tag, on the right page.

| Check | Right | Usual fix |
|---|---|---|
| title-present, title-unique | Each indexable page has its own title, description and H1 | Missing: ask SEO for the text. The same on archives: the template must print the term's name |
| title-brand | The brand once at the end | SEO's title already ends with the brand: turn the template's suffix off for that page. Never cut SEO's text |
| title-place | Title, H1 and address do not name different places | Two facts disagree: one line to SEO |
| headings | One H1; no level skipped; no heading tag in the footer, on a form label or for a small line above a title | Change the tag, keep the look with a class. The same text twice for desktop and mobile: print it once, lay it out with CSS |
| page-basics | `lang`, a viewport that lets people zoom, one title tag, one `<main>` | The base template |
| footer-year | This year | Print it with code |
| links-internal | Links go straight to a page that answers 200 | Point old links at the new address, do not lean on the redirect. An icon link needs an `aria-label` |
| links-hidden | No link to a noindex or retired page | Remove the link, or bring the page back: SEO says which |
| links-orphan | A link leads to every page | A listing, the menu or the footer. Which text links to add is SEO's choice |
| links-outbound | No 404 | 404: ask SEO for a new source. 403, 429 or a timeout: open it by hand, many public bodies block scripts |

## Rules worth knowing
- Google says heading order and the number of headings do not matter to it. We keep them right for screen readers and
  for clean code, so never sell them as a ranking gain.
- Google sets no length limit for titles and descriptions, and may show other text. Length is not a check here.
- A link is an `<a href="...">`. Google cannot follow `onclick`. The alt text is the link text of an image link.
- Paid links: `rel="sponsored"`. User content: `rel="ugc"`. Never `nofollow` on our own internal links.
- A FAQ question is a heading inside its button or summary, and the answer is in the HTML while it is closed.
- A new link SEO asks for: their words as link text, their target, inside the sentence they name.

## Sources (read 2026-12-29)
developers.google.com/search/docs/ : fundamentals/seo-starter-guide, appearance/title-link, appearance/snippet,
crawling-indexing/links-crawlable, crawling-indexing/qualify-outbound-links, crawling-indexing/special-tags
