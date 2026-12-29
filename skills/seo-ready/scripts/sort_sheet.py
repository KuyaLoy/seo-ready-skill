"""Fix mode: reads the SEO team's workbooks (.xlsx, .csv) and sorts every row by who can act on it. Standard library only.

    python sort_sheet.py sort <file or folder> [more files] --out <folder>
        writes sorted.md (grouped by page) and sorted.json, prints the counts. Nothing on any site is touched.
    python sort_sheet.py show <sorted.json> [--bucket fix] [--page /x/] [--from 1]
        the rows of one bucket or page, 40 lines at a time. Rows that ask for the same thing are one line.
    python sort_sheet.py verify <sorted.json> <crawl folder>
        after the fix: each title, description, H1 and text of the "words" rows is on its page exactly as given

Buckets: fix (ours), words (SEO's words go in exactly as given), client (held: a fact, an approval or a decision is
missing), pick (files disagree: SEO picks), seo (no final words yet), hand (the script cannot tell: a person sorts it).
Every row keeps its source: task + sheet + ID, because IDs repeat across files. SEO's words are never changed, judged
or measured.
"""
import argparse
import csv
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter, defaultdict
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from site_checks import draft_marks, unsure  # noqa: E402

BUCKETS = {"fix": "We fix it", "words": "SEO's words go in exactly as given", "client": "Held: needs the client",
           "pick": "Files disagree: SEO picks", "seo": "SEO writes it first", "hand": "Sort by hand", "done": "Already done or keep"}
MOST_LINES = 40
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


# -- reading a workbook ----------------------------------------------------------------------------------------------
def column_number(ref):
    number = 0
    for letter in re.match(r"[A-Z]+", ref).group(0):
        number = number * 26 + ord(letter) - 64
    return number - 1


def rich_text(node):
    return "".join(t.text or "" for t in node.iter(NS + "t") if t is not None)


def fill_down(rows, ref):
    """One page name merged over three rows belongs to all three. Merged across only (a title bar): nothing to fill."""
    corners = re.findall(r"([A-Z]+)(\d+)", ref)
    if len(corners) != 2:
        return
    column, first, last = column_number(corners[0][0]), int(corners[0][1]), min(int(corners[1][1]), len(rows))
    if last <= first or len(rows[first - 1]) <= column:
        return
    for cells in rows[first:last]:
        if any(squash(c) for c in cells):
            cells += [""] * (column + 1 - len(cells))
            cells[column] = cells[column] or rows[first - 1][column]


def read_xlsx(path):
    """[(sheet name, hidden, rows)]: each row is a list with "" for an empty cell, so columns never shift."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [rich_text(si) for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si")]
        targets = {r.get("Id"): r.get("Target") for r in ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        sheets = []
        for sheet in ElementTree.fromstring(z.read("xl/workbook.xml")).iter(NS + "sheet"):
            target = targets[sheet.get(REL)]
            target = target.lstrip("/") if target.startswith("/") else "xl/" + target
            if target not in names or "worksheets" not in target:
                continue
            rows, tree = [], ElementTree.fromstring(z.read(target))
            for row in tree.iter(NS + "row"):
                at = int(row.get("r") or len(rows) + 1)
                while len(rows) < at:
                    rows.append([])
                cells = rows[at - 1]
                for cell in row.iter(NS + "c"):
                    place = column_number(cell.get("r")) if cell.get("r") else len(cells)
                    while len(cells) <= place:
                        cells.append("")
                    kind, value = cell.get("t"), cell.find(NS + "v")
                    if kind == "inlineStr":
                        cells[place] = rich_text(cell)
                    elif value is not None and value.text is not None:
                        cells[place] = shared[int(value.text)] if kind == "s" else value.text
            for merge in tree.iter(NS + "mergeCell"):
                fill_down(rows, merge.get("ref", ""))
            sheets.append((sheet.get("name"), sheet.get("state", "visible") != "visible", rows))
        return sheets


def read_book(path):
    if path.lower().endswith((".csv", ".tsv")):
        return [("list", False, read_csv(path))]
    return read_xlsx(path)


def read_csv(path):
    """Excel saves a list as UTF-8, UTF-16 or cp1252, with a comma, a semicolon or a tab: the file says which."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    tables = [list(csv.reader(io.StringIO(text, newline=""), delimiter=mark)) for mark in ",;\t"]

    def fits(table):
        at = find_header(table)
        names = {role_of(c) for c in table[at]} - {""} if at >= 0 else ()
        return len(names), max((len(r) for r in table[:20]), default=0)
    return max(tables, key=fits)


# -- what a column is ------------------------------------------------------------------------------------------------
def squash(text):
    return re.sub(r"\s+", " ", str(text or "").replace("\u00a0", " ")).strip()


NEW = (r"(?:(?:new|proposed|suggested|recommended|optimi[sz]ed|updated|revised|final|approved) {0}|"
       r"{0} \((?:new|proposed|suggested|recommended|optimi[sz]ed|updated|revised|final|approved)\))")
ROLES = [  # the first match wins; a header is matched whole
    ("hold", r"confirm (first|before publishing|with .+ first)|sign-?off needed|who (should review|confirms|decides|should "
             r"confirm|can supply it|should resolve it)|needed from .+|decided by|reviewer needed"),
    ("owner", r"(suggested )?owner( \(suggested\))?|who|responsible"),
    ("status", r"status|progress|done\??|fixed\??( \(yes or no\))?"),
    ("priority", r"priority|severity|risk"),
    ("id", r"id|no\.?|#|step|ref(erence)?|number"),
    ("words:title", NEW.format(r"((meta|seo|page|title) )?(title|title tag|meta title tag)")),
    ("words:description", NEW.format(r"((meta|seo|page) )?description( tag)?")),
    ("words:h1", NEW.format(r"((page|main) )?(h1|main heading|h1 heading|h1 tag)")),
    ("words:heading", NEW.format(r"(sub)?heading")),
    ("words:tag", r"new tag"),
    ("words:alt", NEW.format(r"(image )?alt( text| tag)?")),
    ("words:caption", NEW.format(r"(image )?caption")),
    ("words:link text", NEW.format(r"(link|anchor) text") + "|link text"),
    ("words:link target", r"new destination|link to|point it to"),
    ("words:text", r"(new|proposed|suggested|recommended|optimi[sz]ed|updated|revised|approved|draft|sharper benefit-led|final) "
                   r"(text|copy|wording|answer|rewrite|replacement.*)( \(draft\))?|(text|copy|wording) \((new|proposed|final)\)|"
                   r"change to|use this|suggested wording or action"),
    ("todo", r"what to do|recommend(ation|ed fix|ed action)s?|fix|how to (do|fix|settle) it|main fix|what is needed|what's needed|"
             r"what to add|what to check|how|alt text action|comment( or action)?"),
    ("verdict", r"(alt text )?verdict"),
    ("finding", r"finding|what (we|i) found|problem|main problem|issue|main issue|action|gap|topic|question|what is unfinished|"
                r"text (showing( now)?|shown( to visitors)?( now)?|on the (live )?(page|site)|there now)|exact text( on the page)?|"
                r"draft text( \(shortened\))?|text visible on the page|subtopic|claim|visual to add|change|item"),
    ("page", r"(main )?page( title| link)?|pages?( ?\(s\)| affected| involved| \(on .+\))?|url|address|where( on the page| to see it| "
             r"it goes)?|link from|from|add link on this page|main page|places to fix|guide|all pages affected"),
    ("old", r"(current|live) .+|title now|main heading now|now|replaces|exact wording on the site|wording on the site|what the site says( now)?"),
    ("area", r"area|category|type|theme|focus area|review area|issue type|fix type"),
]
ROLES = [(role, re.compile(rf"^({pattern})$", re.I)) for role, pattern in ROLES]


# "Meta Title" alone does not say if it is the new or the current one: read only when nothing else in the sheet asks for something
PLAIN = [("words:title", r"((meta|seo|page) )?title( tag)?"), ("words:description", r"((meta|seo|page) )?description( tag)?"),
         ("words:h1", r"h1|main heading"), ("words:alt", r"alt( text| tag)?"), ("words:caption", r"caption")]
FINAL = re.compile(r"\b(final|approved)\b", re.I)
FIRST = re.compile(r"\bdraft\b", re.I)
NAMES_WORDS = re.compile(r"\b(title|headings?|h1|description|text|copy|wording|caption|alt)\b(?!.*\blength\b)", re.I)


def role_of(header):
    header = squash(header)
    return next((role for role, pattern in ROLES if pattern.match(header)), "")


def find_header(rows):
    """The header row by its names: the row under a title and a note, wherever that is."""
    best = (1, -1)
    for i, row in enumerate(rows[:20]):
        cells = [squash(c) for c in row if squash(c)]
        if len(cells) < 2 or any(len(c) > 60 for c in cells):
            continue
        score = len({role_of(c) for c in cells} - {""})
        if score > best[0]:
            best = (score, i)
    return best[1]


REFERENCE = re.compile(r"summary|method|sources?\b(?! to add)|keyword|search demand|inventory|scor(e|ing)|screenshots?|competitor|"
                       r"benchmark|checked out|checked and current|pages reviewed|coverage|stuffing|relevance|search results|"
                       r"link data|page data|readability$|schema code|ai access|evidence|calendar|matrix|scope|peer|guide patterns|"
                       r"ctas by page|customer journeys|page check|fees|templates|image review|existing citations|page audit|^pages$", re.I)
CONFLICT_SHEET = re.compile(r"conflict|contradiction|claims?\b|facts to match|details check|accuracy|credential", re.I)
NEW_CONTENT_SHEET = re.compile(r"missing subtopics|page gaps|questions|objections|sources to add|(duplicate|overlapping) pages|trust signals", re.I)
DRAFT_SHEET = re.compile(r"placeholder|unfinished|draft text|also noticed", re.I)
OURS = re.compile(r"\b(web|website|dev|developers?|web editor|agency|designers?|it)\b", re.I)
SEO = re.compile(r"\b(seo|content|copywriter|writers?|marketing|(?<!web )editor)\b", re.I)
CLIENT = re.compile(r"\b(clinical|medical|directors?|managers?|legal|lawyer|adviser|billing|radiolog\w+|operations|management|client|owner|"
                    r"reception|hr|compliance|doctors?|principal|accounts|to confirm|leads?|specialists?|clinicians?|nurs\w+)\b", re.I)
WORDING = re.compile(r"\b(re-?title|re-?word|re-?write|re-?phrase|aim this|wording|(to|change|update) the (title|h1|heading|description)|"
                     r"in the title|write an?|expand|publish (one|an?)|add (one|an?) .{0,30}sentence)\b", re.I)
NO_CHANGE = re.compile(r"^(keep( (it|empty|as is))?|no (change|action)( needed)?|none|nothing( to do)?|leave( it)?( as is)?)[.!]?$", re.I)
TEAM = r"(the )?((web|website|dev|development|it|design|seo|content) team|web|website|dev|it|developers?|web (editor|developer)|web agency|agency|designers?)"
OUR_TEAM = re.compile(rf"^{TEAM}(\s*([+,/&]|and)\s*{TEAM})*\.?$", re.I)  # "Is it still offered?" is a question, not our IT team
GOOD = re.compile(r"^(good|correct(ly empty)?|ok|fine|pass(ed)?)\b", re.I)
AS_NOW = re.compile(r"^(keep( (it|as is|(the )?(current|existing|same)\b.*))?|no change\b.*|as is|unchanged|same( as .+)?|ok(ay)?( as is)?|good( as is)?|fine|correct)[.!]?$", re.I)
# A "suggested wording" cell can hold an order to us ("Remove both items") instead of words: that must never be pasted.
ORDER = re.compile(r"^(Add|Remove|Replace|Confirm|State|Check|Use|Delete|Keep|Move|Link|Say|Cut|Change|Set|Write|Merge|Split|Put|Make|"
                   r"Show|Give|Explain|List|Rewrite|Reword|Shorten|Clarify|Update|Fix|Hide|Drop|Publish|Ask|See|Choose|Pick|Decide|"
                   r"Repair|Redirect|Rebuild|Create|Describe|Agree|Supply|Retire|Rename|Restore|Reorder|Correct|Test|Always|Never|"
                   r"Either|As above|Same (text|wording|as)|Spell out|Turn|Combine|Mention|Include|Avoid|Swap|Leave|Name the|Point)\b"
                   r"(?!\W+(\w+\W+){0,2}(us|our|you|your|yours|we)\b)", re.I)
# "TBD", "Awaiting client", "Please remove": a note about the words, not the words
NOTE = re.compile(r"^(tb[adc]\b|pending\b|await\w*|waiting (for|on)\b|to be (written|confirmed|supplied|provided|advised|decided|agreed|done)\b|"
                  r"(the )?(client|customer|owner|business|company|clinic|practice|manager|director|doctor|seo|(\w+ )?team|(copy)?writer|copy|text|wording|"
                  r"content|details?|title|photo|image) to (supply|provide|confirm|advise|write|send|approve|decide|come|follow)\b|to (come|follow)\b|coming soon$|"
                  r"please (add|remove|change|use|replace|keep|update|delete|confirm|check|write|fix|move|rewrite|shorten|provide|supply|advise|insert|include|ensure|make)\b|"
                  r"should (be|say|read|include|mention|have)\b|needs (a|an|to|new|more|better)\b|"
                  r"(ensure|consider)\b(?!\W+(\w+\W+){0,2}(us|our|you|your|yours|we)\b)|we (recommend|suggest)\b|insert\b|"
                  r"see (note|notes|above|below|comments?|row|tab|sheet)\b|same\b$|\?+$)", re.I)
ABOUT_WORDS = re.compile(r"\b(title|heading|h1|page|description|keywords?|tag|copy|wording)\b", re.I)
SMALL = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "with", "by", "from", "your", "our", "near", "is", "vs", "&"}
# "Confirmed price", "The approved disclosure": it says which words are needed, it is not the words
DESCRIBED = re.compile(r"^((The|One|A) )?(same )?(\w+ )?(confirmed|approved|clinically approved|final approved|standard|agreed)\b|"
                       r"^Needs? (facts|details|the client)\b|^(Current|Confirmed) [\w ]+ only$", re.I)
WHOLE_QUOTE = re.compile(r"^[\"\u201c]([^\"\u201c\u201d]+)[\"\u201d]$")
PART_QUOTE = re.compile(r"[\"\u201c][^\"\u201c\u201d]{2,}[\"\u201d]")
STYLE_SHEET = re.compile(r"\bstyle\b|terminology|brand standard|tone of voice|word list", re.I)
BLANK = re.compile(r"\((date|name|number|month|year|price|amount|xx+)\)|\{[^{}]+\}|_{2,}|\bXX+\b(?!L)|"
                   r"<(?!/|(a|b|i|u|p|em|strong|span|br|sup|sub|small|div|li|ul|ol|h[1-6]|abbr|time|mark)\b)[A-Za-z][\w -]*>", re.I)
AN_ID = re.compile(r"^[A-Z]{1,3}-?\d{1,3}$")
EMPTY = re.compile(r"^(|-|\u2013|\u2014|no|none|n/?a|not needed|nothing|no sign-?off|nil|not required|not applicable)\.?$", re.I)
DONE = re.compile(r"^(done|fixed|yes|complete[d]?|closed|won'?t fix|keep|live)\b", re.I)
TECH = re.compile(r"\b(alt|schema|json-ld|structured data|redirects?|canonical|sitemap|robots|noindex|nofollow|tel:|tappable|contrast|"
                  r"buttons?|links?|heading (tag|level)s?|og:image|share image|image size|menu|footer|forms|form (fields?|labels?|buttons?|legends?)|breadcrumbs?|page speed|"
                  r"template|broken|404|duplicate title|author (name|field)|mobile|developers?|4\.5:1)\b", re.I)
ASK = re.compile(r"\b(confirm|sign-?off|reviewer|credentials?|licen[cs]e|accredit\w+|legal|consent|insurer|fees?|prices?|"
                 r"opening (date|hours)|who (is|are)|supply|provide)\b", re.I)


ADDRESS = re.compile(r"https?://|www\.[\w-]+\.|(?:[\w-]+\.)+[a-z]{2,}/", re.I)


def page_key(text):
    text = squash(text)
    if ADDRESS.match(text):
        text = urlsplit(text if "://" in text.split()[0] else "//" + text.split()[0]).path or "/"
    if text.startswith("/"):
        text = text.split()[0].rstrip(",;")
        return text if text.endswith("/") or "." in text.rsplit("/", 1)[-1] else text + "/"
    return text


def paths_in(text):
    """Every page address in a cell: "/a/ /b/", "https://x.com/a/, /b/"."""
    found = [page_key(m) for m in re.findall(r"(?<![\w./-])(?:https?://[^\s,;]+|www\.[\w-]+\.[^\s,;]+|"
                                          r"(?:[\w-]+\.)+[a-z]{2,}/[^\s,;]*|/(?:[\w%.-]+/?)*)(?![\w])", squash(text))]
    return list(dict.fromkeys(found))


def place(row):
    """The heading a row stands under: one page, several pages, or the name the sheet gives."""
    if len(row["pages"]) == 1:
        return row["pages"][0]
    if row["pages"]:
        return f"{len(row['pages'])} pages: {', '.join(row['pages'][:3])}" + (", ..." if len(row["pages"]) > 3 else "")
    return row["page"] or "whole site"


QUOTED = re.compile(r"\b(?:change|set|replace|rename|update|rewrite|reword|correct|make|edit)\b[^.\"\u201c]*?"
                    r"\b(title|description|h1|heading|alt|caption|label|text|wording)\b[^.\"\u201c]*?\b(?:to|with)\s+"
                    r"[\"\u201c]([^\"\u201c\u201d]{4,})[\"\u201d]\s*[.!]?$", re.I)
QUOTES = re.compile(r"\b(?:to|with|say)\s+[\"\u201c][^\"\u201d]{4,}[\"\u201d]", re.I)
REFUSED = re.compile(r"\b(not|never|don'?t|instead|avoid|without|no longer)\b", re.I)


def words_in_request(row):
    """Change the heading to "Our rooms": a plain order that ends with the exact words, once."""
    asked = QUOTED.search(row["todo"].replace("\u2019", "'"))
    if not asked or len(row["pages"]) > 1 or len(PART_QUOTE.findall(row["todo"])) != 1 or REFUSED.search(row["todo"][: asked.start(2)]):
        return {}
    field = asked[1].lower()
    return {field if field in ("title", "description", "h1", "heading", "alt", "caption") else "text": asked[2]}


def looks_like_a_title(text):
    """"Fix Blocked Drains Fast | Acme" is a title, "Remove this title" is an order."""
    if ABOUT_WORDS.search(text):
        return False
    words = [w for w in re.findall(r"[^\W\d_][\w'\u2019-]*", text) if w.lower() not in SMALL]
    return " | " in text or len(words) > 2 and all(w[0].isupper() for w in words)


def sort_row(row):
    """(bucket, why). The order matters: a missing approval holds a row, whoever owns it."""
    if row["status"] and DONE.match(row["status"]) and not (row["words"] and row["status"].lower() == "live"):
        return "done", f"status is \"{row['status']}\""
    if squash(row["priority"]).lower() == "keep":
        return "done", "priority is \"Keep\""
    if NO_CHANGE.match(row["todo"]) or GOOD.match(row["verdict"]) and not row["words"] and not row["todo"]:
        return "done", f"the sheet says \"{row['todo'] or row['verdict']}\""
    for header, value in row["hold"]:
        if not EMPTY.match(value) and not OUR_TEAM.match(value):
            return "client", f"{header}: {value}"
    owner = row["owner"]
    if DRAFT_SHEET.search(row["sheet"]):
        return "client", "draft text: the missing fact comes from the client; until then it must not show"
    if CLIENT.search(owner):
        return "client", f"owner: {owner}"
    if STYLE_SHEET.search(row["sheet"]):
        return "hand", "a style rule for the whole site, not text for one place: ask SEO where it applies"
    if any(not unsure([m.rstrip("?") if m[0] == "[" else m for m in draft_marks(t)]) or BLANK.search(t) for t in row["words"].values()):
        return "client", "SEO's words have a blank or a note in them: the missing fact comes from the client"
    if row["mixed"]:
        return "hand", row["mixed"]
    if not row["words"] and words_in_request(row):
        row["words"], row["from_request"] = words_in_request(row), True
        return "words", "exact words given in the request itself: " + ", ".join(row["words"])
    if row["words"]:
        return "words", "exact words given: " + ", ".join(row["words"])
    if QUOTES.search(row["todo"]):
        return "hand", "the request quotes words and says more: read it whole"
    if SEO.search(owner):
        return "seo", f"owner: {owner}, no final words in the row"
    if OURS.search(owner) and WORDING.search(row["todo"]) and not re.search(r"\b(30[128]|redirect|schema|areaServed)\b", row["todo"], re.I):
        return "seo", f"owner: {owner}, but it asks for new wording (\"{WORDING.search(row['todo'])[0]}\") and gives none"
    if OURS.search(owner):
        return "fix", f"owner: {owner}"
    if row["new_tag"]:
        return "fix", f"only the tag changes, to {row['new_tag']}"
    if any(draft_marks(t) for t in row["old"].values()):
        return "client", "draft text on the page: the missing fact comes from the client; until then it must not show"
    if CONFLICT_SHEET.search(row["sheet"]):
        return "client", "facts or claims that disagree or need proof: the client says which one is right"
    if NEW_CONTENT_SHEET.search(row["sheet"]):
        return "seo", "it asks for new content or a page decision, no final words in the row"
    text = " ".join([row["area"], row["finding"], row["todo"]])
    if ASK.search(text):
        return "client", f"no owner; it asks for \"{ASK.search(text)[0]}\" (a guess)"
    if WORDING.search(row["todo"]):
        return "seo", f"no owner; it asks for new wording (\"{WORDING.search(row['todo'])[0]}\"), none given (a guess)"
    if TECH.search(row["todo"] or text):
        return "fix", f"no owner; it is about \"{TECH.search(row['todo'] or text)[0]}\" (a guess)"
    return "hand", "no owner, no exact words, nothing the script knows"


MIXED = "words and an instruction in one cell: take the quoted words out by hand"


def read_row(book, sheet, number, headers, roles, cells):
    row = {"book": book, "sheet": sheet, "row": number, "alone": sum(1 for c in cells if squash(c)) == 1, "id": "", "page": "", "pages": [], "priority": "", "finding": "",
           "todo": "", "owner": "", "status": "", "verdict": "", "area": "", "hold": [], "words": {}, "old": {}, "new_tag": "", "mixed": "", "from_request": False}
    given = defaultdict(list)  # {field: [(0 draft, 1 new, 2 final), text or "" for keep]}: the final column wins
    for header, role, cell in zip(headers, roles, cells):
        value = squash(cell)
        if value and (role == "page" or re.match(r"(link|url)$", header, re.I)):
            row["pages"] = row["pages"] or paths_in(value)
        if not value or not role:
            continue
        if role == "hold":
            row["hold"].append([header, value])
        elif role == "old":
            row["old"][header] = str(cell)
        elif role == "words:tag":
            row["new_tag"] = value
        elif role.startswith("words:"):
            field, rank = role[6:], 2 if FINAL.search(header) else 0 if FIRST.search(header) else 1
            quoted = WHOLE_QUOTE.match(str(cell).strip())
            loose = field in ("text", "caption", "link text")
            note = NOTE.match(value)
            order = ORDER.match(value) or loose and DESCRIBED.match(value)
            if EMPTY.match(value):
                continue
            if AS_NOW.match(value):
                given[field].append((rank, ""))
            elif note or order and not loose and not looks_like_a_title(value):
                row["todo"] = f"{row['todo']} {value}".strip()
                row["mixed"] = f"\"{header}\" holds a note, not the words: \"{value[:80]}\""
            elif order and loose:
                row["todo"] = f"{row['todo']} {value}".strip()
                row["mixed"] = row["mixed"] or MIXED * bool(PART_QUOTE.search(value))
            elif quoted:  # the quote marks only say "these words": they do not go on the page
                given[field].append((rank, quoted[1]))
            elif loose and PART_QUOTE.search(value):
                row["todo"], row["mixed"] = f"{row['todo']} {value}".strip(), MIXED
            else:
                given[field].append((rank, str(cell)))  # the cell as typed: it goes in like this
        elif not row[role] or role == "page" and row[role].isdigit():
            row[role] = value
    for field, texts in given.items():
        best = max(rank for rank, _ in texts)
        final = {squash(text): text for rank, text in texts if rank == best}
        if any(final):
            row["words"][field] = next(text for key, text in final.items() if key)
        if len(final) > 1:
            row["mixed"] = f"two different texts for the {field}: " + " / ".join(f"\"{t[:60] or 'keep'}\"" for t in final)
        if best < 2 and any(role == "words:" + field and FINAL.search(h) for h, role in zip(headers, roles)):
            row["mixed"] = f"the final {field} column is empty, this is an earlier version"
    if set(row["words"]) <= {"link target"}:
        row["words"] = {}
    return row


def asks(cells, roles):
    """A row with two filled cells, or one that asks for something. One cell in another column is a heading between rows."""
    filled = [i for i, c in enumerate(cells) if squash(c)]
    return len(filled) > 1 or len(filled) == 1 and filled[0] < len(roles) and roles[filled[0]].split(":")[0] in ("todo", "words")


def plain_header(table, at, headers, roles):
    """URL, Meta Title, Meta Description and nothing that asks: the columns are read, and every row waits for a person."""
    def plain(header):
        return next((role for role, pattern in PLAIN if re.fullmatch(pattern, squash(header), re.I)), "")
    for i in [at] if at >= 0 else range(min(len(table), 20)):
        found = [plain(h) or role_of(h) for h in table[i]]
        known = all(r or not squash(h) for h, r in zip(table[i], found))  # other columns: a table of facts, not a list of new words
        if known and any(r.startswith("words") for r in found) and "page" in found:
            return i, [squash(h) for h in table[i]], found
    return at, headers, roles


def read_rows(path):
    """(rows, notes on the sheets that were left out)"""
    book, rows, notes, by_id = os.path.splitext(os.path.basename(path))[0], [], [], {}
    for sheet, hidden, table in read_book(path):
        filled = sum(1 for r in table if any(squash(c) for c in r))
        at = find_header(table)
        headers = [squash(h) for h in table[at]] if at >= 0 else []
        roles = [role_of(h) for h in headers]
        plain = at < 0 or not {r.split(":")[0] for r in roles} & {"todo", "words", "finding", "verdict"}
        if plain:
            at, headers, roles = plain_header(table, at, headers, roles)
        why = "" if at >= 0 else "no header row found"
        if at >= 0 and not {r.split(":")[0] for r in roles} & {"todo", "words", "finding"}:
            why = "no column that asks for something"
        found = [] if why else [read_row(book, sheet, n, headers, roles, list(cells) + [""] * (len(headers) - len(cells)))
                                for n, cells in enumerate(table[at + 1:], at + 2) if asks(cells, roles)]
        above = ""
        for row in found:
            if row["pages"] or row["page"]:
                above = place(row)
            elif above and row["alone"]:
                row["mixed"] = row["mixed"] or f"no page in the row; the one above it is {above[:80]}"
            if plain and row["words"]:
                row["plain"], row["mixed"] = True, "the column does not say if this is the new or the current text: ask SEO"
        for row in found:
            if row["id"] and (row["words"] or row["todo"] and not AN_ID.match(row["todo"])):
                by_id.setdefault(row["id"], row)
        if REFERENCE.search(sheet):
            why = "reference"
        if why:
            notes.append(f"{sheet}: {why}, {filled} rows not sorted")
            continue
        if hidden:
            notes.append(f"{sheet}: a hidden sheet, sorted too")
        rows += found
        left = [h for h, r in zip(headers, roles) if not r and NAMES_WORDS.search(h)]
        if left:
            notes.append(f"{sheet}: column {', '.join(left)} is not read: look at it")
    for row in rows:
        for field in ("finding", "todo"):  # a cell that only holds the ID of a row in another sheet: "R01"
            goal = by_id.get(row[field]) if AN_ID.match(row[field]) else None
            if goal is not None and goal is not row:
                row[field] = f"{row[field]}: {field == 'finding' and goal['finding'] or goal['todo'] or 'see that row'}"
                row["words"], row["hold"] = row["words"] or dict(goal["words"]), row["hold"] or goal["hold"]
                row["todo"] = row["todo"] or goal["todo"]
                row["owner"] = row["owner"] or goal["owner"]
        row["bucket"], row["why"] = sort_row(row)
    return rows, notes


def find_disagreements(rows):
    """The same page with two different titles, descriptions or H1s: SEO picks, we never choose."""
    given = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for field in ("title", "description", "h1"):
            if field in row["words"] and (len(row["pages"]) == 1 or not row["pages"] and row["page"]) and row["bucket"] != "done" and not row.get("plain"):
                given[(place(row).lower(), field)][squash(row["words"][field])].append(row)
    for (_, field), versions in given.items():
        if len(versions) > 1:
            for same in versions.values():
                for row in same:
                    others = [f"{r['book']} > {r['sheet']}" for v in versions.values() if v is not same for r in v]
                    row["held_by"] = row["why"] if row["bucket"] == "client" else ""
                    row["bucket"], row["why"] = "pick", f"another {field} for this page in {', '.join(sorted(set(others)))}"


def sort_files(paths):
    rows, notes = [], []
    for path in paths:
        try:
            found, left = read_rows(path)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError, csv.Error) as err:
            raise ValueError(f"{os.path.basename(path)}: {type(err).__name__}: {err}") from err
        rows += found
        notes += [f"{os.path.basename(path)} > {n}" for n in left]
    find_disagreements(rows)
    return rows, notes


def write_out(folder, rows, notes, paths):
    os.makedirs(folder, exist_ok=True)
    counts = Counter(r["bucket"] for r in rows)
    with open(os.path.join(folder, "sorted.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"files": [os.path.basename(p) for p in paths], "rows": rows, "not_sorted": notes}, f, indent=1, ensure_ascii=False)
    lines = ["# SEO sheet, sorted", "Files: " + ", ".join(os.path.basename(p) for p in paths), "",
             "| Bucket | Rows |", "|---|---|", *(f"| {BUCKETS[b]} | {counts[b]} |" for b in BUCKETS)]
    pages = defaultdict(list)
    for row in rows:
        if row["bucket"] != "done":
            pages[place(row)].append(row)
    order = list(BUCKETS)
    for page in sorted(pages, key=lambda p: (not p.startswith("/"), p.lower())):
        lines += ["", f"## {page[:120]}"]
        for row in sorted(pages[page], key=lambda r: order.index(r["bucket"])):
            what = row["todo"] or row["finding"] or "; ".join(row["words"].values())
            source = f"{row['book']} > {row['sheet']} > {row['id'] or 'row ' + str(row['row'])}"
            lines.append(f"- **{BUCKETS[row['bucket']]}** | {row['priority'] or '-'} | {squash(what)[:220]} | {row['why'][:160]} | {source}")
            if row["bucket"] in ("words", "hand", "pick"):
                lines += [f"  - {field}: {squash(text)}" for field, text in row["words"].items()]
    lines += ["", "## Sheets not sorted (read them for the reasons)", *(f"- {n}" for n in notes)]
    with open(os.path.join(folder, "sorted.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return counts


def show(sorted_file, bucket, page, start):
    """Short grouped rows for the chat: the same request on many pages is one line."""
    with open(sorted_file, encoding="utf-8") as f:
        rows = json.load(f)["rows"]
    rows = [r for r in rows if (not bucket or r["bucket"] == bucket) and (bucket == "done" or r["bucket"] != "done")
            and (not page or page_key(page) in r["pages"] or page.lower() == r["page"].lower())]
    groups = defaultdict(list)
    for row in rows:
        what = squash(row["todo"] or row["finding"] or row["area"] or "see the row")
        if row["words"]:
            what = "; ".join(f"{field}: {squash(text)}" for field, text in row["words"].items())
            if row["todo"] and (row["from_request"] or row["bucket"] == "hand"):
                what = f"{what[:70]} | it says: {squash(row['todo'])}"
        groups[(row["bucket"], what)].append(row)
    lines = []
    for (name, what), same in sorted(groups.items(), key=lambda g: (list(BUCKETS).index(g[0][0]), -len(g[1]))):
        places = list(dict.fromkeys(place(r) for r in same))
        first = same[0]
        lines.append(f"{name} {len(same)}x | {', '.join(p[:50] for p in places[:3])}{', ...' if len(places) > 3 else ''} | {what[:150]}"
                     f"{'...' if len(what) > 150 else ''} | {first['sheet']} {first['id'] or 'row ' + str(first['row'])}")
    room = MOST_LINES - 2
    print(f"{len(rows)} rows, {len(lines)} different requests. Whole texts: sorted.md; exact words: sorted.json")
    print("\n".join(lines[start - 1:][:room]))
    if len(lines) > start - 1 + room:
        print(f"more: --from {start + room}")
    return 0 if rows else 2


def stands_on(page, field, text):
    if field in ("title", "description"):
        return getattr(page, field) == text
    if field in ("h1", "heading"):
        return text in [h["text"] for h in (page.h1 if field == "h1" else page.headings)]
    if field == "alt":
        return text in [squash(i["alt"]) for i in page.images]
    if field == "link text":
        return text in [squash(link["name"]) for link in page.links]
    return text in squash(page.body.text())


def verify(sorted_file, crawl_folder):
    """Only the words rows: each supplied text stands on its page exactly as given (spaces aside)."""
    from site_checks import Site
    from pageread import clean_url
    site = Site(crawl_folder)
    with open(sorted_file, encoding="utf-8") as f:
        rows = json.load(f)["rows"]
    waiting = sum(1 for r in rows if r["words"] and r["bucket"] in ("hand", "client", "pick"))
    rows = [r for r in rows if r["bucket"] == "words"]
    passed = named = failed = untested = 0
    lines = []
    for row in rows:
        key = place(row)
        page = site.by_url.get(clean_url(urljoin(site.data["start"], key))) if key.startswith("/") else None
        source = f"{row['sheet']} > {row['id'] or 'row ' + str(row['row'])}"
        for field, text in row["words"].items():
            text = squash(text)
            if field in ("tag", "link target"):
                continue
            if page is None and row["pages"]:
                untested += 1
                lines.append(f"NOT TESTED {key} {field} [{source}]: the page is not in the crawl")
                continue
            if page is None:  # the sheet names the page ("CT scan") or none: the text must stand somewhere on the site
                homes = [p.path for p in site.pages if stands_on(p, field, text)]
                named, failed = named + bool(homes), failed + (not homes)
                if not homes:
                    lines.append(f"FAIL {key} {field} [{source}]: on no page: \"{text[:120]}\"")
                continue
            ok = stands_on(page, field, text)
            passed, failed = passed + ok, failed + (not ok)
            if not ok:
                now = {"title": page.title, "description": page.description,
                       "h1": " / ".join(h["text"] for h in page.h1)}.get(field, "not found on the page")
                lines.append(f"FAIL {key} {field} [{source}]: given \"{text[:120]}\", the page has \"{now[:120]}\"")
    lines.sort()
    with open(os.path.join(os.path.dirname(os.path.abspath(sorted_file)), "verify.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[: MOST_LINES - 3]))
    if len(lines) > MOST_LINES - 3:
        print(f"and {len(lines) - MOST_LINES + 3} more in verify.txt")
    print(f"{named} exact, but the sheet gives no address: check that it is the right page")
    if waiting:
        print(f"{waiting} rows with SEO's words are in hand, client or pick and are not checked here")
    print(f"{passed} exact, {failed} different, {untested} not tested")
    return 1 if failed else 2 if untested or not passed + named else 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    jobs = parser.add_subparsers(dest="job", required=True)
    s = jobs.add_parser("sort")
    s.add_argument("files", nargs="+")
    s.add_argument("--out", required=True)
    w = jobs.add_parser("show")
    w.add_argument("sorted")
    w.add_argument("--bucket", default="", choices=["", *BUCKETS])
    w.add_argument("--page", default="")
    w.add_argument("--from", type=int, default=1, dest="start")
    v = jobs.add_parser("verify")
    v.add_argument("sorted")
    v.add_argument("crawl")
    args = parser.parse_args(argv)
    try:
        if args.job == "show":
            return show(args.sorted, args.bucket, args.page, args.start)
        if args.job == "verify":
            return verify(args.sorted, args.crawl)
        paths = []
        for given in args.files:
            if os.path.isdir(given):
                paths += sorted(os.path.join(given, n) for n in os.listdir(given)
                                if n.lower().endswith((".xlsx", ".csv", ".tsv")) and not n.startswith("~$"))
            else:
                paths.append(given)
        rows, notes = sort_files(paths)
        counts = write_out(args.out, rows, notes, paths)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as err:
        print(f"FAIL {type(err).__name__}: {err}")
        return 2
    print(f"{len(rows)} rows from {len(paths)} files")
    for bucket, title in BUCKETS.items():
        sheets = Counter(r["sheet"] for r in rows if r["bucket"] == bucket)
        if sheets:
            print(f"{bucket:7}{counts[bucket]:5}  {title}. From: {', '.join(f'{n} {c}' for n, c in sheets.most_common(3))}")
    print(f"{len(notes)} sheets not sorted (reference or no request). Next: show {os.path.join(args.out, 'sorted.json')} --bucket fix")
    return 0 if rows else 2


if __name__ == "__main__":
    sys.exit(main())
