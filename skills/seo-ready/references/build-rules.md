# Build rules: right in the first template, before it is copied

A mistake in a template is on every page made from it. Build these in first, then run the script on the first page.
How to fix one: the file in the last column. The words themselves always come from SEO or the client.

## Every template
| Part | It has | More |
|---|---|---|
| Base | `lang`, a viewport that lets people zoom, one title tag, one `<main>`; text, links and schema in the raw HTML | `technical.md` |
| Title, description | One field each per page. The brand is added once, by one place, and can be turned off for a page | `on-page.md` |
| Headings | One H1 from its own field; H2 and H3 in order; none in the footer or on a form label. A small line above a title is a `<p>`. A size is a class, never another tag | `on-page.md` |
| Canonical, robots | One absolute canonical to the page itself, printed by one plugin or the framework. noindex on the thank-you page | `technical.md` |
| Share image | `og:image` with `og:image:alt`: the page's own photo, else a default | `images-speed.md` |
| Images | `alt` from its own field, `width` and `height`; the first big one not lazy | `images-speed.md` |
| Links | `<a href>` straight to the final address, with a trailing slash if the site uses one; an icon link has an `aria-label` | `on-page.md` |
| Footer | Legal name and business number from the facts; the year by code; "Website by ..." as plain text | `trust.md` |

## Facts: one source
Phones, email, address, hours, prices and planned dates live in one place: an options page, or one config file. Every
template, form, email and schema block prints them from there. Nobody types one into page text.
- **One phone helper** prints the number and its `tel:` link together.
- **An empty field prints nothing:** no label, no heading, no "TBC", no empty schema property.
- A service has a status field (open, planned). Planned: the page says so, and the form and the schema leave it out.
- Start `facts.json` now: it is the list of what to ask the client (`facts.md`).

## Schema
Printed by the template, from the same fields as the page, encoded by the language's own function (`schema.md`).
| Template | Types |
|---|---|
| Every page | WebPage; BreadcrumbList on all but home, from the same list as the visible breadcrumb |
| Home | Organization or its nearest real type, WebSite; a shop or clinic people visit: `local.md` |
| Service, product | Service, or Product with an Offer |
| Article | Article with author, datePublished, dateModified |
| Questions | Only what the page shows |

## Templates with more
- **Questions (FAQ):** each question is a heading inside its button or `<summary>`; the answer is in the HTML while
  closed.
- **Article:** a visible date with a label, "Updated" only when it changed; an author field that holds a person, never a
  login or the agency; "Reviewed by" is its own field, and empty means not shown.
- **Archive, category, author list:** title and H1 print the term's name. An empty or thin one: ask SEO, index or not.
- **Form:** labels are `<label>`, the thank-you page is noindex and fires the conversion once, the button's words are
  SEO's.
- **404:** answers 404, with links to the main pages. Never a redirect to home.

## Once for the whole site
- Tracking is loaded in one place: the theme, a plugin or a tag manager, never two of them. Each tracker is named on the
  privacy page.
- One sitemap and one robots.txt, by the SEO plugin or the framework. The live address comes from one setting, so no
  test address is left in the code.
- A test site is noindex by its environment setting, so it goes off by itself at go-live, and is checked there.

## Then prove the template
`python S/seo_check.py run <address> --only /a-page/ --out <notes>/t-service --facts <notes>/facts.json`
0 Fail on that page: copy the template. The rules above come from the areas' own files; their sources are there.
