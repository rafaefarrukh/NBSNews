"""Rebuilds claude/daily_briefs_prompt.md (the single scheduled task) from the three part prompts."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEAD = (HERE / "daily_briefs_prompt.md").read_text().split("==================== PART A")[0]
PARTS = [("PART A. DAILY NEWS BRIEF", "news"), ("PART B. DAILY SECURITY BRIEF", "security"),
         ("PART C. WEEKLY RESEARCH DIGEST (Sundays only)", "research")]
out = HEAD + "".join(f"==================== {t} ====================\n" + (HERE / f"{k}_task_prompt.md").read_text().strip() + "\n\n"
                     for t, k in PARTS)
(HERE / "daily_briefs_prompt.md").write_text(out.strip() + "\n")
print(f"wrote {len(out)} chars")
