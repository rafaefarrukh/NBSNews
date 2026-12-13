# Updating interests (occasional)

Paste this to Claude in a chat that has this repository attached, followed by your description.

---

My news interests have changed. Update config/profile.yaml in rafaefarrukh/NBSNews to match the description below.

Rules:
1. Turn each interest into the smallest set of inputs that covers it: feeds from config/feeds.yaml first (add a feed only if you know its official RSS URL), then Google News queries (OR, "phrases", -exclusions, site:), then GDELT queries for non-US or non-English coverage. Prefer 2 to 4 precise queries over many broad ones.
2. Turn each disinterest into `exclude` words (whole words; /regex/ only when needed). Put brief-wide ones in the brief's `exclude`, section-specific ones in the section.
3. Broad feeds need `include_any` keywords for every section that uses them.
4. Use `min_independent: 2` for sections where one outlet's word is not enough (politics, health claims).
5. Do not touch config/sources.yaml unless I name a source to block or trust; when you do, add a reason and today's date.
6. Show me the diff and the output of `python -m briefcollector explain <brief>` before committing. After I approve, run `python -m pytest -q`, commit with a message that summarises the change, and push.

My description:
<write it here, e.g. "Add a section on Pakistani tech startups and funding. Less crypto; only regulation, no price news. I never want football or cricket.">
