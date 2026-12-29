# seo-ready

An Agent Skill (packaged as a Claude Code plugin) for the developer's side of SEO, AEO, GEO and AIO. It finds what an
SEO team would send back before the site goes live, and puts an SEO team's work in exactly as given.

- **Prevent, while you build:** a short list of what each template must have, then the script on the first page of each
  template (`--only`), so a mistake is fixed once and not on thirty pages.
- **Prevent, before go-live:** one read-only command checks the whole site: draft text left on a page or in its
  schema, phones, hours and prices that disagree, crawling and AI search bots, redirects, canonicals, sitemap,
  structured data, headings, links, images, authors and dates, forms, trackers. It prints a short summary; every
  finding goes to a file.
- **Fix:** an SEO audit sheet (.xlsx or .csv) is sorted by who can act on each row: ours, SEO's exact words, waiting for
  the client, or files that disagree. After the work it proves that each supplied text stands on its page as given.
- **Honest results:** Fail is proven, Review needs a person, a page that could not be read is never a pass.
- **Short:** one last run, one fix pass, one re-check. No loop.
- **Light:** the scripts read the pages and the sheets, not the chat.
- **Not in it:** keywords, wording, title length, content advice, scores and ranking promises. Those are the SEO team's.

## Requirements

An AI coding tool that reads Agent Skills and runs commands (Claude Code, Codex, Antigravity, Cursor, OpenCode...), and
Python 3.9 or later. Nothing else to install.

## Install

**Claude Code**, in a chat:

```
/plugin marketplace add KuyaLoy/seo-ready-skill
/plugin install seo-ready@seo-ready
```

Then turn on automatic updates (once): `/plugin` > Marketplaces > seo-ready > Enable auto-update. Or as a git clone
(updates with `git pull --ff-only`): clone this repository and link `skills/seo-ready/` into `~/.claude/skills/seo-ready`.

**Codex** (also Cursor and Devin Desktop): clone this repository and link `skills/seo-ready/` into
`~/.agents/skills/seo-ready`. **Antigravity:** link it into `~/.gemini/config/skills/seo-ready`. **OpenCode:**
`~/.config/opencode/skills/seo-ready`.

**claude.ai or the desktop app:** upload the release zip of `skills/seo-ready/` as a skill.

## Use

"Check this staging site before go-live: https://staging.example.com" or "Do this SEO audit file: audit.xlsx". The
scripts also run without an AI tool:

```
python skills/seo-ready/scripts/seo_check.py run http://localhost:3000 --only /a-page/ --out notes/t-1
python skills/seo-ready/scripts/seo_check.py run https://www.example.com --out notes/seo-1 --facts notes/facts.json
python skills/seo-ready/scripts/sort_sheet.py sort audit.xlsx --out notes/sheet
```

## Safety

The scripts only read. A live site is read one page every three seconds. Crawls, facts and sheets hold client data: keep
them in private notes, never in a repository or a web folder.

## Layout

| Path | What |
|---|---|
| `skills/seo-ready/SKILL.md` | the two modes, step by step |
| `skills/seo-ready/references/` | the build rules, then one short file per area: what is right, the usual fix, the official source |
| `skills/seo-ready/scripts/` | the crawler, the checks, the sheet sorter |
| `skills/seo-ready/assets/facts.example.json` | the facts file to start from |
| `tests/` | a small good site, one fault per check, and test sheets |

## Credits and licence

MIT. The structure follows
[usmansharjeel619/seo-aeo-geo-skill](https://github.com/usmansharjeel619/seo-aeo-geo-skill) (MIT).
