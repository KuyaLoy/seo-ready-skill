"""The read-only crawl behind seo_check.py. It saves every page once; the checks then read the saved copy.

GET and HEAD only, one retry. A live site: one request at a time with a pause between them. A local or staging site:
several at a time, and it falls back to the slow way at the first 5xx or 429. A page that could not be read is saved as
"not read", with the reason, and is never counted as a pass.
"""
import base64
import datetime
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from pageread import LOCAL, Page, clean_url, folder_of, is_test_host, plain

AGENT = "Mozilla/5.0 (compatible; seo-ready-check)"
SKIP_PATH = re.compile(r"/(wp-admin|wp-login\.php|wp-json|cdn-cgi|xmlrpc\.php)|/feed/?$|/embed/?$", re.I)
FILE_PATH = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|jpe?g|png|gif|webp|avif|svg|mp4|webm|mp3|ics|vcf|csv|txt|xml)$", re.I)
BOT_WALL = re.compile(r"one moment, please|just a moment\.\.\.|checking your browser|attention required! \| cloudflare|"
                      r"sucuri website firewall|verify you are human", re.I)
# A link that does something when it is opened: never requested, only named in the report.
ACTION = re.compile(r"/([\w-]*(log-?out|sign-?out)[\w-]*|admin|administrator|delete|remove|destroy|unsubscribe|cancel)(/|\.\w+$|$)", re.I)
ACTION_QUERY = re.compile(r"(^|&)([\w-]*(nonce|token|add-to|remove|delete|logout|unsubscribe|action|cancel|undo|empty)[\w-]*|do|hash|key)=", re.I)
# example.com.au is a name of its own, staging.example.com is part of one
SECOND_LEVEL = {"com", "net", "org", "edu", "gov", "co", "ac", "asn", "id", "ltd", "plc", "gen", "or", "ne"}
MAX_BYTES = 8 * 1024 * 1024
MOST_QUERIES = 100


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _auth():
    """Staging behind a browser password: SEO_CHECK_AUTH="user:password" in the shell, never on the command line."""
    value = os.environ.get("SEO_CHECK_AUTH", "")
    return "Basic " + base64.b64encode(value.encode()).decode() if value else ""


def fetch(url, method="GET", agent=AGENT, timeout=30, auth=""):
    """One request, no redirect followed. Returns status 0 and the reason when nothing came back."""
    headers = {"User-Agent": agent, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
               "Accept-Encoding": "gzip"}
    if auth:
        headers["Authorization"] = auth
    out = {"status": 0, "location": "", "type": "", "x_robots": "", "link": "", "body": b"", "error": ""}
    try:
        request = urllib.request.Request(url, method=method, headers=headers)
        try:
            answer = _OPENER.open(request, timeout=timeout)
        except urllib.error.HTTPError as err:
            answer = err
        with answer:
            out["status"] = answer.status if hasattr(answer, "status") else answer.code
            goal = answer.headers.get("Location") or ""
            try:  # a header arrives as Latin-1; most servers send UTF-8
                goal = goal.encode("latin-1").decode("utf-8")
            except ValueError:
                pass
            out["location"] = clean_url(urljoin(url, goal)) if goal else ""
            out["type"] = answer.headers.get("Content-Type", "")
            out["x_robots"] = "\n".join(answer.headers.get_all("X-Robots-Tag") or [])
            out["link"] = ", ".join(answer.headers.get_all("Link") or [])
            if method == "GET":
                body = answer.read(MAX_BYTES)
                if answer.headers.get("Content-Encoding", "").lower() == "gzip" or body[:2] == b"\x1f\x8b":
                    body = gzip.decompress(body)
                out["body"] = body
    except Exception as err:  # noqa: BLE001  a crawl must go on: the reason is saved with the page
        out["error"] = f"{type(err).__name__}: {err}"[:200]
    return out


def decode(body, kind):
    found = re.search(r"charset=([\w-]+)", kind or "") or re.search(rb'charset=["\']?([\w-]+)', body[:2000])
    name = found.group(1) if found else "utf-8"
    name = name.decode() if isinstance(name, bytes) else name
    try:
        return body.decode(name, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


def is_action(url):
    parts = urlsplit(url)
    return bool(ACTION.search(parts.path) or ACTION_QUERY.search(parts.query))


class Crawl:
    def __init__(self, start, out, delay=3.0, limit=500, extra=(), agent=AGENT, outbound=True, retry_wait=20.0, log=None,
                 workers=1, slow_delay=3.0, staging=False, only=()):
        self.start = asked = clean_url(start if "://" in start else "https://" + start)
        if "@" in urlsplit(self.start).netloc:
            raise ValueError("the address holds a user name or password: take it out, and give it as SEO_CHECK_AUTH=\"user:password\"")
        self.out, self.delay, self.limit = out, delay, limit
        self.extra, self.agent, self.outbound, self.retry_wait = list(extra), agent, outbound, retry_wait
        self.log = log or (lambda line: print(line, flush=True))
        self.workers, self.slow_delay, self.ready = max(1, workers), slow_delay, {}
        self.last = 0.0
        self.auth = _auth()
        os.makedirs(os.path.join(out, "html"), exist_ok=True)
        saved = os.path.join(out, "site.json")
        self.site = {"start": "", "asked": asked, "staging": staging, "only": list(only), "date": "", "pages": {}, "links": {}, "outbound": {}, "hosts": [], "notes": [],
                     "server_errors": [], "robots": {}, "sitemaps": [], "in_sitemap": [], "wordpress": None, "feed": None,
                     "missing_page": None}
        if os.path.isfile(saved):  # an interrupted crawl goes on where it stopped
            with open(saved, encoding="utf-8") as f:
                old = json.load(f)
            if asked in (old.get("asked"), old.get("start")) and not old.get("finished"):
                self.site = old
                self.site["staging"] = staging  # as asked now, not as asked before the stop
                self.site["notes"] = []
                self.start = old["start"]
                self.log(f"going on with the crawl in {out}: {len(old['pages'])} pages saved")
        self.host, self.folder = urlsplit(self.start).netloc, folder_of(self.start)
        if not self.site["start"]:
            self.find_start()
        self.test_site = self.site.get("staging") or is_test_host(self.host)

    def find_start(self):
        """example.com that leads to https://www.example.com/: that is the site to read."""
        url = self.start
        for _ in range(5):
            answer = self.get(url)
            if answer["status"] not in (301, 302, 303, 307, 308) or not answer["location"]:
                break
            url = clean_url(answer["location"])
        else:
            answer = {"status": 0}
        there, here = urlsplit(url), urlsplit(self.start)
        if answer["status"] and there[:2] != here[:2]:
            if there.netloc.removeprefix("www.") != here.netloc.removeprefix("www."):
                raise ValueError(f"{self.start} leads to {url}: run it on that address")
            self.start = urlunsplit((there.scheme, there.netloc, here.path, here.query, ""))
            self.host = there.netloc
        if url == self.start:
            self.ready[("GET", url)] = answer
        self.site["start"] = self.start

    # -- requests to the site, one at a time --------------------------------------------------------------------
    def get(self, url, method="GET"):
        if (method, url) in self.ready:
            return self.ready.pop((method, url))
        for attempt in (1, 2):
            wait = self.last + self.delay - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            ours = urlsplit(url).netloc.removeprefix("www.") == self.host.removeprefix("www.")
            answer = fetch(url, method, self.agent, auth=self.auth if ours else "")
            self.last = time.monotonic()
            walled = method == "GET" and bool(BOT_WALL.search(decode(answer["body"][:3000], answer["type"])))
            if walled:
                answer["error"] = "bot protection page"
            if answer["status"] >= 500 or answer["status"] in (0, 429) or walled:
                if self.workers > 1:
                    self.workers, self.delay = 1, max(self.delay, self.slow_delay)
                    self.log(f"slowed down: {answer['status']} {answer['error']} at {url}")
                if answer["status"] >= 500:
                    self.site["server_errors"].append({"url": url, "status": answer["status"], "try": attempt})
                if attempt == 1:
                    time.sleep(self.retry_wait)
                    continue
            return answer
        return answer

    def fetch_ahead(self, urls, method="GET"):
        """A local or staging site: the next few addresses at the same time. The main loop then takes them from self.ready."""
        urls = [u for u in dict.fromkeys(urls) if (method, u) not in self.ready][: self.workers * 2]
        if self.workers > 1 and len(urls) > 1:
            with ThreadPoolExecutor(self.workers) as pool:
                self.ready.update(zip([(method, u) for u in urls], pool.map(lambda u: self.get(u, method), urls)))

    def same_site(self, url):
        """On our host, and in our folder when the site lives in one (https://example.com/shop/)."""
        parts = urlsplit(url)
        return parts.netloc == self.host and (parts.path.startswith(self.folder) or parts.path + "/" == self.folder)

    def at(self, path):
        return urljoin(self.start, self.folder + path)

    def save(self, finished=False):
        self.site["date"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        self.site["finished"] = finished
        tmp = os.path.join(self.out, "site.json.tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(self.site, f, indent=1, ensure_ascii=False)
        os.replace(tmp, os.path.join(self.out, "site.json"))

    # -- page lists ---------------------------------------------------------------------------------------------
    def read_robots(self):
        answer = self.get(urljoin(self.start, "/robots.txt"))
        text = decode(answer["body"], answer["type"]) if answer["status"] == 200 else ""
        self.site["robots"] = {"status": answer["status"], "text": text}
        named = [self.ours(u) for u in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)]
        return [u for u in named if self.folder == "/" or urlsplit(u).path.startswith(self.folder)]

    def ours(self, url):
        """A test site often names the live domain's sitemap: read its own copy, not the live one."""
        return urlunsplit(urlsplit(self.start)[:2] + urlsplit(url)[2:]) if self.test_site else url

    def read_sitemaps(self, named):
        queue = list(dict.fromkeys(named)) or [self.at(p) for p in
                                               ("sitemap_index.xml", "sitemap.xml", "wp-sitemap.xml")]
        seen, found = set(), []
        self.site["sitemap_odd"] = []
        while queue and len(seen) < 60:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            answer = self.get(url)
            hops = 0
            while answer["status"] in (301, 302, 307, 308) and answer["location"] and hops < 3:
                url, hops = answer["location"], hops + 1
                if url in seen:
                    break
                seen.add(url)
                answer = self.get(url)
            if answer["status"] != 200 or b"<" not in answer["body"][:200]:
                self.site["sitemaps"].append({"url": url, "status": answer["status"], "error": answer["error"], "count": 0})
                continue
            text = decode(answer["body"], "charset=utf-8")
            places = [re.sub(r"&amp;", "&", p.strip()) for p in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?([^<\]]+)", text)]
            if "<sitemapindex" in text:
                queue += [self.ours(p) for p in places]
            else:
                self.site["sitemap_odd"] += [f"{p} is on another host" for p in places if urlsplit(p).netloc.lower() != self.host]
                now = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
                for day in re.findall(r"<lastmod>\s*([^<]*)", text):
                    if not re.match(r"\d{4}-\d\d(-\d\d)?(T\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d))?\s*$", day) or day[:10] > now:
                        self.site["sitemap_odd"].append(f"lastmod \"{day.strip()}\" in {url} is in the future or not a valid date")
                found += [clean_url(p) for p in places if not FILE_PATH.search(urlsplit(p).path)]
            self.site["sitemaps"].append({"url": url, "status": 200, "error": "", "count": len(places)})
            if not named and found and not queue:
                break
        self.site["in_sitemap"] = list(dict.fromkeys(found))

    def read_wordpress(self):
        """WordPress's own list of published pages: the only way to see a page nothing links to."""
        answer = self.get(self.at("wp-json/wp/v2/types"))
        try:
            types = json.loads(answer["body"])
            assert isinstance(types, dict)
        except (ValueError, AssertionError):
            self.site["wordpress"] = {"read": False, "why": f"status {answer['status']} {answer['error']}".strip(), "urls": []}
            return
        skip = {"attachment", "nav_menu_item", "wp_block", "wp_template", "wp_template_part", "wp_global_styles",
                "wp_navigation", "wp_font_family", "wp_font_face", "elementor_library", "e-landing-page"}
        urls, unread = [], []
        for name, kind in types.items():
            if name in skip or not isinstance(kind, dict) or not kind.get("rest_base"):
                continue
            for number in range(1, 21):
                answer = self.get(self.at(f"wp-json/wp/v2/{kind['rest_base']}?per_page=100&page={number}&_fields=link,status,modified_gmt"))
                try:
                    items = json.loads(answer["body"])
                except ValueError:
                    items = None
                if not isinstance(items, list):
                    if number == 1:
                        unread.append(f"{name}: status {answer['status']}")
                    break
                urls += [clean_url(i["link"]) for i in items if isinstance(i, dict) and i.get("link")]
                if len(items) < 100:
                    break
        self.site["wordpress"] = {"read": True, "why": "; ".join(unread), "urls": list(dict.fromkeys(urls))}

    # -- pages --------------------------------------------------------------------------------------------------
    def read_page(self, url, found_by):
        answer = self.get(url)
        record = {"status": answer["status"], "location": answer["location"], "type": answer["type"].split(";")[0],
                  "x_robots": answer["x_robots"], "link": answer["link"], "bytes": len(answer["body"]), "error": answer["error"],
                  "found_by": found_by, "file": ""}
        page = None
        no_type = not answer["type"] and re.match(rb"(\xef\xbb\xbf)?\s*<(!doctype html|html)", answer["body"][:200], re.I)
        if answer["status"] == 200 and not answer["error"] and ("html" in answer["type"] or no_type):
            record["file"] = f"html/{hashlib.sha256(url.encode()).hexdigest()[:16]}.html"
            text = decode(answer["body"], answer["type"])
            with open(os.path.join(self.out, record["file"]), "w", encoding="utf-8", newline="") as f:
                f.write(text)
            page = self.parsed(url, text, record)
        self.site["pages"][url] = record
        return page

    @staticmethod
    def parsed(url, text, record):
        """One page that cannot be parsed is named as not read; the run goes on."""
        try:
            return Page(url, text, record)
        except Exception as err:  # noqa: BLE001
            record.update(file="", error=f"the HTML could not be parsed: {type(err).__name__}")
            return None

    def read_query(self, url):
        """/page.php?id=3 is a page of its own, /shop/?colour=red the shop again. Only reading it tells which."""
        page = self.read_page(url, "link")
        record = self.site["pages"][url]
        if page is None and record["status"] == 200 and not record["error"]:  # a file behind a query address
            return None
        base = self.site["pages"].get(url.split("?")[0]) or {}
        if page is None or not base.get("file"):
            return page
        with open(os.path.join(self.out, base["file"]), encoding="utf-8", newline="") as f:
            first = self.parsed(url.split("?")[0], f.read(), {})
        named = [plain(h["text"]) for h in page.h1]
        same = first is not None and (page.title, named) == (first.title, [plain(h["text"]) for h in first.h1])
        if same or page.canonical and clean_url(page.canonical) != url:
            os.remove(os.path.join(self.out, record["file"]))
            del self.site["pages"][url]
            self.site["links"][url] = {"status": 200, "location": "", "error": "", "same_as": url.split("?")[0]}
            return None
        return page

    def run(self):
        began = time.monotonic()
        site = self.site
        only = [clean_url(urljoin(self.start, u)) for u in site.get("only") or []]
        if only and not site["robots"]:
            self.read_robots()
        elif not site["robots"]:
            self.read_sitemaps(self.read_robots())
            self.read_wordpress()
            self.save()
        if not only and not site.get("missing_page"):
            answer = self.get(self.at("seo-ready-no-such-page-4f1c9/"))
            site["missing_page"] = {k: answer[k] for k in ("status", "location", "error")}
        queue = [(self.start, "start")] + [(u, "sitemap") for u in site["in_sitemap"]]
        queue += [(u, "wordpress") for u in (site["wordpress"] or {}).get("urls", [])]
        queue += [(clean_url(urljoin(self.start, u)), "list") for u in self.extra]
        if only:
            queue = [(u, "list") for u in only]
        outside, files, queries, done, articles = {}, {}, [], set(), []
        actions = set(site.get("actions") or [])
        while queue or queries:
            if not queue:
                queue.append((queries.pop(0), "query"))
            url, found_by = queue.pop(0)
            if url in done or not self.same_site(url) or SKIP_PATH.search(urlsplit(url).path):
                continue
            done.add(url)
            saved = site["pages"].get(url)
            if saved:
                page = None
                if saved["file"]:
                    with open(os.path.join(self.out, saved["file"]), encoding="utf-8", newline="") as f:
                        page = self.parsed(url, f.read(), saved)
            elif url in site["links"]:
                continue
            else:
                if len(site["pages"]) >= self.limit:
                    site["notes"].append(f"stopped at --max {self.limit}: more pages were found but not read")
                    break
                if self.workers > 1 and ("GET", url) not in self.ready:
                    room = self.limit - len(site["pages"])
                    ahead = [u for u, _ in queue[:200] if u not in done and u not in site["pages"] and self.same_site(u)
                             and not SKIP_PATH.search(urlsplit(u).path)]
                    self.fetch_ahead([url, *ahead][:room])
                page = self.read_query(url) if found_by == "query" else self.read_page(url, found_by)
                record = site["pages"].get(url) or site["links"][url]
                self.log(f"{len(site['pages']):4d} {record['status']} {urlsplit(url).path} {record['error']}".rstrip())
                self.save()
            location = site["pages"].get(url, {}).get("location")
            if location and self.same_site(location) and not only and not is_action(location):
                queue.append((clean_url(location), "redirect"))
            if page and page.is_article and "/wp-content/" in page.html:
                articles.append((url, page.oembed))
            for link in page.links if page else []:
                target = link["url"]
                if not target.lower().startswith(("http://", "https://")):
                    continue
                target = clean_url(target)
                parts = urlsplit(target)
                if parts.netloc.removeprefix("www.") == self.host.removeprefix("www."):
                    if SKIP_PATH.search(parts.path) or target in site["pages"]:
                        continue
                    if is_action(target):
                        actions.add(target)
                    elif only or parts.scheme != urlsplit(self.start).scheme or not self.same_site(target) or FILE_PATH.search(parts.path):
                        files.setdefault(target, url)  # looked up, not read: a file, or the http:// or www spelling of our own site
                    elif not parts.query:
                        queue.append((target, "link"))
                    elif target not in done and target not in queries:
                        asked = sum(1 for u in done if "?" in u) + len(queries)
                        if asked < MOST_QUERIES:
                            queries.append(target)
                        elif not any("with a ?" in n for n in site["notes"]):
                            site["notes"].append(f"more than {MOST_QUERIES} addresses with a ? are linked: the rest were not read")
                elif link["where"] == "main":
                    outside.setdefault(target, url)
        site["actions"] = sorted(actions)
        wanted = [u for u in files if u not in site["links"] and u not in site["pages"]]
        for at, url in enumerate(wanted):
            if url not in site["links"]:
                if self.workers > 1 and ("HEAD", url) not in self.ready:
                    self.fetch_ahead(wanted[at:], "HEAD")
                answer = self.get(url, "HEAD")
                if answer["status"] in (405, 501):  # a server that does not answer HEAD
                    answer = self.get(url)
                site["links"][url] = {"status": answer["status"], "location": answer["location"], "error": answer["error"]}
        self.save()
        if articles:
            self.read_authors(articles)
        if not site["hosts"] and not only:
            self.read_hosts()
        if self.outbound:
            self.read_outbound([u for u in outside if u not in site["outbound"]])
        else:
            site["notes"].append("outbound links were not opened (--no-outbound)")
        read = sum(1 for r in site["pages"].values() if r["file"])
        site["seconds"] = round(time.monotonic() - began, 1)
        self.save(finished=True)
        self.log(f"saved {read} pages of {len(site['pages'])} addresses in {site['seconds']:.0f} s: {self.out}")
        return site

    def read_authors(self, articles):
        """WordPress names an author in the feed and the embed data too, where nobody looks."""
        site = self.site
        if site["feed"] is None:
            url = self.at("feed/")
            answer = self.get(url)
            if answer["status"] in (301, 302, 308) and answer["location"]:
                answer = self.get(answer["location"])
            authors = re.findall(r"<dc:creator>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</dc:creator>",
                                 decode(answer["body"], "charset=utf-8"), re.S)
            site["feed"] = {"status": answer["status"], "authors": sorted({a.strip() for a in authors})}
        for url, embed in articles:
            record = site["pages"][url]
            if "oembed_author" in record:
                continue
            reply = self.get(embed or self.at("wp-json/oembed/1.0/embed?url=" + quote(url, safe="")))
            if reply["status"] in (401, 403, 404):
                break  # closed for one article is closed for all
            try:
                record["oembed_author"] = str(json.loads(reply["body"]).get("author_name") or "")
            except (ValueError, AttributeError):
                pass

    def read_hosts(self):
        """http and https, with and without www, on a page that exists: each one twice, because one test can mislead."""
        bare = self.host.removeprefix("www.")
        if LOCAL.match(bare) or re.match(r"^[\d.]+$", bare) or ":" in bare:
            return
        labels = bare.split(".")
        whole = len(labels) == 2 or len(labels) == 3 and labels[1] in SECOND_LEVEL and len(labels[2]) == 2
        names = [bare, "www." + bare] if self.host.startswith("www.") or whole else [self.host]
        for scheme in ("http", "https"):
            for name in names:
                first = urlunsplit((scheme, name, "/", "", ""))
                tries = []
                for _ in range(2):
                    url, chain = first, []
                    for _hop in range(5):
                        answer = self.get(url)
                        chain.append({"url": url, "status": answer["status"], "error": answer["error"]})
                        if answer["status"] not in (301, 302, 303, 307, 308) or not answer["location"]:
                            break
                        url = clean_url(answer["location"])
                    tries.append(chain)
                self.site["hosts"].append({"url": first, "tries": tries})

    def read_outbound(self, urls):
        """Other people's sites: each site gets one request at a time, several sites run side by side."""
        groups = {}
        for url in urls:
            groups.setdefault(urlsplit(url).netloc, []).append(url)

        def one_site(batch):
            results = {}
            for url in batch:
                answer = fetch(url, "GET", self.agent, timeout=20)
                results[url] = {"status": answer["status"], "location": answer["location"], "error": answer["error"]}
                time.sleep(1)
            return results

        with ThreadPoolExecutor(8) as pool:
            for results in pool.map(one_site, groups.values()):
                self.site["outbound"].update(results)


if __name__ == "__main__":
    sys.exit("Run seo_check.py run <address> --out <folder>")
