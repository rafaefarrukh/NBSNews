# briefs-collector

Collects, filters, scores and clusters news so that Claude only has to select and summarise.
Feeds Rafae's daily news, daily security and weekly research briefs.

```
Claude scheduled task (08:00 Lahore)
 claude/get_candidates.py ─► latest.json recent? ─► select & write ─► briefs page
          │                         ▲
          │ no: start and wait      │
          ▼                         │
GitHub Actions `collect` (also on a schedule, as a backup)
 profile.yaml ─► collect ─► filter ─► dedup ─► cluster ─► score ─► enrich ─► candidates/<brief>/latest.json
                RSS, Google News,  window,   same URL   model2vec  independent  decode GN
                GDELT, Guardian,   blocklist, or title   + entity   sources,     links, lead
                KEV, Arch, arXiv,  exclusions, quality   overlap    quality,     text
                bioRxiv, HN, GitHub                                 recency
```

## Why this design

* **Cheap for Claude**: one file read per brief instead of 15 to 30 search and fetch calls.
* **Less bias**: sources come from fixed feeds and scored, version-controlled lists, not from
  whatever a search engine ranks that morning. Stories are ranked mainly by how many
  *independent* outlets covered them: wire copies (Reuters, AP, AFP text republished elsewhere),
  near-identical text, and shared newsrooms (`same_owner`) count once.
* **Every story keeps all its sources**, with quality scores, so the page can list them.
* **Web search is the last resort**, used only when the steps under *When the collector is late* all fail.

## Layout

| Path | What |
|---|---|
| `config/profile.yaml` | Briefs, sections, inputs (feeds, queries), exclusions, thresholds |
| `config/feeds.yaml` | Feed catalogue (ids used by the profile) |
| `config/sources.yaml` | Block list, trusted list, aggregators, quality overrides, primary sources, shared newsrooms |
| `data/domain_pc1.csv` | Domain quality ratings, Lin et al. 2023 (CC BY 4.0, see below) |
| `briefcollector/` | The pipeline (`adapters/` = one module per source type) |
| `candidates/<brief>/` | Output: `latest.json` plus one dated file per day (kept 60 days) |
| `state/` | Run-to-run memory (Arch ids already seen, previous PKR rate) and `replay/<brief>.json.gz`, the last run's articles |
| `claude/` | `get_candidates.py` gets the files for the Claude task and starts the collector when they are old. Prompts: `daily_briefs_prompt.md` is the one scheduled task (news + security daily, research on Sundays), built from the three `*_task_prompt.md` parts; `setup_prompt.md` updates interests |
| `tests/` | Offline tests with fictional fixtures |

## Commands

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                        # offline tests
python -m briefcollector explain news      # what the profile expands to
python -m briefcollector check-feeds       # fetch every feed once, report dead ones
python -m briefcollector run news          # real run, writes candidates/news/latest.json
python -m briefcollector run news --no-enrich --no-model   # faster, TF-IDF clustering
python -m briefcollector replay news       # re-cluster and re-rank the last run's saved articles offline
python3 claude/get_candidates.py           # what the Claude task runs: today's files, collected now if they are old
```

## Setup (once)

1. Create the GitHub repo `rafaefarrukh/NBSNews` (**public**: the Claude task reads
   `raw.githubusercontent.com` without credentials, and Actions minutes are free on public repos).
   Note that this makes the interest profile and source lists public.
2. Push this code. In *Settings > Actions > General*, allow "Read and write permissions" for
   `GITHUB_TOKEN` so the workflow can commit candidates.
3. Optional: add a free Guardian Open Platform key as the repository secret `GUARDIAN_API_KEY`
   (without it the Guardian inputs are skipped, not failed).
4. Run the `collect` workflow once by hand (*Actions > collect > Run workflow*) and check the job
   summary: it lists stories per section and every input that failed.
5. Point one daily 08:00 Claude scheduled task at `claude/daily_briefs_prompt.md`. The task needs this
   repository attached, because that is what lets its session start the workflow. After editing a
   `*_task_prompt.md` part, rebuild the prompt: `python claude/build_daily_prompt.py`.

## Operating notes

* **When the collector is late.** GitHub started all 12 scheduled runs of 14 to 24 Dec 2026 between 5
  and 19 hours late ([a known problem](https://github.com/orgs/community/discussions/215049)), so 6 of
  7 morning briefs found an old file and searched the web. Runs started through `workflow_dispatch`
  begin within seconds, so the 08:00 task now uses, in this order:
  1. a file less than 4 hours old (research: 3 days);
  2. a new one: it starts `collect`, waits 5 to 12 minutes, and retries once if the run fails;
  3. the last file, if it is under 23 hours old and so was not in yesterday's brief (research: 5 days);
  4. web search.

  The schedules exist for step 3. They skip a brief that was collected in the last 10 hours. If the
  morning notification says the collector could not be started, check that the Claude GitHub App still
  has access to this repository.
* Public repos disable schedules after 60 days without activity; the daily data commit counts as activity.
* **Tuning clustering.** Each run saves its de-duplicated articles to `state/replay/<brief>.json.gz`
  (git history keeps earlier days), so `python -m briefcollector replay news` shows the effect of a
  change on real data without fetching anything. If stories that belong together are split, lower
  `embedding.threshold.model2vec` (or `entity_threshold`) a little; if unrelated stories merge, raise it.
  Add paraphrase pairs to `entity_aliases` (e.g. `"pakistan central bank": sbp`). Built-in guards:
  headlines with conflicting figures ($571M vs $197.2M) never join; names frequent in the run
  (OpenAI, Bitcoin) cannot link two articles on their own; clusters of the same event worded
  differently ("prices reduced" vs "petrol down Rs2") are merged when their distinctive words overlap.
* **Source counts.** `independent_sources` counts syndication groups (wire copies and shared
  newsrooms once). `rated_sources` counts those led by a rated (quality >= 0.6), trusted or primary
  outlet. Ranking uses rated + 0.5 x the rest; `aggregators` in `sources.yaml` (Digg, TradingView...)
  count 0. Pakistani outlets are mostly unrated, so trusting good ones raises their stories.
* **`require_any`** on a section keeps only articles matching at least one keyword, whatever the
  input. Security news uses it, because keyword searches also return product launches and quote pages.
* **Blocking or trusting a source.** Tell Claude "block X because Y" or "trust Z"; it edits
  `config/sources.yaml` with a reason and a date and commits. `git log -p config/sources.yaml` is the history.
* **Google News links** are opaque redirects. The outlet comes from each item's `<source>` element;
  links are decoded (googlenewsdecoder) only for articles that end up in the output. If decoding
  stops working, the Google link is kept, and it still opens the article.
* **GDELT** asks for at most one request per 5 seconds; the client waits 6.
* **PKR/USD** is a market reference rate from ExchangeRate-API, not the SBP interbank rate.

## Data and attribution

Domain quality scores: Lin, H., Lasser, J., Lewandowsky, S., Cole, R., Gully, A., Rand, D. G., &
Pennycook, G. (2023). High level of correspondence across different news domain quality rating sets.
*PNAS Nexus*, 2(9), pgad286. https://doi.org/10.1093/pnasnexus/pgad286. Data:
https://github.com/hauselin/domain-quality-ratings, licensed CC BY 4.0 (`data/domain_pc1.LICENSE`).
Exchange rates: Rates By Exchange Rate API (https://www.exchangerate-api.com). Crypto prices: CoinGecko.
