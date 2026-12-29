"""Every check: it passes on the good site, and it catches the fault planted for it."""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "skills", "seo-ready", "scripts")]
sys.dont_write_bytecode = True

import fixture_site as fx  # noqa: E402
from pageread import is_test_host  # noqa: E402
from site_checks import CHECKS, Site, clock_key, cut, dates_in, draft_at, draft_marks, phone_key, phones_in, run_checks  # noqa: E402

MAIN_END = "</main>"


def results(site, pages, facts=None, only=()):
    with tempfile.TemporaryDirectory() as folder:
        fx.save(folder, site, pages)
        return {r["check"]: r for r in run_checks(Site(folder, fx.FACTS if facts is None else facts), only)}


def body(path, html):
    """Adds html at the end of a page's content."""
    return lambda s, p, f: p.__setitem__(path, p[path].replace(MAIN_END, html + MAIN_END))


def swap(path, old, new):
    def change(s, p, f):
        assert old in p[path], f"{old!r} is not on {path}"
        p[path] = p[path].replace(old, new)
    return change


def footer(html):
    return lambda s, p, f: p.update({k: v.replace("</footer>", html + "</footer>") for k, v in p.items()})


def host_status(status):
    return lambda s, p, f: [t[0].update(status=status) for t in s["hosts"][1]["tries"]]


def hidden_page(s, p, f):
    p["/areas/"] = p["/thank-you/"].replace("Thank you", "Areas we serve").replace('rel="canonical" href="https://www.example.com/x"', 'rel="canonical" href="https://www.example.com/areas/"')


GUIDE = "https://www.example.com/guide/"
# (check, level, part of the finding, the planted fault)
FAULTS = [
    ("pages-read", "Not tested", "508", lambda s, p, f: s["pages"][GUIDE].update(status=508, file="")),
    ("pages-read", "Not tested", "hidden page", lambda s, p, f: s["wordpress"].update(read=False)),
    ("draft-text", "Fail", "TBC", body("/eye-test/", "<p>Price TBC</p>")),
    ("draft-text", "Fail", "IN A HEADING", body("/eye-test/", "<h2>[Confirm opening date]</h2>")),
    ("draft-text", "Fail", "legal page", body("/privacy/", "<p>Legal review required</p>")),
    ("draft-schema", "Fail", "to be confirmed", swap("/eye-test/", '"text": "Yes, from your doctor."', '"text": "To be confirmed"')),
    ("draft-schema", "Fail", "only in the markup", swap("/eye-test/", "<h3>Do I need a referral?</h3>", "<h3>Referral?</h3>")),
    ("facts-phone", "Fail", "02 9000 0009", body("/", "<p>Call 02 9000 0009</p>")),
    ("facts-phone", "Fail", "tel:0290000008", body("/", '<a href="tel:0290000008">Call us</a>')),
    ("facts-phone", "Review", "another organisation", body("/", "<p>Ask Example Helpline on 1300 555 777</p>")),
    ("facts-phone", "Fail", "almost our", body("/", "<p>Call 02 9000 0010</p>")),
    ("facts-email", "Fail", "admin@example.com", body("/", "<p>admin@example.com</p>")),
    ("facts-address", "Fail", "12 Sample", body("/", "<p>Find us at 12 Sample Street</p>")),
    ("facts-address", "Fail", "postcode reads 2001", body("/", "<p>Sampletown NSW 2001</p>")),
    ("facts-address", "Fail", "business number", body("/", "<p>ABN 12 345 678 999</p>")),
    ("facts-price", "Fail", "$330", body("/", "<p>From $330</p>")),
    ("facts-time", "Fail", "7am", body("/", "<p>Open from 7am</p>")),
    ("facts-time", "Review", "3pm", body("/", "<p>The lift is serviced at 3pm</p>")),
    ("draft-text", "Review", "before launch", body("/hearing-test/", "<p>Fees are set before launch</p>")),
    ("facts-phrase", "Fail", "until 6pm", body("/", "<p>Open until 6pm every day</p>")),
    ("facts-service-time", "Review", "30 minutes", body("/", "<p>An eye test takes 30 minutes.</p>")),
    ("outside-contacts", "Review", "last checked 2020", lambda s, p, f: f["outside_contacts"][0].update(checked="2020-01-01")),
    ("image-alt", "Fail", "no alt attribute", body("/", '<img src="/a.jpg">')),
    ("image-alt", "Review", "empty alt", body("/", '<img src="/a.jpg" alt="">')),
    ("image-alt", "Review", "file name", body("/", '<img src="/front-door.jpg" alt="front door.jpg">')),
    ("image-labels", "Fail", "different alt", lambda s, p, f: (
        body("/", '<img src="/a-300x200.jpg" alt="Hearing test scanner">')(s, p, f), body("/eye-test/", '<img src="/a.jpg" alt="Eye test chair">')(s, p, f))),
    ("image-labels", "Review", "concept", body("/", '<img src="/b.jpg" alt="Concept of the lobby">')),
    ("share-image", "Fail", "no og:image", swap("/", 'property="og:image"', 'property="og:x"')),
    ("share-image", "Fail", "no og:image:alt", swap("/", 'property="og:image:alt"', 'property="og:x"')),
    ("schema-valid", "Fail", "does not parse", body("/", '<script type="application/ld+json">{"a":}</script>')),
    ("schema-valid", "Fail", "country code", swap("/", '"telephone": "+61 2 9000 0000"', '"telephone": "0290000000"')),
    ("schema-valid", "Fail", "closes 17:00", swap("/", '"closes": "18:00"', '"closes": "17:00"')),
    ("schema-valid", "Fail", "name", swap("/", '"name": "Example Clinic"', '"name": "Exampel Clinic"')),
    ("schema-breadcrumb", "Fail", "BreadcrumbList", swap("/eye-test/", '"BreadcrumbList"', '"ItemList"')),
    ("article-author", "Fail", "login name", swap("/guide/", "</title>", '</title><meta name="author" content="site-dev">')),
    ("article-author", "Fail", "blank author", swap("/guide/", '"name": "Alex Sample"', '"name": ""')),
    ("article-author", "Fail", "agency", lambda s, p, f: s["feed"].update(authors=["Sample Agency"])),
    ("article-author", "Fail", "no link", swap("/guide/", '"@type": "Person", "name": "Alex Sample"',
                                                '"@type": "Organization", "name": "Example Clinic"')),
    ("article-date", "Fail", "only in the markup", swap("/guide/", ", 2 January 2026", "")),
    ("article-date", "Fail", "no name after it", body("/guide/", "<div><p>Reviewed by</p><p>TBC</p></div>")),
    ("review-date", "Review", "modified date", body("/guide/", "<p>Reviewed 3 February 2026</p>")),
    ("redirects", "Fail", "does not redirect", lambda s, p, f: [t.pop() and t[0].update(status=200) for t in [s["hosts"][1]["tries"][0]]]),
    ("redirects", "Fail", "temporary", host_status(302)),
    ("sitemap", "Fail", "not in the sitemap", lambda s, p, f: s["in_sitemap"].remove(GUIDE)),
    ("sitemap", "Fail", "but noindex", swap("/guide/", "</title>", '</title><meta name="robots" content="noindex">')),
    ("sitemap", "Review", "still needed", hidden_page),
    ("canonical", "Fail", "canonical is", swap("/guide/", 'rel="canonical" href="https://www.example.com/guide/"',
                                                'rel="canonical" href="https://www.example.com/"')),
    ("crawlers", "Fail", "Googlebot", lambda s, p, f: s["robots"].update(text="User-agent: *\nDisallow: /")),
    ("crawlers", "Review", "PerplexityBot", lambda s, p, f: s["robots"].update(text="User-agent: PerplexityBot\nDisallow: /")),
    ("crawlers", "Review", "cannot quote", swap("/", "</title>", '</title><meta name="robots" content="nosnippet">')),
    ("crawlers", "Fail", "answers 503", lambda s, p, f: s["robots"].update(status=503, text="")),
    ("crawlers", "Fail", "out of this page", lambda s, p, f: s["robots"].update(text="User-agent: *\nDisallow: /gui")),
    ("crawlers", "Review", "from /js/app.js", lambda s, p, f: (body("/", '<script src="/js/app.js"></script>')(s, p, f), s["robots"].update(
        text="User-agent: *\nDisallow: /js/"))),
    ("crawlers", "Review", "nofollow", swap("/", "</head>", '<meta name="robots" content="index"><meta name="robots" content="nofollow"></head>')),
    ("crawlers", "Fail", "MB of HTML", lambda s, p, f: s["pages"][GUIDE].update(bytes=3_000_000)),
    ("crawlers", "Review", "meta refresh", swap("/", "</head>", '<meta http-equiv="refresh" content="0;url=/eye-test/"></head>')),
    ("canonical", "Fail", "in the header", lambda s, p, f: s["pages"][GUIDE].update(link='<https://www.example.com/>; rel="canonical"')),
    ("canonical", "Review", "og:url", swap("/", "</head>", '<meta property="og:url" content="https://www.example.com/x/"></head>')),
    ("sitemap", "Fail", "another host", lambda s, p, f: s.update(sitemap_odd=["http://x.test/ is on another host"])),
    ("sitemap", "Fail", "answers 404", lambda s, p, f: s["sitemaps"].append({"url": "https://www.example.com/s.xml", "status": 404, "error": ""})),
    ("schema-valid", "Fail", "without \"@context\"", body("/", '<script type="application/ld+json">{"@type": "Thing"}</script>')),
    ("schema-valid", "Fail", "ISO date", swap("/guide/", "2026-01-02T09:00:00+00:00", "2 January 2026")),
    ("schema-valid", "Review", "star rating", swap("/", '"alternateName": "Example"', '"aggregateRating": {"@type": "AggregateRating"}')),
    ("schema-valid", "Fail", "offer price", body("/", '<script type="application/ld+json">{"@context": "https://schema.org", "@type": "Product",'
                                                '"offers": {"@type": "Offer", "price": "$1,200", "priceCurrency": "AUD"}}</script>')),
    ("schema-valid", "Fail", "priceCurrency", body("/", '<script type="application/ld+json">{"@context": "https://schema.org", "@type": '
                                                  '"Offer", "price": "12.50", "priceCurrency": "$"}</script>')),
    ("hreflang", "Fail", "full address", swap("/", "</head>", '<link rel="alternate" hreflang="en" href="/"></head>')),
    ("hreflang", "Not tested", "was not read", swap("/", "</head>", '<link rel="alternate" hreflang="fr" href="https://fr.example.com/"></head>')),
    ("staging-address", "Fail", "staging.example.com", body("/", '<img src="https://staging.example.com/a.jpg" alt="Door">')),
    ("staging-address", "Fail", "example.test", body("/", '<script>var a="http:\\/\\/example.test\\/x"</script>')),
    ("links-internal", "Fail", "no text or label", body("/", '<a href="/hearing-test/"><svg></svg></a>')),
    ("mixed-content", "Fail", "over http", body("/", '<img src="http://www.example.com/c.jpg" alt="Door">')),
    ("title-present", "Fail", "no title", swap("/", "<title>Example Clinic</title>", "")),
    ("title-present", "Fail", "no meta description", swap("/", 'name="description"', 'name="x"')),
    ("title-unique", "Fail", "same title", swap("/hearing-test/", "<title>Hearing test, coming soon |", "<title>Eye test in Sampletown |")),
    ("title-unique", "Review", "same H1", lambda s, p, f: (hidden_page(s, p, f), swap("/areas/", "<h1>Areas we serve", "<h1>Hearing test is coming soon")(s, p, f))),
    ("title-brand", "Fail", "side by side", swap("/hearing-test/", "<title>Hearing test, coming soon |", "<title>Work at Example Clinic |")),
    ("headings", "Fail", "no H1", swap("/", "<h1>Care in Sampletown</h1>", "")),
    ("headings", "Fail", "2 H1s", body("/", "<h1>Another</h1>")),
    ("headings", "Fail", "skipped level", body("/", "<h3>Too deep</h3>")),
    ("headings", "Fail", "same text twice", body("/", "<h2><span>Our rooms</span><span>Our rooms</span></h2>")),
    ("headings", "Fail", "in the footer", footer("<h2>Services</h2>")),
    ("headings", "Fail", "form label", body("/", "<form><label><h2>Your name</h2><input></label></form>")),
    ("headings", "Report", "single H3", body("/", "<h2>Rooms</h2><h3>Room one</h3>")),
    ("headings", "Report", "no heading tag", body("/", "<details><summary>Can I park there?</summary>Yes.</details>")),
    ("title-place", "Review", "two facts disagree", swap("/eye-test/", "<h1>Eye test in Sampletown", "<h1>Eye test in Otherville")),
    ("service-status", "Fail", "do not say so", lambda s, p, f: p.__setitem__("/hearing-test/", p["/hearing-test/"].replace(
        "Hearing test, coming soon", "Hearing test").replace("Hearing test is coming soon", "Hearing test scans"))),
    ("service-status", "Fail", "in a form", body("/", "<form><select><option>Hearing test</option></select></form>")),
    ("service-status", "Fail", "markup offers", swap("/", '"alternateName": "Example"',
                                                      '"availableService": {"@type": "MedicalTest", "name": "Hearing test"}')),
    ("footer-year", "Fail", "out of date", footer("<p>\u00a9 2020 Example</p>")),
    ("page-basics", "Fail", "no lang", swap("/", '<html lang="en-AU">', "<html>")),
    ("page-basics", "Fail", "no mobile viewport", swap("/", 'name="viewport"', 'name="x"')),
    ("page-basics", "Fail", "zooming", swap("/", "initial-scale=1", "initial-scale=1, user-scalable=no")),
    ("page-basics", "Fail", "2 title tags", swap("/", "</head>", "<title>Again</title></head>")),
    ("image-size", "Review", "no width and height", body("/", '<img src="/a.jpg" alt="Door">')),
    ("image-size", "Review", "lazy-loaded", swap("/", "</h1>", '</h1><img src="/a.jpg" alt="Door" width="900" height="600" loading="lazy">')),
    ("duplicate-page", "Review", "same content", lambda s, p, f: p.__setitem__("/copy/", (p["/guide/"] + "").replace(
        "https://www.example.com/guide/", "https://www.example.com/copy/"))),
    ("hreflang", "Fail", "not a language", swap("/", "</head>", '<link rel="alternate" hreflang="en-uk" href="/"></head>')),
    ("hreflang", "Fail", "point back", swap("/", "</head>", '<link rel="alternate" hreflang="en" href="/">'
                                             '<link rel="alternate" hreflang="fr" href="/hearing-test/"></head>')),
    ("hreflang", "Fail", "its own address", swap("/", "</head>", '<link rel="alternate" hreflang="fr" href="/hearing-test/"></head>')),
    ("missing-page", "Fail", "answers 200", lambda s, p, f: s["missing_page"].update(status=200)),
    ("missing-page", "Fail", "goes to", lambda s, p, f: s["missing_page"].update(status=301, location=fx.START)),
    ("missing-page", "Not tested", "not tested", lambda s, p, f: s.pop("missing_page")),
    ("tracking-once", "Fail", "2 times", swap("/", "</head>", '<script src="https://www.googletagmanager.com/gtag/js?id=G-TEST123456">'
                                               "</script></head>")),
    ("tracking-once", "Fail", "is missing on 1", swap("/hearing-test/", "gtag/js?id=G-TEST123456", "gtag/js")),
    ("links-internal", "Fail", "broken link", lambda s, p, f: (body("/", '<a href="/gone/">Gone page</a>')(s, p, f), s["pages"].update(
        {"https://www.example.com/gone/": {"status": 404, "location": "", "error": "", "file": "", "x_robots": ""}}))),
    ("links-internal", "Fail", "through a redirect", lambda s, p, f: (body("/", '<a href="/eye-test">eye test room</a>')(s, p, f), s["links"].update(
        {"https://www.example.com/eye-test": {"status": 301, "location": "https://www.example.com/eye-test/", "error": ""}}))),
    ("links-internal", "Fail", "nowhere", body("/", '<a href="#">Book now</a>')),
    ("links-hidden", "Fail", "noindex page", lambda s, p, f: (hidden_page(s, p, f), body("/", '<a href="/areas/">Areas</a>')(s, p, f))),
    ("links-hidden", "Fail", "retired", body("/", '<a href="/old/">Old page</a>')),
    ("links-internal", "Not tested", "not opened", body("/", '<a href="/new-page/">New page</a>')),
    ("links-orphan", "Review", "links here", lambda s, p, f: p.__setitem__("/alone/", p["/hearing-test/"])),
    ("canonical", "Fail", "2 canonical", swap("/", "</head>", '<link rel="canonical" href="https://www.example.com/"></head>')),
    ("links-outbound", "Fail", "broken (404)", lambda s, p, f: s["outbound"]["https://health.example.org/glasses"].update(status=404)),
    ("links-outbound", "Not tested", "by hand (403)", lambda s, p, f: s["outbound"]["https://health.example.org/glasses"].update(status=403)),
    ("links-outbound", "Report", "moved", lambda s, p, f: s["outbound"]["https://health.example.org/glasses"].update(
        status=301, location="https://health.example.org/new")),
    ("phone-links", "Fail", "cannot be tapped", body("/", "<p>Call 02 9000 0000 today</p>")),
    ("phone-links", "Fail", "dials", body("/", '<a href="tel:0290000005">02 9000 0000</a>')),
    ("phone-links", "Review", "both are ours", body("/", '<div>02 9000 0000 <a href="tel:1300000000">Call us</a></div>')),
    ("phone-links", "Review", "shows 02 9000 0000, dials 1300", body(
        "/", '<div><p>02 9000 0000</p><a href="tel:1300000000">1300 000 000</a></div>')),
    ("forms", "Review", "Book online", swap("/", "Send request", "Book online")),
    ("identity", "Fail", "legal name", lambda s, p, f: p.update({k: v.replace("Example Holdings Pty Ltd", "") for k, v in p.items()})),
    ("identity", "Fail", "business number", lambda s, p, f: p.update({k: v.replace("ABN 12 345 678 901", "") for k, v in p.items()})),
    ("agency-badge", "Review", "Empowered by", lambda s, p, f: p.update({k: v.replace("Website by", "Empowered by") for k, v in p.items()})),
    ("trackers", "Fail", "clarity.ms", body("/", '<script>t.src="https://www.clarity.ms/tag/x"</script>')),
    ("trackers", "Review", "unknown script", body("/", '<script src="https://cdn.stats.example.net/a.js"></script>')),
]


US = {"country_code": "1", "phones": [{"number": "(512) 555-0100"}]}


def add_noindex(s, p, f):
    p.update({k: v if 'content="noindex"' in v else v.replace("</title>", '</title><meta name="robots" content="noindex">') for k, v in p.items()})


def us_site(s, p, f):
    for path in p:
        p[path] = p[path].replace("+61 2 9000 0000", "+1 512-555-0100").replace(
            '<a href="tel:+61290000000">(02) 9000 0000</a>', '<a href="tel:+15125550100">(512) 555-0100</a>')
    p["/"] = p["/"].replace('<p>Advice line: <a href="tel:1800000111">1800 000 111</a></p>', "")


def organisation(**change):
    def plant(s, p, f):
        block = dict(copy.deepcopy(fx.ORG), **change)
        p["/"] = p["/"].replace(json.dumps(fx.ORG), json.dumps(block))
    return plant


def second_blog_page(s, p, f):
    first = fx.page("/guide/", "Blog | Example Clinic", "Blog", "").replace("/guide/", "/blog/")
    p["/blog/page/2/"] = first.replace("<title>Blog", "<title>Blog - Page 2 of 2").replace('example.com/blog/"', 'example.com/blog/page/2/"')
    p["/blog/"] = first.replace(MAIN_END, '<a href="/blog/page/2/">2</a>' + MAIN_END)
    body("/", '<a href="/blog/">Blog</a>')(s, p, f)
    s["in_sitemap"].append(fx.START + "blog/")


def address(path, status, **more):
    """An address of the site that was asked for, with no page saved."""
    return lambda s, p, f: s["pages"].update({fx.START + path: dict({"status": status, "location": "", "type": "", "x_robots": "", "error": "",
                                                                     "found_by": "link", "file": ""}, **more)})


def both(*plants):
    return lambda s, p, f: [plant(s, p, f) for plant in plants]


GTM = "(function(w,d,s,l,i){j.src='https://www.googletagmanager.com/gtm.js?id='+i+dl})(window,document,'script','dataLayer','GTM-ABC1234');"
NEXT_JS = both(*[swap(path, "</head>", '<script>' + GTM + '</script><script>self.__next_f.push([1,"' + GTM + '"])</script></head>')
                 for path in ("/", "/eye-test/", "/hearing-test/", "/guide/", "/privacy/", "/thank-you/")])
SATURDAY = {"openingHoursSpecification": [*fx.ORG["openingHoursSpecification"], {
    "@type": "OpeningHoursSpecification", "dayOfWeek": "Saturday", "opens": "09:00", "closes": "13:00"}]}
# (check, what is right as it is): never a Fail
RIGHT = [
    ("article-author", body("/guide/", '<p>By <a href="/author/alex-sample/">Alex Sample</a></p>')),
    ("article-date", swap("/guide/", "2026-01-02T09:00:00+00:00", "2026-01-01T22:00:00Z")),
    ("article-date", both(swap("/guide/", "2 January 2026", "01/02/2026"), swap("/guide/", "2026-02-03T", "2026-01-02T"))),
    ("schema-valid", both(organisation(**SATURDAY), lambda s, p, f: f.update(other_times=["9am", "1pm"]))),
    ("sitemap", second_blog_page), ("title-unique", second_blog_page), ("canonical", second_blog_page),
    ("tracking-once", NEXT_JS),
    ("draft-text", body("/", "<p>Your booking needs to be confirmed by phone.</p><p>[They] were kind.</p>"
                             '<a href="/eye-test/">Fees [opens in a new tab]</a><a href="/eye-test/">Form [PDF 120 KB]</a>')),
    ("staging-address", body("/", '<script src="https://dev.vendor.example.org/j.js"></script>')),
    ("headings", body("/eye-test/", "<h2>Wagga Wagga</h2>")),
    ("phone-links", body("/", "<dl><dt>Fax</dt><dd>02 9000 0000</dd></dl>")),
    ("links-internal", both(address("account/", 302, location=fx.START + "login/"), body("/", '<a href="/account/">Account</a>'))),
    ("canonical", swap("/eye-test/", 'rel="canonical" href="https://www.example.com/eye-test/"', 'rel="canonical" href="/eye-test/"')),
]
# (check, level, part of the finding, the planted fault): more of the same checks, each was missed once
MISSED = [
    ("crawlers", "Fail", "every page is noindex", add_noindex),
    ("crawlers", "Review", "4 of 6 pages are noindex", lambda s, p, f: p.update({k: v.replace(
        "</title>", '</title><meta name="robots" content="noindex">') for k, v in p.items() if k not in ("/", "/thank-you/")})),
    ("crawlers", "Fail", "every page is noindex", lambda s, p, f: [r.update(x_robots="bingbot: noindex\nnoindex") for r in s["pages"].values()]),
    ("crawlers", "Fail", "noindex for Bingbot", lambda s, p, f: [r.update(x_robots="bingbot: noindex") for r in s["pages"].values()]),
    ("crawlers", "Fail", "noindex for Bingbot", lambda s, p, f: p.update(
        {k: v.replace("</title>", '</title><meta name="bingbot" content="noindex">') for k, v in p.items()})),
    ("crawlers", "Fail", "the home page is noindex", lambda s, p, f: (add_noindex(s, p, f), s.update(only=["/", "/guide/"]))),
    ("canonical", "Fail", "empty canonical", swap("/eye-test/", 'rel="canonical" href="https://www.example.com/eye-test/"', 'rel="canonical" href=""')),
    ("schema-valid", "Fail", "Other Garage", organisation(**{"@type": "AutoRepair", "name": "Other Garage"})),
    ("schema-valid", "Fail", "99 Wrong Road", organisation(**{"@type": "AutoRepair", "address": dict(fx.ORG["address"], streetAddress="99 Wrong Road")})),
    ("mixed-content", "Fail", "a2.jpg", body("/", '<img src="/a.jpg" alt="Door" srcset="http://www.example.com/a2.jpg 2x">')),
    ("mixed-content", "Fail", "b.jpg", body("/", '<div style="background:url(http://www.example.com/b.jpg)"></div>')),
    ("links-internal", "Not tested", "timeout", both(body("/", '<a href="/a.pdf">Form</a>'), lambda s, p, f: s["links"].update(
        {fx.START + "a.pdf": {"status": 0, "location": "", "error": "timeout"}}))),
    ("links-internal", "Not tested", "no clear answer", both(body("/", '<a href="/a.pdf">Form</a>'), lambda s, p, f: s["links"].update(
        {fx.START + "a.pdf": {"status": 500, "location": "", "error": ""}}))),
    ("pages-read", "Not tested", "status 400", address("old-page/", 400)),
    ("pages-read", "Not tested", "status 200", address("plain/", 200)),
]


class EveryCheck(unittest.TestCase):
    maxDiff = None

    def test_what_is_right_never_fails(self):
        for name, plant in RIGHT:
            with self.subTest(check=name):
                site, pages = fx.good_site()
                facts = copy.deepcopy(fx.FACTS)
                plant(site, pages, facts)
                found = results(site, pages, facts, [name])[name]["found"]
                self.assertEqual([], [f for f in found if f["level"] == "Fail"])

    def test_faults_that_were_missed_once(self):
        for name, level, words, plant in MISSED:
            with self.subTest(check=name, fault=words):
                site, pages = fx.good_site()
                plant(site, pages, None)
                found = results(site, pages, None, [name])[name]["found"]
                self.assertTrue([f for f in found if f["level"] == level and words in f["text"]], found)

    def test_one_noindex_page_is_still_checked(self):
        """A landing page on staging: noindex, and nothing filled in yet."""
        site, pages = fx.good_site()
        html = pages["/"].replace("<title>Example Clinic</title>", '<title></title><meta name="robots" content="noindex">')
        html = html.replace('<link rel="canonical" href="https://www.example.com/">', "")
        site["pages"], site["in_sitemap"], site["staging"] = {fx.START: site["pages"][fx.START]}, [fx.START], True
        found = results(site, {"/": html}, None, ["title-present", "canonical", "crawlers"])
        self.assertEqual({"title-present": "Fail", "canonical": "Fail"}, {k: v["status"] for k, v in found.items() if k != "crawlers"})
        self.assertNotEqual("Pass", found["crawlers"]["status"])

    def test_a_closed_test_site_with_pages_that_are_noindex_on_purpose(self):
        site, pages = fx.good_site()
        add_noindex(site, pages, None)
        pages["/topic/a/"] = pages["/thank-you/"].replace("Thank you", "Topic A").replace('name="description"', 'name="x"')
        for left_out in ('name="description"', 'rel="canonical"'):
            pages["/thank-you/"] = pages["/thank-you/"].replace(left_out, left_out.split("=")[0] + '="x"')
        site["staging"] = True
        found = results(site, pages)
        self.assertEqual("Report", found["crawlers"]["status"])
        self.assertEqual([], [f for r in found.values() for f in r["found"] if f["level"] == "Fail"])

    def test_test_hosts(self):
        for host in ("staging.example.com", "dev2.example.com.au", "localhost:3000", "example.test", "x.vercel.app"):
            self.assertTrue(is_test_host(host), host)
        for host in ("stage.com.au", "dev.to", "preview.co.uk", "www.example.com", "devices.example.com"):
            self.assertFalse(is_test_host(host), host)

    def test_phones_outside_australia(self):
        site, pages = fx.good_site()
        us_site(site, pages, None)
        self.assertEqual({"Pass"}, {r["status"] for r in results(site, pages, US, ["facts-phone", "phone-links"]).values()})
        body("/", "<p>Call 512-555-0177 24 hours a day</p><p>(512) 555-0188 (512) 555-0199</p>"
                  '<p>Sales <a href="tel:+15125550166">(512) 555-0155</a></p>')(site, pages, None)
        for facts in (US, {}):  # without facts the country is read from the site's own links
            found = results(site, pages, facts, ["facts-phone", "phone-links"])
            said = " ".join(f["text"] for f in found["phone-links"]["found"] if f["level"] == "Fail")
            for number in ("512-555-0177", "(512) 555-0188", "(512) 555-0199", "dials +15125550166"):
                self.assertIn(number, said)

    def test_a_check_that_breaks_is_not_tested_and_the_rest_goes_on(self):
        site, pages = fx.good_site()
        body("/", "<span>" * 1200 + "x")(site, pages, None)
        body("/", '<script type="application/ld+json">{"@context": "https://schema.org", "@type": "Thing", "@id": ["a"]}</script>')(site, pages, None)
        found = results(site, pages)
        self.assertEqual(len(CHECKS), len(found))
        self.assertEqual("Pass", found["draft-text"]["status"])

    def test_facts_as_people_write_them(self):
        site, pages = fx.good_site()
        for change in ({"prices": [{"amount": 250, "what": "visit"}]}, {"phones": ["02 9000 0000", "1300 000 000"]}, {"business_number": 12345678901},
                       {"address": dict(fx.FACTS["address"], postcode=2000)}):
            with self.subTest(change=change):
                found = results(site, pages, dict(fx.FACTS, **change), ["facts-price", "facts-phone", "facts-address", "schema-valid"])
                self.assertEqual({"Pass"}, {r["status"] for r in found.values()})
        with self.assertRaisesRegex(ValueError, "address"):
            results(site, pages, dict(fx.FACTS, address="10 Sample Street"))

    def test_a_local_build_of_the_live_site(self):
        """Its canonicals and sitemap name the live domain, and that is right."""
        site, pages = fx.good_site()
        site = json.loads(json.dumps(site).replace("https://www.example.com", "http://localhost:3000"))
        site["in_sitemap"] = [u.replace("http://localhost:3000", "https://www.example.com") for u in site["in_sitemap"]]
        with tempfile.TemporaryDirectory() as folder:
            fx.save(folder, site, {})
            for i, html in enumerate(pages.values()):
                with open(os.path.join(folder, "html", f"{i}.html"), "w", encoding="utf-8") as f:
                    f.write(html)
            found = {r["check"]: r["status"] for r in run_checks(Site(folder, fx.FACTS), ["canonical", "sitemap", "title-unique"])}
        self.assertEqual({"canonical": "Not tested", "sitemap": "Not tested", "title-unique": "Pass"}, found)

    def test_the_good_site_has_no_fail_and_nothing_untested(self):
        site, pages = fx.good_site()
        for name, r in results(site, pages).items():
            bad = [f for f in r["found"] if f["level"] in ("Fail", "Review", "Not tested")]
            self.assertEqual([], bad, name)

    def test_every_check_catches_its_fault(self):
        for name, level, words, plant in FAULTS:
            with self.subTest(check=name, fault=words):
                site, pages = fx.good_site()
                facts = copy.deepcopy(fx.FACTS)
                clean = results(site, pages, facts, [name])[name]
                self.assertFalse([f for f in clean["found"] if f["level"] == level and words.lower() in f["text"].lower()], "found before the fault")
                plant(site, pages, facts)
                found = results(site, pages, facts, [name])[name]["found"]
                self.assertTrue([f for f in found if f["level"] == level and words.lower() in f["text"].lower()], found)

    def test_every_check_has_a_fault(self):
        self.assertEqual({c[0] for c in CHECKS}, {f[0] for f in FAULTS})

    def test_a_missing_fact_is_never_a_pass(self):
        site, pages = fx.good_site()
        found = results(site, pages, {})
        for name, _, needs, _ in CHECKS:
            if needs:
                self.assertEqual("Not tested", found[name]["status"], name)

    def test_no_page_read_is_never_a_pass(self):
        site, pages = fx.good_site()
        for record in site["pages"].values():
            record.update(status=503, file="")
        self.assertEqual({"Not tested"}, {r["status"] for r in results(site, pages).values()})

    def test_staging_noindex_does_not_hide_the_pages(self):
        site, pages = fx.good_site()
        pages = {k: v.replace("</title>", '</title><meta name="robots" content="noindex">') for k, v in pages.items() if k != "/thank-you/"}
        site["pages"] = {u: r for u, r in site["pages"].items() if "thank" not in u}
        site["staging"] = True
        pages["/hearing-test/"] = pages["/hearing-test/"].replace("Hearing test, coming soon |", "Eye test in Sampletown |")
        found = results(site, pages)
        self.assertEqual("Fail", found["title-unique"]["status"])
        self.assertNotIn("Fail", {found["sitemap"]["status"], found["links-hidden"]["status"]})

    def test_accepted_needs_the_same_page_and_text(self):
        site, pages = fx.good_site()
        body("/", "<p>Price TBC</p>")(site, pages, None)
        body("/hearing-test/", "<p>Price TBC</p>")(site, pages, None)
        facts = dict(fx.FACTS, accepted=[{"check": "draft-text", "page": "/", "text": "Price TBC", "why": "test"}])
        levels = {f["page"]: f["level"] for f in results(site, pages, facts, ["draft-text"])["draft-text"]["found"]}
        self.assertEqual({"/": "Accepted", "/hearing-test/": "Fail"}, levels)


class Readers(unittest.TestCase):
    def test_draft_words(self):
        for text in ("TBC", "[Confirm fees]", "to be confirmed", "Confirm: hours", "Will provide", "Draft for review", "{{name}}"):
            self.assertTrue(draft_marks(text), text)
        for text in ("Fees confirmed when you book", "not yet confirmed", "contact us to confirm", "We will provide a summary",
                     "[email protected]", "[1]", "[\u2026]", "notebook"):
            self.assertFalse(draft_marks(text), text)

    def test_phone_numbers(self):
        for raw in ("+61 2 9000 0000", "(02) 9000 0000", "0290000000", "+61 (0)2 9000 0000"):
            self.assertEqual("0290000000", phone_key(raw, "61"), raw)
        self.assertEqual("1300000000", phone_key("+61 1300 000 000", "61"))
        for text in ("ABN 12 345 678 901", "2026-01-02 10:00", "from 1000 to 2000", "$1,300,000"):
            self.assertEqual([], [k for k, _, _ in phones_in(text, "61")], text)
        self.assertEqual(["0290000000", "1300000000", "131126"],
                         [k for k, _, _ in phones_in("Call (02) 9000 0000 1300 000 000 or 13 11 26", "61")])
        self.assertEqual(["131450"], [k for k, _, _ in phones_in("TIS on 131 450", "61")])
        self.assertEqual([], [k for k, _, _ in phones_in("With the area code, for example 0412 345 678.", "61")])
        self.assertEqual("2125550100", phone_key("+1 (212) 555-0100", "1"))

    def test_times_and_dates(self):
        self.assertEqual(clock_key("7:20pm"), clock_key("19:20"))
        self.assertEqual(clock_key("7.20 p.m."), clock_key("19:20"))
        self.assertEqual(1, len({d for t in ("24 December 2026", "December 24, 2026", "24/12/2026", "24th Dec 2026", "2026-12-24")
                                 for d in dates_in(t)}))

    def test_a_long_finding_shows_its_reason(self):
        text = "word " * 60 + "[Policy TBC] " + "word " * 60
        self.assertIn("[Policy TBC]", cut(text, at=draft_at(text)))
        self.assertEqual("short TBC", cut("short TBC", at=6))


if __name__ == "__main__":
    unittest.main()
