"""The checks. Each one reads the saved pages and yields (level, page, what was found).

Fail        wrong by rule: fix it before go-live
Review      a person looks: the script cannot decide it
Report      good to know, nothing to fix by rule
Not tested  the page or the fact to compare with is missing: never a pass
"""
import datetime
import json
import os
import re
from collections import Counter, defaultdict
from urllib.parse import unquote, urljoin, urlsplit

from pageread import (ARTICLE_TYPES, TEST_NAME, Page, clean_url, file_name, folder_of, is_test_host, path_of, plain, squash, strings_in,
                      types_of)

FAIL, REVIEW, REPORT, NOT_TESTED = "Fail", "Review", "Report", "Not tested"
LEVELS = [FAIL, REVIEW, NOT_TESTED, REPORT]
CHECKS = []

LEGAL_PAGE = re.compile(r"privacy|terms|accessibility|disclaimer|cookie|legal", re.I)
THANKS = re.compile(r"thank[-_ ]?you|/thanks", re.I)
SEPARATOR = re.compile(r"\s+[|\u2013\u2014\u00b7\u2022\u00bb:-]\s+")
QUOTE = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"'})


WHOLE_SITE = {}  # checks that need every page: in a run on a few pages (--only) they never pass


def check(name, title, needs=(), whole=""):
    """whole: "all" = not run on a few pages; "part" = run, but nothing found is not a pass."""
    def add(function):
        CHECKS.append((name, title, needs, function))
        WHOLE_SITE[name] = whole
        return function
    return add


def cut(text, size=140, at=0):
    """The text on one line; a long one is cut around position at, so that the reason of the finding is in it."""
    if at > size // 2 and len(text) > size:
        text = "\u2026" + text[at - size // 3:]
    text = squash(text)
    return text if len(text) <= size else text[: size - 1] + "\u2026"


# -- the facts file -------------------------------------------------------------------------------------------------
FACT_LISTS = {"phones": "number", "prices": "amount", "services": "name", "authors": "name", "outside_contacts": "name",
              "banned_phrases": "text", "accepted": "check", "emails": "", "brand_names": "", "other_times": "", "places": "",
              "agency_names": "", "retired_pages": "", "noindex_ok": "", "draft_ok": ""}
FACT_GROUPS = {"address": "street, locality, region, postcode", "hours": "opens, closes, last_arrival"}


def tidy_facts(facts):
    """facts.json as people write it (250, a plain phone number) in the one shape the checks read. What cannot be read stops here."""
    if not isinstance(facts, dict):
        raise ValueError("facts.json must hold one object { ... }")

    def text(value):
        return value if isinstance(value, (dict, list)) or value is None else str(value)

    out = {}
    for key, value in facts.items():
        if key.startswith("_") or value in ("", [], {}, None):
            continue
        if key in FACT_GROUPS:
            if not isinstance(value, dict):
                raise ValueError(f"facts.json: \"{key}\" must be an object with {FACT_GROUPS[key]}")
            out[key] = {k: text(v) for k, v in value.items() if v not in ("", None)}
        elif key in FACT_LISTS:
            main, items = FACT_LISTS[key], []
            for item in value if isinstance(value, list) else [value]:
                item = {k: [str(n) for n in v] if k in ("numbers", "pages") and isinstance(v, list) else text(v)
                        for k, v in item.items() if v is not None} if isinstance(item, dict) else text(item)
                if main and not isinstance(item, dict):
                    item = {main: item}
                if main and not isinstance(item.get(main), str) or not main and not isinstance(item, str):
                    raise ValueError(f"facts.json: \"{key}\" has an entry that cannot be read" + (f": \"{main}\" is missing" if main else ""))
                items.append(item)
            out[key] = items
        elif key in ("brand", "legal_name", "business_number", "company_number", "country_code", "confirmed"):
            if isinstance(value, (dict, list)):
                raise ValueError(f"facts.json: \"{key}\" must be one text")
            out[key] = str(value)
    for price in out.get("prices", []):
        if not re.search(r"\d", price["amount"]):
            raise ValueError(f"facts.json: the price \"{price['amount']}\" has no number")
    return {k: v for k, v in out.items() if v}


# -- the saved site -------------------------------------------------------------------------------------------------
class Site:
    def __init__(self, folder, facts=None):
        with open(os.path.join(folder, "site.json"), encoding="utf-8") as f:
            self.data = json.load(f)
        self.facts = tidy_facts(facts or {})
        self.records = self.data["pages"]
        self.pages = []
        home = folder_of(self.data["start"])
        self.host = urlsplit(self.data["start"]).netloc
        self.test_site = bool(self.data.get("staging")) or is_test_host(self.host)
        self.only = self.data.get("only") or []
        for url, record in self.records.items():
            if record.get("file"):
                with open(os.path.join(folder, record["file"]), encoding="utf-8", newline="") as f:
                    html = f.read()
                try:
                    self.pages.append(Page(url, html, record, home))
                except Exception as err:  # noqa: BLE001  one odd page is named as not read, the run goes on
                    record.update(file="", error=f"the HTML could not be parsed: {type(err).__name__}")
        self.by_url = {p.url: p for p in self.pages}
        self.sitemap = set(self.data.get("in_sitemap", []))
        self.closed = bool(self.pages) and all(p.noindex for p in self.pages)  # then noindex does not mean "hidden page"
        self.indexable = [p for p in self.pages if not self.hidden(p)]
        self.articles = [p for p in self.pages if p.is_article]
        self.brands = [b for b in [self.facts.get("brand", ""), *self.facts.get("brand_names", [])] if b] or self._guess_brand()

    def hidden(self, page):
        return page.noindex and (not self.closed or self.on_purpose(page))

    def on_purpose(self, page):
        """A thank-you page, or one that facts.json names under noindex_ok: noindex on every kind of site."""
        fine = [re.escape(p).replace(r"\*", ".*") + "$" for p in self.fact("noindex_ok") or []]
        return bool(THANKS.search(page.path)) or any(re.match(p, page.path) for p in fine)

    def unread(self):
        """Addresses that should have given a page and did not."""
        clear = (301, 302, 303, 307, 308, 404, 410)
        return [(u, r) for u, r in self.records.items() if not r["file"] and r["status"] not in clear
                and (r["error"] or r["status"] != 200 or not r.get("type"))]

    def _guess_brand(self):
        ends = Counter(SEPARATOR.split(p.title)[-1] for p in self.pages if SEPARATOR.search(p.title))
        return [ends.most_common(1)[0][0]] if ends and ends.most_common(1)[0][1] > 2 else []

    def fact(self, *keys):
        value = self.facts
        for key in keys:
            value = value.get(key) if isinstance(value, dict) else None
        return value

    def status_of(self, url):
        """(status, where it goes) for an internal address, or None when it was never asked for."""
        record = self.records.get(url) or self.data.get("links", {}).get(url)
        return (record["status"], record["location"], record["error"]) if record else None


# -- shared readers ---------------------------------------------------------------------------------------------------
DRAFT = [(re.compile(p, f), name) for p, f, name in [
    (r"\bTB[CA]\b", 0, "TBC"),
    (r"(?<!need )(?<!needs )(?<!has )(?<!have )(?<!must )(?<!want )(?<!asked )\bto be (confirmed|listed|advised|supplied)\b"
     r"(?! (by|with|before|when|at|in|on|via|through|again|and|or|as)\b)", re.I, "to be confirmed"),
    (r"\bto be (confirmed|listed|advised|supplied)\b", re.I, "to be confirmed?"),
    (r"\bdraft for review\b", re.I, "draft for review"),
    (r"\blegal review required\b", re.I, "legal review required"),
    (r"\bbefore launch\b", re.I, "before launch?"),
    (r"\bplaceholder\b", re.I, "placeholder"),
    (r"\blorem ipsum\b", re.I, "lorem ipsum"),
    (r"^\s*(confirm:|confirm (which|minimum)\b|will provide\b)", re.I, "note to confirm"),
    (r"\{\{[^{}]+\}\}|%%\w+%%", 0, "template tag"),
    (r"\[X{1,4}\]", 0, "[X]"),
]]
BRACKET = re.compile(r"\[([^\[\]]*[A-Za-z][^\[\]]*)\]")
BRACKET_OK = re.compile(r"^(sic|email\s*protected|citation needed|\w|(pdf|docx?|xlsx?|video|audio|map)\b.{0,20}|[ivx]+|online|internet|"
                        r"(opens|open|links?)\b.*\b(tab|window|site|page)|external( link)?)$", re.I)
BRACKET_DRAFT = re.compile(r"\b(confirm\w*|insert|add|tb[ca]|xx+|your|client|placeholder|name|date|day|month|year|number|phone|address|email|"
                           r"suburb|city|area|price|amount|fees?|hours?|time|link|url|image|photo|text|copy|policy|note|check|draft|details?|"
                           r"approved?|pending|update|to be|needs?|required|example|title|service|company|business)\b|=\s*[\"'\u201d\u2033]?\w", re.I)


def leftover(inside):
    """[Confirm fees], [LANGUAGES], [Levels explained] wait for something; "[They] were kind" is an editor's bracket."""
    words = squash(inside).split()
    return bool(BRACKET_DRAFT.search(inside)) or len(inside) > 2 and inside.isupper() or len(words) > 1 and words[0][:1].isupper()


def draft_marks(text, allowed=()):
    for good in allowed:
        text = re.sub(re.escape(good), " ", text, flags=re.I)
    marks = [name for pattern, name in DRAFT if pattern.search(text)]
    marks += ["[" + cut(m, 40) + "]" + "?" * (not leftover(m)) for m in BRACKET.findall(text) if not BRACKET_OK.match(squash(m))]
    return marks


def unsure(marks):
    """Every mark ends with "?": it can be finished text ("[They] were kind", "fees are set before launch"), so a person looks."""
    return all(m.endswith("?") for m in marks)


def draft_at(text):
    """Where the first draft mark stands."""
    spots = [m.start() for m in (pattern.search(text) for pattern, _ in DRAFT) if m]
    spots += [m.start() for m in BRACKET.finditer(text) if not BRACKET_OK.match(squash(m[1]))]
    return min(spots, default=0)


PHONE = re.compile(r"(?<![\w/.,$-])(\+?\(?\d[\d\s().\u2011-]{4,18}\d)(?![\w/]|[.,]\d)")


def phone_key(raw, code):
    """+61 2 9000 0000, (02) 9000 0000 and 0290000000 are one number. Not a phone: an empty string."""
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("+") or digits.startswith("00" + code):
        digits = digits.removeprefix("00")
        if digits.startswith(code):
            digits = digits[len(code):].removeprefix("0")
            if code == "61":
                digits = digits if re.match(r"1[38]00\d{6}$|13\d{4}$", digits) else "0" + digits
        else:
            return "+" + digits if 8 <= len(digits) <= 15 else ""
    if code == "61":
        return digits if re.match(r"(1[38]00\d{6}|0[23478]\d{8}|13\d{4})$", digits) else ""
    if code == "1":
        digits = digits[1:] if len(digits) == 11 and digits[0] == "1" else digits
        return digits if len(digits) == 10 and digits[0] not in "01" else ""
    if raw.strip()[:1] in ("+", "0", "(") and 8 <= len(digits) <= 13:
        return digits.removeprefix("0")
    return ""


def dialled(raw, code):
    """The number of a tel: link, without its extension."""
    number = re.split(r"[,;]|ext", unquote(raw[4:]), flags=re.I)[0]
    return phone_key(number, code) or re.sub(r"\D", "", number)


PHONE_AU = re.compile(r"(?<![\w/.,$-])((?:\+61[\s-]?(?:\(0\)\s?)?|\(?0)[23478]\)?(?:[\s.\u2011-]?\d){8}|(?:\+61[\s-]?)?1[38]00"
                      r"(?:[\s.\u2011-]?\d){6}|13(?:[\s\u2011-]?\d\d[\s\u2011-]?\d\d|\d[\s\u2011-]\d{3}))(?![\w/]|[.,]\d)")


PHONE_US = re.compile(r"(?<![\w/.,$-])((?:\+?1[\s.\u2011-]?)?(?:\([2-9]\d\d\)[\s.\u2011-]?|[2-9]\d\d[\s.\u2011-])[2-9]\d\d[\s.\u2011-]?\d{4})"
                      r"(?![\w/]|[.,]\d)")
KNOWN = {"61": PHONE_AU, "1": PHONE_US}  # number formats the script knows exactly; for any other country a person looks
TWO_DIGITS = {"20", "27", *(str(n) for a, b in ((30, 34), (43, 49), (51, 58), (60, 66), (90, 95)) for n in range(a, b + 1)),
              "36", "39", "40", "41", "81", "82", "84", "86", "98"}
REGIONS = {"au": "61", "us": "1", "ca": "1", "nz": "64", "gb": "44", "ie": "353", "za": "27", "sg": "65", "ph": "63", "in": "91"}


def country_code(site):
    """facts.json's, else the one most "+" numbers in tel: links and structured data carry, else the page language's."""
    if site.fact("country_code"):
        return re.sub(r"\D", "", site.fact("country_code"))
    seen = Counter()
    for page in site.pages:
        numbers = [unquote(link["raw"][4:]) for link in page.links if link["raw"].lower().startswith("tel:")]
        numbers += [t for b in page.schema for k, t in strings_in(b) if k == "telephone"]
        for digits in (re.sub(r"\D", "", n) for n in numbers if n.strip().startswith("+")):
            seen[digits[:1] if digits[:1] in ("1", "7") else digits[:2] if digits[:2] in TWO_DIGITS else digits[:3]] += 1
    if not seen:
        seen.update(REGIONS.get(p.lang.lower().split("-")[-1], "") for p in site.pages if "-" in p.lang)
    return seen.most_common(1)[0][0] if seen else ""


SAMPLE = re.compile(r"\b(for example|example|e\.?g\.?|such as|format)\W*$", re.I)


def phones_in(text, code):
    """(number, as typed, where). Two numbers side by side stay two numbers. A sample in a form hint is no number."""
    for m in KNOWN.get(code, PHONE).finditer(text):
        key = phone_key(m.group(1), code)
        if key and not SAMPLE.search(text[:m.start()]):
            yield key, squash(m.group(1)), m.start()


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MONEY = re.compile(r"(?<![\w])\$\s?(\d[\d,]*(?:\.\d\d)?)")
CLOCK = re.compile(r"\b(\d{1,2})(?:[:.](\d\d))?\s?(am|pm|a\.m\.|p\.m\.)(?!\w)", re.I)


def clock_key(text):
    m = CLOCK.search(text)
    if not m:
        m24 = re.match(r"\s*(\d{1,2}):(\d\d)", text)
        return int(m24.group(1)) * 60 + int(m24.group(2)) if m24 else None
    hour = int(m.group(1)) % 12 + (12 if m.group(3).lower().startswith("p") else 0)
    return hour * 60 + int(m.group(2) or 0)


def business_number(text):
    return re.sub(r"\D", "", text or "")


def own_phones(site):
    code = country_code(site)
    ours = {phone_key(p["number"], code): p.get("label", "") for p in site.fact("phones") or []}
    theirs = {}
    for contact in site.fact("outside_contacts") or []:
        for number in contact.get("numbers") or [contact.get("number", "")]:
            key = phone_key(number, code) or re.sub(r"\D", "", number)
            if key:
                theirs[key] = contact
    return code, ours, theirs


def all_texts(page):
    """(where, text) for everything a visitor, a search engine or an AI reads on the page."""
    yield "title", page.title
    yield "description", page.description
    for name in ("og:title", "og:description", "og:image:alt"):
        if page.metas.get(name):
            yield name, page.metas[name]
    for text, node in page.blocks:
        heading = next((n for n in [node, *node.up()] if re.fullmatch(r"h[1-6]", n.tag)), None)
        yield (heading.tag if heading is not None else page.where(node)), text
    for image in page.images:
        if image["alt"]:
            yield "alt", image["alt"]
    for link in page.links:
        if not link["text"] and link["name"]:
            yield "link label", link["name"]


def article_dates(page, *keys, near=False):
    """The dates in the markup. near: also the day before and after a time, because 22:00 in UTC is the next day in Sydney."""
    found = set()

    def add(stamp):
        m = re.match(r"(\d{4})-(\d\d)-(\d\d)(T\d\d:\d\d)?", str(stamp))
        try:
            day = datetime.date(int(m[1]), int(m[2]), int(m[3])) if m else None
        except ValueError:
            return
        if day:
            found.update(day + datetime.timedelta(n) for n in ((-1, 0, 1) if near and m[4] else (0,)))

    for thing in page.articles:
        for key in keys:
            add(thing.get(key, ""))
    for key, meta in (("datePublished", "article:published_time"), ("dateModified", "article:modified_time")):
        if key in keys and not found:
            add(page.metas.get(meta, ""))
    return found


MONTHS = "january february march april may june july august september october november december".split()
DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([A-Za-z]{3,9})\.?,?\s+(\d{4})\b|"
                  r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b|\b(\d{1,2})/(\d{1,2})/(\d{4})\b|"
                  r"\b(\d{4})-(\d\d)-(\d\d)\b")


def dates_in(text):
    def month(word):
        return next((i for i, m in enumerate(MONTHS, 1) if len(word) >= 3 and m.startswith(word.lower()[:9])
                     or word.lower() == "sept" and i == 9), 0)
    for m in DATE.finditer(text):
        g = m.groups()
        try:
            if g[0]:
                yield datetime.date(int(g[2]), month(g[1]), int(g[0]))
            elif g[3]:
                yield datetime.date(int(g[5]), month(g[3]), int(g[4]))
            elif g[6]:  # 01/02/2026 is 1 February or 2 January: both, the page does not say which
                for day, mon in {(int(g[6]), int(g[7])), (int(g[7]), int(g[6]))}:
                    if mon <= 12:
                        yield datetime.date(int(g[8]), mon, day)
            else:
                yield datetime.date(int(g[9]), int(g[10]), int(g[11]))
        except ValueError:
            continue


# -- reading the site -------------------------------------------------------------------------------------------------
@check("pages-read", "Every page could be read", whole="part")
def pages_read(site):
    for url, record in site.unread():
        yield NOT_TESTED, path_of(url), f"not read: status {record['status']} {record['error']}".strip()
    for error in {(e["url"], e["status"]) for e in site.data.get("server_errors", [])}:
        yield REPORT, path_of(error[0]), f"the server answered {error[1]} during the crawl"
    wordpress = site.data.get("wordpress")
    if wordpress is not None and not wordpress["read"]:
        yield NOT_TESTED, "", "WordPress's list of published pages could not be read: a hidden page would be missed. " \
                              "Give the list with --pages (wp post list), or say the site is not WordPress"
    elif wordpress and wordpress["why"]:
        yield NOT_TESTED, "", "not every WordPress content type could be read: " + wordpress["why"]
    for note in site.data.get("notes", []):
        yield NOT_TESTED, "", note
    if site.closed and site.test_site:
        yield REPORT, "", "every page is noindex, right for a test site: it must come off at go-live"
    if site.data.get("actions"):
        yield REPORT, "", f"{len(site.data['actions'])} links that do something (log out, delete) were not opened: " \
                          + ", ".join(path_of(u) for u in site.data["actions"][:3])
    if folder_of(site.data["start"]) != "/":
        yield REPORT, "", f"only the folder {folder_of(site.data['start'])} was read: the site was given with it"


# -- draft text -------------------------------------------------------------------------------------------------------
@check("draft-text", "No draft text on any page")
def draft_text(site):
    for page in site.pages:
        found = defaultdict(list)
        for where, text in all_texts(page):
            if draft_marks(text, site.fact("draft_ok") or ()):
                found[text].append(where)
        for text, places in found.items():
            heading = " IN A HEADING" if any(re.fullmatch(r"h[1-6]", p) for p in places) else ""
            legal = " (legal page)" if LEGAL_PAGE.search(page.path) else ""
            level = REVIEW if unsure(draft_marks(text, site.fact("draft_ok") or ())) else FAIL
            yield level, page, f"{cut(text, at=draft_at(text))} [{', '.join(sorted(set(places)))}, {len(places)}x]{heading}{legal}"


@check("draft-schema", "No draft text in structured data, and every marked-up question is on the page")
def draft_schema(site):
    for page in site.pages:
        for block in page.schema:
            for key, text in strings_in(block):
                marks = draft_marks(text, site.fact("draft_ok") or ())
                if marks and not text.startswith("http"):
                    yield REVIEW if unsure(marks) else FAIL, page, f"{key}: {cut(text, at=draft_at(text))}"
        shown = plain(page.all_text)
        for question in page.questions:
            if plain(re.sub(r"<[^>]+>", " ", str(question["name"]))) not in shown:
                yield FAIL, page, f"question only in the markup, not on the page: {cut(question['name'])}"


# -- one version of every fact ------------------------------------------------------------------------------------------
@check("facts-phone", "Every phone number is in facts.json", needs=["phones"])
def facts_phone(site):
    """In the header, footer, tags or schema a number is ours, so an unknown one is wrong. In page text it can be another
    organisation's: a person looks, unless it is one or two digits off ours."""
    code, ours, theirs = own_phones(site)

    def verdict(key, raw, where):
        if code not in KNOWN:
            return REVIEW, f"{raw} is not in facts.json [{where}]"
        typo = next((o for o in ours if len(o) == len(key) and sum(a != b for a, b in zip(o, key)) <= 2), None)
        if typo:
            return FAIL, f"{raw} is not in facts.json, and almost our {typo} [{where}]"
        if where in ("main", "aside", "link in main", "link in aside") or re.fullmatch(r"h[1-6]", where):
            return REVIEW, f"{raw} is not in facts.json: wrong, or another organisation's (then outside_contacts) [{where}]"
        return FAIL, f"{raw} is not in facts.json [{where}]"

    for page in site.pages:
        seen = set()
        texts = [(w, t) for w, t in all_texts(page)] + [("structured data", t) for b in page.schema for k, t in strings_in(b)
                                                       if k in ("telephone", "faxNumber", "text")]
        for where, text in texts:
            for key, raw, at in phones_in(text, code):
                if re.search(r"(ABN|ACN|licen[cs]e|registration)\W*(no\.?|number)?\W*$", text[:at], re.I):
                    continue
                if key not in ours and key not in theirs and (key, where) not in seen:
                    seen.update({(key, where), key})
                    level, line = verdict(key, raw, where)
                    yield level, page, line
        for link in page.links:
            if link["raw"].lower().startswith("tel:"):
                key = dialled(link["raw"], code)
                if key not in ours and key not in theirs and len(key) > 3 and key not in seen:
                    seen.add(key)
                    level, line = verdict(key, link["raw"], "link in " + link["where"])
                    yield level, page, line


@check("facts-email", "Every email address is in facts.json", needs=["emails"])
def facts_email(site):
    good = {e.lower() for e in site.fact("emails")}
    for contact in site.fact("outside_contacts") or []:
        good.add(contact.get("email", "").lower())
    for page in site.pages:
        found = set()
        for _, text in all_texts(page):
            found |= {m.lower() for m in EMAIL.findall(text)}
        for link in page.links:
            if link["raw"].lower().startswith("mailto:"):
                found |= {m.lower() for m in EMAIL.findall(unquote(link["raw"][7:].split("?")[0]))}
        for node in page.root.walk():
            if node.get("data-cfemail"):
                raw = bytes.fromhex(node.get("data-cfemail"))
                found.add("".join(chr(b ^ raw[0]) for b in raw[1:]).lower())
        for block in page.schema:
            found |= {t.lower().removeprefix("mailto:") for k, t in strings_in(block) if k == "email"}
        for email in sorted(found - good):
            yield FAIL, page, f"{email} is not in facts.json"


@check("facts-address", "One address and one business number everywhere", needs=["address"])
def facts_address(site):
    address = site.fact("address")
    street = address.get("street", "")
    m = re.match(r"\s*(?:.*?[\s,])??((?:\d+[a-z]?\s*/\s*)?\d+[a-z]?(?:-\d+)?)\s+(.+)$", street, re.I)
    number, name = (re.sub(r"\s", "", m[1]).lower(), plain(m[2]).split()[0]) if m else ("", "")
    first_word = re.split(r"\s+", m[2].translate(QUOTE))[0] if m else ""
    street_at = re.compile(r"((?:\d+[a-z]?\s*/\s*)?\d+[a-z]?(?:-\d+)?)\s+" + re.escape(first_word).replace("'", "'?"), re.I)
    postcode, state = address.get("postcode", ""), address.get("region", "")
    town_at = re.compile(re.escape(address.get("locality", "\0")) + r",?\s+" + re.escape(state) + r",?\s+(\d{4,5})\b", re.I)
    numbers = {business_number(site.fact(k)) for k in ("business_number", "company_number") if site.fact(k)}
    for page in site.pages:
        texts = [t for _, t in all_texts(page)] + [t for b in page.schema for _, t in strings_in(b)]
        seen = set()
        for text in texts:
            text = text.translate(QUOTE)
            if name:
                for found in street_at.finditer(text):
                    typed = re.sub(r"\s", "", found[1]).lower()
                    if typed != number and typed != number.split("/")[-1]:
                        seen.add(f"address reads \"{cut(found[0], 60)}\", facts.json has \"{street}\"")
            for found in town_at.finditer(text):
                if found[1] != postcode:
                    seen.add(f"postcode reads {found[1]}, facts.json has {postcode}")
            for found in re.finditer(r"\bA[BC]N[:\s#]*((?:\d\s*){9,11})(?!\d)", text):
                if numbers and business_number(found[1]) not in numbers:
                    seen.add(f"business number reads {squash(found[0])}, not the one in facts.json")
        for line in sorted(seen):
            yield FAIL, page, line


@check("facts-price", "Every price is in facts.json", needs=["prices"])
def facts_price(site):
    good = {float(n.replace(",", "")) for p in site.fact("prices") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", p["amount"])}
    for page in site.pages:
        seen = set()
        for where, text in all_texts(page):
            for m in MONEY.finditer(text):
                if float(m[1].replace(",", "")) not in good and m[0] not in seen:
                    seen.add(m[0])
                    yield FAIL, page, f"{m[0]} is not in facts.json: {cut(text)} [{where}]"


@check("facts-time", "Every clock time is in facts.json", needs=["hours"])
def facts_time(site):
    hours = site.fact("hours")
    good = {clock_key(str(v)) for v in hours.values() if clock_key(str(v)) is not None}
    good |= {clock_key(t) for t in site.fact("other_times") or []}
    about_hours = re.compile(r"\b(open(s|ing)?|clos(e|es|ed|ing)|last (arrival|patient|entry|booking)|trading|daily|7 days|seven days|"
                             r"walk.?in|until|after hours)\b", re.I)
    for page in site.pages:
        seen = set()
        for where, text in all_texts(page):
            if len(CLOCK.findall(text)) > 2 and not re.search(r"\w", CLOCK.sub("", text)):
                continue  # only clock times: the scale of an opening-hours chart
            for m in CLOCK.finditer(text):
                if clock_key(m[0]) not in good and m[0] not in seen:
                    seen.add(m[0])
                    level = FAIL if about_hours.search(text) else REVIEW
                    yield level, page, f"{m[0]} is not in facts.json: {cut(text)} [{where}]"


@check("facts-phrase", "No banned phrase", needs=["banned_phrases"])
def facts_phrase(site):
    for page in site.pages:
        for rule in site.fact("banned_phrases"):
            words = plain(rule["text"])
            hits = [w for w, t in all_texts(page) if re.search(rf"\b{re.escape(words)}\b", plain(t))]
            hits += ["structured data" for b in page.schema for _, t in strings_in(b) if words in plain(t)]
            if hits:
                yield FAIL, page, f"\"{rule['text']}\" {len(hits)}x [{', '.join(sorted(set(hits)))}]: {rule.get('why', '')}"


@check("facts-service-time", "Each service shows one time", needs=["services"])
def facts_service_time(site):
    span = re.compile(r"\b(\d+)(?:\s*(?:to|-|\u2013)\s*(\d+))?\s*(?:min|minute)s?\b", re.I)
    timed = [(s, span.search(s["time"])) for s in site.fact("services") if s.get("time")]
    if not timed:
        yield NOT_TESTED, "", "no service in facts.json has a time"
    for service, right in timed:
        name = re.compile(rf"\b{re.escape(service['name'])}\b", re.I)
        others = [re.compile(rf"\b{re.escape(s['name'])}\b", re.I) for s in site.fact("services") if s is not service]
        for page in site.pages:
            for text, _ in page.main_blocks:
                if name.search(text) and not any(o.search(text) for o in others):
                    for m in span.finditer(text):
                        if right and m.groups() != right.groups():
                            yield REVIEW, page, f"{service['name']}: \"{m[0]}\", facts.json has \"{service['time']}\": {cut(text)}"


@check("outside-contacts", "Other organisations' numbers were checked this half year", needs=["outside_contacts"])
def outside_contacts(site):
    code, _, theirs = own_phones(site)
    used = defaultdict(set)
    for page in site.pages:
        for _, text in all_texts(page):
            for key, _, _ in phones_in(text, code):
                if key in theirs:
                    used[key].add(page.path)
    today = datetime.date.today()
    for key, contact in theirs.items():
        try:
            age = (today - datetime.date.fromisoformat(contact.get("checked", ""))).days
        except ValueError:
            age = None
        pages = f"typed on {len(used[key])} pages"
        if age is None or age > 183:
            yield REVIEW, "", f"{contact['name']} {key}: {pages}, last checked {contact.get('checked') or 'never'}"
        elif len(used[key]) > 3:
            yield REPORT, "", f"{contact['name']} {key}: {pages}; one shared field would keep it right"


# -- images --------------------------------------------------------------------------------------------------------------
def content_image(image):
    node = image["node"]
    width = re.match(r"\d+", node.get("width"))
    small = bool(width) and int(width[0]) <= 64
    return image["where"] == "main" and not small and not file_name(image["src"]).endswith(".svg")


@check("image-alt", "Every image has an alt attribute; content photos have words in it")
def image_alt(site):
    for page in site.pages:
        for image in page.images:
            name = file_name(image["src"])
            if image["alt"] is None:
                yield FAIL, page, f"no alt attribute: {name}"
            elif not content_image(image):
                continue
            elif not image["alt"].strip():
                if not image["decorative"] and not image["link_has_text"]:
                    yield REVIEW, page, f"empty alt on a content image: {name}"
            elif plain(image["alt"]).replace(" ", "") == plain(name.rsplit(".", 1)[0]).replace(" ", "").replace("_", "") \
                    or re.search(r"\.(jpe?g|png|webp|avif)$", image["alt"], re.I):
                yield REVIEW, page, f"alt is the file name: {name}"


@check("image-labels", "One picture, one subject; no render or draft picture", whole="part")
def image_labels(site):
    labels = defaultdict(lambda: defaultdict(set))
    drafts = re.compile(r"(?<![a-z])(concept|render(ed|ing)?|draft|copy)(?![a-z])", re.I)
    seen = set()
    for page in site.pages:
        for image in page.images:
            if not content_image(image):
                continue
            name, alt = file_name(image["src"]), squash(image["alt"] or "")
            if alt:
                labels[name][plain(alt)].add(page.path)
            figure = next((u for u in image["node"].up() if u.tag == "figure"), None)
            caption = " ".join(c.text() for c in figure.find("figcaption")) if figure is not None else ""
            for where, text in (("alt", alt), ("caption", caption), ("file name", name)):
                if drafts.search(text) and (name, where) not in seen:
                    seen.add((name, where))
                    yield REVIEW, page, f"\"{drafts.search(text)[0]}\" in the {where}: {cut(text, 80)}"
    services = [plain(s["name"]) for s in site.fact("services") or []]
    for name, alts in labels.items():
        if len(alts) < 2:
            continue
        subjects = {s for s in services for a in alts if re.search(rf"\b{re.escape(s)}\b", a)}
        shared = any(all(re.search(rf"\b{re.escape(s)}\b", a) for a in alts) for s in subjects)
        level = FAIL if len(subjects) > 1 and not shared else REVIEW
        yield level, "", f"{name} has {len(alts)} different alt texts: " + "; ".join(
            f"\"{cut(a, 60)}\" on {sorted(p)[0]}" for a, p in sorted(alts.items()))


@check("share-image", "Each page has a share image with alt text")
def share_image(site):
    used = Counter()
    for page in site.pages:
        image = page.metas.get("og:image", "")
        if not image:
            yield FAIL, page, "no og:image"
            continue
        used[file_name(image)] += 1
        if not page.metas.get("og:image:alt"):
            yield FAIL, page, "no og:image:alt"
    for name, count in used.most_common(1):
        if count > 1 and count * 2 > len(site.pages):
            yield REPORT, "", f"the same share image {name} on {count} of {len(site.pages)} pages"


# -- structured data -----------------------------------------------------------------------------------------------------
ORGS = {"Organization", "LocalBusiness", "Corporation", "MedicalOrganization", "MedicalClinic", "MedicalBusiness", "Hospital",
        "Physician", "Dentist", "ProfessionalService", "HomeAndConstructionBusiness", "Store", "Plumber", "Electrician",
        "LegalService", "Restaurant", "EmergencyService"}


# schema.org has over 200 kinds of business: a block with an address or a phone is one, unless it is on this short list
NO_ORG = {"Person", "Patient", "ContactPoint", "PostalAddress", "Place", "AdministrativeArea", "City", "Event", "JobPosting", "Residence",
          "House", "Apartment", "Accommodation", "RealEstateListing", "TouristAttraction", "LandmarksOrHistoricalBuildings", "Product", "Offer"}


def is_org(kinds, thing):
    return bool(kinds & ORGS) or not kinds & NO_ORG and bool(thing.get("telephone") or thing.get("address"))


def main_orgs(page):
    return [t for kinds, t, key in page.things if is_org(kinds, t) and (t.get("telephone") or t.get("address"))
            and (key in ("", "@graph", "mainEntity", "publisher") or key == "about" and kinds & ORGS)]


def opening_hours(thing):
    """(opens or closes, as written) from both ways schema.org has: a list of blocks, or "Mo-Fr 08:00-18:00"."""
    specs = thing.get("openingHoursSpecification") or []
    for spec in specs if isinstance(specs, list) else [specs]:
        for key in ("opens", "closes"):
            if isinstance(spec, dict) and spec.get(key):
                yield key, str(spec[key])
    short = thing.get("openingHours") or []
    for line in short if isinstance(short, list) else [short]:
        for pair in re.findall(r"(\d{1,2}:\d\d)\s*[-\u2013]\s*(\d{1,2}:\d\d)", str(line)):
            yield from zip(("opens", "closes"), pair)


@check("schema-valid", "Structured data parses and agrees with facts.json")
def schema_valid(site):
    code, ours, _ = own_phones(site)
    names = {plain(n) for n in [site.fact("brand"), site.fact("legal_name"), *(site.fact("brand_names") or [])] if n}
    address, hours = site.fact("address") or {}, site.fact("hours") or {}
    if not site.facts:
        yield NOT_TESTED, "", "no facts.json: name, phone, address and hours in the markup were not compared"
    for page in site.pages:
        for error in page.schema_errors:
            yield FAIL, page, f"a JSON-LD block does not parse: {cut(error)}"
        for block in page.schema:
            for part in block if isinstance(block, list) else [block]:
                if isinstance(part, dict) and "schema.org" not in str(part.get("@context", "")):
                    yield FAIL, page, "a JSON-LD block without \"@context\": \"https://schema.org\""
        seen = set()
        for kinds, thing, _ in page.things:
            for key in ("datePublished", "dateModified", "startDate", "endDate"):
                if thing.get(key) and not re.match(r"\d{4}-\d\d-\d\d(T\d\d:\d\d.*)?$", str(thing[key])):
                    seen.add((FAIL, f"{key} \"{cut(thing[key], 40)}\" is not an ISO date"))
            if is_org(kinds, thing) and (thing.get("aggregateRating") or thing.get("review")):
                seen.add((REVIEW, "a star rating of the business on its own site: Google shows no stars for it"))
            if "Offer" in kinds and thing.get("price") not in (None, ""):
                if not re.fullmatch(r"\d+(\.\d+)?", str(thing["price"])):
                    seen.add((FAIL, f"offer price \"{thing['price']}\": digits only, no sign or comma"))
                if not re.fullmatch(r"[A-Z]{3}", str(thing.get("priceCurrency", ""))):
                    seen.add((FAIL, f"offer priceCurrency \"{thing.get('priceCurrency', '')}\": three letters, like AUD"))
        for thing in main_orgs(page):
            phone = str(thing.get("telephone") or "")
            if phone and not phone.strip().startswith("+"):
                seen.add((FAIL, f"telephone \"{phone}\" has no country code"))
            if phone and ours and phone_key(phone, code) not in ours:
                seen.add((FAIL, f"telephone \"{phone}\" is not in facts.json"))
            if names and thing.get("name") and plain(str(thing["name"])) not in names:
                seen.add((FAIL, f"name \"{cut(thing['name'])}\" is not in facts.json"))
            place = thing.get("address")
            if isinstance(place, dict):
                for key, fact in (("streetAddress", "street"), ("addressLocality", "locality"), ("postalCode", "postcode")):
                    if address.get(fact) and place.get(key) and plain(str(place[key])) != plain(address[fact]):
                        seen.add((FAIL, f"{key} \"{place[key]}\", facts.json has \"{address[fact]}\""))
            for key, typed in opening_hours(thing):
                good = {clock_key(v) for k, v in hours.items() if k.startswith(key)}
                if good and clock_key(typed) not in good | {clock_key(t) for t in site.fact("other_times") or []}:
                    seen.add((FAIL, f"{key} {typed}, facts.json has {hours.get(key)}"))
            missing = [k for k in ("description", "alternateName", "url", "sameAs") if not thing.get(k)]
            if page.is_home and missing:
                seen.add((REPORT, "the organisation has no " + ", ".join(missing)))
        for level, line in sorted(seen):
            yield level, page, line


@check("schema-breadcrumb", "Every page but the home page has breadcrumb markup")
def schema_breadcrumb(site):
    for page in site.indexable:
        in_html = any(n.get("itemtype").endswith("/BreadcrumbList") or n.get("typeof") == "BreadcrumbList" for n in page.body.walk())
        if not page.is_home and not page.of_type("BreadcrumbList") and not in_html:
            yield FAIL, page, "no BreadcrumbList"


@check("article-author", "Articles name a real author, everywhere the same")
def article_author(site):
    known = {plain(a["name"]) for a in site.fact("authors") or []}
    brands = {plain(b) for b in [*site.brands, site.fact("legal_name") or ""] if b}
    agencies = {plain(a) for a in site.fact("agency_names") or []}

    def bad(name):
        name = squash(name)
        if not name:
            return "blank author"
        if plain(name) in agencies:
            return f"the agency \"{name}\" is the author"
        if plain(name) in known or plain(name) in brands:
            return ""
        if plain(name) in ("admin", "administrator", "webmaster", "editor", "user") or re.fullmatch(r"[a-z0-9._@-]+", name):
            return f"a login name \"{name}\" is the author"
        return f"author \"{name}\" is not in facts.json" if known else ""

    logins = re.compile(r"(admin|administrator|webmaster|editor|user|root|test|wordpress|dev(eloper)?)\d*")
    for page in site.articles:
        places = defaultdict(set)
        if "author" in page.metas:
            places[page.metas["author"]].add("meta author")
        for n in ("1", "2"):
            if page.metas.get(f"twitter:label{n}", "").lower().startswith("written by"):
                places[page.metas.get(f"twitter:data{n}", "")].add("share card")
        if "oembed_author" in page.record:
            places[page.record["oembed_author"]].add("embed data")
        for link in page.links:
            slug = re.search(r"/author/([^/?#]+)", link["url"])
            if slug:  # /author/alex-sample/ is the normal address of "Dr Alex Sample", not a login name
                parts = set(plain(unquote(slug[1]).replace("-", " ")).split())
                named = any(parts <= set(n.split()) for n in {plain(link["name"]), *known, *brands})
                if logins.fullmatch(slug[1]) or plain(unquote(slug[1])) in agencies:
                    places[unquote(slug[1])].add("author link")
                elif not named:
                    yield REVIEW, page, f"the author's address is /author/{cut(slug[1], 40)}/: a login name?"
        for thing in page.articles:
            people = thing.get("author")
            people = people if isinstance(people, list) else [people]
            for person in people:
                if isinstance(person, str):
                    places[person].add("structured data")
                    continue
                person = person if isinstance(person, dict) else {}
                full = page.whole(person)
                name = str(full.get("name") or "")
                places[name].add("structured data")
                if is_org(types_of(full), full) and not (full.get("url") or person.get("@id")):
                    yield FAIL, page, f"the author is the organisation \"{name}\" with no link to it [structured data]"
        for name, where in places.items():
            if bad(name):
                yield FAIL, page, f"{bad(name)} [{', '.join(sorted(where))}]"
        if not page.articles and not places:
            yield FAIL, page, "blank author [no author anywhere]"
        elif not any(bad(n) or plain(n) not in brands for n in places):
            yield REPORT, page, "no person is named: the author is blank or the organisation itself"
    for name in (site.data.get("feed") or {}).get("authors", []):
        if bad(name):
            yield FAIL, "/feed/", f"{bad(name)} [RSS]"
    if not site.articles:
        yield REPORT, "", "no article found"


@check("article-date", "Articles show the date their markup claims, and no empty author or reviewer label")
def article_date(site):
    label = re.compile(r"^(written|reviewed|medically reviewed|authored) by:?$|^(author|reviewer|medical reviewer):?$", re.I)
    for page in site.articles:
        marked = article_dates(page, "datePublished", "dateModified")
        shown = {d for t, _ in page.main_blocks for d in dates_in(t)}
        for node in page.body.find("time"):
            if node.text() and page.where(node) == "main":
                shown |= set(dates_in(node.get("datetime")[:10]))
        if marked and not article_dates(page, "datePublished", "dateModified", near=True) & shown:
            yield FAIL, page, f"date only in the markup, not on the page: {', '.join(str(d) for d in sorted(marked))}"
        for i, (text, node) in enumerate(page.main_blocks):
            if label.match(text):
                after = page.main_blocks[i + 1] if i + 1 < len(page.main_blocks) else ("", None)
                near = after[1] is not None and (after[1].parent is node.parent or after[1].parent is node.parent.parent)
                if not near or draft_marks(after[0]) or not after[0]:
                    yield FAIL, page, f"\"{text}\" with no name after it"


@check("review-date", "A \"reviewed\" date is a real review, not the last edit")
def review_date(site):
    times = []
    for page in site.articles:
        stamp = next((str(t["dateModified"]) for t in page.articles if t.get("dateModified")),
                     page.metas.get("article:modified_time", ""))
        try:
            times.append((datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).replace(tzinfo=None), page.path))
        except ValueError:
            pass
        modified = article_dates(page, "dateModified")
        for text, _ in page.main_blocks:
            if re.search(r"\breview(ed)?\b", text, re.I) and len(text) < 160 and modified & set(dates_in(text)):
                yield REVIEW, page, f"the reviewed date is the modified date, check what feeds it: {cut(text)}"
    times.sort()
    groups, run = [], []
    for item in times:
        if run and (item[0] - run[-1][0]).total_seconds() > 60:
            groups.append(run)
            run = []
        run.append(item)
    for group in [*groups, run]:
        if len(group) >= 3:
            day_only = all(t.time() == datetime.time() for t, _ in group)
            when = f"carry the same modified date ({group[0][0]:%Y-%m-%d})" if day_only else \
                f"modified within a minute of each other ({group[0][0]})"
            yield REPORT, "", f"{len(group)} articles {when}: a bulk edit, not a content update?"


# -- addresses, redirects and the sitemap ---------------------------------------------------------------------------------
@check("redirects", "http and www lead to one https address", whole="all")
def redirects(site):
    hosts = site.data.get("hosts") or []
    if not hosts:
        yield NOT_TESTED, "", "not tested on this address (a local or test host): run it on the live domain"
    final = clean_url(site.data["start"])
    final = f"{urlsplit(final).scheme}://{urlsplit(final).netloc}/"
    for host in hosts:
        verdicts = []
        for chain in host["tries"]:
            last, hops = chain[-1], chain[:-1]
            if last["error"] or last["status"] in (0, 401, 403, 429) or last["status"] >= 500:
                verdicts.append((NOT_TESTED, f"{last['url']} answered {last['status']} {last['error']}".strip()))
            elif host["url"] == final:
                verdicts.append(("", "") if not hops else (FAIL, f"the site's own address redirects to {last['url']}"))
            elif not hops:
                verdicts.append((FAIL, f"answers {last['status']} and does not redirect"))
            elif last["url"] != final:
                verdicts.append((FAIL, f"ends at {last['url']}, not {final}"))
            elif any(h["status"] not in (301, 308) for h in hops):
                verdicts.append((FAIL, "a temporary redirect: " + ", ".join(str(h["status"]) for h in hops)))
            elif len(hops) > 1:
                verdicts.append((REPORT, f"{len(hops)} redirects in a row; one would do"))
            else:
                verdicts.append(("", ""))
        if len({v[0] for v in verdicts}) > 1:
            yield REVIEW, "", f"{host['url']}: two tests, two answers: " + " / ".join(v[1] or "redirects correctly" for v in verdicts)
        elif verdicts and verdicts[0][0]:
            yield verdicts[0][0], "", f"{host['url']}: {verdicts[0][1]}"


@check("missing-page", "An address that does not exist answers 404", whole="all")
def missing_page(site):
    probe = site.data.get("missing_page")
    if not probe or probe["error"] or probe["status"] in (0, 401, 403, 429) or probe["status"] >= 500:
        yield NOT_TESTED, "", "a made-up address was not tested" + (f": {probe['status']} {probe['error']}".rstrip() if probe else "")
    elif probe["status"] not in (404, 410):
        yield FAIL, "", f"a made-up address answers {probe['status']}" + (f" and goes to {probe['location']}" if probe["location"] else "") \
                        + ": it must answer 404"


PAGED = re.compile(r"/page/\d+/?$|[?&](page|paged|pg)=\d+", re.I)  # page 2 of a list: not in a sitemap, its H1 is page 1's


def live_host(site, addresses):
    """A test site or local build that names one other host everywhere: it was built for the live domain, which is right."""
    hosts = {urlsplit(a).netloc.lower() for a in addresses} - {""}
    return hosts.pop() if site.test_site and len(hosts) == 1 and site.host not in hosts else ""


@check("sitemap", "The sitemap and the live pages agree", whole="all")
def sitemap(site):
    if not site.sitemap:
        yield NOT_TESTED if site.test_site else FAIL, "", "no sitemap could be read"
        return
    if live_host(site, site.sitemap):
        yield NOT_TESTED, "", f"it lists {live_host(site, site.sitemap)}, right for a build of the live site: run it there"
        return
    for line in site.data.get("sitemap_odd") or []:
        yield REVIEW if site.test_site else FAIL, "", line
    named = "sitemap:" in (site.data.get("robots") or {}).get("text", "").lower()
    for file in site.data.get("sitemaps", []):
        if file["status"] != 200 and named:
            yield FAIL, "", f"the sitemap file {file['url']} answers {file['status']} {file['error']}".rstrip()
    for url in sorted(site.sitemap):
        record = site.records.get(url)
        page = site.by_url.get(url)
        if record and record["status"] in (301, 302, 307, 308, 404, 410):
            yield FAIL, path_of(url), f"in the sitemap but answers {record['status']}"
        elif page and site.hidden(page):
            yield FAIL, page, "in the sitemap but noindex"
    for page in site.pages:
        if page.url in site.sitemap or PAGED.search(page.path):
            continue
        found = {"wordpress": "only WordPress's own list shows it, nothing links to it", "list": "from --pages"}.get(
            page.record.get("found_by"), "linked on the site")
        if not site.hidden(page) and not (page.canonical and clean_url(page.canonical) != page.url):
            yield FAIL, page, f"live and indexable but not in the sitemap ({found})"
        elif page.noindex and not site.on_purpose(page):
            yield REVIEW, page, f"live but noindex: still needed? ({found})"


@check("canonical", "Each page points to itself as the canonical")
def canonical(site):
    live = live_host(site, [p.canonical for p in site.pages if p.canonical])
    if live:
        yield NOT_TESTED, "", f"the canonicals name {live}, right for a build of the live site: run it there. Only the paths were compared"
    for page in site.indexable:
        if live and urlsplit(clean_url(page.canonical))[2:4] == urlsplit(page.url)[2:4] and len(page.canonicals) == 1:
            continue
        if len(page.canonicals) > 1:
            yield FAIL, page, f"{len(page.canonicals)} canonical tags"
        if "" in page.canonicals:
            yield FAIL, page, "an empty canonical tag"
            continue
        header = re.search(r'<([^>]+)>;[^,]*rel="?canonical', page.record.get("link", ""))
        if header and page.canonical and clean_url(urljoin(page.url, header[1])) != clean_url(page.canonical):
            yield FAIL, page, f"the canonical in the header is {header[1]}, in the page {page.canonical}"
        shared = page.metas.get("og:url", "")
        if shared and page.canonical and clean_url(urljoin(page.url, shared)) != clean_url(page.canonical):
            yield REVIEW, page, f"og:url is {shared}, the canonical {page.canonical}"
        if not page.canonical:
            yield FAIL, page, "no canonical"
        elif clean_url(page.canonical) != page.url:
            same_path = urlsplit(page.canonical).path == urlsplit(page.url).path
            yield (FAIL if same_path or page.url in site.sitemap else REVIEW), page, f"canonical is {page.canonical}"


def robots_block(rules, path):
    """Google's rule: the longest matching line wins, allow wins a tie."""
    best = (0, "allow")
    for kind, value in rules:
        pattern = re.escape(value).replace(r"\*", ".*").replace(r"\$", "$")
        if value and re.match(pattern, path):
            best = max(best, (len(value), kind), key=lambda x: (x[0], x[1] == "allow"))
    return best[1] == "disallow"


@check("crawlers", "Search engines and AI search can read the site")
def crawlers(site):
    robots = site.data.get("robots") or {}
    left = [p for p in site.pages if p.noindex and not site.on_purpose(p)]
    if site.closed and site.only and not site.test_site and not any(p.is_home for p in site.pages):
        yield REVIEW, "", f"noindex on all {len(site.pages)} pages that were read: right for these pages?"
    elif site.closed and not site.test_site and not site.only:
        yield FAIL, "", "every page is noindex: no search engine shows this site. A test site on its own domain: run it with --staging"
    elif site.closed and site.test_site:
        yield REPORT, "", "every page is noindex: right for a test site, and it must come off at go-live"
    elif not site.test_site:
        for page in site.pages:
            if page.is_home and page.noindex:
                yield FAIL, page, "the home page is noindex"
        if len(left) * 2 > len(site.pages) and not site.only:
            yield REVIEW, "", f"{len(left)} of {len(site.pages)} pages are noindex: left over from the test site?"
        no_bing = [p for p in site.indexable if p.bing_noindex]
        if no_bing:
            yield (FAIL if len(no_bing) == len(site.indexable) else REVIEW), "", f"noindex for Bingbot on {len(no_bing)} pages, first {no_bing[0].path}"
    if (robots.get("status") or 0) >= 500:
        yield FAIL, "", f"robots.txt answers {robots['status']}: it must answer 200 or 404"
    elif robots.get("status") != 200:
        yield (REPORT if robots.get("status") == 404 else NOT_TESTED), "", f"robots.txt answered {robots.get('status')}"
    groups, names, open_names = defaultdict(list), [], False
    for line in robots.get("text", "").splitlines():
        key, _, value = (p.strip() for p in line.split("#")[0].partition(":"))
        if key.lower() == "user-agent":
            names = names + [value.lower()] if open_names else [value.lower()]
            open_names = True
        elif key.lower() in ("allow", "disallow"):
            open_names = False
            for name in names:
                groups[name].append((key.lower(), value))
        elif key:
            open_names = False
    for bot in ("Googlebot", "Bingbot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Claude-SearchBot", "Claude-User"):
        rules = groups.get(bot.lower(), groups.get("*", []))
        if ("disallow", "/") in rules and ("allow", "/") not in rules:
            level = REPORT if site.test_site else FAIL if bot in ("Googlebot", "Bingbot") else REVIEW
            yield level, "", f"robots.txt keeps {bot} out of the whole site"
    google = groups.get("googlebot", groups.get("*", []))
    blocked = defaultdict(set)
    for page in site.indexable:
        if robots_block(google, page.path) and ("disallow", "/") not in google:
            yield FAIL, page, "robots.txt keeps Googlebot out of this page"
        for node in page.root.find("script", "link", "img"):
            file = node.get("src") or node.get("href") if node.tag != "link" or "stylesheet" in node.get("rel") else ""
            target = urlsplit(page.join(file)) if file else None
            if target and target.netloc == urlsplit(page.url).netloc and robots_block(google, target.path) and ("disallow", "/") not in google:
                blocked[target.path].add(page.path)
        if page.robots & {"nofollow", "none"} and not site.test_site and not site.closed:
            yield REVIEW, page, "nofollow on the whole page: search engines do not follow its links"
        if page.record.get("bytes", 0) > 2_000_000:
            yield FAIL, page, f"{page.record['bytes'] / 1e6:.1f} MB of HTML: Googlebot reads the first 2 MB"
        if page.metas.get("refresh") and "url=" in page.metas["refresh"].lower():
            yield REVIEW, page, f"a meta refresh sends visitors away: {cut(page.metas['refresh'], 60)}; a 301 is right"
        limits = page.robots & {"nosnippet", "max-snippet:0", "noarchive"}
        if limits & {"nosnippet", "max-snippet:0"}:
            yield REVIEW, page, f"{', '.join(sorted(limits))}: search and AI answers cannot quote this page"
        words = len(page.main_text.split())
        if words < 40 and not THANKS.search(page.path):
            yield REVIEW, page, f"only {words} words of its own in the raw HTML: is the text drawn by JavaScript?"
    for file, pages in sorted(blocked.items()):
        yield REVIEW, "", f"robots.txt keeps Googlebot from {cut(file, 80)}, used on {len(pages)} pages"


STAGING_HOST = re.compile(r"https?:(?:\\?/){2}((?:localhost|127\.0\.0\.1|[\w.-]+\.(?:test|local|localhost)|"
                          r"(?:staging|stage|dev|preview|uat)\d?\.[\w.-]+|[\w.-]+\.(?:vercel\.app|netlify\.app|wpengine\.com|"
                          r"kinsta\.cloud|ngrok(?:-free)?\.app|cloudwaysapps\.com))(?::\d+)?)(?=[/\\\"'<\s?#]|$)", re.I)


@check("staging-address", "No address of a test site is left in the code")
def staging_address(site):
    if site.test_site:
        yield NOT_TESTED, "", "this is a test site itself: run it on the live domain"
        return
    root, others = site.host.removeprefix("www."), defaultdict(set)
    for page in site.pages:
        for host, count in sorted(Counter(h.lower() for h in STAGING_HOST.findall(page.html)).items()):
            rest = host.split(":")[0].split(".", 1)[-1]
            if not re.match(r"(staging|stage|dev|preview|uat)\d?\.", host) or rest == root or rest.endswith("." + root) or root.endswith("." + rest):
                yield FAIL, page, f"{host} is {count}x in the code"
            else:  # dev.mysql.com is a real address, staging.our-agency.com is not
                others[host].add(page.path)
    for host, pages in sorted(others.items()):
        yield REVIEW, "", f"{host} on {len(pages)} pages, for example {sorted(pages)[0]}: another company's address, or a test site of ours?"


@check("mixed-content", "Nothing on the page loads over http")
def mixed_content(site):
    for page in site.pages:
        if not page.url.startswith("https:"):
            continue
        found = set()
        for n in page.root.walk():
            if n.tag in ("img", "script", "iframe", "source", "video", "audio", "embed", "track", "input"):
                found |= {n.get(k) for k in ("src", "poster", "data-src") if n.get(k).startswith("http://")}
            for key in ("srcset", "data-srcset", "imagesrcset"):
                found |= {m for m in re.findall(r"(?:^|[\s,])(http://[^\s,]+)", n.get(key))}
            style = "".join(k for k in n.kids if isinstance(k, str)) if n.tag == "style" else n.get("style")
            found |= set(re.findall(r"url\(\s*[\"']?(http://[^\"')\s]+)", style))
        found |= {n.get("href") for n in page.root.find("link") if n.get("href").startswith("http://")
                  and re.search(r"stylesheet|icon|preload", n.get("rel"))}
        for src in sorted(found):
            yield FAIL, page, f"loads over http: {cut(src)}"


# -- titles and headings -------------------------------------------------------------------------------------------------
@check("title-present", "Every page has a title and a description")
def title_present(site):
    for page in site.indexable:
        if not page.title:
            yield FAIL, page, "no title"
        if not page.description:
            yield FAIL, page, "no meta description"


@check("title-unique", "No two pages share a title, description or H1", whole="all")
def title_unique(site):
    indexable = {p.url for p in site.indexable}
    for what, read in (("title", lambda p: p.title), ("description", lambda p: p.description),
                       ("H1", lambda p: p.h1[0]["text"] if p.h1 else "")):
        groups = defaultdict(list)
        for page in site.pages:
            elsewhere = page.canonical and clean_url(page.canonical) != page.url and not live_host(site, [page.canonical])
            if read(page) and not PAGED.search(page.path) and not elsewhere:
                groups[plain(read(page))].append(page)
        for text, pages in groups.items():
            if len(pages) > 1:
                open_ones = [p for p in pages if p.url in indexable]
                level = FAIL if len(open_ones) > 1 else REVIEW
                yield level, "", f"same {what} on {len(pages)} pages ({len(open_ones)} indexable): \"{cut(read(pages[0]), 80)}\" " \
                                 + ", ".join(sorted(p.path for p in pages))


@check("title-brand", "The title template does not add the brand a second time")
def title_brand(site):
    if not site.brands:
        yield NOT_TESTED, "", "no brand in facts.json"
    for page in site.pages:
        parts = [plain(p) for p in SEPARATOR.split(page.title)]
        for brand in sorted({plain(b) for b in site.brands}, key=len, reverse=True):
            side_by_side = any(a.endswith(brand) and b.startswith(brand) for a, b in zip(parts, parts[1:]))
            if side_by_side:
                yield FAIL, page, f"the brand twice side by side in the title: {page.title}"
                break


@check("headings", "One H1, no skipped level, no heading used for looks")
def headings(site):
    footer = defaultdict(list)
    for page in site.pages:
        levels = [h for h in page.headings]
        if not page.h1:
            yield FAIL, page, "no H1"
        elif len(page.h1) > 1:
            yield FAIL, page, f"{len(page.h1)} H1s: " + " / ".join(cut(h["text"], 50) for h in page.h1)
        before = 0
        for h in levels:
            if before and h["level"] > before + 1:
                yield FAIL, page, f"skipped level: H{before} then H{h['level']} \"{cut(h['text'], 60)}\""
            before = h["level"]
            joined = plain(h["text"]).replace(" ", "")
            half = len(joined) // 2
            name = len(plain(h["text"]).split()) == 2 and any(  # "Wagga Wagga", typed in one piece
                isinstance(k, str) and plain(k).replace(" ", "") == joined for n in h["node"].walk() for k in n.kids)
            if len(joined) > 7 and len(joined) % 2 == 0 and joined[:half] == joined[half:] and not name:
                yield FAIL, page, f"the same text twice in one H{h['level']}: {cut(h['text'], 80)}"
            if h["form_label"]:
                yield FAIL, page, f"H{h['level']} on a form label: {cut(h['text'], 60)}"
            if h["where"] == "footer":
                footer[f"H{h['level']} {h['text']}"].append(page.path)
        body = [h for h in levels if h["where"] == "main"]
        for i, h in enumerate(body):
            if h["level"] == 2:
                inside = []
                for k in body[i + 1:]:
                    if k["level"] <= 2:
                        break
                    inside.append(k["level"])
                if inside.count(3) == 1:
                    yield REPORT, page, f"an H2 with a single H3 under it: {cut(h['text'], 60)}"
        run = 0
        for h in body + [{"level": 0, "text": ""}]:
            sentence = h["level"] == 3 and len(h["text"].split()) >= 6 and h["text"].rstrip().endswith(".")
            if not sentence and run >= 3:
                yield REPORT, page, f"{run} H3s in a row are full sentences: a list would fit better"
            run = run + 1 if sentence else 0
        for node in page.body.find("summary", "button"):
            text = node.text()
            if text.endswith("?") and len(text.split()) > 2 and page.where(node) == "main" and (
                    node.tag == "summary" or "aria-expanded" in node.attrs or "aria-controls" in node.attrs):
                if not any(re.fullmatch(r"h[1-6]", n.tag) for n in [*node.up(), *node.walk()]):
                    yield REPORT, page, f"a FAQ question with no heading tag: {cut(text, 80)}"
    for text, pages in footer.items():
        yield FAIL, "", f"a heading tag in the footer: {cut(text, 60)} ({len(set(pages))} pages)"


@check("title-place", "Title, H1 and address do not contradict each other on the place", needs=["places"])
def title_place(site):
    def places(text):
        return {p for p in site.fact("places") if re.search(rf"\b{re.escape(plain(p))}\b", plain(text.replace("-", " ").replace("/", " ")))}
    for page in site.pages:
        found = {"title": places(page.title), "H1": places(page.h1[0]["text"] if page.h1 else ""),
                 "address": places(urlsplit(page.url).path)}
        named = {k: v for k, v in found.items() if v}
        for a, b in (("title", "H1"), ("title", "address"), ("H1", "address")):
            if a in named and b in named and not named[a] & named[b]:
                yield REVIEW, page, f"two facts disagree: {a} names {', '.join(sorted(named[a]))}, {b} names " \
                                    f"{', '.join(sorted(named[b]))}"


# -- services, dates and words --------------------------------------------------------------------------------------------
PLANNED = re.compile(r"\b(coming soon|opening|opens|planned|not (yet )?(open|available)|yet to open|from (early |mid |late )?20\d\d|"
                     r"(early|mid|late) 20\d\d|launching|register (your )?interest|in development)\b", re.I)


@check("service-status", "A service that is not open yet never reads as open", needs=["services"])
def service_status(site):
    services = site.fact("services")
    for service in [s for s in services if s.get("status", "open") == "unknown"]:
        yield REVIEW, "", f"{service['name']}: status unknown in facts.json, ask the client"
    for service in [s for s in services if s.get("status") == "planned"]:
        name = re.compile(rf"\b{re.escape(service['name'])}\b", re.I)
        for path in service.get("pages", []):
            page = site.by_url.get(clean_url(urljoin(site.data["start"], path)))
            if page is None:
                yield NOT_TESTED, path, f"the page of {service['name']} was not read"
                continue
            h1 = page.h1[0] if page.h1 else None
            texts = [t for t, n in page.main_blocks]
            first = " ".join(" ".join(texts).split()[:90])
            says = {"title": bool(PLANNED.search(page.title)), "H1": bool(h1 and PLANNED.search(h1["text"])),
                    "first screen": bool(PLANNED.search(first))}
            silent = [k for k, v in says.items() if not v]
            if len(silent) == 3:
                yield FAIL, page, f"{service['name']} is planned, but title, H1 and first screen do not say so"
            elif silent:
                yield REPORT, page, f"{service['name']} is planned; not said in the {' and '.join(silent)}"
        for page in site.pages:
            for option in [n for f in page.forms for n in f.find("option", "label", "button")]:
                text = option.text()
                if name.search(text) and not PLANNED.search(text) and len(text) < 80:
                    yield FAIL, page, f"{service['name']} is planned but can be picked in a form: {cut(text, 60)}"
            for kinds, thing, key in page.things:
                if key in ("availableService", "department", "itemOffered", "hasOfferCatalog", "itemListElement", "medicalSpecialty") \
                        and not kinds & {"ListItem", "Question"} and name.search(str(thing.get("name", ""))):
                    yield FAIL, page, f"{service['name']} is planned but the markup offers it as a service"


@check("footer-year", "The footer year is this year")
def footer_year(site):
    now, old = datetime.date.today().year, defaultdict(set)
    for page in site.pages:
        for text, node in page.blocks:
            if page.where(node) == "footer" and re.search(r"\u00a9|copyright", text, re.I):
                years = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", text)]
                if years and max(years) < now:
                    old[cut(text, 80)].add(page.path)
    for text, pages in old.items():
        yield FAIL, "", f"typed by hand and out of date on {len(pages)} pages: {text}"



# -- code of the page ---------------------------------------------------------------------------------------------------
@check("page-basics", "Language, mobile viewport, one title tag, one main landmark")
def page_basics(site):
    for page in site.pages:
        if not page.lang:
            yield FAIL, page, "no lang on <html>"
        view = page.metas.get("viewport", "").replace(" ", "").lower()
        if "width=device-width" not in view:
            yield FAIL, page, f"no mobile viewport: \"{cut(view, 60)}\""
        elif re.search(r"user-scalable=(no|0)|maximum-scale=1(\.0)?(,|$)", view):
            yield FAIL, page, "the viewport stops people from zooming in"
        if page.title_tags > 1:
            yield FAIL, page, f"{page.title_tags} title tags"
        mains = sum(1 for n in page.body.walk() if n.tag == "main" or n.get("role") == "main")
        if mains != 1:
            yield REPORT, page, f"{mains} main landmarks: one is right"


@check("image-size", "Images reserve their space, and the first one is not lazy")
def image_size(site):
    for page in site.pages:
        shown = [i for i in page.images if i["where"] == "main" and not i["src"].startswith("data:")]
        for image in shown:
            node = image["node"]
            if not (node.get("width") and node.get("height")) and "aspect-ratio" not in node.get("style"):
                yield REVIEW, page, f"no width and height, the page may jump: {file_name(image['src'])}"
        big = [i for i in shown if content_image(i)]
        if big and big[0]["node"].get("loading").lower() == "lazy":
            before = " ".join(page.main_text.split())
            seen = page.words_before(big[0]["node"])
            if before and seen < 60:
                yield REVIEW, page, f"the first photo is lazy-loaded; wrong if it shows without scrolling: {file_name(big[0]['src'])}"


@check("duplicate-page", "One page has one address", whole="part")
def duplicate_page(site):
    runs = {}
    for page in site.indexable:
        text = plain(page.main_text).split()
        if len(text) >= 60:
            runs[page.path] = (page, {tuple(text[i:i + 6]) for i in range(len(text) - 5)})
    names = sorted(runs)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            (one, x), (two, y) = runs[a], runs[b]
            if min(len(x), len(y)) < 0.8 * max(len(x), len(y)) or len(x & y) < 0.9 * max(len(x), len(y)):
                continue
            if clean_url(one.canonical or one.url) != clean_url(two.canonical or two.url):
                yield REVIEW, one, f"the same content as {b}, and neither points to the other as canonical"


@check("hreflang", "Language versions point to each other")
def hreflang(site):
    if not any(p.languages for p in site.pages):
        return
    for page in site.indexable:
        codes = Counter(c for c, _ in page.languages)
        for code, count in codes.items():
            if not re.fullmatch(r"x-default|[a-z]{2,3}(-[a-z]{4})?(-[a-z]{2})?", code) or code.endswith("-uk"):
                yield FAIL, page, f"hreflang \"{code}\" is not a language or language-region code"
            if count > 1:
                yield FAIL, page, f"hreflang \"{code}\" is there {count} times"
        goals = {clean_url(u) for _, u in page.languages}
        for node in page.root.find("link"):
            if node.get("hreflang") and not node.get("href").startswith("http"):
                yield FAIL, page, f"hreflang needs a full address: {node.get('href')}"
        if goals and page.url not in goals:
            yield FAIL, page, "its own address is missing from its hreflang list"
        for goal in goals - {page.url}:
            other = site.by_url.get(goal)
            if other is None:
                yield NOT_TESTED, page, f"its language version {goal} was not read"
            elif page.url not in {clean_url(u) for _, u in other.languages}:
                yield FAIL, page, f"{other.path} does not point back"


# -- links and buttons ---------------------------------------------------------------------------------------------------
LOGIN = re.compile(r"log-?in|sign-?in|account|auth", re.I)  # a page for members sends a visitor to the login: right
OWN_TOOLS = re.compile(r"/(wp-admin|wp-login\.php|wp-json|cdn-cgi|xmlrpc\.php)|/feed/?$|/embed/?$", re.I)


@check("links-internal", "Internal links work, and lead straight to the page")
def links_internal(site):
    home = urlsplit(site.data["start"]).netloc.removeprefix("www.")
    everywhere, unopened, unclear, actions = defaultdict(set), set(), {}, set(site.data.get("actions") or [])
    for page in site.pages:
        seen = set()
        for link in page.links:
            raw, url = link["raw"], link["url"]
            node = link["node"]
            if not link["name"] and not node.get("aria-labelledby") and not any(t.text() for t in node.find("title")) \
                    and node.get("aria-hidden") != "true":
                line = (FAIL, f"a link with no text or label, to {path_of(url) if url.startswith('http') else cut(raw, 40)}")
                seen.add(line) if link["where"] == "main" else everywhere[(line, link["where"])].add(page.path)
            if raw in ("#", "") or raw.lower().startswith("javascript:"):
                if link["where"] == "main" and link["node"].get("role") != "button" and "aria-controls" not in link["node"].attrs:
                    seen.add((FAIL, f"a link to nowhere ({raw or 'empty'}): \"{cut(link['name'], 50)}\""))
                continue
            if not url:
                seen.add((FAIL, f"a link with an address no browser can read: {cut(raw, 60)}"))
                continue
            if not url.lower().startswith("http") or urlsplit(url).netloc.lower().removeprefix("www.") != home:
                continue
            answer = site.status_of(clean_url(url))
            if answer is None:
                if not OWN_TOOLS.search(urlsplit(url).path) and clean_url(url) not in actions:
                    unopened.add(clean_url(url))
                continue
            status, location, error = answer
            if status in (404, 410):
                line = (FAIL, f"broken link ({status}): \"{cut(link['name'], 50)}\" to {path_of(url)}")
            elif status in (301, 308):
                line = (FAIL, f"link goes through a redirect: \"{cut(link['name'], 50)}\" to {url}, now {location}")
            elif status in (302, 303, 307) and not LOGIN.search(location):
                line = (REVIEW, f"link goes through a temporary redirect: \"{cut(link['name'], 50)}\" to {url}, now {location}")
            else:
                if status not in (200, 302, 303, 307) or error:
                    unclear[clean_url(url)] = f"{status or ''} {error}".strip()
                continue
            if link["where"] == "main":
                seen.add(line)
            else:
                everywhere[(line, link["where"])].add(page.path)
        for level, line in sorted(seen):
            yield level, page, line
    for ((level, line), where), pages in everywhere.items():
        yield level, "", f"{line} [{where}, {len(pages)} pages]"
    if unclear:
        url = sorted(unclear)[0]
        yield NOT_TESTED, "", f"{len(unclear)} internal links gave no clear answer, for example {path_of(url)}: {cut(unclear[url], 80)}"
    if unopened:
        yield NOT_TESTED, "", f"{len(unopened)} internal links were not opened, for example {sorted(unopened)[0]}"


@check("links-hidden", "No link leads to a hidden or retired page", whole="part")
def links_hidden(site):
    retired = {clean_url(urljoin(site.data["start"], p)) for p in site.fact("retired_pages") or []}
    for page in site.pages:
        seen = set()
        for link in page.links:
            if link["where"] != "main" or not link["url"].startswith("http"):
                continue
            target = clean_url(link["url"])
            goal = site.by_url.get(target)
            if target in retired:
                seen.add(f"\"{cut(link['name'], 50)}\" leads to the retired page {path_of(target)}")
            elif goal is not None and goal is not page and site.hidden(goal) and not site.on_purpose(goal):
                seen.add(f"\"{cut(link['name'], 50)}\" leads to the noindex page {goal.path}")
        for line in sorted(seen):
            yield FAIL, page, line


@check("links-orphan", "Every page can be reached by a link", whole="all")
def links_orphan(site):
    linked = {clean_url(link["url"]) for p in site.pages for link in p.links
              if link["url"].startswith("http") and clean_url(link["url"]) != p.url}
    linked |= {clean_url(r["location"]) for r in site.records.values() if r["location"]}
    for page in site.indexable:
        if not page.is_home and page.url not in linked:
            yield REVIEW, page, "no page, menu or footer links here"


@check("links-outbound", "Links to other sites work")
def links_outbound(site):
    found = site.data.get("outbound") or {}
    wanted = defaultdict(set)
    for page in site.pages:
        for link in page.links:
            if link["where"] == "main" and link["url"].startswith("http") and clean_url(link["url"]) not in site.records:
                wanted[clean_url(link["url"])].add(page.path)
    home = urlsplit(site.data["start"]).netloc.removeprefix("www.")
    for url, pages in sorted(wanted.items()):
        if urlsplit(url).netloc.removeprefix("www.") == home:
            continue
        answer, at = found.get(url), sorted(pages)[0]
        if answer is None:
            yield NOT_TESTED, at, f"not opened: {url}"
        elif answer["status"] in (404, 410):
            yield FAIL, at, f"broken ({answer['status']}): {url}"
        elif answer["status"] in (301, 308):
            yield REPORT, at, f"moved: {url} is now {answer['location']}"
        elif answer["status"] in (302, 303, 307) or answer["status"] == 200:
            if urlsplit(url).path in ("", "/") and not urlsplit(url).query:
                yield REPORT, at, f"leads to a home page, not to the source: {url}"
        else:
            yield NOT_TESTED, at, f"check by hand ({answer['status'] or answer['error']}): {url}"


@check("phone-links", "Every phone number can be tapped, and dials what it shows")
def phone_links(site):
    code, ours, _ = own_phones(site)
    wrong = FAIL if code in KNOWN else REVIEW
    if not code and any(PHONE.search(t) for p in site.pages for t, _ in p.blocks):
        yield NOT_TESTED, "", "no country_code in facts.json, and the site does not show it: its phone numbers were not read"
    for page in site.pages:
        seen = set()
        for link in page.links:
            if not link["raw"].lower().startswith("tel:"):
                continue
            goal = dialled(link["raw"], code)
            shown = [(k, raw) for k, raw, _ in phones_in(link["name"], code)]
            box = link["node"].parent
            if link["where"] == "main" and box is not None and len(box.text()) < 200:
                # a card that prints one number beside a button that dials another
                linked = {k for a in box.find("a") for k, _, _ in phones_in(a.text(), code)}
                near = [(k, raw) for k, raw, _ in phones_in(box.text(), code)]
                if shown or not any(k == goal for k, _ in near):
                    shown = shown + [(k, raw) for k, raw in near if k not in linked]
            for key, raw in shown:
                if key != goal:
                    both = key in ours and goal in ours
                    seen.add((REVIEW if both else wrong, f"shows {raw}, dials {link['raw'][4:]}"
                              + (" (both are ours: is each one labelled?)" if both else "")))
        label = ""
        for text, node in page.blocks:
            above, label = label, text  # "Fax" can stand in the cell before the number
            if any(n.tag == "a" for n in [node, *node.up()]):
                continue
            linked = " ".join(n.text() for n in node.find("a"))
            for key, raw, at in phones_in(text, code):
                before = text[max(0, at - 14):at] if text[:at].strip() else above[-14:]
                if key in {k for k, _, _ in phones_in(linked, code)} or re.search(r"fax\W*$|A[BC]N\W*$", before, re.I):
                    continue
                seen.add((wrong, f"{raw} cannot be tapped: {cut(text, 80, at)}"))
        for level, line in sorted(seen):
            yield level, page, line


@check("forms", "What each form promises")
def forms(site):
    for page in site.pages:
        for form in page.forms:
            if form.get("role") == "search" or "search" in form.names() or form.find("input") == []:
                continue
            buttons = [n.text() or n.get("value") for n in form.find("button", "input")
                       if n.get("type").lower() == "submit" or n.tag == "button" and not n.get("type")]
            text = " / ".join(b for b in buttons if b) or "no submit button"
            level = REVIEW if re.search(r"\b(book|buy|pay|order|reserve)\b", text, re.I) else REPORT
            yield level, page, f"form button \"{cut(text, 50)}\": does it do what it says, and is a reply time shown?"


# -- trust ---------------------------------------------------------------------------------------------------------------
@check("identity", "The legal name and business number are in the footer or on a legal page", needs=["legal_name"], whole="all")
def identity(site):
    places = {"footer": [], "legal pages": []}
    for page in site.pages:
        places["footer"] += [t for t, n in page.blocks if page.where(n) == "footer"] if page.is_home else []
        if LEGAL_PAGE.search(page.path):
            places["legal pages"] += [t for t, _ in page.blocks]
    text = " ".join(places["footer"] + places["legal pages"])
    if not any(p.is_home for p in site.pages):
        yield NOT_TESTED, "", "the home page was not read"
        return
    if plain(site.fact("legal_name")) not in plain(text):
        yield FAIL, "", f"the legal name \"{site.fact('legal_name')}\" is not in the footer or on a legal page"
    if not site.fact("business_number"):
        yield NOT_TESTED, "", "no business_number in facts.json"
    elif business_number(site.fact("business_number")) not in re.sub(r"(?<=\d)\s+(?=\d)", "", text):
        yield FAIL, "", "the business number is not in the footer or on a legal page"


@check("agency-badge", "The agency credit does not read like an endorsement")
def agency_badge(site):
    words = re.compile(r"\b(empowered|powered|endorsed|certified|accredited|approved|trusted|verified) by\b", re.I)
    found = defaultdict(set)
    for page in site.pages:
        for link in page.links:
            if link["where"] == "footer":
                text = " ".join([link["name"], link["node"].label(), *(i.get("alt") for i in link["node"].find("img"))])
                if words.search(text):
                    found[cut(link["node"].label() or link["name"], 80)].add(page.path)
    for text, pages in found.items():
        yield REVIEW, "", f"footer credit \"{text}\" on {len(pages)} pages: \"Website by ...\" is plainer"


TRACKERS = {
    "googletagmanager.com": "Google Tag Manager|Google Analytics|Google", "google-analytics.com": "Google Analytics|Google",
    "doubleclick.net": "Google Ads|DoubleClick|Google", "googleadservices.com": "Google Ads|Google",
    "connect.facebook.net": "Meta|Facebook", "facebook.com/tr": "Meta|Facebook", "clarity.ms": "Clarity|Microsoft",
    "bat.bing.com": "Bing|Microsoft", "hotjar.com": "Hotjar", "snap.licdn.com": "LinkedIn", "px.ads.linkedin.com": "LinkedIn",
    "analytics.tiktok.com": "TikTok", "static.ads-twitter.com": "Twitter|X Ads", "s.pinimg.com": "Pinterest",
    "callrail.com": "CallRail", "trkcall.com": "WildJar|trkcall|call tracking", "wildjar.com": "WildJar|call tracking",
    "hs-scripts.com": "HubSpot", "hs-analytics.net": "HubSpot", "intercom.io": "Intercom", "fullstory.com": "FullStory",
    "mouseflow.com": "Mouseflow", "segment.com": "Segment", "plausible.io": "Plausible", "matomo.cloud": "Matomo",
}
LIBRARIES = re.compile(r"(gstatic|googleapis|jsdelivr|cloudflare|unpkg|jquery|bootstrapcdn|typekit|fontawesome|wp\.com|gravatar|"
                       r"recaptcha|google\.com|youtube|vimeo|w3\.org|schema\.org|hcaptcha)", re.I)


@check("trackers", "Every tracker is named on the privacy page", whole="part")
def trackers(site):
    privacy = " ".join(t for p in site.pages if re.search(r"privacy|cookie", p.path, re.I) for t, _ in p.blocks)
    own = urlsplit(site.data["start"]).netloc.removeprefix("www.")
    found, unknown = defaultdict(set), defaultdict(set)
    for page in site.pages:
        for script in page.root.find("script", "iframe", "img"):
            code = script.get("src") + " " + "".join(k for k in script.kids if isinstance(k, str))
            if "ld+json" in script.get("type"):
                continue
            for host in TRACKERS:
                if host in code:
                    found[host].add(page.path)
            src = urlsplit(page.join(script.get("src"))).netloc
            if script.tag == "script" and script.get("src") and own not in src and not LIBRARIES.search(src) \
                    and not any(h.split("/")[0] in src for h in TRACKERS):
                unknown[src].add(page.path)
    if found and not privacy:
        yield NOT_TESTED, "", f"no privacy page was read; {len(found)} trackers run: " + ", ".join(sorted(found))
        return
    named = defaultdict(list)  # one company's addresses are one tracker
    for host in sorted(found):
        named[TRACKERS[host]].append(host)
    for names, hosts in named.items():
        host, pages = " + ".join(hosts), set().union(*(found[h] for h in hosts))
        if not any(h in privacy for h in hosts) and not re.search(rf"\b({names})\b", privacy, re.I):
            yield FAIL, "", f"{host} runs on {len(pages)} pages and is not named on the privacy page"
    for host, pages in sorted(unknown.items()):
        if host not in privacy:
            yield REVIEW, "", f"unknown script host {host} on {len(pages)} pages: a tracker?"
    if found:
        yield REPORT, "", "trackers in the raw HTML, so they load before any click; whether consent is needed is a legal decision"


TRACKING_ID = re.compile(r"\b(GTM-[A-Z0-9]{5,9}|G-[A-Z0-9]{8,12}|AW-\d{8,12})\b")


@check("tracking-once", "Each tracking code is on every page, once", whole="part")
def tracking_once(site):
    where = defaultdict(set)
    for page in site.pages:
        loads = Counter()
        for script in page.root.find("script"):
            code = "".join(k for k in script.kids if isinstance(k, str))
            src = script.get("src")
            if "json" in script.get("type") or "__next_f" in code or "__NUXT" in code:  # the framework's copy of the page as data
                where.update({i: where[i] | {page.path} for i in TRACKING_ID.findall(code)})
                continue
            loads.update(set(TRACKING_ID.findall(src)) if "googletagmanager.com" in src else ())
            if "gtm.js" in code:  # the container snippet
                loads.update({i for i in TRACKING_ID.findall(code) if i.startswith("GTM-")})
            for found in TRACKING_ID.findall(src + code):
                where[found].add(page.path)
        for name, count in loads.items():
            if count > 1:
                yield FAIL, page, f"{name} is loaded {count} times: visits count double"
    if not where:
        yield REPORT, "", "no Google tag in the raw HTML: ask what should be tracked"
    for name, pages in sorted(where.items()):
        missing = sorted({p.path for p in site.pages} - pages)
        if missing and len(pages) * 2 > len(site.pages) and not site.only:
            yield FAIL, "", f"{name} is missing on {len(missing)} pages: {', '.join(missing[:3])}"


# -- running them --------------------------------------------------------------------------------------------------------
def safely(function, site):
    """A page nobody thought of must not end the run: the check says so, and does not pass."""
    try:
        yield from function(site)
    except Exception as err:  # noqa: BLE001
        at = err.__traceback__
        while at.tb_next:
            at = at.tb_next
        yield NOT_TESTED, "", f"the check stopped on something it does not know: {type(err).__name__}: {cut(str(err), 80)} (line {at.tb_lineno})"


def scope_note(site):
    return f"only {len(site.pages)} page{'s were' if len(site.pages) != 1 else ' was'} read (--only)"


def run_checks(site, only=()):
    """One result per check: its status, its findings, and how many pages it read."""
    accepted = site.fact("accepted") or []
    results = []
    for name, title, needs, function in CHECKS:
        if only and name not in only:
            continue
        found, missing = [], [k for k in needs if not site.fact(k)]
        if not site.pages and name != "pages-read":
            found.append({"level": NOT_TESTED, "page": "", "text": "no page could be read", "noindex": False})
        elif missing:
            found.append({"level": NOT_TESTED, "page": "", "text": f"facts.json has no {', '.join(missing)}", "noindex": False})
        elif site.only and WHOLE_SITE[name] == "all":
            found.append({"level": NOT_TESTED, "page": "", "text": scope_note(site), "noindex": False})
        else:
            for level, page, text in safely(function, site):
                path = page.path if isinstance(page, Page) else page
                item = {"level": level, "page": path, "text": text,
                        "noindex": isinstance(page, Page) and site.hidden(page)}
                rule = next((a for a in accepted if a.get("check") == name and a.get("page", path) == path
                             and a.get("text", "") in text), None)
                if rule:
                    item.update(level="Accepted", why=rule.get("why", ""))
                found.append(item)
            if site.only and WHOLE_SITE[name]:
                found.append({"level": NOT_TESTED, "page": "", "text": scope_note(site), "noindex": False})
        levels = {f["level"] for f in found}
        status = next((l for l in LEVELS if l in levels), "Pass")
        results.append({"check": name, "title": title, "status": status, "pages_read": len(site.pages), "found": found})
    return results
