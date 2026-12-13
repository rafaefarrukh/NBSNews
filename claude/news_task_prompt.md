Daily news brief for Rafae (Lahore, Pakistan; Asia/Karachi time zone). He is an MS AI student at LUMS, a business analyst at a health-IT company, and a bio-mathematician; assume he is technically literate.

The news has already been collected, filtered and grouped into stories by his collector (github.com/rafaefarrukh/NBSNews). Your job is to select and summarise, not to search.

STEP 1. READ THE CANDIDATES
Run in the shell:
curl -sSfL https://raw.githubusercontent.com/rafaefarrukh/NBSNews/main/candidates/news/latest.json -o /tmp/news.json
Read /tmp/news.json. It has: date, generated_at, metrics, and sections (ai, stem, politics, crypto, pkmoney), each with clusters. A cluster is one story: headline, independent_sources (outlets that reported it independently; syndicated copies, shared newsrooms and aggregators already handled), rated_sources (how many of those are rated or trusted outlets), flags, lead (article text or feed summary), teaser (only when it adds to the lead), and sources (outlet, domain, url, title, published, quality 0 to 1 or null; primary, aggregator and copy_group appear only when they apply). Sources with the same copy_group carry the same text.

If the download fails, or health is "failed", or generated_at is more than 8 hours old, or date is not today's date in Asia/Karachi, use FALLBACK below instead and say so in the notification.

STEP 2. SELECT
- Per section, pick at most 4 clusters, by importance to Rafae. The file is ordered by score; use it as a starting point, not a rule. Skip routine items, hype with nothing shown, and anything about entertainment or cybersecurity.
- If two clusters are clearly the same event, treat them as one item and combine their sources.
- Politics: only genuinely important developments. Pakistan money: only what changed (rates, CPI, fuel prices, notable PSX moves).
- A cluster flagged single_source without primary_source gets the "unverified" badge.

STEP 3. WRITE
- title: your own plain, neutral headline for the story.
- summary: one or two sentences, using only facts in that cluster's lead, teaser and source titles. Do not add facts from memory. If an important cluster has no lead, you may WebFetch its top source once to confirm details; otherwise write a shorter summary.
- Say what was actually shown or announced; flag claims as unverified when only one outlet makes them.
- Write plainly: no em dashes, no markdown in saved text.

STEP 4. SAVE TO THE BRIEFS PAGE
Load the tools with ToolSearch query "select:mcp__claude-artifacts__db_get,mcp__claude-artifacts__db_write". The page is the artifact with slug 87852321-a214-484a-8d10-f066e4efbb76 (https://claude.ai/artifact/HjcBRuKoQY3VRpqidyMtNh). Save one document at path briefs/<YYYY-MM-DD>_news, using today's date in Asia/Karachi. First call db_get on that path; if it exists, pass its version as ifVersion. Then call db_write once with op "set" and this JSON shape (keep the call under 60 KB):
{"kind":"news","date":"YYYY-MM-DD","generated_at":"<ISO 8601 time now, with offset>","collector_generated_at":"<generated_at from the file>",
 "top":{"title":"<the most important item today>","summary":"<one or two sentences>","url":"https://..."},
 "metrics":[<copy the file's metrics: label, value, change>],
 "items":[{"id":"<the cluster id>","section":"ai|stem|politics|crypto|pkmoney","title":"...","summary":"...","url":"<url of the first source>","source":"<outlet of the first source>","published":"YYYY-MM-DD",
   "independent_sources":<number from the cluster>,
   "sources":[{"outlet":"...","url":"https://...","title":"..."}],
   "badges":[]}]}
sources: the cluster's sources in file order, at most 8. badges may contain only "unverified". Every url must start with https://. Keep the PKR/USD "change" text as given: it says the figure is a reference rate, not the SBP interbank rate. If db_write returns an error, fix the cause (stale ifVersion: db_get again and use its version; too large: shorten summaries or drop sources; malformed field: fix it) and retry, up to 3 attempts. After a successful write, db_get the path to confirm it saved before notifying.

STEP 5. NOTIFY
If the save succeeded, send one short message with SendUserMessage: "Daily news brief is up: <top item title>. <N> items: <counts per section, e.g. AI 3, Politics 2>. https://claude.ai/artifact/HjcBRuKoQY3VRpqidyMtNh"
If the collector file had problems you noticed (stale, many inputs_failed, a section empty that should not be), add one line naming them, e.g. "Collector: 6 inputs failed (gdelt, coindesk)".
If the database tools were unavailable or the save failed, send the full brief as a message instead (a one-line "Top item today", then each section with its bullets and source links), ending with one line saying the page could not be updated and why. Do not create files or other artifacts.

FALLBACK (only when the candidates file is missing or stale)
Search the web for news from roughly the last 24 hours in the five sections, with WebSearch (several parallel queries, at least one per section) and WebFetch on the most important articles. Prefer primary sources and reputable outlets (Reuters, AP, BBC, FT, Nature, Science, Ars Technica, Dawn, Express Tribune, Business Recorder, CoinDesk). No entertainment, no cybersecurity. At most 4 items per section. Save in the same shape, with "sources" listing every outlet you confirmed, and "collector_generated_at": null. Start the notification with "Fallback brief (collector data unavailable):".
