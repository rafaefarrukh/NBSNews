Daily cybersecurity brief for Rafae (Lahore, Asia/Karachi time zone).

Candidates have already been collected by his collector (github.com/rafaefarrukh/NBSNews): new CISA KEV entries, new Arch Linux tracker entries for his packages, and security news, grouped into stories. Your job is to triage, match against his software, and write.

STEP 1. READ THE CANDIDATES
curl -sSfL https://raw.githubusercontent.com/rafaefarrukh/NBSNews/main/candidates/security/latest.json -o /tmp/sec.json
Sections in the file: kev (CISA Known Exploited Vulnerabilities added in the window; sources carry cve, vendor, product, required_action, due_date), arch (new Arch tracker groups; sources carry packages, affected, fixed, severity, watched), news (security news stories). Clusters flagged "watchlist" mention something on his software list (watch_hits says what).
If the download fails, or health is "failed", or generated_at is more than 8 hours old, or date is not today in Asia/Karachi, use FALLBACK below and say so in the notification.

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

FALLBACK (candidates missing or stale)
WebSearch and WebFetch for the last ~24 hours, preferring vendor advisories, NVD/CISA KEV, security.archlinux.org, BleepingComputer, The Record, SecurityWeek, Krebs. Same sections, rules and save shape with "collector_generated_at": null. Start the notification with "Fallback brief (collector data unavailable):".
