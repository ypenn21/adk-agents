#!/usr/bin/env python3
"""Generate an aggregated Jira ticket token & USD spend report across Antigravity CLI sessions.

Combines:
  1. `transcript.jsonl` token telemetry via `antigravity-session-cost/scripts/session_cost.py`
  2. `conversations/*.db` protobuf `gen_metadata` backfill for earlier sessions whose
     `transcript.jsonl` predates token logging.

Zero external Python dependencies (Python 3.11+ standard library only).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(os.path.realpath(__file__)).resolve().parent.parent
USER_REQ_RE = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.S)
GENERIC_JIRA_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-\d+)\b")

# Common non-Jira uppercase hyphenated tokens to ignore during auto-detection
IGNORE_PREFIXES = {
    "UTF", "HTTP", "HTTPS", "SHA", "MD", "PEP", "RFC", "ISO", "GCP", "AWS", "ADK", "CLI",
    "API", "SQL", "CSS", "HTML", "JSON", "YAML", "UUID", "CVE", "GHSA", "CWE", "E2E",
    "V1", "V2", "V3", "P0", "P1", "P2", "L1", "L2", "M1", "M2", "M3", "M4", "PR", "MR",
    "CI", "CD", "QA", "US", "EU", "AI", "ML", "UI", "UX", "ID", "DB", "OS", "IO", "IP",
    "TCP", "UDP", "TLS", "SSL", "DNS", "SSH", "URL", "URI", "JWT", "IAM", "KMS", "GCS",
    "GKE", "VPC", "IAP", "GPT", "LLM", "RAG", "MCP", "SDK", "IDE", "K8S", "GEMINI",
    "CLAUDE", "FLASH", "PRO", "A2A", "STEP", "TASK", "PHASE", "BUG", "FIX", "FEAT",
}


def load_session_cost_module(explicit_path: str | None = None):
    """Dynamically load sibling antigravity-session-cost/scripts/session_cost.py."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(os.path.expanduser(explicit_path)).resolve())
    # Sibling skill in the same skills directory
    candidates.append(SKILL_ROOT.parent / "antigravity-session-cost" / "scripts" / "session_cost.py")
    # Common global/workspace fallback locations
    candidates.append(Path.home() / ".gemini" / "config" / "skills" / "antigravity-session-cost" / "scripts" / "session_cost.py")
    candidates.append(Path.home() / ".agents" / "skills" / "antigravity-session-cost" / "scripts" / "session_cost.py")

    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("session_cost", str(path))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["session_cost"] = mod
                spec.loader.exec_module(mod)
                return mod, path

    raise FileNotFoundError(
        "Could not locate antigravity-session-cost/scripts/session_cost.py. "
        "Pass --session-cost-script <path>."
    )


def resolve_gemini_root(sc: Any, explicit_gemini_dir: str | None) -> Path:
    """Resolve the active Antigravity config root deterministically."""
    if explicit_gemini_dir:
        return Path(os.path.expanduser(explicit_gemini_dir)).resolve()
    env_dir = os.environ.get("AGY_COST_GEMINI_DIR") or os.environ.get("GEMINI_DIR")
    if env_dir and env_dir.strip():
        return Path(os.path.expanduser(env_dir.strip())).resolve()
    if hasattr(sc, "detect_active_gemini_dir"):
        detected = sc.detect_active_gemini_dir()
        if detected:
            return Path(detected).resolve()
    cfg = sc.load_runtime_config()
    if cfg.get("gemini_dir"):
        return Path(os.path.expanduser(str(cfg["gemini_dir"]))).resolve()
    return (Path.home() / ".gemini").resolve()


def _parse_proto(data: bytes) -> list[tuple[int, str, Any]]:
    """Minimal protobuf wire-format decoder for gen_metadata blobs."""
    i = 0
    n = len(data)
    out: list[tuple[int, str, Any]] = []
    while i < n:
        shift = 0
        key = 0
        while i < n:
            b = data[i]
            i += 1
            key |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        fnum = key >> 3
        wtype = key & 7
        if fnum == 0 or wtype not in (0, 1, 2, 5):
            break
        if wtype == 0:
            shift = 0
            val = 0
            while i < n:
                b = data[i]
                i += 1
                val |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            out.append((fnum, "varint", val))
        elif wtype == 1:
            out.append((fnum, "fixed64", data[i : i + 8]))
            i += 8
        elif wtype == 2:
            shift = 0
            ln = 0
            while i < n:
                b = data[i]
                i += 1
                ln |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            if ln < 0 or i + ln > n:
                break
            out.append((fnum, "bytes", data[i : i + ln]))
            i += ln
        elif wtype == 5:
            out.append((fnum, "fixed32", data[i : i + 4]))
            i += 4
    return out


def _db_session_tokens(
    cid: str,
    conv_dir: Path,
    sc: Any,
    rate_card: dict[str, Any],
) -> dict[str, Any] | None:
    """Extract per-step token counts and model IDs from conversations/<cid>.db."""
    db_file = conv_dir / f"{cid}.db"
    if not db_file.is_file():
        return None
    try:
        cdb = sqlite3.connect(str(db_file))
        rows = cdb.execute("SELECT idx, data FROM gen_metadata ORDER BY idx").fetchall()
        cdb.close()
    except Exception:
        return None

    in_sum = cache_sum = out_sum = steps = 0
    cost_sum = save_sum = 0.0
    any_est = False
    models: set[str] = set()

    for _, blob in rows:
        if not isinstance(blob, (bytes, bytearray)):
            continue
        top = {f: v for f, typ, v in _parse_proto(bytes(blob)) if typ == "bytes"}
        if 1 not in top:
            continue
        f1 = _parse_proto(top[1])
        f4_list = [v for f, typ, v in f1 if f == 4 and typ == "bytes"]
        if not f4_list:
            continue
        f4 = {f: v for f, typ, v in _parse_proto(f4_list[0]) if typ == "varint"}
        in_tok = int(f4.get(2, 0))
        out_tok = int(f4.get(3, 0))
        cache_tok = int(f4.get(5, 0))
        if in_tok == 0 and out_tok == 0 and cache_tok == 0:
            continue
        model_id = ""
        for f, typ, v in f1:
            if f == 19 and typ == "bytes":
                try:
                    model_id = v.decode("utf-8").strip()
                except Exception:
                    pass
                break
        c_usd, s_usd, rates = sc.price_step_detail(model_id, in_tok, cache_tok, out_tok, rate_card)
        if rates.estimated:
            any_est = True
        in_sum += in_tok
        cache_sum += cache_tok
        out_sum += out_tok
        steps += 1
        cost_sum += c_usd
        save_sum += s_usd
        models.add(model_id or rates.key)

    return {
        "in": in_sum,
        "cache": cache_sum,
        "out": out_sum,
        "steps": steps,
        "cost": cost_sum,
        "saved": save_sum,
        "estimated": any_est,
        "models": models,
    }


def compute_session_unified(
    root_cid: str,
    brain_dir: Path,
    conv_dir: Path,
    summary_con: sqlite3.Connection | None,
    sc: Any,
    rate_card: dict[str, Any],
    transcript_only: bool = False,
) -> dict[str, Any]:
    """Compute recursive cost for a root session, preferring transcript.jsonl with DB backfill."""
    transcript_path = brain_dir / root_cid / ".system_generated" / "logs" / "transcript.jsonl"
    sc_cost = (
        sc.compute_session_cost(transcript_path, rate_card, cache_dir=sc.DEFAULT_CACHE_DIR)
        if transcript_path.is_file()
        else {"steps": 0}
    )
    if sc_cost.get("steps", 0) > 0:
        return {
            "source": "transcript.jsonl",
            "total_usd": float(sc_cost["total_usd"]),
            "main_usd": float(sc_cost["main_usd"]),
            "subagent_usd": float(sc_cost["subagent_usd"]),
            "subagent_count": int(sc_cost["subagent_count"]),
            "cache_savings_usd": float(sc_cost["cache_savings_usd"]),
            "input_tokens": int(sc_cost["input_tokens"]),
            "cache_read_tokens": int(sc_cost["cache_read_tokens"]),
            "output_tokens": int(sc_cost["output_tokens"]),
            "steps": int(sc_cost["steps"]),
            "estimated": bool(sc_cost["estimated"]),
            "models": sorted(sc_cost["models"].keys()),
        }

    if transcript_only:
        return {
            "source": "transcript.jsonl",
            "total_usd": 0.0,
            "main_usd": 0.0,
            "subagent_usd": 0.0,
            "subagent_count": 0,
            "cache_savings_usd": 0.0,
            "input_tokens": 0,
            "cache_read_tokens": 0,
            "output_tokens": 0,
            "steps": 0,
            "estimated": False,
            "models": [],
        }

    visited: set[str] = set()
    main_usd = sub_usd = save_usd = 0.0
    in_t = cache_t = out_t = steps = sub_cnt = 0
    any_est = False
    models: set[str] = set()

    def _walk(cid: str, is_root: bool, depth: int) -> None:
        nonlocal main_usd, sub_usd, save_usd, in_t, cache_t, out_t, steps, sub_cnt, any_est
        if cid in visited or depth > 4:
            return
        visited.add(cid)
        if not is_root:
            sub_cnt += 1
        res = _db_session_tokens(cid, conv_dir, sc, rate_card)
        if res:
            if is_root:
                main_usd += res["cost"]
            else:
                sub_usd += res["cost"]
            save_usd += res["saved"]
            in_t += res["in"]
            cache_t += res["cache"]
            out_t += res["out"]
            steps += res["steps"]
            any_est = any_est or res["estimated"]
            models.update(res["models"])

        kids: set[str] = set()
        ct = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
        if ct.is_file():
            delta = sc._read_transcript_incremental(ct, default_model="", cache_dir=sc.DEFAULT_CACHE_DIR)
            for k in delta.child_ids:
                kl = k.lower()
                if kl != cid and (conv_dir / f"{kl}.db").is_file():
                    kids.add(kl)
        if summary_con is not None:
            try:
                for (k,) in summary_con.execute(
                    "SELECT conversation_id FROM conversation_parents WHERE parent_id = ?", (cid,)
                ).fetchall():
                    kl = str(k).lower()
                    if kl != cid:
                        kids.add(kl)
            except sqlite3.Error:
                pass
        for k in sorted(kids):
            _walk(k, False, depth + 1)

    _walk(root_cid, True, 0)
    return {
        "source": "conversations.db",
        "total_usd": round(main_usd + sub_usd, 6),
        "main_usd": round(main_usd, 6),
        "subagent_usd": round(sub_usd, 6),
        "subagent_count": sub_cnt,
        "cache_savings_usd": round(save_usd, 6),
        "input_tokens": in_t,
        "cache_read_tokens": cache_t,
        "output_tokens": out_t,
        "steps": steps,
        "estimated": any_est,
        "models": sorted(models),
    }


def _filter_ticket_keys(keys: list[str], allowed_prefixes: set[str] | None) -> list[str]:
    out: list[str] = []
    for k in keys:
        ku = k.upper()
        pref = ku.split("-", 1)[0]
        if pref in IGNORE_PREFIXES:
            continue
        if allowed_prefixes and pref not in allowed_prefixes:
            continue
        out.append(ku)
    return out


def detect_session_ticket(
    cid: str,
    title: str,
    brain_dir: Path,
    allowed_prefixes: set[str] | None,
) -> tuple[str | None, str]:
    """Identify the Jira ticket targeted by a session, excluding SKILL boilerplate & ask_question options."""
    if "jira skill" in (title or "").lower() and "refactor" in (title or "").lower():
        return "META: Jira Skill Tooling", "meta"

    t = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
    if not t.is_file():
        return None, "no_transcript"

    view_keys: list[str] = []
    dispatch_keys: list[str] = []
    req_keys: list[str] = []
    browse_keys: list[str] = []
    has_jira_activity = False

    prefix_list = sorted(allowed_prefixes) if allowed_prefixes else ["OPS"]
    ci_prefix_re = re.compile(r"\b((?:" + "|".join(re.escape(p) for p in prefix_list) + r")-\d+)\b", re.I)

    with t.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                st = json.loads(line)
            except json.JSONDecodeError:
                continue
            stype = st.get("type", "")
            content = st.get("content") or ""
            if stype == "USER_INPUT" and isinstance(content, str):
                reqs = USER_REQ_RE.findall(content) or [content]
                for r in reqs:
                    rl = r.lower()
                    if "/jira-get-ticket" in rl or "/jira-manage-ticket" in rl:
                        has_jira_activity = True
                    req_keys.extend(_filter_ticket_keys(GENERIC_JIRA_KEY_RE.findall(r), allowed_prefixes))
                    req_keys.extend(_filter_ticket_keys(ci_prefix_re.findall(r), allowed_prefixes))
            elif stype == "PLANNER_RESPONSE":
                for tc in st.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    tname = str(tc.get("name") or "")
                    if tname == "ask_question":
                        continue
                    tc_str = json.dumps(tc)
                    if "acli jira" in tc_str.lower():
                        has_jira_activity = True
                    cmd_hits = re.findall(
                        r"acli\s+jira\s+workitem\s+(?:view|edit|transition|comment)\s+(?:--key\s+)?([A-Z][A-Z0-9]{1,9}-\d+)",
                        tc_str,
                        re.I,
                    )
                    view_keys.extend(_filter_ticket_keys(cmd_hits, allowed_prefixes))
                    if tname in ("run_command", "call_mcp_tool") and (
                        "coder" in tc_str.lower() or "geap" in tc_str.lower() or "dispatch" in tc_str.lower()
                    ):
                        dispatch_keys.extend(
                            _filter_ticket_keys(GENERIC_JIRA_KEY_RE.findall(tc_str), allowed_prefixes)
                        )
                if isinstance(content, str):
                    br_hits = re.findall(r"atlassian\.net/browse/([A-Z][A-Z0-9]{1,9}-\d+)", content, re.I)
                    if br_hits:
                        has_jira_activity = True
                        browse_keys.extend(_filter_ticket_keys(br_hits, allowed_prefixes))

    for bucket in (view_keys, dispatch_keys, req_keys, browse_keys):
        uniq = sorted(set(bucket))
        if len(uniq) == 1:
            return uniq[0], "ticket"
        if len(uniq) > 1:
            top = Counter(bucket).most_common(1)[0][0]
            others = ",".join(k for k in uniq if k != top)
            return f"{top} (+{others})", "multi_ticket"

    if has_jira_activity or "jira" in (title or "").lower():
        return "Unassigned (Search / Listing Only)", "search_only"
    return None, "non_jira"


def discover_candidate_sessions(
    brain_dir: Path,
    summary_con: sqlite3.Connection | None,
    allowed_prefixes: set[str] | None,
    exclude_ids: set[str],
) -> list[tuple[str, str, str]]:
    """Return list of (conversation_id, title, date_str) for candidate Jira root sessions."""
    results: list[tuple[str, str, str]] = []
    if summary_con is not None:
        try:
            # Query all root sessions and filter via title/FTS
            fts_terms = ['"jira-get-ticket"', '"jira-manage-ticket"', '"atlassian.net"']
            prefixes = sorted(allowed_prefixes) if allowed_prefixes else ["OPS"]
            for p in prefixes:
                for idx in range(1, 50):
                    fts_terms.append(f'"{p}-{idx}"')
            fts_query = " OR ".join(fts_terms)
            rows = summary_con.execute(
                """
                SELECT DISTINCT cs.conversation_id, COALESCE(cs.title, ''), COALESCE(cs.last_modified_time, '')
                FROM conversation_summaries cs
                WHERE (cs.parent_conversation_id IS NULL OR cs.parent_conversation_id = '')
                  AND (
                      cs.title LIKE '%Jira%' OR cs.title LIKE '%jira%'
                      OR cs.conversation_id IN (
                          SELECT DISTINCT conversation_id FROM conversations_fts
                          WHERE conversations_fts MATCH ?
                      )
                  )
                ORDER BY cs.last_modified_time
                """,
                (fts_query,),
            ).fetchall()
            for cid, title, ts in rows:
                cid_l = str(cid).lower()
                if cid_l in exclude_ids:
                    continue
                results.append((cid_l, str(title), str(ts)[:10]))
            return results
        except sqlite3.Error:
            pass

    # Fallback: scan brain/*/transcript.jsonl directly
    for t in sorted(brain_dir.glob("*/.system_generated/logs/transcript.jsonl")):
        cid = t.parent.parent.parent.name.lower()
        if cid in exclude_ids:
            continue
        mtime = datetime.fromtimestamp(t.stat().st_mtime).strftime("%Y-%m-%d")
        results.append((cid, "", mtime))
    return results


def resolve_date_range(
    since: str,
    until: str,
    date_range: str,
    all_time: bool,
    today: date | None = None,
) -> tuple[str, str, str]:
    """Resolve effective (since_iso, until_iso, label) date filter.

    When no date filter is provided and ``all_time`` is False, defaults to the
    start of last month through today (covering last month + current month).
    """
    ref_today = today or date.today()

    if all_time:
        return "", "", "all-time"

    eff_since = since.strip()
    eff_until = until.strip()

    if date_range.strip():
        raw = date_range.strip()
        for sep in ("..", " to ", ":", ","):
            if sep in raw:
                parts = [p.strip() for p in raw.split(sep, 1)]
                if len(parts) == 2:
                    if parts[0] and not eff_since:
                        eff_since = parts[0]
                    if parts[1] and not eff_until:
                        eff_until = parts[1]
                    break
        else:
            # Single date or YYYY-MM prefix
            if re.fullmatch(r"\d{4}-\d{2}", raw):
                y, m = map(int, raw.split("-"))
                next_y, next_m = (y + 1, 1) if m == 12 else (y, m + 1)
                last_day = date.fromordinal(date(next_y, next_m, 1).toordinal() - 1)
                eff_since = eff_since or f"{y:04d}-{m:02d}-01"
                eff_until = eff_until or last_day.isoformat()
            elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                eff_since = eff_since or raw
                eff_until = eff_until or raw
            else:
                raise ValueError(
                    f"Invalid --date-range '{raw}'. Use YYYY-MM-DD..YYYY-MM-DD, YYYY-MM, or YYYY-MM-DD."
                )

    if not eff_since and not eff_until:
        # Default: first day of last month through today (last month + current month)
        if ref_today.month == 1:
            last_month_start = date(ref_today.year - 1, 12, 1)
        else:
            last_month_start = date(ref_today.year, ref_today.month - 1, 1)
        eff_since = last_month_start.isoformat()
        eff_until = ref_today.isoformat()
        return eff_since, eff_until, f"{eff_since} – {eff_until} (default: last month + current month)"

    # Validate explicit dates if provided
    for flag_val in (eff_since, eff_until):
        if flag_val:
            date.fromisoformat(flag_val)

    label = f"{eff_since or 'start'} – {eff_until or 'present'}"
    return eff_since, eff_until, label


def render_markdown_report(
    records: list[dict[str, Any]],
    aggregated: dict[str, dict[str, Any]],
    grand: dict[str, Any],
    rate_source: str,
    gemini_root: Path,
    date_filter_label: str,
) -> str:
    dates = [r["date"] for r in records if r["date"]]
    date_span = f"{min(dates)} – {max(dates)}" if dates else "N/A"
    uncached_total = grand["total_usd"] + grand["cache_savings_usd"]
    cache_pct = (grand["cache_savings_usd"] / uncached_total * 100.0) if uncached_total > 0 else 0.0

    sorted_tickets = sorted(aggregated.items(), key=lambda kv: kv[1]["total_usd"], reverse=True)

    # Breakdown by source
    by_src: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"sessions": 0, "subagents": 0, "steps": 0, "in": 0, "cache": 0, "out": 0, "total": 0.0, "saved": 0.0, "dates": []}
    )
    for r in records:
        s = by_src[r["source"]]
        s["sessions"] += 1
        s["subagents"] += r["subagent_count"]
        s["steps"] += r["steps"]
        s["in"] += r["input_tokens"]
        s["cache"] += r["cache_read_tokens"]
        s["out"] += r["output_tokens"]
        s["total"] += r["total_usd"]
        s["saved"] += r["cache_savings_usd"]
        if r["date"]:
            s["dates"].append(r["date"])

    lines: list[str] = []
    lines.append("# Jira Ticket Token & Spend Report")
    lines.append("")
    lines.append(
        f"Aggregated token usage, estimated USD spend, and prompt-cache savings across all local "
        f"Antigravity CLI sessions tied to Jira tickets (`{date_span}`)."
    )
    lines.append("")
    lines.append("> [!NOTE]")
    lines.append(
        f"> **Date Filter:** `{date_filter_label}` | **Config Root:** `{gemini_root}` | "
        f"**Rate Card:** `{rate_source}` | **Generated:** `{datetime.now().strftime('%Y-%m-%d %H:%M')}`"
    )
    lines.append("")
    lines.append("## Executive Summary")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("| :--- | ---: |")
    lines.append(f"| **Total Jira Root Sessions** | {grand['sessions']} |")
    lines.append(f"| **Spawned Subagent Sessions** | {grand['subagents']} |")
    lines.append(f"| **Total LLM Steps** | {grand['steps']:,} |")
    lines.append(f"| **Total Input Tokens** | {grand['in']:,} |")
    lines.append(f"| **Total Cache Read Tokens** | {grand['cache']:,} |")
    lines.append(f"| **Total Output Tokens** | {grand['out']:,} |")
    est_grand = "~" if grand["estimated"] else ""
    lines.append(
        f"| **Total Spend (USD)** | **{est_grand}${grand['total_usd']:.2f}** "
        f"*(Main {est_grand}${grand['main_usd']:.2f} / Subagents {est_grand}${grand['sub_usd']:.2f})* |"
    )
    lines.append(
        f"| **Total Prompt-Cache Savings** | **${grand['cache_savings_usd']:.2f}** "
        f"*(~{cache_pct:.1f}% reduction vs. uncached input)* |"
    )
    lines.append("")

    if sorted_tickets:
        chart_items = sorted_tickets[:10]
        max_val = max(a["total_usd"] for _, a in chart_items)
        y_top = max(5, int((max_val * 1.15 + 4) // 5 * 5))
        def _short_label(tk: str) -> str:
            if tk.startswith("Unassigned"):
                return "Search Only"
            if tk.startswith("META:"):
                return "Skill Meta"
            return tk.replace(" (+", "+").replace(")", "")[:12]
        x_labels = ", ".join(f'"{_short_label(tk)}"' for tk, _ in chart_items)
        y_vals = ", ".join(f"{a['total_usd']:.2f}" for _, a in chart_items)
        lines.append("```mermaid")
        lines.append("xychart-beta")
        lines.append('    title "Aggregated USD Spend by Jira Ticket"')
        lines.append(f"    x-axis [{x_labels}]")
        lines.append(f'    y-axis "USD Spend ($)" 0 --> {y_top}')
        lines.append(f"    bar [{y_vals}]")
        lines.append("```")
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## Aggregated Spend by Jira Ticket")
    lines.append("")
    lines.append(
        "| Jira Ticket | Sessions | Subagents | Steps | Input Tokens | Cache Read Tokens | "
        "Output Tokens | Main USD | Subagent USD | Total USD | Share | Cache Savings |"
    )
    lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for tk, a in sorted_tickets:
        est = "~" if a["estimated"] else ""
        share = (a["total_usd"] / grand["total_usd"] * 100.0) if grand["total_usd"] > 0 else 0.0
        lines.append(
            f"| **{tk}** | {a['sessions']} | {a['subagents']} | {a['steps']:,} | {a['in']:,} | "
            f"{a['cache']:,} | {a['out']:,} | {est}${a['main_usd']:.2f} | {est}${a['sub_usd']:.2f} | "
            f"**{est}${a['total_usd']:.2f}** | {share:.1f}% | ${a['cache_saved']:.2f} |"
        )
    lines.append(
        f"| **Grand Total** | **{grand['sessions']}** | **{grand['subagents']}** | **{grand['steps']:,}** | "
        f"**{grand['in']:,}** | **{grand['cache']:,}** | **{grand['out']:,}** | **{est_grand}${grand['main_usd']:.2f}** | "
        f"**{est_grand}${grand['sub_usd']:.2f}** | **{est_grand}${grand['total_usd']:.2f}** | **100.0%** | **${grand['cache_savings_usd']:.2f}** |"
    )
    lines.append("")

    lines.append("## Breakdown by Telemetry Source")
    lines.append("")
    lines.append("| Source | Date Range | Sessions | Subagents | Steps | Input Tokens | Cache Read Tokens | Output Tokens | Total USD | Cache Savings |")
    lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for src in ("transcript.jsonl", "conversations.db"):
        if src not in by_src:
            continue
        s = by_src[src]
        span = f"{min(s['dates'])} – {max(s['dates'])}" if s["dates"] else "N/A"
        lines.append(
            f"| `{src}` | {span} | {s['sessions']} | {s['subagents']} | {s['steps']:,} | "
            f"{s['in']:,} | {s['cache']:,} | {s['out']:,} | ${s['total']:.2f} | ${s['saved']:.2f} |"
        )
    lines.append("")

    lines.append("## Top 15 Highest-Spend Sessions")
    lines.append("")
    lines.append("| Date | Ticket | Session | Source | Subagents | Input | Cache Read | Output | Total USD | Models |")
    lines.append("| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |")
    for r in sorted(records, key=lambda x: x["total_usd"], reverse=True)[:15]:
        est = "~" if r["estimated"] else ""
        mods = ", ".join(f"`{m}`" for m in r["models"])
        lines.append(
            f"| {r['date']} | **{r['ticket']}** | [{r['cid'][:8]}](conversation://{r['cid']}) | `{r['source']}` | "
            f"{r['subagent_count']} | {r['input_tokens']:,} | {r['cache_read_tokens']:,} | {r['output_tokens']:,} | "
            f"**{est}${r['total_usd']:.2f}** | {mods} |"
        )
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## Complete Per-Ticket Session Appendix")
    lines.append("")
    by_tk: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_tk[r["ticket"]].append(r)

    for tk, a in sorted_tickets:
        est_tk = "~" if a["estimated"] else ""
        lines.append(f"### {tk} ({a['sessions']} sessions, {est_tk}${a['total_usd']:.2f})")
        lines.append("")
        lines.append("| Date | Session | Title | Source | Subagents | Steps | Input | Cache Read | Output | Total USD |")
        lines.append("| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for r in sorted(by_tk[tk], key=lambda x: (x["date"], x["total_usd"]), reverse=True):
            est = "~" if r["estimated"] else ""
            safe_title = (r["title"] or "(untitled)").replace("|", "\\|")[:55]
            lines.append(
                f"| {r['date']} | [{r['cid'][:8]}](conversation://{r['cid']}) | {safe_title} | `{r['source']}` | "
                f"{r['subagent_count']} | {r['steps']} | {r['input_tokens']:,} | {r['cache_read_tokens']:,} | "
                f"{r['output_tokens']:,} | {est}${r['total_usd']:.2f} |"
            )
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## Methodology & Pricing Notes")
    lines.append("")
    lines.append(
        "1. **Ticket Attribution:** Tickets are resolved from executed `acli jira workitem view|edit|transition|comment` "
        "commands, `coder-dispatch` payloads, `<USER_REQUEST>` blocks, and `atlassian.net/browse/` links. "
        "`<SKILL>` boilerplate examples and `ask_question` multiple-choice option lists are excluded."
    )
    lines.append(
        "2. **Estimated Indicator (`~`):** Steps whose model ID is missing or absent from the active rate card "
        "fall back to `default_fallback` (`$2.00 / 1M` input, `$10.00 / 1M` output, `$0.10 / 1M` cache read). "
        "Add model entries under `overrides` in `~/.config/antigravity-session-cost/config.json` to clear `~`."
    )
    lines.append(
        "3. **No Double Counting:** Each root session recursively rolls up spawned subagents once; child "
        "conversations are never counted as standalone root sessions."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate an aggregated Jira ticket token & USD spend report across Antigravity CLI sessions."
    )
    parser.add_argument("--output-dir", default="reporting", help="Directory where the report is saved (default: reporting)")
    parser.add_argument("--filename", default="", help="Optional custom output filename (default: jira-ticket-cost-report-YYYY-MM-DD.md)")
    parser.add_argument("--format", choices=("md", "json", "both"), default="md", help="Output format (default: md)")
    parser.add_argument("--project-prefix", action="append", default=[], help="Restrict to Jira project prefix(es), e.g. --project-prefix OPS")
    parser.add_argument("--date-range", default="", help="Date range filter: YYYY-MM-DD..YYYY-MM-DD, YYYY-MM, or YYYY-MM-DD")
    parser.add_argument("--since", default="", help="Include sessions on or after YYYY-MM-DD")
    parser.add_argument("--until", default="", help="Include sessions on or before YYYY-MM-DD")
    parser.add_argument("--all-time", action="store_true", help="Include all historical sessions (overrides the default last-month + current-month window)")
    parser.add_argument("--transcript-only", action="store_true", help="Skip conversations.db backfill; use transcript.jsonl only")
    parser.add_argument("--gemini-dir", default="", help="Override Antigravity config root (e.g. ~/.gemini)")
    parser.add_argument("--exclude-session", action="append", default=[], help="Exclude specific conversation UUID(s)")
    parser.add_argument("--session-cost-script", default="", help="Explicit path to antigravity-session-cost/scripts/session_cost.py")
    args = parser.parse_args()

    eff_since, eff_until, date_filter_label = resolve_date_range(
        since=args.since,
        until=args.until,
        date_range=args.date_range,
        all_time=args.all_time,
    )

    sc, sc_path = load_session_cost_module(args.session_cost_script or None)
    rate_card, rate_source = sc.load_rate_card()
    gemini_root = resolve_gemini_root(sc, args.gemini_dir or None)

    cli_dir = gemini_root / "antigravity-cli"
    brain_dir = cli_dir / "brain"
    conv_dir = cli_dir / "conversations"
    summary_db = cli_dir / "conversation_summaries.db"
    summary_con = sqlite3.connect(str(summary_db)) if summary_db.is_file() else None

    allowed_prefixes = {p.upper().strip() for p in args.project_prefix if p.strip()} or None
    exclude_ids = {cid.lower().strip() for cid in args.exclude_session if cid.strip()}

    candidates = discover_candidate_sessions(brain_dir, summary_con, allowed_prefixes, exclude_ids)

    records: list[dict[str, Any]] = []
    for cid, title, date_str in candidates:
        if eff_since and date_str and date_str < eff_since:
            continue
        if eff_until and date_str and date_str > eff_until:
            continue
        ticket, kind = detect_session_ticket(cid, title, brain_dir, allowed_prefixes)
        if not ticket or kind in ("non_jira", "no_transcript"):
            continue
        cost = compute_session_unified(
            cid,
            brain_dir=brain_dir,
            conv_dir=conv_dir,
            summary_con=summary_con,
            sc=sc,
            rate_card=rate_card,
            transcript_only=args.transcript_only,
        )
        if cost["steps"] == 0:
            continue
        records.append({
            "date": date_str,
            "cid": cid,
            "title": title or "(untitled)",
            "ticket": ticket,
            "kind": kind,
            **cost,
        })

    if summary_con is not None:
        summary_con.close()

    aggregated: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "sessions": 0, "subagents": 0, "steps": 0,
        "in": 0, "cache": 0, "out": 0,
        "main_usd": 0.0, "sub_usd": 0.0, "total_usd": 0.0, "cache_saved": 0.0,
        "estimated": False, "sources": set(), "models": set(),
    })
    grand: dict[str, Any] = {
        "sessions": 0, "subagents": 0, "steps": 0,
        "in": 0, "cache": 0, "out": 0,
        "main_usd": 0.0, "sub_usd": 0.0, "total_usd": 0.0, "cache_savings_usd": 0.0,
        "estimated": False,
    }

    for r in records:
        a = aggregated[r["ticket"]]
        a["sessions"] += 1
        a["subagents"] += r["subagent_count"]
        a["steps"] += r["steps"]
        a["in"] += r["input_tokens"]
        a["cache"] += r["cache_read_tokens"]
        a["out"] += r["output_tokens"]
        a["main_usd"] += r["main_usd"]
        a["sub_usd"] += r["subagent_usd"]
        a["total_usd"] += r["total_usd"]
        a["cache_saved"] += r["cache_savings_usd"]
        a["estimated"] = a["estimated"] or r["estimated"]
        a["sources"].add(r["source"])
        a["models"].update(r["models"])

        grand["sessions"] += 1
        grand["subagents"] += r["subagent_count"]
        grand["steps"] += r["steps"]
        grand["in"] += r["input_tokens"]
        grand["cache"] += r["cache_read_tokens"]
        grand["out"] += r["output_tokens"]
        grand["main_usd"] += r["main_usd"]
        grand["sub_usd"] += r["subagent_usd"]
        grand["total_usd"] += r["total_usd"]
        grand["cache_savings_usd"] += r["cache_savings_usd"]
        grand["estimated"] = grand["estimated"] or r["estimated"]

    out_dir = Path(os.path.expanduser(args.output_dir)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    base_name = args.filename.strip() or f"jira-ticket-cost-report-{today}.md"
    if not base_name.endswith((".md", ".json")):
        base_name += ".md" if args.format != "json" else ".json"

    written: list[Path] = []
    if args.format in ("md", "both"):
        md_name = base_name if base_name.endswith(".md") else Path(base_name).stem + ".md"
        md_path = out_dir / md_name
        md_text = render_markdown_report(records, aggregated, grand, rate_source, gemini_root, date_filter_label)
        md_path.write_text(md_text, encoding="utf-8")
        written.append(md_path)

    if args.format in ("json", "both"):
        json_name = base_name if base_name.endswith(".json") else Path(base_name).stem + ".json"
        json_path = out_dir / json_name
        payload = {
            "generated_at": datetime.now().isoformat(),
            "date_range": {"since": eff_since or None, "until": eff_until or None, "label": date_filter_label},
            "gemini_root": str(gemini_root),
            "rate_card_source": rate_source,
            "session_cost_script": str(sc_path),
            "grand_total": grand,
            "by_ticket": {
                tk: {k: (sorted(v) if isinstance(v, set) else v) for k, v in a.items()}
                for tk, a in sorted(aggregated.items(), key=lambda kv: kv[1]["total_usd"], reverse=True)
            },
            "sessions": records,
        }
        json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        written.append(json_path)

    est = "~" if grand["estimated"] else ""
    print(
        f"Jira ticket cost report generated [{date_filter_label}]: {grand['sessions']} root sessions, "
        f"{grand['subagents']} subagents, {grand['steps']:,} steps, "
        f"total {est}${grand['total_usd']:.2f} (cache savings ${grand['cache_savings_usd']:.2f})."
    )
    for p in written:
        print(f"Written: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
