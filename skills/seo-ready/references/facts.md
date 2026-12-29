# facts.json: one confirmed version of every fact

The script compares every page, tag and schema block with this file. Start from `assets/facts.example.json`, or let
`seo_check.py facts` draft one. It holds client details: private notes only.

**Confirm first.** The client, a signed document or a public register confirms each value. Then fill `confirmed` with
the date and the source. Until then the report says "NOT confirmed". Two sources disagree: ask, never choose.

| Key | Holds |
|---|---|
| `brand`, `brand_names` | the name, and every accepted way to write it |
| `legal_name`, `business_number`, `company_number` | as registered (ABN, ACN) |
| `country_code` | `"61"` Australia (default), `"1"` US and Canada |
| `phones` | `number`, `label`: every number of ours, also direct lines |
| `emails`, `address` | `address`: street, locality, region, postcode |
| `hours`, `other_times` | opens, closes, last_arrival; other clock times that are right |
| `prices` | `amount`, `what` |
| `places` | suburbs or cities the site names, for title-place |
| `services` | `name`, `status` (open, planned, unknown), `pages`, `time` ("10 to 15 minutes") |
| `authors`, `agency_names` | people who may be an author; names that may never be one |
| `outside_contacts` | `name`, `number` or `numbers`, `email`, `checked` (date): other organisations' details |
| `banned_phrases` | `text`, `why`: wrong claims, an old name, another client's name when a site was copied |
| `retired_pages`, `noindex_ok` | pages nobody may link to; pages that are noindex on purpose (`/topic/*`) |
| `draft_ok` | finished text that only looks like a draft |
| `accepted` | `check`, `page`, `text`, `why`: a finding that is right as it is |

`accepted` needs a reason that someone else can check. Never accept to make the report green.

## The checks
| Check | Fix |
|---|---|
| facts-phone, -email, -address, -price, -time, -phrase | One field (options page, config) that every template prints. Typed copies in page text: replace them with that field or a shortcode |
| facts-phone, Review | An unknown number in page text: another organisation's goes in `outside_contacts`, a wrong one is fixed |
| facts-service-time | One time per service, from its own field |
| service-status | A planned service says so in the title, H1 or first screen (SEO's words), cannot be picked in a form and is not in the schema |
| outside-contacts | Call or open the organisation's own site, then update `checked` |

A key you leave out makes its check "Not tested", not a pass.
