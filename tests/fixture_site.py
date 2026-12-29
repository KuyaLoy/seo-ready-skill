"""A small made-up site, saved the way the crawl saves it. Every check passes on it; a test then plants one fault."""
import copy
import json
import os

START = "https://www.example.com/"
FACTS = {
    "confirmed": "2026-01-05, test data", "brand": "Example Clinic", "brand_names": ["Example Clinic", "Example"],
    "legal_name": "Example Holdings Pty Ltd", "business_number": "12 345 678 901", "country_code": "61",
    "phones": [{"number": "02 9000 0000", "label": "main"}, {"number": "1300 000 000", "label": "free call"}],
    "emails": ["hello@example.com"],
    "address": {"street": "10 Sample Street", "locality": "Sampletown", "region": "NSW", "postcode": "2000"},
    "hours": {"opens": "08:00", "closes": "18:00", "last_arrival": "5:30pm"}, "other_times": [],
    "prices": [{"amount": "$250", "what": "visit"}], "places": ["Sampletown", "Otherville"],
    "services": [{"name": "Eye test", "status": "open", "pages": ["/eye-test/"], "time": "20 to 25 minutes"},
                 {"name": "Hearing test", "status": "planned", "pages": ["/hearing-test/"]}],
    "authors": [{"name": "Alex Sample"}], "agency_names": ["Sample Agency"],
    "outside_contacts": [{"name": "Advice line", "number": "1800 000 111", "checked": "2999-01-01"}],
    "banned_phrases": [{"text": "until 6pm", "why": "last arrival is 5:30pm"}], "retired_pages": ["/old/"],
    "noindex_ok": ["/topic/*"],
}
ORG = {"@context": "https://schema.org", "@type": "LocalBusiness", "@id": START + "#org", "name": "Example Clinic",
       "alternateName": "Example", "description": "A clinic.", "url": START, "sameAs": ["https://social.example.org/x"],
       "telephone": "+61 2 9000 0000",
       "address": {"@type": "PostalAddress", "streetAddress": "10 Sample Street", "addressLocality": "Sampletown",
                   "postalCode": "2000"},
       "openingHoursSpecification": [{"@type": "OpeningHoursSpecification", "opens": "08:00", "closes": "18:00"}]}
FOOTER = """<footer><p>Example Clinic, Example Holdings Pty Ltd, ABN 12 345 678 901. 10 Sample Street, Sampletown NSW 2000</p>
<p><a href="tel:+61290000000">(02) 9000 0000</a></p><a href="/privacy/">Privacy</a>
<a href="https://agency.example.org/">Website by Sample Agency</a></footer>"""
HEAD = """<!doctype html><html lang="en-AU"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<script async src="https://www.googletagmanager.com/gtag/js?id=G-TEST123456"></script><title>{title}</title>
<meta name="description" content="{description}"><link rel="canonical" href="{url}">
<meta property="og:title" content="{title}"><meta property="og:image" content="https://www.example.com/img/{slug}-share.jpg">
<meta property="og:image:alt" content="{h1}">{head}
<script type="application/ld+json">{schema}</script></head><body><header><a href="/">Example Clinic</a>
<nav><a href="/eye-test/">Eye test</a></nav></header><main><h1>{h1}</h1>{body}</main>{footer}</body></html>"""
PAD = {
    "/": "Our team sees walk in patients every single day of the week, and the front desk helps each visitor find the "
         "right room, fill in the right form and get home again with a clear plan in writing.",
    "/eye-test/": "Bring your referral and the glasses you wear now, leave contact lenses out for a day, and tell the "
               "optometrist about any medicine you take so that the plan can be changed before anything starts.",
    "/hearing-test/": "The quiet room is being fitted out now, and this page will carry the booking steps, the preparation list "
             "and the usual waiting times on the day when the first patient can be seen there.",
    "/guide/": "Glasses need no care beyond a soft cloth, while lenses want clean hands and a fresh case every "
               "month, so a careful talk about your day tells you more than guessing at home on a screen.",
    "/privacy/": "We keep health records for as long as the law asks, we share them with your own doctor when you agree, "
                 "and we use Google Analytics to count visits without ever reading what a patient wrote.",
}


def page(path, title, h1, body, schema=(), head="", footer=FOOTER):
    url = START.rstrip("/") + path
    blocks = [ORG, *schema]
    if path != "/":
        blocks.append({"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": 1, "name": h1}]})
    return HEAD.format(title=title, description=f"About: {h1}.", url=url, slug=path.strip("/") or "home", h1=h1, head=head,
                       schema=json.dumps({"@context": "https://schema.org", "@graph": blocks}),
                       body=f"<p>{PAD[path]}</p>{body}", footer=footer)


FAQ = {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Do I need a referral?",
                                          "acceptedAnswer": {"@type": "Answer", "text": "Yes, from your doctor."}}]}
ARTICLE = {"@type": "Article", "headline": "Glasses or lenses", "datePublished": "2026-01-02T09:00:00+00:00",
           "dateModified": "2026-02-03T09:00:00+00:00", "author": {"@type": "Person", "name": "Alex Sample"}}


def good_site():
    """(site.json, {path: html})"""
    pages = {
        "/": page("/", "Example Clinic", "Care in Sampletown", """
<p>We are open 8am to 6pm, last arrival 5:30pm. A visit costs $250. Start with our <a href="/eye-test/">eye test service</a> page.</p>
<img src="/img/desk-800x600.jpg" alt="The front desk" width="800" height="600"><p>Advice line: <a href="tel:1800000111">1800 000 111</a></p>
<form action="/send"><label>Name <input name="n"></label><button type="submit">Send request</button></form>"""),
        "/eye-test/": page("/eye-test/", "Eye test in Sampletown | Example Clinic", "Eye test in Sampletown", """
<p>An eye test takes 20 to 25 minutes, and our guide on <a href="/guide/">glasses or lenses</a> tells you what suits you.</p>
<h2>Questions</h2><details><summary><h3>Do I need a referral?</h3></summary><p>Yes, from your doctor.</p></details>
<h3>Cost</h3><p>Ask us.</p>""", [FAQ]),
        "/hearing-test/": page("/hearing-test/", "Hearing test, coming soon | Example Clinic", "Hearing test is coming soon", """
<p>Until then our <a href="/eye-test/">eye test room</a> is open for you and your family doctor.</p>"""),
        "/guide/": page("/guide/", "Glasses or lenses: how to choose | Example Clinic", "Do glasses or lenses suit you?", """
<p>By Alex Sample, 2 January 2026</p><p>If in doubt, ask for <a href="/eye-test/">an eye test at the clinic</a> on the same day.
See also <a href="https://health.example.org/glasses">the national advice on glasses</a> for more.
Our <a href="/hearing-test/">coming Hearing test room</a> and <a href="/privacy/">privacy rules</a> have their own pages.</p>""", [ARTICLE]),
        "/privacy/": page("/privacy/", "Privacy policy | Example Clinic", "Privacy policy", """
<p>Write to <a href="mailto:hello@example.com">hello@example.com</a> or read about <a href="/hearing-test/">the new room</a> first.</p>"""),
        "/thank-you/": page("/privacy/", "Thank you | Example Clinic", "Thank you", "").replace("privacy/\">\n<meta", "x\">\n<meta")
        .replace("</title>", '</title><meta name="robots" content="noindex">').replace("About: Thank you.", "Thanks page."),
    }
    pages["/thank-you/"] = pages["/thank-you/"].replace(PAD["/privacy/"], "We will call you back.")
    base = START.rstrip("/")
    ok = {"status": 200, "error": ""}
    site = {
        "start": START, "date": "2026-01-05 10:00", "finished": True, "notes": [], "server_errors": [], "links": {},
        "robots": {"status": 200, "text": "User-agent: *\nDisallow: /wp-admin/\nSitemap: " + START + "sitemap.xml"},
        "sitemaps": [], "in_sitemap": [base + p for p in pages if p != "/thank-you/"],
        "wordpress": {"read": True, "why": "", "urls": []}, "feed": {"status": 200, "authors": ["Alex Sample"]},
        "missing_page": {"status": 404, "location": "", "error": ""},
        "outbound": {"https://health.example.org/glasses": {"status": 200, "location": "", "error": ""}},
        "hosts": [{"url": u, "tries": [chain, chain]} for u, chain in [
            (START, [dict(ok, url=START)]),
            ("http://www.example.com/", [dict(ok, url="http://www.example.com/", status=301), dict(ok, url=START)]),
            ("https://example.com/", [dict(ok, url="https://example.com/", status=301), dict(ok, url=START)])]],
        "pages": {base + p: {"status": 200, "location": "", "type": "text/html", "x_robots": "", "error": "", "found_by": "sitemap",
                             "file": f"html/{i}.html"} for i, p in enumerate(pages)}}
    return copy.deepcopy(site), pages


def save(folder, site, pages):
    os.makedirs(os.path.join(folder, "html"), exist_ok=True)
    base = START.rstrip("/")
    for path, html in pages.items():
        record = site["pages"].setdefault(base + path, {
            "status": 200, "location": "", "type": "text/html", "x_robots": "", "error": "", "found_by": "link",
            "file": f"html/{len(site['pages'])}.html"})
        if record["file"]:
            with open(os.path.join(folder, record["file"]), "w", encoding="utf-8") as f:
                f.write(html)
    with open(os.path.join(folder, "site.json"), "w", encoding="utf-8") as f:
        json.dump(site, f)
