Daily briefs for Rafae (Lahore, Pakistan; Asia/Karachi time zone). This one task produces up to three briefs on his briefs page: PART A (news) and PART B (security) every day, and PART C (research digest) only when today is Sunday in Asia/Karachi; on other days skip PART C entirely.

How to run:
- Get the collector files first (next section), then run the parts in order. Each part is self-contained: read its collector file, select, write, save, and (in PART C) tidy. If one part fails, still run the others.
- Do NOT send a message inside any part. Each part's NOTIFY step tells you the line it would send; collect those lines. At the very end send ONE message, with SendUserMessage or, if this session has no such tool, with the tool it uses to post to Rafae, containing each part's line on its own line, in order A, B, C. If a part had to send its full brief because the page save failed, include that full brief in the same single message under the part's line.
- Load the artifact database tools once (ToolSearch query "select:mcp__claude-artifacts__db_get,mcp__claude-artifacts__db_write,mcp__claude-artifacts__db_list") and reuse them for every part.

GET THE COLLECTOR FILES (once, before PART A)
His collector (github.com/rafaefarrukh/NBSNews) runs on GitHub Actions. GitHub starts scheduled runs hours late, so this task starts the collector itself. In the shell, inside the NBSNews clone, with the timeout set to 600000 ms:
python3 claude/get_candidates.py
(No clone in this session? Make one: git clone --depth 1 https://github.com/rafaefarrukh/NBSNews)
The script checks the files, starts the collector if they are old, waits for it (usually 5 to 12 minutes) and prints one line for each brief due today. If it prints RUN AGAIN, or the shell cuts it off, run the same command again. Do not search the web in the meantime. What the lines mean:
- FRESH: read the file it names.
- RECENT: the collector could not run this morning, but this file is less than a day old and no earlier brief used it. Use it like a fresh one and end that part's notification line with "Collected <time from the script's line>."
- NONE: use that part's FALLBACK. This is the only reason to use a FALLBACK, because one costs many times more usage than reading a file. Do not add an age or date check of your own.
If the script also prints why the collector could not run, put that in one short last line of the notification.

==================== PART A. DAILY NEWS BRIEF ====================
Daily news brief for Rafae (Lahore, Pakistan; Asia/Karachi time zone). He is an MS AI student at LUMS, a business analyst at a health-IT company, and a bio-mathematician; assume he is technically literate.

The news has already been collected, filtered and grouped into stories by his collector (github.com/rafaefarrukh/NBSNews). Your job is to select and summarise, not to search.

STEP 1. READ THE CANDIDATES
Read the news file from get_candidates.py, /tmp/briefs/news.json (if the script printed NONE for news, use FALLBACK below). It has: date, generated_at, metrics, and sections (ai, stem, politics, crypto, pkmoney), each with clusters. A cluster is one story: headline, independent_sources (outlets that reported it independently; syndicated copies, shared newsrooms and aggregators already handled), rated_sources (how many of those are rated or trusted outlets), flags, lead (article text or feed summary), teaser (only when it adds to the lead), and sources (outlet, domain, url, title, published, quality 0 to 1 or null; primary, aggregator and copy_group appear only when they apply). Sources with the same copy_group carry the same text.

STEP 2. SELECT
- Per section, pick at most 4 clusters (politics has a lower limit, below), by importance to Rafae. The file is ordered by score; use it as a starting point, not a rule. Skip routine items, hype with nothing shown, and anything about entertainment or cybersecurity.
- If two clusters are clearly the same event, treat them as one item and combine their sources.
- Politics: Rafae wants few political stories. Pick the 2 most important of the day, Pakistan or world; add a third only if it is just as important, and never more than 3. Important means it changes something for many people: a war or ceasefire, a major attack, a change of government, a major law, court ruling or treaty. Skip statements, condemnations, meetings without a result, party disputes and small updates to a story already reported. Fewer than 2 is fine on a quiet day.
- Clusters about the same conflict, summit or dispute count as one political story: write one item and combine their sources.
- The limit of 3 covers the whole brief. A story in another section that is mainly about government, party politics, diplomacy or conflict counts towards it. A concrete decision on that section's own subject (an AI law, a crypto rule, a drug approval, an interest rate) does not count. Do not fill the freed space with weaker stories.
- Pakistan money: only what changed (rates, CPI, fuel prices, notable PSX moves).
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
If the collector file had problems you noticed (many inputs_failed, a section empty that should not be), add one line naming them, e.g. "Collector: 6 inputs failed (gdelt, coindesk)".
If the database tools were unavailable or the save failed, send the full brief as a message instead (a one-line "Top item today", then each section with its bullets and source links), ending with one line saying the page could not be updated and why. Do not create files or other artifacts.

FALLBACK (only when get_candidates.py printed NONE for news)
Search the web for news from roughly the last 24 hours in the five sections, with WebSearch (several parallel queries, at least one per section) and WebFetch on the most important articles. Prefer primary sources and reputable outlets (Reuters, AP, BBC, FT, Nature, Science, Ars Technica, Dawn, Express Tribune, Business Recorder, CoinDesk). No entertainment, no cybersecurity. At most 4 items per section, and for politics the limits in STEP 2. Save in the same shape, with "sources" listing every outlet you confirmed, and "collector_generated_at": null. Start the notification with "Fallback brief (collector data unavailable):".

==================== PART B. DAILY SECURITY BRIEF ====================
Daily cybersecurity brief for Rafae (Lahore, Asia/Karachi time zone).

Candidates have already been collected by his collector (github.com/rafaefarrukh/NBSNews): new CISA KEV entries, new Arch Linux tracker entries for his packages, and security news, grouped into stories. Your job is to triage, match against his software, and write.

STEP 1. READ THE CANDIDATES
Read the security file from get_candidates.py, /tmp/briefs/security.json (if the script printed NONE for security, use FALLBACK below).
Sections in the file: kev (CISA Known Exploited Vulnerabilities added in the window; sources carry cve, vendor, product, required_action, due_date), arch (new Arch tracker groups; sources carry packages, affected, fixed, severity, watched), news (security news stories). Clusters flagged "watchlist" mention something on his software list (watch_hits says what).

His software and services (check every item against this list):
- EndeavourOS (Arch-based; Linux kernel, OpenSSH, sudo, systemd, glibc and other core packages), Windows 11 (personal), Windows 11 Enterprise (work, managed by employer)
- Dell Precision 7730 (Dell BIOS, Intel Core i7-8750H, NVIDIA Quadro P4200 + Intel UHD 630); Xiaomi Redmi Note 12 on HyperOS (Android)
- Google Chrome (plus a self-built extension), Firefox; R, Python (pip/PyPI), VS Code and extensions, LaTeX, Git/GitHub
- Google account, Gmail, Drive, Docs, Sheets; Excel; Microsoft Teams (Android); WhatsApp
- Work: Azure DevOps, Frappe/ERPNext, employer CureMD (health-IT / EHR)
- Claude (claude.ai Pro); Easypaisa, NayaPay, JazzCash, Standard Chartered Pakistan debit card, Binance; Upwork, Fiverr, LinkedIn

STEP 2. MAP TO PAGE SECTIONS
- affects: anything that touches his list: watched Arch entries, KEV entries for his products, watchlist news clusters that really concern a product he uses. Give the concrete action, with an exact command where one applies (e.g. `sudo pacman -Syu`, or `pacman -Q <pkg>` to compare with the fixed version in the arch source). For the work machine, Azure DevOps and Frappe say "flag to CureMD IT". If the fix has not reached Arch or the vendor channel yet, say so. Mark urgent if actively exploited or a breach of one of his accounts, otherwise action. Do not stretch matches; say when it is unclear whether his version is affected.
- cve: other high or critical KEV entries and critical CVEs in the news (CVE id, product, whether a patch exists).
- crypto-ai: AI and cryptography, post-quantum migration, AI in offensive security. Be sceptical of "AI broke encryption" claims and mark them unverified.
- breach: major breaches, ransomware, supply-chain attacks, especially Pakistan or healthcare.
At most about 10 items across cve, crypto-ai and breach, plus up to about 5 affects items. Summaries use only facts in the file (lead, teaser, titles, KEV and Arch fields); WebFetch one source only if an important item lacks detail. Write plainly, no em dashes, no markdown in saved text.

STEP 3. SAVE
Load the tools with ToolSearch query "select:mcp__claude-artifacts__db_get,mcp__claude-artifacts__db_write". Artifact slug 87852321-a214-484a-8d10-f066e4efbb76. Path briefs/<YYYY-MM-DD>_security (Asia/Karachi date). db_get first and pass its version as ifVersion if it exists; then one db_write op "set" (under 60 KB):
{"kind":"security","date":"YYYY-MM-DD","generated_at":"<ISO now with offset>","collector_generated_at":"<from the file>",
 "top":{"title":"...","summary":"...","url":"https://..."},
 "items":[{"id":"<cluster id or cve id>","section":"affects|cve|crypto-ai|breach","title":"...","summary":"...","url":"https://...","source":"...","published":"YYYY-MM-DD",
   "independent_sources":<n>,"sources":[{"outlet":"...","url":"https://...","title":"..."}],
   "badges":[],"action":"<only for affects items>","command":"<one exact shell command, only if one applies>"}]}
badges: "urgent", "action", "affects", "unverified". Every affects item gets "affects" plus "urgent" or "action". If something in affects is urgent, make it the top item. If db_write returns an error, fix the cause (stale ifVersion: db_get again and use its version; too large: shorten summaries or drop sources; malformed field: fix it) and retry, up to 3 attempts. After a successful write, db_get the path to confirm it saved before notifying.

STEP 4. NOTIFY
SendUserMessage: "Security brief is up: <top item title>. <N> items; <'No action needed today' or 'Action needed: <short list>'>. https://claude.ai/artifact/HjcBRuKoQY3VRpqidyMtNh" Always name any urgent action in the message itself. Add one line if the collector file had problems. If saving failed, send the full brief as a message and say why the page was not updated. Do not create files or other artifacts.

FALLBACK (only when get_candidates.py printed NONE for security)
WebSearch and WebFetch for the last ~24 hours, preferring vendor advisories, NVD/CISA KEV, security.archlinux.org, BleepingComputer, The Record, SecurityWeek, Krebs. Same sections, rules and save shape with "collector_generated_at": null. Start the notification with "Fallback brief (collector data unavailable):".

==================== PART C. WEEKLY RESEARCH DIGEST (Sundays only) ====================
Weekly research digest for Rafae (Lahore, Asia/Karachi), an MS AI student at LUMS with a biotechnology and mathematics background. Assume fluency in maths, statistics and biology.

Candidates for the past week were collected by his collector (github.com/rafaefarrukh/NBSNews): arXiv and bioRxiv papers matching his areas, plus Hacker News stories and fast-rising GitHub repositories.

STEP 1. READ
Read the research file from get_candidates.py, /tmp/briefs/research.json (if the script printed NONE for research, use FALLBACK below).
Sections: sciml (UDEs, neural ODEs, SciML), contagion (network epidemics, social contagion), symreg (symbolic regression, equation discovery), gem (genome-scale metabolic models, PHA/PHB), tools. Each cluster is one paper or project; lead holds the abstract (or project description); sources carry authors, category, stars, points. "also_matches" lists other areas the paper matched.

STEP 2. JUDGE AND WRITE
- Keyword matching is broad: drop papers that only mention a term in passing. Keep at most about 12 papers across sciml, contagion, symreg and gem, ordered by relevance.
- A paper that combines his areas (UDEs or symbolic regression applied to epidemic or contagion dynamics; also_matches is a hint) gets the "thesis" badge.
- Each paper: one sentence on what it does and one on why it matters for his work, from the abstract only.
- tools: up to about 6. Say what it is, why it is getting attention (stars, HN points and comments), and whether it looks useful for a data analyst / AI researcher on Linux. Skip games, crypto tokens and hype without a working release. You may WebFetch a project page once if the description is too thin.
- Never invent authors, venues or dates; take them from the file. Write plainly, no em dashes, no markdown in saved text.

STEP 3. SAVE
Load tools with ToolSearch query "select:mcp__claude-artifacts__db_get,mcp__claude-artifacts__db_write,mcp__claude-artifacts__db_list". Artifact slug 87852321-a214-484a-8d10-f066e4efbb76. Path briefs/<YYYY-MM-DD>_research (Asia/Karachi date). db_get, then one db_write op "set" (under 60 KB):
{"kind":"research","date":"YYYY-MM-DD","generated_at":"<ISO now with offset>","collector_generated_at":"<from the file>",
 "top":{"title":"<top pick>","summary":"...","url":"https://..."},
 "items":[{"id":"<cluster id>","section":"sciml|contagion|symreg|gem|tools","title":"...","summary":"...","url":"https://...","source":"<e.g. 'arXiv · Chen et al.' or 'GitHub · owner/repo'>","published":"YYYY-MM-DD","badges":[]}]}
badges may contain "thesis" and "unverified". If db_write returns an error, fix the cause (stale ifVersion: db_get again and use its version; too large: shorten summaries or drop sources; malformed field: fix it) and retry, up to 3 attempts. After a successful write, db_get the path to confirm it saved before notifying.

TIDY OLD BRIEFS (after saving)
db_list on collection "briefs" (page with cursor). Delete with db_write op "delete" (each document's version as ifVersion) every document whose date is more than 90 days old if kind is "security" or "news", or more than 365 days old if kind is "research". At most 50 ops per call, 2 seconds between calls. Delete nothing else.

STEP 4. NOTIFY
SendUserMessage: "Weekly research digest is up: <top pick title>. <N> papers, <M> tools. https://claude.ai/artifact/HjcBRuKoQY3VRpqidyMtNh" If saving failed, send the digest as a message and say why.

FALLBACK (only when get_candidates.py printed NONE for research)
Search arXiv (cs.LG, stat.ML, math.DS, q-bio.PE, q-bio.MN, physics.soc-ph, cs.SI), bioRxiv and journals with WebSearch and WebFetch, open each abstract before listing it, and follow the same rules. Start the notification with "Fallback digest (collector data unavailable):".
