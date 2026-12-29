# Local business

The name, address and phone of each location come from one place (`facts.md`) and read the same in the header, footer,
contact page, schema and forms.

## On the page
- Address as text, a link to the map, the phone as a `tel:` link that dials the number it shows.
- Opening hours with the last arrival or last booking time, when the client has one. Both labelled. Public holidays: a
  field the client can change.
- Each location: its own address, phone, hours and `LocalBusiness` block with the `url` of that location.
- A map embed loads late (`loading="lazy"`) and has a title.

## Schema
- Required: `name` and `address`. Add `telephone` with country and area code, `openingHoursSpecification`, `geo`, `url`,
  `image`, and `priceRange` when it is true.
- The nearest real type (`Dentist`, `Plumber`, `MedicalClinic`), not a plain `Organization`.
- Departments with their own phone or hours: `department`, each with its own name.
- `areaServed`: only places SEO or the client lists.
- No star rating of ourselves (`schema.md`).

## Google Business Profile
The client's or SEO's account: we do not change it. Compare its name, address, phone, hours and website link with
facts.json by eye. A difference is one line to SEO. Google names relevance, distance and prominence for local ranking
and asks for a complete, accurate profile; it does not say that matching listings elsewhere raise the ranking, so do
not promise that.

## Location pages
Which places get a page, and its text, is SEO's choice. Ours: the template, unique title and H1 fields, the right
location's details, breadcrumb, links from the locations page, and no page live with another suburb's name in it
(`title-place`).

## Sources (read 2026-12-29)
developers.google.com/search/docs/appearance/structured-data/local-business ;
support.google.com/business/answer/7091 (ranking) ; support.google.com/business/answer/3038177 (guidelines)
