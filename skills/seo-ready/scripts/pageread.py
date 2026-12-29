"""Reads one HTML page into the parts the checks need. Standard library only.

It reads the raw HTML, not what shows on screen: closed FAQs, tabs and the mobile copy of a menu all count.
"""
import json
import re
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIP = {"script", "style", "template", "noscript", "svg", "iframe", "object"}
BLOCK = {
    "address", "article", "aside", "blockquote", "body", "button", "caption", "dd", "details", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "label",
    "legend", "li", "main", "nav", "ol", "option", "p", "pre", "section", "select", "summary", "table", "tbody", "td",
    "tfoot", "th", "thead", "tr", "ul",
}
CLOSES_P = BLOCK - {"button", "label", "option", "select", "legend", "caption"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
DEEPEST = 300  # browsers stop at 512 levels; a page with unclosed tags must not stop the run
ARTICLE_TYPES = {"Article", "BlogPosting", "NewsArticle", "MedicalWebPage", "TechArticle", "ScholarlyArticle", "Report"}


def squash(text):
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ").replace("\u200b", "").replace("\u00ad", "")).strip()


def plain(text):
    """Lower case, straight quotes, no punctuation: for comparing two texts."""
    text = squash(text).lower().replace("\u2019", "'").replace("\u2018", "'").replace("&", " and ")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.replace("'", ""))).strip()


def _percent(text, safe):
    """/\u00fcber uns/ and /%c3%bcber%20uns/ are one address, and only the second can be requested."""
    return re.sub(r"%[0-9a-fA-F]{2}", lambda m: m[0].upper(), quote(text, safe=safe + "%"))


def clean_url(url):
    """One spelling per address: no #part, lower-case host, a slash for the home page. Not an address: as it is."""
    try:
        parts = urlsplit(url.strip())
        host = parts.netloc.lower()
        host = host if host.isascii() else host.encode("idna").decode()
    except ValueError:
        return url.strip()
    return urlunsplit((parts.scheme.lower(), host, _percent(parts.path or "/", "/:@!$&'()*+,;=~"),
                       _percent(parts.query, "/:@!$&'()*+,;=~?"), ""))


def folder_of(url):
    """The folder a site lives in: "/" for almost every site, "/shop/" for https://example.com/shop/."""
    path = urlsplit(url).path or "/"
    return path if path.endswith("/") else path.rsplit("/", 1)[0] + "/" if "." in path.rsplit("/", 1)[1] else path + "/"


LOCAL = re.compile(r"^(localhost|127\.[\d.]+|10\.[\d.]+|192\.168\.[\d.]+|\[::1\]|.+\.(test|local|localhost))(:\d+)?$", re.I)
TEST_NAME = re.compile(r"^((staging|stage|dev|preview|uat)\d?\.(?!(com|net|org|co|gov|edu|asn|id)\.\w\w(:|$))[\w-]+\.[\w.-]+|[\w.-]+\.(vercel\.app|netlify\.app|wpengine\.com|kinsta\.cloud|"
                       r"ngrok(-free)?\.app|cloudwaysapps\.com))(:\d+)?$", re.I)


def is_test_host(host):
    return bool(LOCAL.match(host) or TEST_NAME.match(host))


def path_of(url):
    parts = urlsplit(url)
    return (parts.path or "/") + ("?" + parts.query if parts.query else "")


class Node:
    __slots__ = ("tag", "attrs", "kids", "parent", "depth")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.kids, self.parent = tag, attrs, [], parent
        self.depth = parent.depth + 1 if parent is not None else 0

    def get(self, name, default=""):
        value = self.attrs.get(name, default)
        return default if value is None else value

    def up(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def walk(self):
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(k for k in reversed(node.kids) if isinstance(k, Node))

    def find(self, *tags):
        return [n for n in self.walk() if n.tag in tags and n is not self]

    def text(self):
        out = []

        def visit(node):
            for kid in node.kids:
                if isinstance(kid, str):
                    out.append(kid)
                elif kid.tag in SKIP:
                    continue
                elif kid.tag == "br" or kid.tag in BLOCK:
                    out.append(" ")
                    visit(kid)
                    out.append(" ")
                else:
                    visit(kid)

        visit(self)
        return squash("".join(out))

    def label(self):
        return squash(self.get("aria-label") or self.get("title"))

    def names(self):
        return " ".join((self.get("class"), self.get("id"), self.get("aria-label"), self.get("role"))).lower()


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {}, None)
        self.at = self.root

    def handle_starttag(self, tag, attrs):
        if tag in CLOSES_P:
            self._close_open("p", {"td", "th", "li", "div", "section", "article", "button", "a"})
        if tag == "li":
            self._close_open("li", {"ul", "ol", "menu"})
        elif tag in ("dt", "dd"):
            self._close_open("dt", {"dl"})
            self._close_open("dd", {"dl"})
        elif tag in ("tr", "td", "th"):
            for name in (("td", "th") if tag != "tr" else ("td", "th", "tr")):
                self._close_open(name, {"table"} if tag == "tr" else {"tr", "table"})
        elif tag == "option":
            self._close_open("option", {"select", "optgroup", "datalist"})
        node = Node(tag, {k.lower(): v for k, v in attrs}, self.at)
        self.at.kids.append(node)
        if tag not in VOID and (node.depth < DEEPEST or tag in ("script", "style")):  # their code is never page text
            self.at = node

    def handle_startendtag(self, tag, attrs):
        inside_svg = any(n.tag == "svg" for n in [self.at, *self.at.up()])
        if tag in VOID or inside_svg or tag in ("path", "circle", "rect", "use"):
            self.at.kids.append(Node(tag, {k.lower(): v for k, v in attrs}, self.at))
        else:  # <div/> is only an open tag in HTML
            self.handle_starttag(tag, attrs)

    def _close_open(self, tag, stop):
        node = self.at
        while node is not None and node.tag != "root":
            if node.tag == tag:
                self.at = node.parent
                return
            if node.tag in stop:
                return
            node = node.parent

    def handle_endtag(self, tag):
        node = self.at
        while node is not None and node.tag != "root":
            if node.tag == tag:
                self.at = node.parent
                return
            node = node.parent

    def handle_data(self, data):
        self.at.kids.append(data)


def parse(html):
    builder = _Builder()
    builder.feed(html)
    builder.close()
    return builder.root


def _is_footer(node):
    if node.tag == "footer":
        return not any(n.tag in ("article", "main", "blockquote", "section") for n in node.up())
    return node.get("role") == "contentinfo" or bool(re.search(r"\b(site-footer|colophon|location-footer)\b", node.names()))


def _is_header(node):
    if node.tag == "header":
        return not any(n.tag in ("article", "main", "section") for n in node.up())
    return node.get("role") == "banner" or bool(re.search(r"\b(site-header|masthead|location-header)\b", node.names()))


def region(node):
    """Where a node sits: breadcrumb, footer, header, nav, aside or main (the page's own content)."""
    found = "main"
    for n in [node, *node.up()]:
        if "breadcrumb" in n.names():
            return "breadcrumb"
        if _is_footer(n):
            found = "footer"
        elif _is_header(n):
            found = "header"
        elif found == "main" and (n.tag == "nav" or n.get("role") == "navigation"):
            found = "nav"
        elif found == "main" and n.tag == "aside":
            found = "aside"
    return found


def _join(base, href):
    try:
        url = urljoin(base, href.strip())
        urlsplit(url)
        return url
    except ValueError:
        return ""


class Page:
    """One page: its parts as plain lists, so a check reads like the rule it tests."""

    def __init__(self, url, html, record=None, home="/"):
        self.url, self.home = url, home
        self.path = path_of(url)
        self.record = record or {}
        self.html = html
        self.root = parse(html)
        self._regions = {}
        base = next((n.get("href") for n in self.root.find("base") if n.get("href")), "")
        self.base = _join(url, base) or url
        self._read_head()
        self._read_blocks()
        self._read_body()
        self._read_schema()

    # -- head ---------------------------------------------------------------------------------------------------
    def _read_head(self):
        titles = [n for n in self.root.find("title") if not any(u.tag == "svg" for u in n.up())]
        self.title = titles[0].text() if titles else ""
        self.title_tags = len(titles)
        self.metas = {}
        for m in self.root.find("meta"):
            name = (m.get("name") or m.get("property") or m.get("http-equiv")).lower()
            if name:
                self.metas.setdefault(name, squash(m.get("content")))
        self.description = self.metas.get("description", "")
        self.canonicals = [self.join(n.get("href")) if n.get("href").strip() else "" for n in self.root.find("link")
                           if n.get("rel").lower() == "canonical"]
        self.canonical = self.canonicals[0] if self.canonicals else ""
        self.languages = [(n.get("hreflang").strip().lower(), self.join(n.get("href"))) for n in self.root.find("link")
                          if n.get("rel").lower() == "alternate" and n.get("hreflang")]
        self.oembed = next((self.join(n.get("href")) for n in self.root.find("link")
                            if n.get("type").lower() == "application/json+oembed"), "")
        html = self.root.find("html")
        self.lang = html[0].get("lang") if html else ""
        rules = [m.get("content") for m in self.root.find("meta") if m.get("name").lower() in ("robots", "googlebot")]
        named = r"\b[\w-]*bot[\w-]*\s*:[^,\n]*(,[ \t]*(noindex|nofollow|none|noarchive|nosnippet))*"  # one bot's rules, to the end of its line
        header = re.sub(r"\bgooglebot\s*:", ",", self.record.get("x_robots", "") or "", flags=re.I)
        bing = [m[0] for m in re.finditer(named, header, re.I) if m[0].lower().startswith("bingbot")]
        bing += [m.get("content") for m in self.root.find("meta") if m.get("name").lower() == "bingbot"]
        self.bing_noindex = bool(re.search(r"\b(noindex|none)\b", " ".join(bing), re.I))
        header = re.sub(named, "", header, flags=re.I).replace("\n", ",")
        self.robots = {r.strip().lower() for r in ",".join([*rules, header]).split(",") if r.strip()}
        self.noindex = bool(self.robots & {"noindex", "none"})

    def where(self, node):
        if id(node) not in self._regions:
            self._regions[id(node)] = region(node)
        return self._regions[id(node)]

    # -- text ---------------------------------------------------------------------------------------------------
    def _read_blocks(self):
        """self.blocks: (text, nearest block node), in page order, each piece of text once."""
        self.blocks = []
        body = (self.root.find("body") or [self.root])[0]
        self.body = body

        def visit(node, owner, run):
            for kid in node.kids:
                if isinstance(kid, str):
                    run.append(kid)
                elif kid.tag in SKIP or kid.tag in ("head", "title"):
                    continue
                elif kid.tag == "br":
                    run.append(" ")
                elif kid.tag in BLOCK:
                    self._flush(run, owner)
                    inner = []
                    visit(kid, kid, inner)
                    self._flush(inner, kid)
                else:
                    visit(kid, owner, run)

        run = []
        visit(body, body, run)
        self._flush(run, body)
        self.all_text = "\n".join(t for t, _ in self.blocks)
        self.main_blocks = [(t, n) for t, n in self.blocks if self.where(n) == "main"]
        self.main_text = "\n".join(t for t, _ in self.main_blocks)

    def _flush(self, run, owner):
        text = squash("".join(run))
        run.clear()
        if text:
            self.blocks.append((text, owner))

    # -- body ---------------------------------------------------------------------------------------------------
    def _read_body(self):
        self.headings, self.links, self.images, self.forms = [], [], [], []
        for n in self.body.walk():
            if any(u.tag in ("template", "noscript") for u in n.up()):
                continue
            if n.tag in HEADINGS:
                self.headings.append({
                    "level": int(n.tag[1]), "text": n.text() or " ".join(i.get("alt") for i in n.find("img")).strip(),
                    "where": self.where(n), "node": n,
                    "form_label": any(u.tag in ("label", "legend") for u in n.up())
                    or any(k.tag in ("label", "legend") for k in n.walk())})
            elif n.tag == "a" and n.attrs.get("href") is not None:
                href = n.get("href").strip()
                images = " ".join(i.get("alt") for i in n.find("img")).strip()
                self.links.append({
                    "raw": href, "url": self.join(href), "text": n.text(), "name": n.text() or n.label() or images,
                    "where": self.where(n), "node": n, "in_text": self._in_text(n)})
            elif n.tag == "img":
                link = next((u for u in n.up() if u.tag == "a"), None)
                self.images.append({
                    "src": self.join(n.get("src") or n.get("data-src")), "alt": n.attrs.get("alt", None)
                    if "alt" not in n.attrs else (n.attrs["alt"] or ""), "where": self.where(n), "node": n,
                    "link_has_text": bool(link is not None and link.text()),
                    "decorative": n.get("role") in ("presentation", "none") or any(
                        u.get("aria-hidden") == "true" for u in [n, *n.up()])})
            elif n.tag == "form":
                self.forms.append(n)
        self.h1 = [h for h in self.headings if h["level"] == 1]

    def words_before(self, node):
        """How many words of the page's own content stand before a node: is it near the top?"""
        order = {id(n): i for i, n in enumerate(self.body.walk())}
        return sum(len(t.split()) for t, n in self.main_blocks if order.get(id(n), 0) < order[id(node)])

    def join(self, href):
        """The full address of a link on this page, <base href> included. An empty text: it is not an address."""
        return _join(self.base, href)

    @staticmethod
    def _in_text(a):
        """A link inside a sentence, not a button or a card."""
        holder = next((u for u in a.up() if u.tag in ("p", "li", "td", "dd", "blockquote")), None)
        if holder is None:
            return False
        around = plain(holder.text().replace(a.text(), " ", 1))
        return len(around.split()) >= 4

    # -- structured data ----------------------------------------------------------------------------------------
    def _read_schema(self):
        self.schema_errors, self.schema = [], []
        for s in self.root.find("script"):
            if "ld+json" not in s.get("type").lower():
                continue
            raw = "".join(k for k in s.kids if isinstance(k, str)).strip()
            raw = re.sub(r"^\s*(<!--|//<!\[CDATA\[)|(-->|//\]\]>)\s*$", "", raw)
            try:
                self.schema.append(json.loads(raw, strict=False))
            except (ValueError, RecursionError) as err:
                self.schema_errors.append(str(err))
        self.things = []

        def visit(value, key):
            if isinstance(value, list):
                for v in value:
                    visit(v, key)
            elif isinstance(value, dict):
                if "@type" in value:
                    self.things.append((types_of(value), value, key))
                for k, v in value.items():
                    visit(v, k)

        for block in self.schema:
            visit(block, "")
        self.by_id = {}
        for _, thing, _ in self.things:
            name = thing.get("@id")
            if isinstance(name, str) and len(thing) > len(self.by_id.get(name, {})):
                self.by_id[name] = thing

    def whole(self, thing):
        """{"@id": "#anna"} is only a pointer: the block it points to."""
        name = thing.get("@id")
        return self.by_id.get(name, thing) if isinstance(name, str) else thing

    def of_type(self, *names):
        return [t for kinds, t, _ in self.things if kinds & set(names)]

    @property
    def articles(self):
        return self.of_type(*ARTICLE_TYPES - {"MedicalWebPage"})

    @property
    def is_article(self):
        return bool(self.articles) or self.metas.get("og:type") == "article" and bool(
            self.metas.get("article:published_time"))

    @property
    def questions(self):
        return [t for t in self.of_type("Question") if squash(str(t.get("name", "")))]

    @property
    def is_home(self):
        return self.path == self.home


def types_of(thing):
    kinds = thing.get("@type", [])
    kinds = kinds if isinstance(kinds, list) else [kinds]
    return {str(k).rsplit("/", 1)[-1] for k in kinds}


def strings_in(value, key=""):
    """Every text in a JSON-LD block, with the property it sits in."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from strings_in(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from strings_in(v, key)
    elif isinstance(value, str):
        yield key, squash(re.sub(r"<[^>]+>", " ", value))


def file_name(src):
    """hero-1024x683.webp, hero-scaled.webp and hero.webp are one picture."""
    name = unquote(urlsplit(src).path.rsplit("/", 1)[-1]).lower()
    return re.sub(r"(-\d+x\d+|-scaled|-e\d{10,})+(?=\.\w+$)", "", name)
