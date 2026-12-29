# Structured data: say only what the page shows

JSON-LD, printed by the template from the same fields as the page, so the two cannot differ. Google may act by hand
against markup for things a visitor cannot see. Schema helps machines read the page; it is not a ranking promise.

| Check | Right | Usual fix |
|---|---|---|
| schema-valid | It parses, has `@context`, ISO dates, and agrees with facts.json | Encode with the language's own function (`wp_json_encode`), never by hand |
| draft-schema | No draft text; each marked question is on the page | Print schema from the same field; empty field, no property |
| schema-breadcrumb | Every page but home | The SEO plugin's breadcrumb, or two or more ListItems with position, name, item |
| article-author | A real person or the organisation with a link, the same in every place | WordPress prints the author in the meta tag, share card, RSS, embed data and `/author/`: change the display name, or the post's author |
| article-date | The date in the markup shows on the page, with a label | "Published" and "Updated" from the post. No future date |
| review-date | "Reviewed" is a real review | Its own field, empty means not shown. Never the modified date |

## What to print
- **Every page:** WebPage and BreadcrumbList, joined with `@id`.
- **Home or about page:** Organization, or its nearest real type, with name, url, logo (112 px or more), `sameAs`,
  `legalName`, telephone as `+61 2 ...`. WebSite with name and url on the home page: Google's site name.
- **Local business:** `local.md`.
- **Article:** headline, image, author with name and url, datePublished and dateModified with a time zone.
- **Product:** name and an Offer with price as digits (`1200.00`) and priceCurrency (`AUD`). In the HTML, not by
  JavaScript, when prices change.
- **Service that is not open yet:** not in the list of services.

## What not to promise
- **FAQ:** Google stopped FAQ rich results on 7 May 2026. HowTo ended in 2023. Markup that is there may stay when it
  matches the page; never add it "for rich results".
- **Stars:** Google shows none for a business's reviews of itself, widgets included. No self-made `aggregateRating`.
- Reviewer, credentials and specialties: only what the client confirmed.

## Prove it
The script, then one page per template in Google's Rich Results Test (search.google.com/test/rich-results) and
validator.schema.org. Images, logo and `url` in the markup answer 200.

## Sources (read 2026-12-29)
developers.google.com/search/docs/appearance/structured-data/ : sd-policies, breadcrumb, article, organization,
local-business, product-snippet, merchant-listing, review-snippet. FAQ: developers.google.com/search/updates .
Dates: developers.google.com/search/docs/appearance/publication-dates . Site name: .../appearance/site-names
