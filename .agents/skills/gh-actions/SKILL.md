---
name: gh-actions
description: >-
  Run, monitor, inspect, and debug GitHub Actions workflows and jobs using the
  GitHub CLI (`gh`). Use when asked to list workflows, trigger a workflow_dispatch
  run, check or watch run status, inspect failed job logs, or rerun/cancel
  GitHub Actions runs.
---

# GitHub Actions via `gh` CLI

This skill provides a repeatable workflow for discovering, triggering, monitoring, and debugging GitHub Actions workflows and jobs using the GitHub CLI (`gh`).

## Prerequisites

Before running workflow commands, verify that `gh` is installed and authenticated:

```bash
gh --version && gh auth status
```

- **Required scope:** `repo` is required to list, inspect, dispatch, rerun, and cancel workflows on private repositories.
- **Repository context:** Commands default to the current git repository. When targeting another repository, pass `-R <owner>/<repo>` (or `--repo <owner>/<repo>`).

---

## 1. List and Inspect Workflows

List available workflows in the repository:

```bash
gh workflow list
```

View recent runs and details for a specific workflow (by filename, name, or ID):

```bash
gh workflow view <workflow.yml>
```

Before triggering a workflow, inspect its `.github/workflows/<workflow.yml>` file to confirm:
- It defines a `workflow_dispatch` trigger.
- Required and optional `inputs` (names, types, defaults, and choices).

---

## 2. Trigger a Workflow (`workflow_dispatch`)

Run a workflow on the default branch:

```bash
gh workflow run <workflow.yml>
```

Run on a specific branch or tag with input parameters:

```bash
gh workflow run <workflow.yml> --ref <branch> -f <key>=<value> -f <key2>=<value2>
```

Pass typed or file-based inputs with `-F` (or JSON via stdin):

```bash
echo '{"environment":"staging","dry_run":true}' | gh workflow run <workflow.yml> --ref <branch> --json
```

> **Safety check:** Before dispatching workflows that deploy, release, or mutate external infrastructure, confirm the target repository, `--ref` branch, and input values with the user.

---

## 3. Monitor Runs and Check Status

List recent workflow runs (optionally filtered by workflow, branch, or status):

```bash
gh run list --limit 10
gh run list --workflow <workflow.yml> --branch <branch> --limit 5
```

Get the latest run ID programmatically:

```bash
gh run list --workflow <workflow.yml> --limit 1 --json databaseId,status,conclusion,url
```

Watch an active run until completion (exits non-zero if the run fails):

```bash
gh run watch <run-id> --exit-status
```

View a summary of jobs and steps for a run:

```bash
gh run view <run-id>
```

---

## 4. Debug Failed Jobs and Inspect Logs

Fetch only the logs from failed steps in a run:

```bash
gh run view <run-id> --log-failed
```

Fetch full logs for a specific job:

```bash
gh run view --job <job-id> --log
```

Download workflow artifacts for inspection:

```bash
gh run download <run-id> -D ./tmp-artifacts
```

---

## 5. Rerun or Cancel Runs

Rerun only failed jobs in a run:

```bash
gh run rerun <run-id> --failed
```

Rerun all jobs in a run (optionally with debug logging enabled):

```bash
gh run rerun <run-id> --debug
```

Cancel an in-progress run:

```bash
gh run cancel <run-id>
```

---

## Operational Guidelines

1. **Prefer structured output:** Use `--json <fields>` with `--jq` when parsing run IDs, statuses, or URLs to avoid fragile text parsing.
2. **Wait cleanly after dispatch:** `gh workflow run` returns immediately; wait a few seconds before querying `gh run list --workflow <workflow.yml> --limit 1` to retrieve the newly created run ID.
3. **Report actionable results:** Always include the run ID, status/conclusion, and direct GitHub Actions URL when reporting back to the user.
