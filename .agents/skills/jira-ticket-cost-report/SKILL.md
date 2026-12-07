---
name: jira-ticket-cost-report
description: >-
  Generates an aggregated Markdown (and optional JSON) token usage and USD spend
  report per Jira ticket across all local Antigravity CLI sessions and spawned
  subagents, combining transcript.jsonl telemetry with conversations.db backfill
  and saving the report into a reporting folder. Use when asked to generate a
  Jira cost report, aggregate token costs per Jira ticket across sessions, or
  audit AI spend by Jira work item.
---

# Jira Ticket Cost Report (`jira-ticket-cost-report`)

Aggregates token usage, estimated USD spend, and prompt-cache savings for each Jira ticket across all local Antigravity CLI root sessions and their spawned subagents, writing a structured report into a `reporting/` folder.

## Core Principles

- **Dual Telemetry Coverage**: Uses `antigravity-session-cost` (`session_cost.py`) for sessions with `transcript.jsonl` token telemetry and automatically backfills earlier sessions (predating transcript token logging) from per-step protobuf `gen_metadata` in `conversations/*.db`.
- **No Double Counting**: Rolls up spawned subagents recursively into their parent root session and never counts child transcripts as standalone root rows.
- **Clean Ticket Attribution**: Matches tickets strictly from executed `acli jira workitem view|edit|transition|comment` commands, `coder-dispatch` payloads, `<USER_REQUEST>` blocks, and `atlassian.net/browse/<KEY>` links—excluding `<SKILL>` boilerplate examples and `ask_question` multiple-choice option lists.
- **Dynamic Path & Rate-Card Resolution**: Reuses `antigravity-session-cost`'s layered rate card (`rate_card.json`, local overrides, enterprise discounts, and cached GCS/HTTPS rate cards) and deterministic `--gemini-dir` resolution without hardcoded usernames or external Python packages.

---

## Workflow: Generate Aggregated Jira Ticket Cost Report

### 1. Run the Report Generator

Execute `scripts/generate_jira_cost_report.py` (resolved relative to this skill directory):

```bash
python3 <skill_dir>/scripts/generate_jira_cost_report.py \
  --output-dir reporting
```

By default, this writes `reporting/jira-ticket-cost-report-<YYYY-MM-DD>.md` in the current workspace (creating `reporting/` if it does not exist) and prints a concise summary to stdout.

### 2. Optional CLI Flags

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--output-dir <dir>` | `reporting` | Target directory where the generated report is written. |
| `--filename <name>` | `jira-ticket-cost-report-YYYY-MM-DD.md` | Custom output filename inside `--output-dir`. |
| `--format <md\|json\|both>` | `md` | Output format: Markdown report (`md`), raw JSON (`json`), or both (`both`). |
| `--project-prefix <KEY>` | *(auto-detect, e.g. `OPS`)* | Restrict ticket matching to specific Jira project key prefix(es) (repeatable, e.g., `--project-prefix OPS --project-prefix ENG`). |
| `--date-range <RANGE>` | *last month + current month* | Shorthand date range filter: `YYYY-MM-DD..YYYY-MM-DD`, single month `YYYY-MM`, or single day `YYYY-MM-DD`. |
| `--since <YYYY-MM-DD>` | *1st of last month* | Include only sessions on or after this local date. |
| `--until <YYYY-MM-DD>` | *today* | Include only sessions on or before this local date. |
| `--all-time` | `false` | Aggregate across the entire local session history (overrides the default last-month + current-month window). |
| `--transcript-only` | `false` | Skip `conversations/*.db` backfill and include only sessions with `transcript.jsonl` token telemetry. |
| `--gemini-dir <dir>` | *(auto-detected)* | Override the Antigravity config root (e.g., `~/.gemini` or `~/.antigravity`). |
| `--exclude-session <uuid>` | *(none)* | Exclude a specific conversation ID (such as the current reporting session). |
| `--session-cost-script <path>` | *(sibling skill)* | Explicit path to `antigravity-session-cost/scripts/session_cost.py`. |

### 3. Verify & Present Output

1. Confirm exit code `0` and verify the generated report file exists in `--output-dir` (e.g., `reporting/jira-ticket-cost-report-YYYY-MM-DD.md`).
2. Share the clickable `file://` link to the generated report along with the high-level totals (sessions, subagents, total USD spend, prompt-cache savings, and any `~` estimated rate-card notes).

---

## Pricing & Calibration Notes

- **Estimated Indicator (`~`)**: Appears when one or more steps used an unrecognized model ID (for example `gemini-4-hydrogen` or older transcripts without a `model` tag) and fell back to `default_fallback` (`$2.00 / 1M` input, `$10.00 / 1M` output, `$0.10 / 1M` cache read).
- **Custom Rates / Discounts**: Configure `global_discount_pct` or per-model `overrides` in `~/.config/antigravity-session-cost/config.json` (see the `antigravity-session-cost` skill) and re-run the script to immediately recalibrate all ticket totals.
