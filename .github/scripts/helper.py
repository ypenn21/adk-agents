"""Shared Helper Utilities for GitHub Actions Antigravity Agents.

Provides reusable utilities for GitHub REST API calls, report serialization,
environment variable resolution, response streaming, formatting, and MCP configuration.

Cites Decisions from docs/spec.md (D-1, D-4, D-5, D-6, D-7, D-10, D-13, D-14).
"""

from __future__ import annotations

import os
import sys
import json
import re
import asyncio
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional, Union, Any, TypeVar
from pydantic import BaseModel, Field

try:
    from google.antigravity import types
except ImportError:
    types = None

T = TypeVar("T", bound=BaseModel)

POSITIVE_APPROVAL_TEMPLATE = (
    "## ✅ Automated PR Review: APPROVED\n\n"
    "Great job! No code defects, architectural issues, or Cloud DLP security "
    "findings were detected in this pull request. All changes look clean and ready to merge."
)


# =====================================================================
# Batch & Triage Schemas (Decision D-15, D-16)
# =====================================================================

class FileDiffItem(BaseModel):
    """Represents a modified file diff item with token estimation and risk scoring."""
    filename: str
    status: str = "modified"
    additions: int = 0
    deletions: int = 0
    changes: int = 0
    patch: str = ""
    estimated_tokens: int = 0
    pii_flagged: bool = False
    risk_score: int = 0


class ReviewBatch(BaseModel):
    """Represents a bounded batch of files partitioned for isolated context review."""
    batch_index: int
    total_batches: int
    files: list[FileDiffItem] = Field(default_factory=list)
    total_estimated_tokens: int = 0


class PRTriageSummary(BaseModel):
    """Metadata tracking file counts, exclusion filtering, and triage capping."""
    total_files_in_pr: int
    reviewable_files_count: int
    excluded_files_count: int
    triaged_files_count: int
    skipped_files_count: int
    batches_executed: int = 0
    triage_applied: bool = False


# =====================================================================
# Environment and Configuration Helpers (D-4, D-13)
# =====================================================================

def resolve_env_config(
    pr_number: Optional[str] = None,
    repo: Optional[str] = None,
    token: Optional[str] = None,
    project_id: Optional[str] = None,
    location: str = "us-central1",
    model: Optional[str] = None,
    max_total_tokens: Optional[int] = None,
    max_input_tokens: Optional[int] = None,
    max_output_tokens: Optional[int] = None,
    max_model_calls: Optional[int] = None,
    max_tool_calls: Optional[int] = None,
    max_spend_usd: Optional[float] = None,
    pr_review_prompt_version: Optional[str] = None,
    quality_gate_prompt_version: Optional[str] = None,
    pr_review_prompt_path: Optional[str] = None,
    quality_gate_prompt_path: Optional[str] = None,
    batch_pr_review_prompt_version: Optional[str] = None,
    batch_pr_review_prompt_path: Optional[str] = None,
    batch_max_files: Optional[int] = None,
    batch_max_tokens: Optional[int] = None,
    max_review_files_cap: Optional[int] = None,
) -> dict[str, Any]:
    """Resolves configuration, token budget, batch thresholds, and prompt template parameters (Decision D-4, D-13, D-15, D-16, D-19)."""
    resolved_pr = pr_number or os.environ.get("PULL_REQUEST_NUMBER") or os.environ.get("PR_NUMBER")
    if resolved_pr is not None:
        resolved_pr = str(resolved_pr).strip()
        if not resolved_pr:
            resolved_pr = None

    resolved_repo = (
        repo
        or os.environ.get("GITHUB_REPOSITORY")
        or os.environ.get("REPOSITORY")
    )
    if resolved_repo is not None:
        resolved_repo = resolved_repo.strip()
        if not resolved_repo:
            resolved_repo = None

    resolved_token = (
        token
        or os.environ.get("GH_TOKEN")
        or os.environ.get("GITHUB_TOKEN")
        or os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN")
    )
    if resolved_token is not None:
        resolved_token = resolved_token.strip()
        if not resolved_token:
            resolved_token = None

    resolved_project = (
        project_id
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or os.environ.get("GCP_PROJECT")
        or "local-project"
    )

    resolved_location = (
        location
        if location != "us-central1"
        else os.environ.get("GOOGLE_CLOUD_LOCATION", location)
    )

    resolved_model = (
        model
        or os.environ.get("LLM_Model")
        or os.environ.get("LLM_MODEL")
        or "gemini-4-hydrogen"
    )

    resolved_pr_review_prompt_version = (
        pr_review_prompt_version
        or os.environ.get("PR_REVIEW_PROMPT_VERSION")
        or "1.0.0"
    )
    if resolved_pr_review_prompt_version:
        resolved_pr_review_prompt_version = str(resolved_pr_review_prompt_version).strip() or "1.0.0"

    resolved_quality_gate_prompt_version = (
        quality_gate_prompt_version
        or os.environ.get("QUALITY_GATE_PROMPT_VERSION")
        or "1.0.0"
    )
    if resolved_quality_gate_prompt_version:
        resolved_quality_gate_prompt_version = str(resolved_quality_gate_prompt_version).strip() or "1.0.0"

    resolved_pr_review_prompt_path = (
        pr_review_prompt_path
        or os.environ.get("PR_REVIEW_PROMPT_PATH")
    )
    if resolved_pr_review_prompt_path:
        resolved_pr_review_prompt_path = str(resolved_pr_review_prompt_path).strip() or None

    resolved_quality_gate_prompt_path = (
        quality_gate_prompt_path
        or os.environ.get("QUALITY_GATE_PROMPT_PATH")
    )
    if resolved_quality_gate_prompt_path:
        resolved_quality_gate_prompt_path = str(resolved_quality_gate_prompt_path).strip() or None

    resolved_batch_pr_review_prompt_version = (
        batch_pr_review_prompt_version
        or os.environ.get("BATCH_PR_REVIEW_PROMPT_VERSION")
        or resolved_pr_review_prompt_version
        or "1.0.0"
    )
    if resolved_batch_pr_review_prompt_version:
        resolved_batch_pr_review_prompt_version = str(resolved_batch_pr_review_prompt_version).strip() or "1.0.0"

    resolved_batch_pr_review_prompt_path = (
        batch_pr_review_prompt_path
        or os.environ.get("BATCH_PR_REVIEW_PROMPT_PATH")
    )
    if resolved_batch_pr_review_prompt_path:
        resolved_batch_pr_review_prompt_path = str(resolved_batch_pr_review_prompt_path).strip() or None

    # Budget limits resolution (D-13)
    def _parse_int_env(val: Optional[int], env_name: str, default: int) -> int:
        if val is not None:
            try:
                return int(val)
            except (ValueError, TypeError):
                return default
        env_val = os.environ.get(env_name)
        if env_val is not None:
            try:
                return int(env_val)
            except (ValueError, TypeError):
                return default
        return default

    def _parse_float_env(val: Optional[float], env_name: str) -> Optional[float]:
        if val is not None:
            try:
                return float(val)
            except (ValueError, TypeError):
                return None
        env_val = os.environ.get(env_name)
        if env_val is not None:
            try:
                return float(env_val)
            except (ValueError, TypeError):
                return None
        return None

    resolved_total_tokens = _parse_int_env(max_total_tokens, "MAX_TOTAL_TOKENS", 1_100_000)
    resolved_input_tokens = _parse_int_env(max_input_tokens, "MAX_INPUT_TOKENS", 800_000)
    resolved_output_tokens = _parse_int_env(max_output_tokens, "MAX_OUTPUT_TOKENS", 200_000)
    resolved_model_calls = _parse_int_env(max_model_calls, "MAX_MODEL_CALLS", 100)
    resolved_tool_calls = _parse_int_env(max_tool_calls, "MAX_TOOL_CALLS", 50)
    resolved_spend_usd = _parse_float_env(max_spend_usd, "MAX_SPEND_USD")
    resolved_batch_max_files = _parse_int_env(batch_max_files, "BATCH_MAX_FILES", 25)
    resolved_batch_max_tokens = _parse_int_env(batch_max_tokens, "BATCH_MAX_TOKENS", 60_000)
    resolved_max_review_files_cap = _parse_int_env(max_review_files_cap, "MAX_REVIEW_FILES_CAP", 200)

    if resolved_spend_usd is not None and resolved_spend_usd > 0:
        model_rates = get_model_pricing(resolved_model)
        output_rate = float(model_rates.get("output_per_m", 7.50))
        if output_rate > 0:
            spend_derived_tokens = int((resolved_spend_usd / output_rate) * 1_000_000)
            resolved_total_tokens = min(resolved_total_tokens, spend_derived_tokens)

    return {
        "pr_number": resolved_pr,
        "repo": resolved_repo,
        "token": resolved_token,
        "project_id": resolved_project,
        "location": resolved_location,
        "model": resolved_model,
        "max_total_tokens": resolved_total_tokens,
        "max_input_tokens": resolved_input_tokens,
        "max_output_tokens": resolved_output_tokens,
        "max_model_calls": resolved_model_calls,
        "max_tool_calls": resolved_tool_calls,
        "max_spend_usd": resolved_spend_usd,
        "pr_review_prompt_version": resolved_pr_review_prompt_version,
        "quality_gate_prompt_version": resolved_quality_gate_prompt_version,
        "pr_review_prompt_path": resolved_pr_review_prompt_path,
        "quality_gate_prompt_path": resolved_quality_gate_prompt_path,
        "batch_pr_review_prompt_version": resolved_batch_pr_review_prompt_version,
        "batch_pr_review_prompt_path": resolved_batch_pr_review_prompt_path,
        "batch_max_files": resolved_batch_max_files,
        "batch_max_tokens": resolved_batch_max_tokens,
        "max_review_files_cap": resolved_max_review_files_cap,
    }


def ensure_directory(path: str) -> str:
    """Ensures that the directory for the given path exists and returns the path string."""
    dir_path = Path(path)
    dir_path.mkdir(parents=True, exist_ok=True)
    return str(dir_path.resolve())


def read_text_file(path: str, default: str = "") -> str:
    """Safely reads text from a file, returning default if file does not exist or fails."""
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        return default
    try:
        return file_path.read_text(encoding="utf-8")
    except Exception:
        return default


# =====================================================================
# GitHub REST API Operations & Helpers (D-1, D-10)
# =====================================================================

def sanitize_and_validate_repo(repo: str) -> Optional[tuple[str, str]]:
    """Sanitizes repository string and validates owner/repo format."""
    if not repo:
        return None
    cleaned = repo.strip().strip("'\"")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    cleaned = cleaned.strip("/")
    parts = cleaned.split("/")
    if len(parts) == 2 and parts[0] and parts[1]:
        return parts[0], parts[1]
    return None



# =====================================================================
# File Discovery, Exclusion, Triage, and Batching (D-15, D-16)
# =====================================================================

EXCLUDED_FILE_PATTERNS: list[str] = [
    r"package-lock\.json$",
    r"yarn\.lock$",
    r"pnpm-lock\.yaml$",
    r"poetry\.lock$",
    r"Pipfile\.lock$",
    r"composer\.lock$",
    r"go\.sum$",
    r"\.min\.(js|css)$",
    r"\.map$",
    r"\.(png|jpg|jpeg|gif|svg|ico|pdf|zip|tar|gz|woff|woff2|ttf|eot)$",
    r"vendor/",
    r"node_modules/",
]


def is_excluded_file(filename: str) -> bool:
    """Checks if a file path matches any exclusion pattern in EXCLUDED_FILE_PATTERNS."""
    if not filename:
        return False
    normalized = filename.replace("\\", "/")
    for pattern in EXCLUDED_FILE_PATTERNS:
        if re.search(pattern, normalized, re.IGNORECASE):
            return True
    return False


def calculate_file_risk_score(
    filename: str,
    pii_context: str = "",
    additions: int = 0,
    changes: int = 0,
) -> tuple[int, bool]:
    """Calculates file risk score and DLP/PII sensitivity flag (Decision D-16)."""
    pii_flagged = False
    risk_score = 0

    if not filename:
        return 0, False

    filename_lower = filename.lower()
    base_name = os.path.basename(filename)

    # 1. PII Context match (+100 risk, pii_flagged = True)
    if pii_context:
        if filename in pii_context or (base_name and base_name in pii_context):
            risk_score += 100
            pii_flagged = True

    # 2. Security / Auth / Crypto paths (+50 risk)
    security_keywords = (
        "auth",
        "security",
        "crypto",
        "secret",
        "credential",
        "password",
        "login",
        "token",
        "cert",
        "key",
    )
    if any(kw in filename_lower for kw in security_keywords):
        risk_score += 50

    # 3. API routes / endpoints (+30 risk)
    api_keywords = (
        "api",
        "endpoint",
        "routes",
        "views",
        "controllers",
        "urls",
    )
    if any(kw in filename_lower for kw in api_keywords):
        risk_score += 30

    # 4. Size contribution: min(20, (changes or additions) // 10)
    size_risk = min(20, max(0, (changes or additions) // 10))
    risk_score += size_risk

    return risk_score, pii_flagged


def fetch_all_pr_modified_files(
    owner: str,
    repo_name: str,
    pr_number: Union[str, int],
    token: str,
    timeout: int = 15,
) -> list[dict[str, Any]]:
    """Paginates through GitHub REST API to fetch all modified files on a PR (Decision D-15).

    Queries GET https://api.github.com/repos/{owner}/{repo_name}/pulls/{pr_number}/files?per_page=100&page={page}
    Paginates from page=1 up to page=100 (10,000 files max), halting when an empty page or < 100 items are returned.
    """
    if not token or not token.strip():
        return []

    all_files: list[dict[str, Any]] = []
    for page in range(1, 101):
        url = f"https://api.github.com/repos/{owner}/{repo_name}/pulls/{pr_number}/files?per_page=100&page={page}"
        req = urllib.request.Request(
            url=url,
            method="GET",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "automated-pr-reviewer/1.0",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read().decode("utf-8")
                files_data = json.loads(data)
                if not isinstance(files_data, list) or not files_data:
                    break
                all_files.extend(files_data)
                if len(files_data) < 100:
                    break
        except Exception as e:
            print(f"[Warning] Could not fetch PR diff hunks from GitHub API: {e}", flush=True)
            break

    return all_files


def fetch_pr_modified_lines(
    owner: str,
    repo_name: str,
    pr_number: Union[str, int],
    token: str,
    timeout: int = 10,
) -> dict[str, list[int]]:
    """Queries GitHub REST API to get modified files and their modified/added line numbers."""
    if not token or not token.strip():
        return {}

    diff_map: dict[str, list[int]] = {}
    try:
        files_data = fetch_all_pr_modified_files(
            owner=owner,
            repo_name=repo_name,
            pr_number=pr_number,
            token=token,
            timeout=timeout,
        )
        for file_info in files_data:
            filename = file_info.get("filename")
            patch = file_info.get("patch", "")
            if not filename or not patch:
                continue

            lines: list[int] = []
            current_line = 0
            for line in patch.splitlines():
                hunk_match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
                if hunk_match:
                    current_line = int(hunk_match.group(1))
                elif line.startswith("+") and not line.startswith("+++"):
                    lines.append(current_line)
                    current_line += 1
                elif line.startswith(" "):
                    lines.append(current_line)
                    current_line += 1
            diff_map[filename] = lines
    except Exception as e:
        print(f"[Warning] Could not fetch PR diff hunks from GitHub API: {e}", flush=True)

    return diff_map


def triage_and_filter_files(
    files: list[dict[str, Any]],
    pii_context: str = "",
    max_cap: int = 200,
) -> tuple[list[FileDiffItem], PRTriageSummary]:
    """Filters non-reviewable files, assigns risk scores, and caps review volume (Decision D-16)."""
    total_files_in_pr = len(files)
    excluded_files_count = 0
    reviewable_items: list[FileDiffItem] = []

    for file_info in files:
        filename = file_info.get("filename", "")
        if not filename or is_excluded_file(filename):
            excluded_files_count += 1
            continue

        status = file_info.get("status", "modified")
        additions = int(file_info.get("additions", 0) or 0)
        deletions = int(file_info.get("deletions", 0) or 0)
        changes = int(file_info.get("changes", additions + deletions) or 0)
        patch = file_info.get("patch", "") or ""

        estimated_tokens = max(1, len(patch) // 4) if patch else 0

        risk_score, pii_flagged = calculate_file_risk_score(
            filename=filename,
            pii_context=pii_context,
            additions=additions,
            changes=changes,
        )

        reviewable_items.append(
            FileDiffItem(
                filename=filename,
                status=status,
                additions=additions,
                deletions=deletions,
                changes=changes,
                patch=patch,
                estimated_tokens=estimated_tokens,
                pii_flagged=pii_flagged,
                risk_score=risk_score,
            )
        )

    reviewable_files_count = len(reviewable_items)
    triage_applied = False
    triaged_files_count = reviewable_files_count
    skipped_files_count = 0

    if reviewable_files_count > max_cap:
        reviewable_items.sort(
            key=lambda item: (item.risk_score, item.changes, item.additions),
            reverse=True,
        )
        capped_items = reviewable_items[:max_cap]
        triage_applied = True
        triaged_files_count = max_cap
        skipped_files_count = reviewable_files_count - max_cap
    else:
        capped_items = reviewable_items

    summary = PRTriageSummary(
        total_files_in_pr=total_files_in_pr,
        reviewable_files_count=reviewable_files_count,
        excluded_files_count=excluded_files_count,
        triaged_files_count=triaged_files_count,
        skipped_files_count=skipped_files_count,
        batches_executed=0,
        triage_applied=triage_applied,
    )

    return capped_items, summary


triage_review_files = triage_and_filter_files


def partition_files_into_batches(
    files: list[FileDiffItem],
    max_files_per_batch: int = 25,
    max_tokens_per_batch: int = 60_000,
) -> list[ReviewBatch]:
    """Partitions files into bounded batches based on file count and estimated tokens (Decision D-16)."""
    if not files:
        return []

    batches: list[list[FileDiffItem]] = []
    current_batch: list[FileDiffItem] = []
    current_batch_tokens = 0

    for file_item in files:
        if file_item.estimated_tokens >= max_tokens_per_batch:
            if current_batch:
                batches.append(current_batch)
                current_batch = []
                current_batch_tokens = 0
            batches.append([file_item])
            continue

        if current_batch and (
            len(current_batch) >= max_files_per_batch
            or (current_batch_tokens + file_item.estimated_tokens) > max_tokens_per_batch
        ):
            batches.append(current_batch)
            current_batch = [file_item]
            current_batch_tokens = file_item.estimated_tokens
        else:
            current_batch.append(file_item)
            current_batch_tokens += file_item.estimated_tokens

    if current_batch:
        batches.append(current_batch)

    total_batches = len(batches)
    review_batches: list[ReviewBatch] = []
    for idx, batch_files in enumerate(batches, start=1):
        total_tokens = sum(f.estimated_tokens for f in batch_files)
        review_batches.append(
            ReviewBatch(
                batch_index=idx,
                total_batches=total_batches,
                files=batch_files,
                total_estimated_tokens=total_tokens,
            )
        )

    return review_batches



def fetch_pr_comments(
    owner: str,
    repo_name: str,
    pr_number: Union[str, int],
    token: str,
    timeout: int = 10,
) -> list[dict[str, Any]]:
    """Queries GitHub REST API to fetch all existing review comments on a pull request."""
    if not token or not token.strip():
        return []

    url = f"https://api.github.com/repos/{owner}/{repo_name}/pulls/{pr_number}/comments?per_page=100"
    req = urllib.request.Request(
        url=url,
        method="GET",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "automated-pr-reviewer/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read().decode("utf-8")
            parsed = json.loads(data)
            if isinstance(parsed, list):
                return [c for c in parsed if isinstance(c, dict)]
            return []
    except Exception as e:
        print(f"[Warning] Could not fetch existing PR comments from GitHub API: {e}", flush=True)
        return []


def is_duplicate_comment(
    finding: Any,
    existing_comments: list[dict[str, Any]],
) -> bool:
    """Checks if a candidate inline finding has already been posted in prior PR comments."""
    if not isinstance(existing_comments, list):
        return False

    finding_title_lower = getattr(finding, "title", "").strip().lower()
    file_path = getattr(finding, "file_path", "")
    line_number = getattr(finding, "line_number", None)

    for comment in existing_comments:
        if not isinstance(comment, dict):
            continue
        comment_path = comment.get("path")
        if comment_path != file_path:
            continue
        comment_line = comment.get("line") or comment.get("original_line")
        if comment_line != line_number:
            continue
        comment_body = comment.get("body", "").lower()
        if finding_title_lower and finding_title_lower in comment_body:
            return True

    return False



def validate_and_sanitize_findings(
    findings: list[Any],
    modified_files_diff: dict[str, list[int]],
) -> tuple[list[Any], list[Any]]:
    """Splits findings into valid inline diff hunk findings vs out-of-hunk general findings."""
    inline_findings: list[Any] = []
    general_findings: list[Any] = []

    for finding in findings:
        file_path = getattr(finding, "file_path", "")
        line_num = getattr(finding, "line_number", None)

        if not file_path or line_num is None:
            general_findings.append(finding)
            continue

        if file_path not in modified_files_diff:
            general_findings.append(finding)
            continue

        valid_lines = modified_files_diff[file_path]
        if line_num not in valid_lines:
            general_findings.append(finding)
        else:
            inline_findings.append(finding)

    return inline_findings, general_findings


def send_github_review_sync(
    owner: str,
    repo_name: str,
    pr_number: Union[str, int],
    token: str,
    payload: dict[str, Any],
    timeout: int = 10,
) -> tuple[int, str]:
    """Sends review request payload to GitHub REST API synchronously."""
    url = f"https://api.github.com/repos/{owner}/{repo_name}/pulls/{pr_number}/reviews"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "automated-pr-reviewer/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")
    except Exception as e:
        print(f"[Warning] Failed to post PR review to GitHub: {e}", flush=True)
        return 0, str(e)


def send_github_issue_comment_sync(
    owner: str,
    repo_name: str,
    pr_number: Union[str, int],
    token: str,
    body: str,
    timeout: int = 10,
) -> tuple[int, str]:
    """Sends issue comment fallback payload to GitHub REST API synchronously."""
    url = f"https://api.github.com/repos/{owner}/{repo_name}/issues/{pr_number}/comments"
    data = json.dumps({"body": body}).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "automated-pr-reviewer/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")
    except Exception as e:
        print(f"[Warning] Failed to post PR comment fallback: {e}", flush=True)
        return 0, str(e)


async def post_github_pr_review(
    report: Any,
    pr_number: Union[str, int],
    repo: str,
    token: str,
    modified_files_diff: Optional[dict[str, list[int]]] = None,
    existing_comments: Optional[list[dict[str, Any]]] = None,
) -> bool:
    """Posts a structured review to GitHub Pull Request Review API with deduplication & 422 fallback."""
    if not token or not token.strip():
        print("[Warning] No GitHub token provided; skipping PR review submission.", flush=True)
        return False

    repo_parsed = sanitize_and_validate_repo(repo)
    if not repo_parsed:
        print(f"[Warning] Invalid repository '{repo}'; skipping PR review submission.", flush=True)
        return False

    owner, repo_name = repo_parsed
    event = "COMMENT"
    comments: list[dict[str, Any]] = []
    comments_to_check = existing_comments or []

    findings = getattr(report, "findings", [])
    overall_status = getattr(report, "overall_status", None)
    status_val = getattr(overall_status, "value", str(overall_status))
    summary_val = getattr(report, "summary", "")

    if not findings:
        if status_val == "APPROVE":
            if summary_val and summary_val.strip():
                body = f"{POSITIVE_APPROVAL_TEMPLATE}\n\n### Summary & Implementation Highlights:\n{summary_val.strip()}"
            else:
                body = POSITIVE_APPROVAL_TEMPLATE
        else:
            body = summary_val
    else:
        inline_findings, general_findings = validate_and_sanitize_findings(
            findings, modified_files_diff or {}
        )

        skipped_duplicates_count = 0
        for finding in inline_findings:
            if is_duplicate_comment(finding, comments_to_check):
                skipped_duplicates_count += 1
                continue
            line_num = getattr(finding, "line_number", None)
            if line_num is not None:
                sev_val = getattr(getattr(finding, "severity", None), "value", "INFO")
                title_val = getattr(finding, "title", "")
                pii_leak = getattr(finding, "pii_leak", False)
                details_val = getattr(finding, "details", "")
                suggestion_val = getattr(finding, "suggestion", "")

                comment_body = (
                    f"**[{sev_val}] {title_val}**"
                    + (" [PII DETECTED]" if pii_leak else "")
                    + f"\n\n{details_val}"
                )
                if suggestion_val:
                    comment_body += f"\n\n```suggestion\n{suggestion_val}\n```"
                comments.append(
                    {
                        "path": getattr(finding, "file_path", ""),
                        "line": line_num,
                        "body": comment_body,
                    }
                )

        if skipped_duplicates_count > 0:
            print(
                f"ℹ️ Skipped {skipped_duplicates_count} duplicate inline review comment(s) already present on PR.",
                flush=True,
            )

        body_lines = [
            f"### Status: {status_val}",
            f"Summary: {summary_val}\n",
        ]
        if general_findings:
            body_lines.append("### General & Out-of-Hunk Findings:")
            for idx, gf in enumerate(general_findings, 1):
                gf_line = getattr(gf, "line_number", None)
                gf_path = getattr(gf, "file_path", "")
                coord = f"{gf_path}:{gf_line}" if gf_line is not None else gf_path
                pii_tag = " [PII DETECTED]" if getattr(gf, "pii_leak", False) else ""
                gf_sev = getattr(getattr(gf, "severity", None), "value", "INFO")
                gf_title = getattr(gf, "title", "")
                gf_details = getattr(gf, "details", "")
                gf_sugg = getattr(gf, "suggestion", "")

                body_lines.append(f"{idx}. [{gf_sev}] {coord} - {gf_title}{pii_tag}")
                body_lines.append(f"   Details: {gf_details}")
                if gf_sugg:
                    body_lines.append(f"   Suggestion: {gf_sugg}")
                body_lines.append("")
        body = "\n".join(body_lines)

    payload = {
        "body": body,
        "event": event,
        "comments": comments,
    }

    try:
        status_code, resp_body = await asyncio.to_thread(
            send_github_review_sync, owner, repo_name, pr_number, token, payload, 10
        )
        if status_code in (200, 201):
            print(f"✅ Successfully posted GitHub PR review ({status_val}) to {owner}/{repo_name}#{pr_number}.")
            return True

        if status_code == 422:
            is_self_review = (
                "own pull request" in resp_body.lower()
                or "cannot approve" in resp_body.lower()
                or "can not approve" in resp_body.lower()
            )
            if is_self_review:
                print(
                    "[Notice] PR review rejected due to GitHub self-review restrictions. Retrying with event 'COMMENT'...",
                    flush=True,
                )
                comment_payload = {
                    "body": body,
                    "event": "COMMENT",
                    "comments": comments,
                }
                retry_status, retry_body = await asyncio.to_thread(
                    send_github_review_sync, owner, repo_name, pr_number, token, comment_payload, 10
                )
                if retry_status in (200, 201):
                    print(f"✅ Successfully posted GitHub PR review (COMMENT fallback) to {owner}/{repo_name}#{pr_number}.")
                    return True

                print("[Notice] Retrying comment submission via PR conversation comment API...", flush=True)
                issue_status, issue_body = await asyncio.to_thread(
                    send_github_issue_comment_sync, owner, repo_name, pr_number, token, format_pr_review_text(report), 10
                )
                if issue_status in (200, 201):
                    print(f"✅ Successfully posted PR comment via issue comment API to {owner}/{repo_name}#{pr_number}.")
                    return True
                else:
                    print(f"[Warning] Failed to post PR comment fallback (HTTP {issue_status}: {issue_body}).")
                    return False

            if len(comments) > 0:
                print(f"[Warning] Initial review submission with inline comments failed (HTTP 422: {resp_body}). Retrying with consolidated body comments.")
                fallback_body = format_pr_review_text(report)
                fallback_payload = {
                    "body": fallback_body,
                    "event": event,
                    "comments": [],
                }
                retry_status, retry_body = await asyncio.to_thread(
                    send_github_review_sync, owner, repo_name, pr_number, token, fallback_payload, 10
                )
                if retry_status in (200, 201):
                    print(f"✅ Successfully posted fallback PR review ({event}) to {owner}/{repo_name}#{pr_number}.")
                    return True
                elif retry_status == 422 and ("own pull request" in retry_body.lower() or "approve" in retry_body.lower()):
                    fallback_payload["event"] = "COMMENT"
                    retry_comment_status, _ = await asyncio.to_thread(
                        send_github_review_sync, owner, repo_name, pr_number, token, fallback_payload, 10
                    )
                    if retry_comment_status in (200, 201):
                        print(f"✅ Successfully posted fallback PR review (COMMENT) to {owner}/{repo_name}#{pr_number}.")
                        return True
                    issue_status, _ = await asyncio.to_thread(
                        send_github_issue_comment_sync, owner, repo_name, pr_number, token, fallback_body, 10
                    )
                    if issue_status in (200, 201):
                        print(f"✅ Successfully posted fallback PR issue comment to {owner}/{repo_name}#{pr_number}.")
                        return True

                print(f"[Warning] Fallback PR review submission failed (HTTP {retry_status}: {retry_body}).")
                return False
            else:
                print(f"[Warning] GitHub PR review rejected (HTTP 422: {resp_body}).")
                return False

        print(f"[Warning] Failed to post PR review to GitHub (HTTP {status_code}: {resp_body}).")
        return False
    except Exception as e:
        print(f"[Warning] Failed to post PR review to GitHub: {e}")
        return False


# =====================================================================
# Formatting & Report Serialization Utilities (D-5)
# =====================================================================

def format_pr_review_text(report: Any) -> str:
    """Formats a PRReviewReport into human-readable text."""
    overall_status = getattr(report, "overall_status", None)
    status_str = getattr(overall_status, "value", str(overall_status))
    summary_str = getattr(report, "summary", "")
    findings = getattr(report, "findings", [])

    lines = [
        f"### Status: {status_str}",
        f"Summary: {summary_str}",
    ]
    if findings:
        lines.append("\n### Findings:")
        for idx, finding in enumerate(findings, 1):
            coord = (
                f"{getattr(finding, 'file_path', '')}:{getattr(finding, 'line_number', '')}"
                if getattr(finding, "line_number", None) is not None
                else getattr(finding, "file_path", "")
            )
            pii_tag = " [PII DETECTED]" if getattr(finding, "pii_leak", False) else ""
            sev_str = getattr(getattr(finding, "severity", None), "value", "INFO")
            title_str = getattr(finding, "title", "")
            details_str = getattr(finding, "details", "")
            suggestion_str = getattr(finding, "suggestion", "")

            lines.append(f"{idx}. [{sev_str}] {coord} - {title_str}{pii_tag}")
            lines.append(f"   Details: {details_str}")
            if suggestion_str:
                lines.append(f"   Suggestion: {suggestion_str}")

    return "\n".join(lines) + "\n"


def format_text_decision(decision: Any) -> str:
    """Formats QualityGateDecision into deterministic text starting with GATE_PASSED or GATE_FAILED."""
    passed = getattr(decision, "passed", False)
    summary = getattr(decision, "summary", "")
    failures = getattr(decision, "failures", [])

    if passed:
        return f"GATE_PASSED\n\n{summary}"

    lines: list[str] = [
        "GATE_FAILED\n",
        f"Summary: {summary}\n",
        "Failures Detected:",
    ]
    for idx, failure in enumerate(failures, 1):
        sev = getattr(getattr(failure, "severity", None), "value", "HIGH")
        cat = getattr(getattr(failure, "category", None), "value", "VIOLATION")
        comp = getattr(failure, "component", "unknown")
        reason = getattr(failure, "reason", "")
        remediation = getattr(failure, "remediation", "")
        lines.append(f"{idx}. [{sev}] {cat} in {comp}: {reason}")
        lines.append(f"   Remediation: {remediation}")

    return "\n".join(lines)


def write_json_and_text_reports(
    json_path: str,
    json_data: Any,
    text_path: str,
    text_content: str,
) -> None:
    """Writes structured JSON and text artifacts to disk."""
    json_file = Path(json_path)
    text_file = Path(text_path)

    json_file.parent.mkdir(parents=True, exist_ok=True)
    text_file.parent.mkdir(parents=True, exist_ok=True)

    if hasattr(json_data, "model_dump_json"):
        json_str = json_data.model_dump_json(indent=2)
    elif hasattr(json_data, "json"):
        json_str = json_data.json(indent=2)
    elif isinstance(json_data, dict):
        json_str = json.dumps(json_data, indent=2)
    else:
        json_str = str(json_data)

    json_file.write_text(json_str, encoding="utf-8")
    text_file.write_text(text_content, encoding="utf-8")


def write_pr_reports(report: Any) -> None:
    """Writes reports/pr-review.json and reports/pr-review.txt."""
    text_content = format_pr_review_text(report)
    write_json_and_text_reports(
        json_path="reports/pr-review.json",
        json_data=report,
        text_path="reports/pr-review.txt",
        text_content=text_content,
    )


def write_gate_reports(
    decision: Any,
    prompt_metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Writes reports/gate-decision.json, reports/decision.txt, and prompt metadata telemetry (Decision D-7, D-19)."""
    text_content = format_text_decision(decision)
    write_json_and_text_reports(
        json_path="reports/gate-decision.json",
        json_data=decision,
        text_path="reports/decision.txt",
        text_content=text_content,
    )
    if prompt_metadata is not None:
        telemetry_file = Path("reports/telemetry/quality_gate_agent/prompt-metadata.json")
        telemetry_file.parent.mkdir(parents=True, exist_ok=True)
        telemetry_file.write_text(json.dumps(prompt_metadata, indent=2), encoding="utf-8")



# =====================================================================
# Agent SDK, Streaming, and Structured Output Parsing (D-6, D-7)
# =====================================================================

def create_github_mcp_server(token: str, repo: str) -> Any:
    """Constructs a types.McpStdioServer configured for GitHub MCP container."""
    if types is None:
        return None
    return types.McpStdioServer(
        name="github",
        command="docker",
        args=[
            "run",
            "-i",
            "--rm",
            "-e",
            "GITHUB_PERSONAL_ACCESS_TOKEN",
            "-e",
            "GITHUB_REPOSITORY",
            "ghcr.io/github/github-mcp-server:v0.27.0",
        ],
        env={
            "GITHUB_PERSONAL_ACCESS_TOKEN": token or "",
            "GITHUB_REPOSITORY": repo or "",
        },
    )


async def stream_agent_response(
    response: Any,
    header_title: str = "AGENT EXECUTION & THINKING STREAM",
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Streams and logs Thought, ToolCall, ToolResult, and Text chunks from Agent chat response."""
    print("=" * 80)
    print(f"📡 {header_title}")
    print("=" * 80)
    thoughts: list[str] = []
    tool_calls: list[str] = []
    tool_results: list[str] = []
    text_chunks: list[str] = []

    if hasattr(response, "chunks"):
        async for chunk in response.chunks:
            if types and isinstance(chunk, types.Thought):
                thoughts.append(chunk.text)
                print(chunk.text, end="", flush=True)
            elif types and isinstance(chunk, types.ToolCall):
                tool_calls.append(str(chunk))
                print(f"\n🔧 [Tool Call] {chunk.name}({chunk.args})", flush=True)
            elif types and isinstance(chunk, types.ToolResult):
                tool_results.append(str(chunk))
                print(f"📦 [Tool Result] {chunk.name}", flush=True)
            elif types and isinstance(chunk, types.Text):
                text_chunks.append(chunk.text)
                print(chunk.text, end="", flush=True)
    elif hasattr(response, "__aiter__"):
        async for chunk in response:
            if types and isinstance(chunk, types.Thought):
                thoughts.append(chunk.thought if hasattr(chunk, "thought") else chunk.text)
                print(f"💭 [Thought]: {getattr(chunk, 'thought', getattr(chunk, 'text', ''))}")
            elif types and isinstance(chunk, types.ToolCall):
                tool_calls.append(str(chunk))
                print(f"🛠️ [ToolCall]: {getattr(chunk, 'name', getattr(chunk, 'tool_name', 'tool'))}")
            elif types and isinstance(chunk, types.ToolResult):
                tool_results.append(str(chunk))
                print(f"📊 [ToolResult]: {getattr(chunk, 'name', getattr(chunk, 'tool_name', 'tool'))}")
            elif types and isinstance(chunk, types.Text):
                text_chunks.append(chunk.text)
                print(chunk.text, end="", flush=True)

    print("\n" + "=" * 80)
    return thoughts, tool_calls, tool_results, text_chunks


def parse_agent_structured_output(raw_output: Any, schema_cls: type[T]) -> T:
    """Validates and coerces structured output from Agent into target Pydantic schema."""
    if isinstance(raw_output, schema_cls):
        return raw_output
    if isinstance(raw_output, dict):
        return schema_cls.model_validate(raw_output)
    if isinstance(raw_output, str):
        cleaned = raw_output.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\n?", "", cleaned)
            cleaned = re.sub(r"\n?```$", "", cleaned)
        try:
            data = json.loads(cleaned)
            if isinstance(data, dict):
                return schema_cls.model_validate(data)
        except Exception:
            pass
        return schema_cls.model_validate_json(raw_output)
    return schema_cls.model_validate(raw_output)


# =====================================================================
# Token Tracking and Spend Governance (D-13, D-14)
# =====================================================================

MODEL_PRICING: dict[str, dict[str, float]] = {
    # Gemini 4 series (Standard Global — https://cloud.google.com/model-garden/pricing, post-Feb 2027)
    "gemini-4-hydrogen": {
        "input_per_m": 1.50,
        "output_per_m": 7.50,
        "cached_per_m": 0.075,
        "cache_write_per_m": 1.875,
    },
    "gemini-4-neon": {
        "input_per_m": 3.00,
        "output_per_m": 15.00,
        "cached_per_m": 0.15,
        "cache_write_per_m": 3.75,
    },
    "gemini-4-neon-cyber": {
        "input_per_m": 3.00,
        "output_per_m": 15.00,
        "cached_per_m": 0.15,
        "cache_write_per_m": 3.75,
    },
    "gemini-4-carbon": {
        "input_per_m": 4.00,
        "output_per_m": 20.00,
        "cached_per_m": 0.20,
    },
    "gemini-4-carbon-cyber-permissive": {
        "input_per_m": 4.00,
        "output_per_m": 20.00,
        "cached_per_m": 0.20,
    },
    "gemini-4-argon": {
        "input_per_m": 4.00,
        "output_per_m": 20.00,
        "cached_per_m": 0.20,
    },
    "gemini-4-argon-cyber-permissive": {
        "input_per_m": 4.00,
        "output_per_m": 20.00,
        "cached_per_m": 0.20,
    },
    # Gemini 3 Flash series (Standard Global — https://cloud.google.com/model-garden/pricing, post-Jan 2027)
    "gemini-3.8-flash": {
        "input_per_m": 1.50,
        "output_per_m": 7.50,
        "cached_per_m": 0.15,
    },
    "gemini-3.8-flash-cyber": {
        "input_per_m": 1.50,
        "output_per_m": 7.50,
        "cached_per_m": 0.15,
    },
    "gemini-3.7-flash": {
        "input_per_m": 1.50,
        "output_per_m": 7.50,
        "cached_per_m": 0.15,
    },
    "gemini-3.6-flash": {
        "input_per_m": 1.50,
        "output_per_m": 7.50,
        "cached_per_m": 0.15,
    },
    "gemini-3.5-flash": {
        "input_per_m": 1.50,
        "output_per_m": 9.00,
        "cached_per_m": 0.15,
    },
    "gemini-3.5-flash-lite": {
        "input_per_m": 0.30,
        "output_per_m": 2.50,
        "cached_per_m": 0.03,
    },
    "gemini-3.1-flash-lite": {
        "input_per_m": 0.25,
        "output_per_m": 1.50,
        "cached_per_m": 0.025,
    },
    "default": {
        "input_per_m": 1.50,
        "output_per_m": 7.50,
        "cached_per_m": 0.075,
        "cache_write_per_m": 1.875,
    },
}


def get_model_pricing(model_name: Optional[str] = None) -> dict[str, float]:
    """Returns the Standard Global MODEL_PRICING rate card entry for model_name (falling back to 'default')."""
    if model_name and model_name in MODEL_PRICING:
        return MODEL_PRICING[model_name]
    return MODEL_PRICING["default"]


def calculate_token_spend(
    usage: Any,
    model_name: str = "gemini-4-hydrogen",
) -> dict[str, Any]:
    """Calculates approximate spend in USD from SDK UsageMetadata or response metadata.

    Uses Standard Global post-Feb 2027 Model Garden rates from MODEL_PRICING.
    Accounts for prompt cache read discounts, optional cache write tokens, and prices
    extended thinking tokens at the candidate output rate. Safely returns 0 values if usage is None.

    Args:
        usage: SDK UsageMetadata instance or response object containing token counts.
        model_name: Identifier of the Gemini model used.

    Returns:
        dict containing:
            prompt_tokens (int)
            cached_tokens (int)
            cache_write_tokens (int)
            candidate_tokens (int)
            thought_tokens (int)
            total_tokens (int)
            total_cost_usd (float rounded to 6 decimals)
    """
    if usage is None:
        return {
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "cache_write_tokens": 0,
            "candidate_tokens": 0,
            "thought_tokens": 0,
            "total_tokens": 0,
            "total_cost_usd": 0.0,
        }

    def _extract_val(obj: Any, *keys: str) -> int:
        for k in keys:
            if isinstance(obj, dict):
                v = obj.get(k)
            else:
                v = getattr(obj, k, None)
            if v is not None and not hasattr(v, "_mock_name") and type(v).__name__ not in ("MagicMock", "Mock", "AsyncMock"):
                try:
                    return int(v)
                except (ValueError, TypeError):
                    pass
        return 0

    prompt_tokens = _extract_val(usage, "prompt_token_count", "prompt_tokens", "input_token_count", "input_tokens")
    cached_tokens = _extract_val(usage, "cached_content_token_count", "cached_tokens", "cached_token_count", "cache_read_input_tokens")
    cache_write_tokens = _extract_val(usage, "cache_write_token_count", "cache_write_tokens", "cache_creation_input_tokens", "cached_content_write_token_count")
    candidate_tokens = _extract_val(usage, "candidates_token_count", "candidate_tokens", "output_token_count", "output_tokens", "completion_tokens")
    thought_tokens = _extract_val(usage, "thoughts_token_count", "thought_tokens", "thinking_token_count", "thinking_tokens", "reasoning_tokens")
    total_tokens = _extract_val(usage, "total_token_count", "total_tokens")

    if not total_tokens:
        total_tokens = prompt_tokens + candidate_tokens + thought_tokens

    rate = get_model_pricing(model_name)
    default_rate = MODEL_PRICING["default"]
    input_rate = rate.get("input_per_m", default_rate["input_per_m"])
    output_rate = rate.get("output_per_m", default_rate["output_per_m"])
    cached_rate = rate.get("cached_per_m", default_rate["cached_per_m"])
    cache_write_rate = rate.get("cache_write_per_m") or input_rate

    net_input = max(0, prompt_tokens - cached_tokens - cache_write_tokens)
    output_tokens = candidate_tokens + thought_tokens

    cost = (
        (net_input * (input_rate / 1_000_000.0))
        + (cached_tokens * (cached_rate / 1_000_000.0))
        + (cache_write_tokens * (cache_write_rate / 1_000_000.0))
        + (output_tokens * (output_rate / 1_000_000.0))
    )

    return {
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached_tokens,
        "cache_write_tokens": cache_write_tokens,
        "candidate_tokens": candidate_tokens,
        "thought_tokens": thought_tokens,
        "total_tokens": total_tokens,
        "total_cost_usd": round(cost, 6),
    }


def _is_mock_object(obj: Any) -> bool:
    """Returns True if obj appears to be a unittest.mock object."""
    return hasattr(obj, "_mock_name") or type(obj).__name__ in ("MagicMock", "Mock", "AsyncMock")


def extract_agent_usage_stats(
    agent: Any,
    response: Any,
    model_name: str = "gemini-4-hydrogen",
) -> dict[str, Any]:
    """Extracts token usage from agent.conversation.total_usage or response.usage_metadata.

    Checks agent.conversation.total_usage first, and falls back to
    response.usage_metadata or response.usage when total_tokens == 0.
    Preserves all mock guards.

    Args:
        agent: Antigravity Agent instance or mock.
        response: Agent response object or mock.
        model_name: Identifier of the Gemini model used.

    Returns:
        dict containing token usage and cost metrics from calculate_token_spend.
    """
    stats = calculate_token_spend(None, model_name)

    conv = getattr(agent, "conversation", None)
    raw_usage = getattr(conv, "total_usage", None) if conv is not None else None
    if raw_usage is not None and not _is_mock_object(raw_usage):
        stats = calculate_token_spend(raw_usage, model_name)

    if stats.get("total_tokens", 0) == 0:
        for attr_name in ("usage_metadata", "usage"):
            resp_usage = getattr(response, attr_name, None)
            if resp_usage is not None and not _is_mock_object(resp_usage):
                resp_stats = calculate_token_spend(resp_usage, model_name)
                if resp_stats.get("total_tokens", 0) > 0:
                    stats = resp_stats
                    break

    return stats


def normalize_stop_reason(stop_reason: Any, default: str = "COMPLETED") -> str:
    """Normalizes an SDK StopReason enum or string while guarding against test mocks."""
    if stop_reason is not None and not _is_mock_object(stop_reason):
        stop_reason_val = getattr(stop_reason, "name", str(stop_reason))
        if _is_mock_object(stop_reason_val):
            return default
        return str(stop_reason_val)
    return default


def write_token_usage_report(
    usage_data: dict[str, Any],
    stop_reason: Optional[str] = None,
    output_path: str = "reports/token-usage.json",
    model: str = "gemini-4-hydrogen",
    budget_limits: Optional[dict[str, Any]] = None,
    prompt_metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Persists structured token usage and cost metrics to reports directory (Decision D-14, D-19).

    Args:
        usage_data: Dictionary returned by calculate_token_spend.
        stop_reason: String name or value of turn StopReason.
        output_path: Target path for JSON persistence.
        model: Model identifier string.
        budget_limits: Dict of configured budget thresholds.
        prompt_metadata: Optional dict of prompt template audit telemetry.
    """
    stop_reason_val = normalize_stop_reason(stop_reason, default="COMPLETED")

    if "budget_exceeded" in usage_data:
        budget_exceeded = bool(usage_data["budget_exceeded"])
    elif stop_reason is not None and "EXCEEDED" in stop_reason_val.upper():
        budget_exceeded = True
    else:
        budget_exceeded = False

    payload = {
        "model": model,
        "stop_reason": stop_reason_val,
        "budget_exceeded": budget_exceeded,
        "prompt_tokens": int(usage_data.get("prompt_tokens", 0)),
        "cached_tokens": int(usage_data.get("cached_tokens", 0)),
        "candidate_tokens": int(usage_data.get("candidate_tokens", 0)),
        "thought_tokens": int(usage_data.get("thought_tokens", 0)),
        "total_tokens": int(usage_data.get("total_tokens", 0)),
        "total_cost_usd": float(usage_data.get("total_cost_usd", 0.0)),
        "budget_limits": budget_limits or {},
    }
    if int(usage_data.get("cache_write_tokens", 0)) > 0:
        payload["cache_write_tokens"] = int(usage_data["cache_write_tokens"])
    if prompt_metadata is not None:
        payload["prompt_template"] = prompt_metadata


    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
