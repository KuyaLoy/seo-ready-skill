# Trust, tracking, forms and phones

| Check | Right | Usual fix |
|---|---|---|
| draft-text | No "TBC", "[...]", "to be confirmed", "draft for review" anywhere, closed FAQs included | Hide the line or block until the fact arrives: an empty field prints nothing. Ask for the fact. Never fill it in ourselves |
| identity | Legal name and business number in the footer or on a legal page | From facts.json's source |
| agency-badge | "Website by ..." in plain text | "Empowered by" beside a clinic's or a bank's logo reads like an endorsement |
| phone-links | Every number can be tapped and dials what it shows | One helper prints text and `tel:` from the same field |
| trackers | Every tracker in the HTML is named on the privacy page | List them for whoever owns that page. Whether consent is needed is a legal decision, not ours |
| tracking-once | Each Google tag on every page, once | Tag in the theme and in a plugin: keep one |
| forms | The button says what happens | "Book now" that only sends a request: SEO or the client picks the word |

## By hand
- **Forms:** send one test lead per form (say it is a test): the mail arrives, the visitor sees a clear next step and
  a reply time that is true, the thank-you page is noindex, one conversion event fires. A link from a service page
  picks that service in the form.
- **Tracking:** Google Tag Assistant on one page per template; GA4's realtime view shows one page view per page.
- **Legal pages:** published only when signed off. The draft banner goes when the client says so, not before.
- **Author and reviewer:** real people with their consent, linked to a page about them. Google calls invented author
  profiles deceptive.
- **Stop it coming back (WordPress):** a pre-publish check that blocks "[", "TBC" and "Confirm:", if the client wants
  it.

## Health, legal and money sites
Claims, prices, credentials, waiting times and comparisons need a named person's sign-off. The script lists what
disagrees; the client decides. We never soften or strengthen a claim.

## Sources (read 2026-12-29)
developers.google.com/search/docs/fundamentals/creating-helpful-content (who, how and why; bylines)
