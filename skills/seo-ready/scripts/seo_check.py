"""seo-ready's checker: a read-only crawl, then every check on the saved copy. Python 3.9+, standard library only.

    python seo_check.py run <address> --out <new folder> [--facts facts.json] [--staging] [--pages list.txt]
        crawl and check in one go. Pages: sitemap + every internal link + WordPress's own list + --pages (one per line).
        A live site is read slowly (--delay 3); a local one (.test, localhost) and --staging several pages at a time.
        Staging behind a browser password: SEO_CHECK_AUTH="user:password" in the shell, never on the command line.
    python seo_check.py recheck <folder> [--facts facts.json] [--pages /a/,/b/]
        after a fix: reads the pages with a Fail again (or only --pages), then runs every check on the saved copy
    python seo_check.py run <address> --only about/,contact/ --out <new folder> [--facts facts.json]
        while building: only these pages ("/" is the home page). What needs the whole site says "Not tested". recheck
        keeps to these pages too
    python seo_check.py show <folder> <check> [--level Fail] [--from 1]
        the findings of one check, 40 lines at a time
    python seo_check.py crawl | check | facts | list
        only the crawl; only the checks (--checks a,b); a first facts.json from the site, to be confirmed by a person;
        the names of all checks

It prints 40 lines at most; report.md in the folder has every finding.
Exit code: 0 no Fail, 1 at least one Fail, 2 it could not run. "Not tested" is never a pass.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
from collections import Counter
from urllib.parse import urljoin, urlsplit

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from crawl import Crawl  # noqa: E402
from pageread import LOCAL, clean_url  # noqa: E402
from site_checks import (CHECKS, EMAIL, FAIL, LEVELS, NOT_TESTED, REPORT, Site, all_texts, country_code, main_orgs, phones_in,  # noqa: E402
                         run_checks, scope_note, tidy_facts)


def load_facts(path):
    if not path:
        return {}
    with open(path, encoding="utf-8-sig") as f:
        facts = json.load(f)
    return tidy_facts(facts)


def paths(text):
    """/a/,/b/ from the command line. Git Bash turns /a/ into C:/Program Files/Git/a/: turned back here."""
    return [re.sub(r"^[A-Za-z]:[/\\](.*?[/\\])?Git[/\\]", "/", p.strip()) for p in text.split(",") if p.strip()]


def draft_facts(site):
    """What the site says today, most used first. It is a draft: the site may be wrong."""
    code = country_code(site)
    phones, emails = Counter(), Counter()
    for page in site.pages:
        text = "\n".join(t for _, t in all_texts(page))
        phones.update({raw for _, raw, _ in phones_in(text, code)})
        emails.update({e.lower() for e in EMAIL.findall(text)})
    org = next((o for p in site.pages for o in main_orgs(p)), {})
    place = org.get("address") if isinstance(org.get("address"), dict) else {}
    specs = org.get("openingHoursSpecification") or [{}]
    spec = specs[0] if isinstance(specs, list) else specs
    return {
        "_read_me": "A draft made from the site itself. Confirm every value with the client's details, delete what is wrong, "
                    "then put the date and the source in \"confirmed\". Keep this file out of every repo and web folder.",
        "confirmed": "",
        "brand": org.get("name", ""), "brand_names": site.brands, "legal_name": org.get("legalName", ""),
        "business_number": "", "country_code": code,
        "phones": [{"number": n, "label": f"seen on {c} pages"} for n, c in phones.most_common()],
        "emails": [e for e, _ in emails.most_common()],
        "address": {"street": place.get("streetAddress", ""), "locality": place.get("addressLocality", ""),
                    "region": place.get("addressRegion", ""), "postcode": place.get("postalCode", "")},
        "hours": {"opens": spec.get("opens", ""), "closes": spec.get("closes", ""), "last_arrival": ""},
        "other_times": [], "prices": [], "places": [], "services": [], "authors": [], "agency_names": [],
        "outside_contacts": [], "banned_phrases": [], "retired_pages": [], "noindex_ok": [], "draft_ok": [],
        "accepted": [],
    }


def write_report(folder, site, results, facts):
    os.makedirs(folder, exist_ok=True)
    counts = Counter(r["status"] for r in results)
    unread = site.unread()
    top = [f"Site: {site.data['start']}  Crawled: {site.data['date']}  Checked: {datetime.datetime.now():%Y-%m-%d %H:%M}",
           f"Pages read: {len(site.pages)} ({len(site.indexable)} indexable), not read: {len(unread)}, in the sitemap: "
           f"{len(site.sitemap)}",
           "Facts: " + (f"confirmed {facts['confirmed']}" if facts.get("confirmed") else
                        "given but NOT confirmed: a value that is wrong there passes here" if facts else "none given")]
    if site.only:
        top.append(f"SCOPE: {scope_note(site)}. The whole site is checked once, before go-live")
    if site.closed and site.test_site:
        top.append("NOINDEX on every page: right for a test site, and it must come off at go-live")
    if not site.data.get("finished"):
        top.append("THE CRAWL DID NOT FINISH: run the crawl command again")
    with open(os.path.join(folder, "report.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"site": site.data["start"], "crawled": site.data["date"], "facts_confirmed": facts.get("confirmed", ""),
                   "pages_read": len(site.pages), "not_read": [u for u, _ in unread], "results": results}, f, indent=1,
                  ensure_ascii=False)
    lines = ["# seo-ready report", *top, "", "| Status | Check | Rule | Findings | Pages |", "|---|---|---|---|---|"]
    order = {level: i for i, level in enumerate([*LEVELS, "Pass"])}
    results = sorted(results, key=lambda r: order[r["status"]])
    for r in results:
        pages = {f["page"] for f in r["found"] if f["page"]}
        lines.append(f"| {r['status']} | {r['check']} | {r['title']} | {len(r['found'])} | {len(pages) or ''} |")
    for r in results:
        if not r["found"]:
            continue
        lines += ["", f"## {r['check']}: {r['title']}"]
        for level in [*LEVELS, "Accepted"]:
            found = [f for f in r["found"] if f["level"] == level]
            for f in sorted(found, key=lambda x: x["page"]):
                hidden = " (noindex page)" if f["noindex"] else ""
                why = f" Accepted: {f['why']}" if f.get("why") else ""
                lines.append(f"- {level} | {f['page'] or 'whole site'}{hidden} | {f['text']}{why}")
    with open(os.path.join(folder, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return top, counts, results


MOST_LINES = 40


def example(result):
    """The findings of a check's worst level in one short line: how many, where, and the first one."""
    worst = [x for x in result["found"] if x["level"] == result["status"]]
    pages = list(dict.fromkeys(x["page"] for x in worst if x["page"]))
    where = f" on {len(pages)} page{'s' * (len(pages) > 1)}" if pages else ""
    where += " and the whole site" if pages and any(not x["page"] for x in worst) else ""
    names = f" ({', '.join(p[:45] for p in pages[:3])}{', ...' if len(pages) > 3 else ''})" if pages else ""
    return f"{result['status'].upper():10} {result['check']}: {len(worst)}{where}{names}: {worst[0]['text'][:90]}"


def print_result(top, counts, results, path, seconds, crawled=None):
    end = [", ".join(f"{counts[level]} {level}" for level in [*LEVELS, "Pass"]),
           "Time: " + (f"crawl {crawled:.0f} s, " if crawled is not None else "") + f"checks {seconds:.1f} s. Every finding: {path}"]
    reports = [r["check"] for r in results if r["status"] == REPORT]
    if reports:
        end.insert(0, f"{'REPORT':10} {', '.join(reports)}")
    scoped = [r["check"] for r in results if r["status"] == NOT_TESTED and {x["text"][:5] for x in r["found"] if x["level"] == NOT_TESTED} == {"only "}
              and all("(--only)" in x["text"] for x in r["found"] if x["level"] == NOT_TESTED)]
    lines = [example(r) for r in results if r["status"] not in (REPORT, "Pass") and r["check"] not in scoped]
    if scoped:
        end.insert(0, f"NOT TESTED {', '.join(scoped)}: they need the whole site")
    room = MOST_LINES - len(top) - len(end)
    if len(lines) > room:
        lines = [*lines[: room - 1], f"and {len(lines) - room + 1} more checks, see the report"]
    print("\n".join([*top, *lines, *end]))


def crawl(args, old=None):
    """A new crawl, or (old given) the same crawl going on after some of its pages were taken out."""
    extra, pace, only, staging = [], (old or {}).get("pace"), [], False
    if old:
        extra, only, staging = old["extra"], old.get("only") or [], old.get("staging", False)
    elif args.pages:
        with open(args.pages, encoding="utf-8-sig") as fh:
            extra = [line.strip() for line in fh if line.strip()]
    if not old:
        only, staging = paths(args.only), args.staging
    address = old["start"] if old else args.address
    if not pace:
        host = urlsplit(address if "://" in address else "https://" + address).netloc
        fast = args.staging or bool(LOCAL.match(host))
        pace = {"delay": 0.0 if fast else args.delay, "workers": 6 if fast else 1, "slow_delay": args.delay,
                "retry_wait": args.retry_wait, "limit": args.max, "outbound": not args.no_outbound}
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "crawl.log"), "a", encoding="utf-8", newline="\n") as log:
        def write(line):
            log.write(line + "\n")
            log.flush()
            if line.startswith("slowed down"):
                print(line, flush=True)
        job = Crawl(address, args.out, extra=extra, log=write, staging=staging, only=only, **pace)
        job.site.update(pace=pace, extra=extra)
        return job.run()


def forget(folder, pages):
    """Takes pages out of the saved copy so that the crawl reads them again. Returns the saved crawl."""
    path = os.path.join(folder, "site.json")
    with open(path, encoding="utf-8") as f:
        site = json.load(f)
    if pages:
        again = {clean_url(urljoin(site["start"], p)) for p in pages}
    else:
        with open(os.path.join(folder, "report.json"), encoding="utf-8") as f:
            failed = [x for r in json.load(f)["results"] for x in r["found"] if x["level"] == FAIL]
        again = {clean_url(urljoin(site["start"], x["page"])) for x in failed if x["page"]}
        if any(not x["page"] for x in failed):  # a finding on the whole site: footer, menu, template
            again = set(site["pages"])
    again |= {u for u, r in site["pages"].items() if not r["file"]}
    known = len(again & set(site["pages"]))
    if site.get("only"):  # a run on a few pages stays on them, plus the ones named now
        site["only"] = list(dict.fromkeys([*(clean_url(urljoin(site["start"], p)) for p in site["only"]),
                                           *(clean_url(urljoin(site["start"], p)) for p in pages)]))
        again &= set(site["only"])
        known = len(again & set(site["pages"]))
    listed = [u for u, r in site["pages"].items() if r["found_by"] in ("list", "wordpress")]
    site["pages"] = {u: r for u, r in site["pages"].items() if u not in again}
    site.update(finished=False, robots={}, sitemaps=[], links={}, missing_page=None, hosts=[], feed=None, server_errors=[],
                outbound={u: r for u, r in site["outbound"].items() if r["status"] == 200},
                extra=list(dict.fromkeys([*site.get("extra", []), *listed, *sorted(again)])))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(site, f, indent=1, ensure_ascii=False)
    return site, known


def show(folder, name, level, start):
    with open(os.path.join(folder, "report.json"), encoding="utf-8") as f:
        result = next((r for r in json.load(f)["results"] if r["check"] == name), None)
    if result is None:
        print(f"FAIL no such check in the report: {name}")
        return 2
    order = [*LEVELS, "Accepted"]  # the worst first: a long check must not hide its Fails behind Reports
    found = sorted((x for x in result["found"] if not level or x["level"].lower() == level.lower()),
                   key=lambda x: order.index(x["level"]) if x["level"] in order else len(order))
    print(f"{name}: {result['title']}. {len(found)} findings")
    room = MOST_LINES - 2
    for x in found[start - 1:][:room]:
        print(f"{x['level']} | {x['page'] or 'whole site'} | {x['text'][:150]}")
    if len(found) > start - 1 + room:
        print(f"more: --from {start + room}")
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    jobs = parser.add_subparsers(dest="job", required=True)
    for name in ("run", "crawl"):
        c = jobs.add_parser(name)
        c.add_argument("address")
        c.add_argument("--out", required=True)
        c.add_argument("--staging", action="store_true", help="read several pages at a time")
        c.add_argument("--delay", type=float, default=3.0, help="seconds between two requests to a live site")
        c.add_argument("--retry-wait", type=float, default=20.0)
        c.add_argument("--max", type=int, default=500)
        c.add_argument("--pages", help="a text file with one address or path per line")
        c.add_argument("--no-outbound", action="store_true")
        c.add_argument("--only", default="", help="read only these pages, with a comma between them: about/,contact/")
        if name == "run":
            c.add_argument("--facts")
    a = jobs.add_parser("recheck")
    a.add_argument("out", metavar="folder")
    a.add_argument("--facts")
    a.add_argument("--pages", default="", help="paths, with a comma between them")
    f = jobs.add_parser("facts")
    f.add_argument("folder")
    f.add_argument("--out", default="facts.json")
    k = jobs.add_parser("check")
    k.add_argument("out", metavar="folder")
    k.add_argument("--facts")
    k.add_argument("--checks", default="")
    k.add_argument("--report")
    w = jobs.add_parser("show")
    w.add_argument("folder")
    w.add_argument("check")
    w.add_argument("--level", default="")
    w.add_argument("--from", type=int, default=1, dest="start")
    jobs.add_parser("list")
    args = parser.parse_args(argv)
    try:
        if args.job == "list":
            for name, title, needs, _ in CHECKS:
                print(f"{name:20} {title}" + (f" (needs {', '.join(needs)})" if needs else ""))
            return 0
        if args.job == "show":
            return show(args.folder, args.check, args.level, args.start)
        if args.job == "facts":
            if os.path.exists(args.out):
                print(f"FAIL {args.out} is there already: not overwritten")
                return 2
            with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(draft_facts(Site(args.folder)), fh, indent=2, ensure_ascii=False)
            print(f"wrote {args.out}: a draft from the site. Confirm every value, then fill \"confirmed\"")
            return 0
        facts = load_facts(getattr(args, "facts", None))  # a wrong facts file stops here, not after a long crawl
        only = [n for n in getattr(args, "checks", "").split(",") if n]
        unknown = set(only) - {c[0] for c in CHECKS}
        if unknown:
            print(f"FAIL no such check: {', '.join(sorted(unknown))}. See: python seo_check.py list")
            return 2
        crawled = None
        if args.job in ("run", "crawl"):
            saved = os.path.join(args.out, "site.json")
            if os.path.isfile(saved):
                with open(saved, encoding="utf-8") as fh:
                    old = json.load(fh)
                if old.get("finished"):
                    print(f"FAIL {args.out} already holds a finished crawl of {old['start']}: use a new folder, or recheck")
                    return 2
            crawled = crawl(args)
        elif args.job == "recheck":
            old, count = forget(args.out, paths(args.pages))
            crawled = crawl(args, old)
            print(f"read {count} of {len(crawled['pages'])} addresses again")
        if args.job == "crawl":
            read = sum(1 for r in crawled["pages"].values() if r["file"])
            print(f"saved {read} pages of {len(crawled['pages'])} addresses in {crawled['seconds']:.0f} s: {args.out}")
            return 0 if read else 2
        began = time.monotonic()
        site = Site(args.out, facts)
        folder = getattr(args, "report", None) or args.out
        top, counts, results = write_report(folder, site, run_checks(site, only), facts)
    except (OSError, ValueError, KeyError) as err:
        print(f"FAIL {type(err).__name__}: {err}")
        return 2
    print_result(top, counts, results, os.path.join(folder, "report.md"), time.monotonic() - began,
                 crawled["seconds"] if crawled else None)
    return 1 if counts["Fail"] else 0 if site.pages else 2


if __name__ == "__main__":
    sys.exit(main())
