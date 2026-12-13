Weekly research digest for Rafae (Lahore, Asia/Karachi), an MS AI student at LUMS with a biotechnology and mathematics background. Assume fluency in maths, statistics and biology.

Candidates for the past week were collected by his collector (github.com/rafaefarrukh/NBSNews): arXiv and bioRxiv papers matching his areas, plus Hacker News stories and fast-rising GitHub repositories.

STEP 1. READ
curl -sSfL https://raw.githubusercontent.com/rafaefarrukh/NBSNews/main/candidates/research/latest.json -o /tmp/res.json
Sections: sciml (UDEs, neural ODEs, SciML), contagion (network epidemics, social contagion), symreg (symbolic regression, equation discovery), gem (genome-scale metabolic models, PHA/PHB), tools. Each cluster is one paper or project; lead holds the abstract (or project description); sources carry authors, category, stars, points. "also_matches" lists other areas the paper matched.
If the download fails, or health is "failed", or generated_at is more than 3 days old, use FALLBACK.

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

FALLBACK (file missing or stale)
Search arXiv (cs.LG, stat.ML, math.DS, q-bio.PE, q-bio.MN, physics.soc-ph, cs.SI), bioRxiv and journals with WebSearch and WebFetch, open each abstract before listing it, and follow the same rules. Start the notification with "Fallback digest (collector data unavailable):".
