"""Fix mode: a small workbook made here, one row for every bucket, and the check that the words went in exactly."""
import contextlib
import csv
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "skills", "seo-ready", "scripts")]
sys.dont_write_bytecode = True

import fixture_site as fx  # noqa: E402
import sort_sheet  # noqa: E402

LONG_NOTE = "Read on 5 January 2026. A long note under the title, as the SEO team's files have it, is never a header row."
FINDINGS = ["ID", "Priority", "Area", "Page", "Finding", "What to do", "Suggested owner", "Confirm first", "Status"]


def workbook(path, sheets, merged=()):
    """sheets: {name: rows}. Empty cells are left out of the file, the way Excel does it. merged: ranges of the first sheet."""
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>' + "".join(
            f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)) + "</Relationships>")
        shared = []
        for i, rows in enumerate(sheets.values(), 1):
            out = []
            for r, row in enumerate(rows, 1):
                cells = ""
                for c, value in enumerate(row):
                    if value != "":
                        shared.append(value)
                        cells += f'<c r="{chr(65 + c)}{r}" t="s"><v>{len(shared) - 1}</v></c>'
                out.append(f'<row r="{r}">{cells}</row>')
            z.writestr(f"xl/worksheets/sheet{i}.xml", f'<worksheet xmlns="{main}"><sheetData>{"".join(out)}</sheetData>'
                       + "<mergeCells>" * bool(merged and i == 1) + "".join(f'<mergeCell ref="{m}"/>' for m in merged if i == 1)
                       + "</mergeCells>" * bool(merged and i == 1) + "</worksheet>")
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}">' + "".join(
            f'<si><t xml:space="preserve">{escape(t)}</t></si>' for t in shared) + "</sst>")


def quiet(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = sort_sheet.main(list(args))
    return code, out.getvalue()


class Sorting(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.at = lambda name: os.path.join(self.folder.name, name)

    def tearDown(self):
        self.folder.cleanup()

    def sort(self, **books):
        for name, sheets in books.items():
            workbook(self.at(name + ".xlsx"), sheets)
        code, said = quiet("sort", *[self.at(n + ".xlsx") for n in books], "--out", self.at("out"))
        self.assertEqual(0, code, said)
        self.assertLessEqual(len(said.splitlines()), 40)
        with open(self.at("out/sorted.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data["rows"], data["not_sorted"]

    def one(self, sheet, header, row):
        return self.sort(book={sheet: [["Title"], [LONG_NOTE], [], header, row]})[0][0]

    def test_every_bucket(self):
        for bucket, row in {
            "fix": ["F1", "High", "Links", "/eye-test/", "Broken link", "Repair the link", "Web team", "", "Open"],
            "client": ["F2", "High", "Hours", "/", "Hours differ", "Set the hours", "Web team", "Opening hours", "Open"],
            "seo": ["F3", "High", "Copy", "/", "Thin intro", "Rewrite the intro", "Content", "", "Open"],
            "hand": ["F4", "High", "Other", "/", "Something odd", "Think about it", "", "", "Open"],
            "done": ["F5", "High", "Links", "/", "Broken link", "Repair the link", "Web team", "", "Done"],
            "words": ["F6", "High", "Headings", "/", "Vague heading", 'Change the heading to "Our rooms"', "Web editor", "", "Open"],
        }.items():
            with self.subTest(bucket=bucket):
                self.assertEqual(bucket, self.one("Findings", FINDINGS, row)["bucket"])

    def test_the_owner_client_wins_over_ours_and_seo(self):
        row = ["F1", "High", "Links", "/", "x", "Repair the link", "Web team + Clinical lead", "", "Open"]
        self.assertEqual("client", self.one("Findings", FINDINGS, row)["bucket"])

    def test_web_editor_is_ours_unless_it_asks_for_new_words(self):
        row = ["F1", "High", "Links", "/", "x", "Repair the link", "Web editor", "", "Open"]
        self.assertEqual("fix", self.one("Findings", FINDINGS, row)["bucket"])
        row[5] = "Rewrite this paragraph"
        self.assertEqual("seo", self.one("Findings", FINDINGS, row)["bucket"])

    def test_no_sign_off_needed_does_not_hold_a_row(self):
        row = ["F1", "High", "Links", "/", "x", "Repair the link", "Web team", "None", "Open"]
        self.assertEqual("fix", self.one("Findings", FINDINGS, row)["bucket"])

    def test_header_in_another_row_a_repeated_header_and_empty_cells(self):
        rows, _ = self.sort(book={"New metadata": [
            ["Title"], [LONG_NOTE], [], [], [], [], [], ["Page", "Length", "New title", "Length", "New description", "Owner"],
            ["/eye-test/", "", "Eye test in Sampletown", "", "", "SEO"]]})
        self.assertEqual({"title": "Eye test in Sampletown"}, rows[0]["words"])
        self.assertEqual(("words", ["/eye-test/"], "SEO"), (rows[0]["bucket"], rows[0]["pages"], rows[0]["owner"]))

    def test_the_words_stay_as_typed(self):
        typed = "Caf\u00e9 & more:  \u201cEye test\u201d <today>"
        rows, _ = self.sort(book={"New metadata": [["Page", "New title"], ["/", typed]]})
        self.assertEqual(typed, rows[0]["words"]["title"])

    def test_only_real_words_can_be_pasted(self):
        """An order, a blank, a mix or a description in a "suggested wording" cell never lands in the words bucket."""
        for cell, bucket, words in [
            ("Remove both items until it is confirmed", "hand", {}),
            ("Repair the broken link", "fix", {}),
            ("Add the ramp photo to the footer", "fix", {}),
            ("Remove both. Add: \u201cSome visits take longer\u201d", "hand", {}),
            ("\u201cOpen daily\u201d on every page", "hand", {}),
            ("\u201cOpen daily\u201d", "words", {"text": "Open daily"}),
            ("The approved disclosure", "hand", {}),
            ("Wait: [XX] minutes", "client", {"text": "Wait: [XX] minutes"}),
            ("We opened in (month)", "client", {"text": "We opened in (month)"}),
            ("Ask us anything", "words", {"text": "Ask us anything"}),
        ]:
            with self.subTest(cell=cell):
                row = self.one("Findings", ["ID", "Page", "Suggested text"], ["F1", "/", cell])
                self.assertEqual((bucket, words), (row["bucket"], row["words"]))
        self.assertEqual("hand", self.one("Site-wide style", ["ID", "Page", "Suggested text"], ["F1", "/", "Eye test"])["bucket"])

    def text(self, cell, header="Suggested text", sheet="Findings"):
        row = self.one(sheet, ["ID", "Page", header], ["F1", "/", cell])
        return row["bucket"], row["words"]

    def test_a_note_or_a_blank_is_never_words(self):
        for cell in ["TBD", "TBA", "Pending", "remove this title", "Please remove", "Awaiting client", "Client to supply", "To be written", "?",
                     "Should be shorter", "Needs a location", "Ensure the suburb is in it", "Consider a question", "We recommend a new one",
                     "Insert suburb here", "See note", "Same"]:
            for header in ("New title", "Suggested text"):
                with self.subTest(cell=cell, header=header):
                    self.assertEqual({}, self.text(cell, header)[1])
        for cell in ["____", "XX", "Dentist in {City}", "Dentist in <suburb>", "Dentist in [suburb]"]:
            with self.subTest(cell=cell):
                self.assertEqual("client", self.text(cell, "New title")[0])
        for cell in ["Not applicable", "OK as is", "Good", "Keep"]:
            with self.subTest(cell=cell):
                self.assertEqual({}, self.text(cell, "New title")[1])

    def test_real_words_that_look_like_a_note_or_an_order_stay_words(self):
        for header, cell in [("New title", "Split System Installation Sydney | Acme"), ("New title", "Point Cook Dentist | Acme"),
                             ("New title", "Repair Services in Austin | Acme"), ("New title", "Fix Blocked Drains Fast | Acme"),
                             ("New heading", "Need an eye test this week?"), ("New heading", "How to send us your form"),
                             ("Suggested text", "Please call us before you come."), ("Suggested text", "Fees are set before launch.")]:
            with self.subTest(cell=cell):
                self.assertEqual(("words", [cell]), (self.text(cell, header)[0], list(self.text(cell, header)[1].values())))

    def test_an_order_in_a_title_cell_is_shown_not_dropped(self):
        rows, _ = self.sort(book={"New metadata": [["Page", "New title", "New description"], ["/", "Shorten this title", "Eye tests every day."]]})
        self.assertEqual(("hand", {"description": "Eye tests every day."}), (rows[0]["bucket"], rows[0]["words"]))
        said = quiet("show", self.at("out/sorted.json"))[1]
        self.assertIn("Eye tests every day.", said)
        self.assertIn("Shorten this title", said)

    def test_a_quote_in_a_request_is_words_only_in_a_plain_order(self):
        for todo, bucket in [('Change the title to "Best eye test"', "words"), ('Do not change the title to "Best eye test"', "hand"),
                             ('Add an internal link to "Eye tests"', "hand"), ('Keep one page and cut the heading to "How it works" or merge', "hand")]:
            with self.subTest(todo=todo):
                row = self.one("Findings", ["ID", "Page", "What to do"], ["F1", "/", todo])
                self.assertEqual((bucket, bucket == "words"), (row["bucket"], bool(row["words"])))
        self.one("Findings", ["ID", "Page", "What to do"], ["F1", "/", 'Change the title to "Best eye test"'])
        self.assertIn('it says: Change the title to "Best eye test"', quiet("show", self.at("out/sorted.json"))[1])

    def test_only_our_own_team_releases_a_held_row(self):
        for value, bucket in [("Web team", "words"), ("Web team and developer", "words"), ("Is it still offered?", "client"),
                              ("Price on the website differs", "client")]:
            with self.subTest(value=value):
                row = self.one("Findings", ["ID", "Page", "Suggested text", "Confirm first"], ["F1", "/", "Eye tests every day.", value])
                self.assertEqual(bucket, row["bucket"])

    def test_header_names(self):
        for header, role in {"Recommended Meta Title": "title", "Optimised title tag": "title", "Title (new)": "title", "Final SEO title": "title",
                             "New page title": "title", "Proposed Meta Description": "description", "Revised H1": "h1"}.items():
            with self.subTest(header=header):
                self.assertEqual("words:" + role, sort_sheet.role_of(header))
        self.assertEqual(["", "old"], [sort_sheet.role_of(h) for h in ("Meta Title", "Current title")])

    def test_a_plain_title_column_waits_for_a_person_and_an_unread_column_is_named(self):
        rows, _ = self.sort(book={"List": [["URL", "Meta Title", "Meta Description"], ["/", "Eye tests", "Every day."]]})
        self.assertEqual(("hand", {"title": "Eye tests", "description": "Every day."}), (rows[0]["bucket"], rows[0]["words"]))
        _, notes = self.sort(book={"List": [["Page", "New title", "Hero text B"], ["/", "Eye tests", "x"]]})
        self.assertIn("column Hero text B is not read", notes[0])

    def test_the_final_text_wins_over_the_draft(self):
        for draft, final, bucket, words in [("First.", "Last.", "words", "Last."), ("First.", "", "hand", "First."), ("", "Last.", "words", "Last.")]:
            with self.subTest(draft=draft, final=final):
                row = self.one("Findings", ["ID", "Page", "Draft text", "Final text"], ["F1", "/", draft, final])
                self.assertEqual((bucket, words), (row["bucket"], row["words"]["text"]))
        row = self.one("Findings", ["ID", "Page", "New text", "Suggested wording"], ["F1", "/", "One.", "Two."])
        self.assertEqual("hand", row["bucket"])

    def test_a_merged_page_cell_belongs_to_every_row(self):
        table = [["Page", "Fix"], ["/a/", "Repair the link"], ["", "Repair the menu"], ["", "Repair the footer"], ["/b/", "Repair the link"]]
        workbook(self.at("m.xlsx"), {"Findings": table}, merged=["A2:A4"])
        rows, _ = sort_sheet.sort_files([self.at("m.xlsx")])
        self.assertEqual([["/a/"], ["/a/"], ["/a/"], ["/b/"]], [r["pages"] for r in rows])
        workbook(self.at("m.xlsx"), {"Findings": table})  # not merged, only left empty
        rows, _ = sort_sheet.sort_files([self.at("m.xlsx")])
        self.assertEqual(["fix", "hand", "hand", "fix"], [r["bucket"] for r in rows])
        self.assertIn("the one above it is /a/", rows[1]["why"])

    def test_status_live_hides_no_new_words(self):
        self.assertEqual("words", self.one("Titles", ["Page", "New title", "Status"], ["/", "Eye tests", "Live"])["bucket"])
        self.assertEqual("done", self.one("Titles", ["Page", "New title", "Status"], ["/", "Eye tests", "Done"])["bucket"])
        self.assertEqual("done", self.one("Findings", ["Page", "Fix", "Status"], ["/", "Repair the link", "Live"])["bucket"])

    def test_addresses_without_http(self):
        for cell in ("www.example.com/about/", "example.com/about/", "https://www.example.com/about", "/about/"):
            with self.subTest(cell=cell):
                self.assertEqual((["/about/"], "/about/"), (sort_sheet.paths_in(cell), sort_sheet.page_key(cell)))

    def test_line_breaks_in_a_quoted_cell_stay(self):
        self.assertEqual({"text": "One.\n\nTwo."}, self.text("\u201cOne.\n\nTwo.\u201d")[1])

    def test_csv_as_excel_saves_it(self):
        rows = [["Page", "New title"], ["/a/", "Caf\u00e9, open \u2013 daily"]]
        for name, mark, code in [("a", ",", "utf-8-sig"), ("b", ";", "cp1252"), ("c", "\t", "utf-16"), ("d", ",", "utf-8")]:
            with self.subTest(code=code, mark=mark):
                with open(self.at(name + ".csv"), "w", encoding=code, newline="") as f:
                    csv.writer(f, delimiter=mark).writerows(rows)
                found, _ = sort_sheet.sort_files([self.at(name + ".csv")])
                self.assertEqual([{"title": rows[1][1]}], [r["words"] for r in found])

    def test_a_broken_file_is_named(self):
        with open(self.at("broken.xlsx"), "wb") as f:
            f.write(b"not a workbook")
        code, said = quiet("sort", self.at("broken.xlsx"), "--out", self.at("out"))
        self.assertEqual(2, code)
        self.assertIn("broken.xlsx", said)

    def test_two_files_two_titles_seo_picks(self):
        rows, _ = self.sort(a={"New metadata": [["Page", "New title"], ["https://www.example.com/eye-test/", "One"], ["/hearing-test/", "Same day scans"]]},
                            b={"Titles": [["Page", "New title"], ["/eye-test/", "Two"], ["/hearing-test/", "Same day scans"]]})
        self.assertEqual({"/eye-test/": {"pick"}, "/hearing-test/": {"words"}},
                         {p: {r["bucket"] for r in rows if r["pages"] == [p]} for p in ("/eye-test/", "/hearing-test/")})

    def test_draft_text_and_conflicts_wait_for_the_client(self):
        self.assertEqual("client", self.one("Placeholder text", ["Page", "Text now", "Fix"], ["/", "x", "Remove it"])["bucket"])
        self.assertEqual("client", self.one("Fix list", ["Page", "Finding", "Live wording found"], ["/", "F1", "Opening [TBC]"])["bucket"])
        self.assertEqual("client", self.one("Contradictions", ["Topic", "Fix"], ["Hours", "Use one"])["bucket"])

    def test_a_cell_that_names_a_row_elsewhere_is_filled_in(self):
        rows, _ = self.sort(book={"Findings": [["ID", "Finding", "Page", "Fix"], ["F01", "Broken link", "/", "R01"]],
                                  "Recommendations": [["ID", "Recommendation", "Owner"], ["R01", "Repair the link", "Web team"]]})
        self.assertEqual(("fix", "R01: Repair the link"), (rows[0]["bucket"], rows[0]["todo"]))

    def test_reference_sheets_are_named_not_lost(self):
        rows, notes = self.sort(book={"Summary": [["Finding", "Fix"], ["a", "b"]], "Findings": [["Finding", "Fix"], ["a", "b"]]})
        self.assertEqual(1, len(rows))
        self.assertIn("Summary: reference, 2 rows not sorted", notes[0])

    def test_show_groups_the_same_request_and_stays_short(self):
        self.sort(book={"Findings": [FINDINGS] + [[f"F{i}", "High", "Links", f"/p{i}/", "x", "Repair the link", "Web team", "", ""]
                                                 for i in range(60)]
                        + [[f"G{i}", "High", "Links", "/", "x", f"Repair link {i}", "Web team", "", ""] for i in range(60)]})
        code, said = quiet("show", self.at("out/sorted.json"), "--bucket", "fix")
        self.assertEqual(0, code)
        self.assertIn("fix 60x", said)
        self.assertLessEqual(len(said.splitlines()), 40)
        self.assertIn("more: --from 39", said)

    def test_verify_exact_and_different(self):
        site, pages = fx.good_site()
        fx.save(self.at("crawl"), site, pages)
        self.sort(book={"New metadata": [["Page", "New title", "New H1"], ["/eye-test/", "Eye test in Sampletown | Example Clinic", "Eye test in Sampletown"]]})
        self.assertEqual(0, quiet("verify", self.at("out/sorted.json"), self.at("crawl"))[0])
        self.sort(book={"New metadata": [["Page", "New title"], ["/eye-test/", "Eye Test in Sampletown | Example Clinic"], ["/gone/", "A"]]})
        code, said = quiet("verify", self.at("out/sorted.json"), self.at("crawl"))
        self.assertEqual(1, code)
        self.assertIn("FAIL /eye-test/ title", said)
        self.assertIn("NOT TESTED /gone/", said)


if __name__ == "__main__":
    unittest.main()
