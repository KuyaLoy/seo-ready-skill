"""The crawl against a small local server: hidden pages, redirects, a server error, bot protection, resume, no writes."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "skills", "seo-ready", "scripts")
sys.path[:0] = [HERE, SCRIPTS]
sys.dont_write_bytecode = True

import seo_check  # noqa: E402
from crawl import Crawl  # noqa: E402
from site_checks import WHOLE_SITE  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    seen, broken_once = [], set()

    def do_HEAD(self):
        self.answer()

    def do_GET(self):
        self.answer()

    def answer(self):
        cls = type(self)
        cls.seen.append((self.command, self.path))
        base = f"http://{self.headers['Host']}"
        page = "<html><head><title>{0}</title></head><body><main><h1>{0}</h1>{1}</main></body></html>"
        routes = {
            "/robots.txt": (200, "text/plain", f"Sitemap: {base}/sitemap.xml"),
            "/sitemap.xml": (200, "text/xml", f"<sitemapindex><sitemap><loc>{base}/pages.xml</loc></sitemap></sitemapindex>"),
            "/pages.xml": (200, "text/xml", f"<urlset><url><loc>{base}/</loc></url><url><loc>{base}/a/</loc></url></urlset>"),
            "/wp-json/wp/v2/types": (200, "application/json", json.dumps({"page": {"rest_base": "pages"}})),
            "/wp-json/wp/v2/pages": (200, "application/json", json.dumps([{"link": f"{base}/hidden/"}])),
            "/": (200, "text/html", page.format("Home", '<a href="/a">A</a><a href="/b/#x">B</a><a href="/file.pdf">PDF</a>'
                                                '<a href="/wp-admin/">in</a><a href="/walled/">W</a><a href="/down/">D</a><a href="/shop/?colour=red">S</a>')),
            "/a": (301, "", base + "/a/"), "/a/": (200, "text/html", page.format("A", "TBC")),
            "/b/": (200, "text/html", page.format("B", "")), "/hidden/": (200, "text/html", page.format("Hidden", "")),
            "/file.pdf": (200, "application/pdf", "x"), "/walled/": (200, "text/html", page.format("One moment, please...", "")),
            "/down/": (508, "text/html", "limit"),
        }
        path = self.path.split("?")[0]
        code, kind, text = routes.get(path, (404, "text/html", "no"))
        if path == "/b/" and path not in cls.broken_once:
            cls.broken_once.add(path)
            code, text = 508, "limit"
        self.send_response(code)
        if code == 301:
            self.send_header("Location", text)
        self.send_header("Content-Type", kind)
        self.end_headers()
        if self.command == "GET" and code != 301:
            self.wfile.write(text.encode())

    def log_message(self, *args):
        pass


def quiet(*args):
    """(exit code, what it printed)"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = seo_check.main(list(args))
    return code, out.getvalue()


class Router(BaseHTTPRequestHandler):
    """{address: (status, headers, text)}: a small site for one test."""
    routes, seen = {}, []

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        cls = type(self)
        cls.seen.append((self.command, self.path))
        code, headers, text = cls.routes.get(self.path, (404, {"Content-Type": "text/html"}, "no"))
        self.send_response(code)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(text.encode())

    def log_message(self, *args):
        pass


def html(title, inside="", head=""):
    return 200, {"Content-Type": "text/html; charset=utf-8"}, (
        f"<!doctype html><html lang='en'><head>{head}<title>{title}</title></head><body><main><h1>{title}</h1>{inside}</main></body></html>")


class SmallSites(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Router)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.folder = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.folder.name, "run")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()

    def run_site(self, routes, *more, start="/", login=""):
        """(exit code, printed, {check: result}, pages that were read)"""
        Router.routes, Router.seen = routes, []
        code, said = quiet("run", f"http://{login}{self.host}{start}", "--out", self.out, "--no-outbound", "--retry-wait", "0", "--delay", "0", *more)
        if not os.path.exists(os.path.join(self.out, "report.json")):
            return code, said, {}, []
        with open(os.path.join(self.out, "report.json"), encoding="utf-8") as f:
            found = {r["check"]: r for r in json.load(f)["results"]}
        with open(os.path.join(self.out, "site.json"), encoding="utf-8") as f:
            read = [u.split(self.host)[1] for u, r in json.load(f)["pages"].items() if r["file"]]
        return code, said, found, sorted(read)

    SITE = {"/": html("Home", '<a href="/a/">A</a><a href="/b/">B</a><a href="/gone/">Gone</a>'),
            "/a/": html("Same", '<p>Price TBC</p><a href="/b/">B</a><a href="/gone/">Gone</a>'), "/b/": html("Same")}

    def test_only_reads_those_pages_and_claims_nothing_about_the_rest(self):
        code, said, found, read = self.run_site(self.SITE, "--only", "a/")
        self.assertEqual((1, ["/a/"]), (code, read))
        self.assertEqual({"/", "/a/", "/robots.txt"}, {p for m, p in Router.seen if m == "GET"}, "the home page only to find the host")
        self.assertEqual({"/b/", "/gone/"}, {p for m, p in Router.seen if m == "HEAD"})
        self.assertEqual("Fail", found["draft-text"]["status"])
        self.assertIn("404", " ".join(f["text"] for f in found["links-internal"]["found"]))
        for name, whole in WHOLE_SITE.items():
            if whole:
                self.assertNotEqual("Pass", found[name]["status"], name)
            if whole == "all":
                self.assertEqual("Not tested", found[name]["status"], name)
        self.assertLessEqual(len(said.splitlines()), 40)

    def test_recheck_stays_on_the_pages_of_only(self):
        self.run_site(self.SITE, "--only", "/a/")
        Router.routes, Router.seen = dict(self.SITE, **{"/a/": html("Same", "<p>Price $10</p>")}), []
        quiet("recheck", self.out)
        self.assertIn(("GET", "/a/"), Router.seen)
        self.assertNotIn(("GET", "/b/"), Router.seen)
        with open(os.path.join(self.out, "report.json"), encoding="utf-8") as f:
            found = {r["check"]: r["status"] for r in json.load(f)["results"]}
        self.assertEqual(("Pass", "Not tested"), (found["draft-text"], found["title-unique"]))

    def test_log_out_and_delete_links_are_not_opened(self):
        self.run_site({"/": html("Home", '<a href="/logout/">Out</a><a href="/account/customer-logout/?_wpnonce=1">Out</a><a href="/shop/?add-to-cart=12">Add</a>'
                                         '<a href="/cart/?remove_item=ab">Remove</a><a href="/admin/users/delete/5">Delete</a><a href="/a/">A</a>'), "/a/": html("A")})
        asked = {p for _, p in Router.seen}
        self.assertIn("/a/", asked)
        self.assertEqual(set(), {p for p in asked for word in ("logout", "add-to-cart", "remove_item", "delete") if word in p})

    def test_a_page_with_a_query_address_is_read(self):
        _, _, found, read = self.run_site({"/": html("Home", '<a href="/index.php?page=about">About</a>'), "/index.php?page=about": html("About", "TBC")})
        self.assertIn("/index.php?page=about", read)
        self.assertEqual("Fail", found["draft-text"]["status"])

    def test_base_href(self):
        _, _, found, read = self.run_site({"/": html("Home", '<a href="/sub/">Sub</a>'), "/contact/": html("Contact"),
                                           "/sub/": html("Sub", '<a href="contact/">Contact</a>', '<base href="/">')})
        self.assertEqual(["/", "/contact/", "/sub/"], read)
        self.assertEqual("Pass", found["links-internal"]["status"])

    def test_the_start_address_redirects(self):
        there = f"http://{self.host}/home/"
        _, _, _, read = self.run_site({"/": (301, {"Location": there}, ""), "/home/": html("Home", '<a href="/a/">A</a>'), "/a/": html("A")})
        self.assertEqual({"/home/", "/a/"}, set(read) & {"/home/", "/a/"})

    def test_a_password_in_the_address_is_refused(self):
        code, said, _, _ = self.run_site({"/": html("Home")}, login="bob:S3cretPw@")
        self.assertEqual((2, []), (code, Router.seen))
        self.assertNotIn("s3cretpw", said.lower())
        self.assertIn("SEO_CHECK_AUTH", said)
        self.assertFalse(os.path.exists(os.path.join(self.out, "site.json")))

    def test_a_site_in_a_folder(self):
        _, _, found, read = self.run_site({
            "/shop1/": html("Home", '<a href="/shop1/a/">A</a><a href="/other/">Other</a>'), "/shop1/a/": html("A"), "/other/": html("Other"),
            "/shop1/sitemap.xml": (200, {"Content-Type": "text/xml"}, f"<urlset><url><loc>http://{self.host}/shop1/</loc></url></urlset>")}, start="/shop1/")
        self.assertEqual(["/shop1/", "/shop1/a/"], read)
        self.assertIn("/shop1/a/", {f["page"] for f in found["sitemap"]["found"]})

    def test_letters_and_spaces_in_an_address(self):
        _, _, _, read = self.run_site({"/": html("Home", '<a href="/\u00fcber-uns/">U</a><a href="/our team/">T</a>'), "/%C3%BCber-uns/": html("U"),
                                       "/our%20team/": html("T")})
        self.assertEqual(3, len(read))


class CrawlTest(unittest.TestCase):
    def setUp(self):
        Handler.seen, Handler.broken_once = [], set()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.folder = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()

    def crawl(self, **more):
        options = {"delay": 0, "retry_wait": 0, "outbound": False, "log": lambda line: None, **more}
        return Crawl(self.base, self.folder.name, **options).run()

    def test_pages_links_and_errors(self):
        site = self.crawl()
        pages = {u.removeprefix(self.base): r for u, r in site["pages"].items()}
        self.assertEqual("wordpress", pages["/hidden/"]["found_by"])
        self.assertEqual(301, pages["/a"]["status"])
        self.assertTrue(pages["/b/"]["file"], "one 508 is tried again")
        self.assertIn({"url": self.base + "/b/", "status": 508, "try": 1}, site["server_errors"])
        self.assertEqual("bot protection page", pages["/walled/"]["error"])
        self.assertEqual("", pages["/walled/"]["file"])
        self.assertEqual(200, site["links"][self.base + "/file.pdf"]["status"])
        self.assertNotIn("/wp-admin/", pages)
        self.assertEqual({"GET", "HEAD"}, {m for m, _ in Handler.seen})
        self.assertEqual({"/", "/a/"}, {u.removeprefix(self.base) for u in site["in_sitemap"]})

    def test_a_page_not_read_is_not_a_pass(self):
        self.crawl()
        self.assertEqual(1, seo_check.main(["check", self.folder.name]))
        with open(os.path.join(self.folder.name, "report.json"), encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual({"/walled/", "/down/"}, {u.removeprefix(self.base) for u in report["not_read"]})
        status = {r["check"]: r["status"] for r in report["results"]}
        self.assertEqual("Not tested", status["pages-read"])
        self.assertEqual("Fail", status["draft-text"])

    def test_it_goes_on_after_a_stop_and_keeps_a_finished_crawl(self):
        self.crawl(limit=2)
        path = os.path.join(self.folder.name, "site.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(2, seo_check.main(["crawl", self.base, "--out", self.folder.name]))
        data["finished"] = False
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        Handler.seen = []
        self.assertGreater(len(self.crawl()["pages"]), 5)
        self.assertNotIn(("GET", "/"), Handler.seen)

    def test_staging_given_after_a_stop_counts(self):
        self.crawl(limit=2)
        path = os.path.join(self.folder.name, "site.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["finished"] = False
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertTrue(self.crawl(staging=True)["staging"])

    def test_facts_draft_is_not_confirmed(self):
        self.crawl()
        out = os.path.join(self.folder.name, "facts.json")
        self.assertEqual(0, seo_check.main(["facts", self.folder.name, "--out", out]))
        self.assertEqual(2, seo_check.main(["facts", self.folder.name, "--out", out]))
        with open(out, encoding="utf-8") as f:
            self.assertEqual("", json.load(f)["confirmed"])

    def test_several_at_a_time_reads_the_same_pages_and_slows_down_on_an_error(self):
        one = {u: r["status"] for u, r in self.crawl()["pages"].items()}
        Handler.seen, Handler.broken_once, said = [], set(), []
        with tempfile.TemporaryDirectory() as folder:
            job = Crawl(self.base, folder, delay=0, retry_wait=0, outbound=False, log=said.append, workers=4, slow_delay=0)
            many = {u: r["status"] for u, r in job.run()["pages"].items()}
        self.assertEqual(one, many)
        self.assertEqual(1, job.workers)
        self.assertTrue([line for line in said if line.startswith("slowed down")])

    def test_run_prints_40_lines_at_most_and_the_time(self):
        code, said = quiet("run", self.base, "--out", self.folder.name, "--no-outbound", "--retry-wait", "0", "--delay", "0")
        self.assertEqual(1, code)
        self.assertLessEqual(len(said.splitlines()), 40)
        self.assertRegex(said, r"Time: crawl \d+ s, checks [\d.]+ s")

    def test_recheck_reads_only_the_failing_page_again(self):
        quiet("run", self.base, "--out", self.folder.name, "--no-outbound", "--retry-wait", "0", "--delay", "0")
        Handler.seen = []
        code, said = quiet("recheck", self.folder.name, "--pages", "/a/")
        read = {p for m, p in Handler.seen}
        self.assertIn("/a/", read)
        self.assertNotIn("/hidden/", read)
        self.assertIn("draft-text", said)
        self.assertLessEqual(len(said.splitlines()), 41)

    def test_a_query_address_is_looked_up(self):
        site = self.crawl()
        self.assertEqual(404, site["pages"][self.base + "/shop/?colour=red"]["status"])
        self.assertEqual(404, site["missing_page"]["status"])

    def test_show_gives_the_findings_in_parts(self):
        self.crawl()
        quiet("check", self.folder.name)
        code, said = quiet("show", self.folder.name, "draft-text")
        self.assertEqual(0, code)
        self.assertIn("/a/", said)
        self.assertEqual(2, quiet("show", self.folder.name, "nothing")[0])

    def test_command_line(self):
        run = subprocess.run([sys.executable, os.path.join(SCRIPTS, "seo_check.py"), "check", os.path.join(self.folder.name, "no")],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(2, run.returncode)
        self.assertIn("FAIL", run.stdout)


if __name__ == "__main__":
    unittest.main()
