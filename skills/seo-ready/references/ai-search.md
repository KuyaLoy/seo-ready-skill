# AI answers: AEO, GEO and AIO

Three names for one aim: AEO (answer boxes and voice), GEO (ChatGPT, Perplexity, Claude, Copilot), AIO (Google's AI
Overviews and AI Mode). For a developer they come down to: the bots may read the page, the answer is in the HTML, and
the facts agree everywhere. There is no secret file or tag.

## Ours to build
1. **Crawlable:** the `crawlers` check. Search bots allowed, no `nosnippet` or `max-snippet:0` unless the client wants
   it.
2. **In the raw HTML:** answers, prices, hours and tables are text, not pictures or script output. Closed accordions
   count.
3. **Findable parts:** each question is a heading, its answer comes right after it. SEO writes both.
4. **One version of each fact** on the page, in the schema and in the share tags: the `facts-*` checks.
5. **Who and when:** real author, visible dates, sources as links beside the claim, as SEO supplies them.
6. **IndexNow** (Bing): the SEO plugin or CDN has a switch. It tells Bing about new, changed and removed pages.

## The bots
| Company | Search and answers | A user's own request | Training |
|---|---|---|---|
| OpenAI | OAI-SearchBot | ChatGPT-User | GPTBot |
| Perplexity | PerplexityBot | Perplexity-User | none |
| Anthropic | Claude-SearchBot | Claude-User | ClaudeBot |
| Google | Googlebot | | Google-Extended (no effect on Search or AI Overviews) |
| Microsoft | Bingbot | | page tags, see below |

Blocking a training bot is the client's choice and does not hide the site from that company's search. A firewall or
CDN can block bots that robots.txt allows: look at its bot settings and test with the bot's user agent.

## Google AI Overviews and AI Mode
- Needs: indexed, may show a snippet, and the site is included under "Search generative AI" in Search Console (it is
  by default). That switch belongs to the client and SEO: name it, do not change it.
- Google says no special schema, AI file or Markdown copy is needed, and that it ignores `llms.txt`. We do not add one
  unless SEO's task asks for it.
- To keep a part out: `data-nosnippet`. Google-Extended does not do it.

## Microsoft Copilot
`noarchive` and `nocache` limit AI use only until 1 March 2027. From 1 February 2027 Bing reads `ai-training` and
`ai-grounding` instead. A site that uses the old tags for this needs a change.

## Not in this skill
"Citability" scores, brand mentions, word counts, prompts to test rankings: SEO's side, or not proven.

## Sources (read 2026-12-29)
developers.google.com/search/docs/fundamentals/ai-optimization-guide and .../gen-ai-controls ;
developers.google.com/crawling/docs/google-extended ; developers.openai.com/api/docs/bots ; docs.perplexity.ai
(crawlers) ; support.claude.com/en/articles/8896518 ; bing.com/webmasters/help : webmaster guidelines,
new-ai-preferences-2t1cc16d ; bing.com/indexnow
