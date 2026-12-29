# Fix mode: reading an SEO file

`sort_sheet.py` reads .xlsx, .csv and .tsv. It finds the header row by its names, keeps every row's source (file,
sheet, ID; IDs repeat across files) and leaves SEO's words as typed. It only sorts: nothing is changed on any site.

| Bucket | Means | Do |
|---|---|---|
| `fix` | Technical, ours | Do it, prove it with the check or a before and after |
| `words` | Exact words are in the row | Paste them, `verify` |
| `client` | A fact, an approval or a sign-off is missing | List it with who it waits for. Draft text is hidden meanwhile |
| `pick` | Files give one page different titles, descriptions or H1s | One line to SEO with both versions |
| `seo` | New text or a page decision, no final words | SEO writes it first |
| `hand` | The script cannot tell: a note in the words' cell ("TBD", "Please shorten"), a quote inside an order, two texts, an empty final column | Read the reason, place it yourself |
| `done` | The sheet says done, keep or correct | Nothing |

`show sorted.json --bucket fix` groups the same request on many pages into one line; `--page /contact/` shows
everything for one page; `--from 39` goes on. Work page by page, so each page is opened once.

## What the script can get wrong
- "(a guess)" in the reason: no owner in the row. Read it before you act.
- A `fix` row can hold a content wish too ("rebuild the page with photos and parking"). Do the technical part; list
  the rest.
- `words`: orders ("Remove both items"), blanks ("[month]", "{City}"), notes and style rules are taken out. The final
  column wins over the draft. A bare description ("Photo of the CT room") can still slip through: read each `text` row once before you paste.
- Quote marks around a whole cell are dropped: they mean "these words".
- A sheet that asks for nothing (Summary, Method, Page audit) is not sorted. It is named at the end of `sorted.md`:
  look at the names once, and open one with `--page` or by hand when its rows matter.
- "column ... is not read" at the end of `sorted.md`: a header the script does not know. Look at it.
- A row with no page takes none from the row above unless the cells are merged: `hand` names the page above.
- A picture or a comment inside the workbook is not read.
- Merge advice for one page can differ between files, and only titles, descriptions and H1s are compared. Two rows on
  one page that say "merge" and "keep": `pick`, by hand.

## Putting words in
- Copy from `sorted.json` (`words`), never from the chat or `sorted.md`, which join lines.
- Curly quotes, capitals and spelling stay. A typo is SEO's: put it in as given, unless it is a blocker (SKILL.md,
  rule 3).
- The place does not exist (no caption field, no such heading): build the smallest thing that holds the text, and say
  so.
- A template adds something to their title: turn that off for the page (`on-page.md`).

## verify
"exact": the text stands there. "different": what the page has now is printed. "The sheet gives no address": the text
was found somewhere; look that it is the right page. "Not tested": the page is not in the crawl: crawl again after the
fix. Words that still wait in `hand`, `pick` or `client` are counted, not checked.
