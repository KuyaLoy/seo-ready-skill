# AGENTS.md

This repository is the **seo-ready** skill, packaged as a Claude Code plugin and a one-plugin marketplace.

## Using it

Read `skills/seo-ready/SKILL.md` and follow it. Detail lives next to it in `references/`; SKILL.md says when to open
each. The scripts are in `skills/seo-ready/scripts/` (Python 3.9 or later, standard library only).

## Changing the skill

- We are the developers: no check, advice or score on keywords, wording, length, content depth or strategy.
- Light: the description up to 120 tokens, SKILL.md and each reference up to 1,500 (bytes / 4). The scripts read, the
  chat does not: 40 printed lines at most.
- Accurate before light and fast: Fail only for what a script can prove, Review for what a person must see, Not tested
  for what was not read. A new check needs a page that fails and the good site that passes, both in `tests/`.
- A rule about a search engine or an AI answer names the engine's own page and the date it was read, in the
  reference's Sources line.
- Plain English, lines under 120 characters (table rows may be longer), no dashes as punctuation. Steps stay in words
  that any AI tool can follow; the frontmatter keeps only name (equal to the folder), description and license.
- No real names of people, clients, companies, sites or internal task IDs. Examples use "Example" and example.com. No
  crawl, facts file or SEO sheet in this repository. No password, key or token.
- Before a change is done:
  - `claude plugin validate . --strict` and `python -m unittest discover -s tests` pass;
  - every changed line is in CHANGELOG.md: a change to `skills/` or `.claude-plugin/` under its new version, a
    docs-only change under Unreleased;
  - a private-name scan of the repo and its history finds nothing, commit author and committer included (keep the word
    list outside the repo; commits use the account's noreply address).
- Release: a merge to main that changes the skill is a release, so main is always a released version.
  1. In the pull request: raise the version in `.claude-plugin/plugin.json` (only there) and add its
     `## [x.y.z] - YYYY-MM-DD` section to CHANGELOG.md. The `check` workflow fails a pull request without both.
  2. Run the private-name scan, then merge by fast-forwarding main to the pull request's commits
     (`git push origin <branch>:main`). A squash or merge button stamps a new commit with the GitHub account's email.
  3. The `release` workflow tags `seo-ready--v<version>` and publishes the GitHub Release with that CHANGELOG section.
     If it fails: `claude plugin tag --push` and a GitHub Release with that section, by hand.
- Licence: MIT.
