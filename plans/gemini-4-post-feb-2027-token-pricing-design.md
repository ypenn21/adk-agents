# Feature Implementation Plan: Gemini 4 Post-Feb 2027 Token Pricing Update

## 📋 Todo Checklist
- [x] Task 1: Update `MODEL_PRICING`, `calculate_token_spend()`, `write_token_usage_report()`, and model-aware `MAX_SPEND_USD` derivation in `.github/scripts/helper.py`
- [x] Task 2: Remove hardcoded legacy rate fallbacks in `.github/scripts/tests/eval/eval_runner.py` and update pricing docstrings in `.github/scripts/tests/eval/metrics.py`
- [x] Task 3: Sync post-Jan/Feb 2027 rates and optional `cache_write` fields in `.agents/skills/antigravity-session-cost/config/rate_card.json`
- [x] Task 4: Update existing unit/contract/replay tests and add new post-Feb 2027 Gemini 4, cache-write, and model-aware `MAX_SPEND_USD` tests across `.github/scripts/tests/test_helper.py`, `.github/scripts/tests/test_pr_reviewer_agent.py`, `.github/scripts/tests/test_eval_metrics_and_runner.py`, and `.github/scripts/tests/eval/test_replay_pipeline.py`
- [x] Task 5: Update tokenomics rate tables, cost upper-bound scenarios, and formulas in `.github/CI_CD.md`

---

## 🔍 Analysis & Investigation

### Codebase Structure

| File Path | Current Responsibility | Target Changes |
| :--- | :--- | :--- |
| [`.github/scripts/helper.py`](file:///Users/yannipeng/git-projects/adk-agents/.github/scripts/helper.py) | Single source of truth for `MODEL_PRICING`, `calculate_token_spend()`, `write_token_usage_report()`, and `resolve_env_config()`. | Update `MODEL_PRICING` to post-Feb 2027 Standard Global rates for Gemini 4 (`hydrogen`, `neon`, `neon-cyber`, `carbon`, `carbon-cyber-permissive`, `argon`, `argon-cyber-permissive`), `default`, and post-Jan 2027 Gemini 3.x Flash (`3.8`, `3.7`, `3.6`); add optional `cache_write_per_m` & `cache_write_tokens` extraction; make `MAX_SPEND_USD` derivation model-aware. |
| [`.github/scripts/tests/eval/eval_runner.py`](file:///Users/yannipeng/git-projects/adk-agents/.github/scripts/tests/eval/eval_runner.py) | Renders `eval-summary.md` & `$GITHUB_STEP_SUMMARY` token spend breakdown using `MODEL_PRICING`. | Replace hardcoded fallback literals (`0.75`, `0.075`, `3.75`) in `generate_markdown_summary()` with `MODEL_PRICING["default"]` lookups. |
| [`.github/scripts/tests/eval/metrics.py`](file:///Users/yannipeng/git-projects/adk-agents/.github/scripts/tests/eval/metrics.py) | Imports `MODEL_PRICING` & `calculate_token_spend` from `helper.py` to score evaluation runs. | Update stale docstring in `calculate_total_and_average_spend()` that still cites `$0.75 / $0.075 / $3.75`. |
| [`.agents/skills/antigravity-session-cost/config/rate_card.json`](file:///Users/yannipeng/git-projects/adk-agents/.agents/skills/antigravity-session-cost/config/rate_card.json) | Local session cost rate card for Antigravity CLI telemetry. | Already has post-Feb 2027 Gemini 4 rates; sync `gemini-3.8-flash` (plus `gemini-3.7-flash`/`gemini-3.6-flash`) to `$1.50 / $7.50 / $0.15`, add `cache_write` to `gemini-4-hydrogen` (`1.875`) and `gemini-4-neon` (`3.75`), and bump `updated_at`. |
| [`.github/scripts/tests/test_helper.py`](file:///Users/yannipeng/git-projects/adk-agents/.github/scripts/tests/test_helper.py) | Unit tests for `calculate_token_spend`, `resolve_env_config`, and `write_token_usage_report`. | Update expected USD totals for post-Feb 2027 rates; add coverage for `gemini-4-neon`, `gemini-4-carbon`, `cache_write_tokens`, and model-aware `MAX_SPEND_USD` ceilings. |
| [`.github/scripts/tests/test_pr_reviewer_agent.py`](file:///Users/yannipeng/git-projects/adk-agents/.github/scripts/tests/test_pr_reviewer_agent.py) | Acceptance/contract tests for PR Reviewer Agent budget halt and telemetry. | Update `test_run_pr_review_budget_halt_flow` expected `total_cost_usd` (`0.1515` → `0.3015`). |
| [`.github/scripts/tests/test_eval_metrics_and_runner.py`](file:///Users/yannipeng/git-projects/adk-agents/.github/scripts/tests/test_eval_metrics_and_runner.py) | Unit tests for `evaluate_case_assertions` and `generate_markdown_summary`. | Update expected cost and Markdown rate table assertions for `gemini-4-hydrogen`, `gemini-4-argon`, `gemini-4-neon`, and `gemini-4-carbon`. |
| [`.github/scripts/tests/eval/test_replay_pipeline.py`](file:///Users/yannipeng/git-projects/adk-agents/.github/scripts/tests/eval/test_replay_pipeline.py) | Tier 2 offline cassette replay tests. | Update `test_offline_token_spend_calculation_zero_network` expected formula from `$0.75/$3.75` to `$1.50/$7.50`. |
| [`.github/CI_CD.md`](file:///Users/yannipeng/git-projects/adk-agents/.github/CI_CD.md) | CI/CD tokenomics, budget caps, and evaluation telemetry documentation. | Update Section 5.1–5.4 and Section 9.3 with post-Feb 2027 Gemini 4 rates, model-aware `MAX_SPEND_USD` formula, and recalculated worst-case cost scenarios (`$2.70 USD` max for Hydrogen). |

### Reference Plans
This design builds directly on the architecture established in:
- [`plans/pr-reviewer-token-spend-cap.md`](file:///Users/yannipeng/git-projects/adk-agents/plans/pr-reviewer-token-spend-cap.md) — Introduced `MODEL_PRICING`, `calculate_token_spend()`, `write_token_usage_report()`, and `MAX_SPEND_USD` ceiling derivation in `resolve_env_config()`.
- [`plans/inference-eval-token-telemetry-design.md`](file:///Users/yannipeng/git-projects/adk-agents/plans/inference-eval-token-telemetry-design.md) — Unified token extraction via `extract_agent_usage_stats()`, added Quality Gate token telemetry, and wired per-case cost reporting into `eval_runner.py`.

### Current Architecture
1. **Single Rate Card Source**: `.github/scripts/helper.py::MODEL_PRICING` drives cost computation across `pr_reviewer_agent.py`, `quality_gate_agent.py`, `eval/metrics.py`, and `eval/eval_runner.py`.
2. **Stale Pre-2027 Pricing**:
   - `gemini-4-hydrogen` is misclassified under `# Gemini 3 Flash series` at introductory `$0.75 / $3.75 / $0.075`.
   - `gemini-4-neon` and `gemini-4-neon-cyber` are absent, causing them to silently fall back to `default` (`$0.75 / $3.75 / $0.075` — 4x under-reported).
   - `gemini-4-carbon` and `gemini-4-argon` reflect pre-Dec 2026 pricing (`$2.00 / $10.00 / $0.10`, 2x under-reported) while their `-cyber-permissive` variants are already at `$4.00 / $20.00 / $0.20`.
   - `gemini-3.8-flash` and `gemini-3.6-flash` still use introductory `$0.75 / $3.75 / $0.075` (which expired Dec 31, 2026).
3. **Hardcoded `MAX_SPEND_USD` Divisor**: `resolve_env_config()` (line 233 of `helper.py`) computes `spend_derived_tokens = int((resolved_spend_usd / 3.75) * 1_000_000)`. Under post-Feb 2027 rates (`$7.50`–`$20.00 / 1M` output), this allows 2x–5.33x more tokens than the configured dollar cap.

### Dependencies & Integration Points
- **Pricing Authority**: [Google Cloud Model Garden Pricing](https://cloud.google.com/model-garden/pricing) (Standard Global rates effective post-Jan 1 / Jan 12 / Feb 2027).
- **Antigravity SDK (`google.antigravity`)**: Emits `UsageMetadata` with `prompt_token_count`, `cached_content_token_count`, `candidates_token_count`, `thoughts_token_count`, `total_token_count`. Cache-write token counts are not yet emitted by the current SDK, so extraction must default cleanly to `0`.
- **CI/CD Workflows**: `.github/workflows/source-code-pii-review.yml` and `.github/workflows/inference-evaluation.yml` default `LLM_Model` to `gemini-4-hydrogen` and consume `reports/token-usage.json` and `reports/eval-summary.md`. No workflow YAML changes are required because model selection and pricing lookup happen dynamically in Python.

### Considerations & Challenges
1. **Preventing Double-Billing on Cache Writes**: When future SDK versions expose `cache_write_token_count` / `cache_creation_input_tokens`, `net_input` must be clamped as `max(0, prompt_tokens - cached_tokens - cache_write_tokens)` so cache-write tokens are billed once at `cache_write_per_m` rather than at both `input_per_m` and `cache_write_per_m`. When `cache_write_tokens == 0`, this reduces identically to `max(0, prompt_tokens - cached_tokens)`.
2. **Fallback Safety for Models with `N/A` Cache Write**: For Carbon, Argon, and Gemini 3.x models where `cache_write_per_m` is omitted (`None`), if `cache_write_tokens > 0` is ever passed, fallback to `input_rate` (`rate.get("cache_write_per_m") or input_rate`) rather than `$0.00`.
3. **Backwards Compatibility of Telemetry JSON**: `reports/token-usage.json` and `reports/quality-gate-token-usage.json` consumers (including `generate_job_summary.py` and existing tests) expect the existing schema. `calculate_token_spend()` will always return `"cache_write_tokens": int`, while `write_token_usage_report()` will only serialize `"cache_write_tokens"` when `> 0` (avoiding unnecessary schema noise when the SDK does not emit cache-write counts).
4. **Module Initialization Order in `helper.py`**: `resolve_env_config()` is defined near the top of `helper.py` (line 76) while `MODEL_PRICING` is near the bottom (line 1171). Because Python resolves module globals at function call time, `resolve_env_config()` can safely call `get_model_pricing(resolved_model)` without reordering the entire file.
5. **ADK / Django Separation**: All changes are strictly within `.github/scripts/`, `.agents/skills/`, and `.github/CI_CD.md`; zero Django or ADK runtime code is touched.

### Resolved Design Decisions
All four architectural trade-offs were clarified and confirmed with the user via `/grill-me`:

1. **Model Scope — All Gemini 4 + `default` + Gemini 3.x Flash + `rate_card.json` Sync**:
   - *Chosen Path*: Update all Gemini 4 models (`gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-neon-cyber`, `gemini-4-carbon`, `gemini-4-carbon-cyber-permissive`, `gemini-4-argon`, `gemini-4-argon-cyber-permissive`), align `default` to `gemini-4-hydrogen` (`$1.50 / $7.50 / $0.075`, `cache_write_per_m: 1.875`), update Gemini 3.x Flash (`gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.6-flash`) to their post-Jan 1, 2027 standard rates (`$1.50 / $7.50 / $0.15`), and sync `.agents/skills/antigravity-session-cost/config/rate_card.json`.
   - *Rationale*: Keeps the entire rate card consistent with post-Feb 2027 Model Garden pricing and eliminates silent fallback drift between CI agents and local session-cost telemetry.
2. **Pricing Tier — Standard Global Rates Only**:
   - *Chosen Path*: Use Standard Global rates only across `MODEL_PRICING` and `rate_card.json`.
   - *Rationale*: Matches existing `helper.py` and `rate_card.json` conventions and preserves the `calculate_token_spend(usage, model_name)` signature across all call sites.
3. **Model-Aware `MAX_SPEND_USD` Derivation**:
   - *Chosen Path*: Derive `spend_derived_tokens` in `resolve_env_config()` using the resolved model's `output_per_m` from `MODEL_PRICING` (`int((resolved_spend_usd / output_rate) * 1_000_000)`).
   - *Rationale*: Preserves the conservative worst-case dollar ceiling guarantee from `plans/pr-reviewer-token-spend-cap.md` across Hydrogen (`$7.50`), Neon (`$15.00`), and Carbon/Argon (`$20.00`).
4. **Future-Ready Optional Cache Write Pricing**:
   - *Chosen Path*: Store optional `cache_write_per_m` (`1.875` for Hydrogen/default, `3.75` for Neon/Neon Cyber; omitted for Carbon/Argon/Gemini 3.x) and extract optional `cache_write_tokens` (defaulting to `0`) in `calculate_token_spend()`.
   - *Rationale*: Captures the Jan 12, 2027 Model Garden cache-write rates immediately without breaking current SDK metadata extraction or downstream schemas.

---

## 📐 Technical Specification & Design

### Component Architecture
1. **Rate Card & Lookup Helper (`.github/scripts/helper.py`)**:
   - `MODEL_PRICING`: Canonical dictionary keyed by model ID with `input_per_m`, `output_per_m`, `cached_per_m`, and optional `cache_write_per_m`.
   - `get_model_pricing(model_name: str) -> dict[str, float]`: Helper returning `MODEL_PRICING.get(model_name, MODEL_PRICING["default"])` so `resolve_env_config()`, `calculate_token_spend()`, and `eval_runner.py` share one lookup path.
2. **Cost Engine (`calculate_token_spend`)**:
   - Extracts `prompt_tokens`, `cached_tokens`, `cache_write_tokens`, `candidate_tokens`, `thought_tokens`, `total_tokens`.
   - Computes:
     $$\text{net\_input} = \max(0, \text{prompt\_tokens} - \text{cached\_tokens} - \text{cache\_write\_tokens})$$
     $$\text{cost} = \frac{\text{net\_input} \cdot r_{\text{in}} + \text{cached\_tokens} \cdot r_{\text{cache\_read}} + \text{cache\_write\_tokens} \cdot r_{\text{cache\_write}} + (\text{candidate\_tokens} + \text{thought\_tokens}) \cdot r_{\text{out}}}{10^6}$$
3. **Model-Aware Spend Cap (`resolve_env_config`)**:
   - Looks up `output_rate = get_model_pricing(resolved_model)["output_per_m"]`.
   - Computes `spend_derived_tokens = int((resolved_spend_usd / output_rate) * 1_000_000)` when `resolved_spend_usd is not None and resolved_spend_usd > 0`.
4. **Evaluation Runner & Local Rate Card Sync**:
   - `eval_runner.py` dynamically pulls rates via `MODEL_PRICING.get(summary.model_name, MODEL_PRICING["default"])` with no hardcoded legacy rate literals.
   - `antigravity-session-cost/config/rate_card.json` aligns Gemini 3.x Flash and Gemini 4 `cache_write` fields with `MODEL_PRICING`.

### Mermaid Diagram
```mermaid
flowchart TD
    subgraph Config ["1. Configuration & Budget Cap (helper.py)"]
        ENV["Env / CLI: LLM_Model, MAX_SPEND_USD, MAX_TOTAL_TOKENS"] --> Resolve["resolve_env_config()"]
        Pricing["MODEL_PRICING (Post-Feb 2027 Standard Global)"] --> Lookup["get_model_pricing(model_name)"]
        Lookup -->|output_per_m| Resolve
        Resolve -->|"min(max_total_tokens, floor(MAX_SPEND_USD / output_per_m * 1e6))"| Budget["types.BudgetConfig"]
    end

    subgraph Runtime ["2. Agent Execution & Cost Engine"]
        Budget --> Agents["pr_reviewer_agent.py & quality_gate_agent.py"]
        Agents --> Extract["extract_agent_usage_stats()"]
        Extract --> Spend["calculate_token_spend(usage, model_name)"]
        Lookup -->|"input / cached / cache_write / output"| Spend
        Spend --> Reports["reports/token-usage.json & reports/quality-gate-token-usage.json"]
    end

    subgraph Eval ["3. Eval Suite & Observability"]
        Reports --> EvalTests["test_inference_*.py -> reports/eval-metrics.json"]
        EvalTests --> Runner["eval_runner.py::generate_markdown_summary()"]
        Lookup --> Runner
        Runner --> Summary["eval-summary.json, eval-summary.md & $GITHUB_STEP_SUMMARY"]
    end
```

### Schemas & Models

#### 1. Post-Feb 2027 `MODEL_PRICING` Table (Standard Global, USD per 1M Tokens)

| Model Key | `input_per_m` | `output_per_m` | `cached_per_m` | `cache_write_per_m` | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `gemini-4-hydrogen` | `1.50` | `7.50` | `0.075` | `1.875` | Default model; 95% cache read discount; cache write eff. Jan 12, 2027 |
| `gemini-4-neon` | `3.00` | `15.00` | `0.15` | `3.75` | New entry; 95% cache read discount; cache write eff. Jan 12, 2027 |
| `gemini-4-neon-cyber` | `3.00` | `15.00` | `0.15` | `3.75` | New entry; matches Neon Standard Global |
| `gemini-4-carbon` | `4.00` | `20.00` | `0.20` | *(omitted / N/A)* | Updated from `$2.00/$10.00/$0.10` (eff. Dec 1, 2026) |
| `gemini-4-carbon-cyber-permissive` | `4.00` | `20.00` | `0.20` | *(omitted / N/A)* | Retained at `$4.00/$20.00/$0.20` |
| `gemini-4-argon` | `4.00` | `20.00` | `0.20` | *(omitted / N/A)* | Updated from `$2.00/$10.00/$0.10` (eff. Dec 1, 2026) |
| `gemini-4-argon-cyber-permissive` | `4.00` | `20.00` | `0.20` | *(omitted / N/A)* | Retained at `$4.00/$20.00/$0.20` |
| `gemini-3.8-flash` | `1.50` | `7.50` | `0.15` | *(omitted / N/A)* | Post-Jan 1, 2027 standard rate (90% cache read discount) |
| `gemini-3.8-flash-cyber` | `1.50` | `7.50` | `0.15` | *(omitted / N/A)* | Aligned to Gemini 3.8 Flash standard rate |
| `gemini-3.7-flash` | `1.50` | `7.50` | `0.15` | *(omitted / N/A)* | New entry; post-Jan 1, 2027 standard rate |
| `gemini-3.6-flash` | `1.50` | `7.50` | `0.15` | *(omitted / N/A)* | Post-Jan 1, 2027 standard rate |
| `gemini-3.5-flash` | `1.50` | `9.00` | `0.15` | *(omitted / N/A)* | Unchanged |
| `gemini-3.5-flash-lite` | `0.30` | `2.50` | `0.03` | *(omitted / N/A)* | Unchanged |
| `gemini-3.1-flash-lite` | `0.25` | `1.50` | `0.025` | *(omitted / N/A)* | Unchanged |
| `default` | `1.50` | `7.50` | `0.075` | `1.875` | Aligned to `gemini-4-hydrogen` |

#### 2. `calculate_token_spend()` Return Dictionary Schema
```python
{
    "prompt_tokens": int,
    "cached_tokens": int,
    "cache_write_tokens": int,  # New optional-backed field, defaults to 0
    "candidate_tokens": int,
    "thought_tokens": int,
    "total_tokens": int,
    "total_cost_usd": float,    # Rounded to 6 decimals
}
```

### API & Code Signatures

#### `.github/scripts/helper.py`
```python
def get_model_pricing(model_name: Optional[str] = None) -> dict[str, float]:
    """Returns the Standard Global MODEL_PRICING rate card entry for model_name (falling back to 'default')."""
    if model_name and model_name in MODEL_PRICING:
        return MODEL_PRICING[model_name]
    return MODEL_PRICING["default"]
```

```python
def calculate_token_spend(
    usage: Any,
    model_name: str = "gemini-4-hydrogen",
) -> dict[str, Any]:
    """Calculates approximate spend in USD from SDK UsageMetadata or response metadata.

    Uses Standard Global post-Feb 2027 Model Garden rates from MODEL_PRICING.
    Accounts for prompt cache read discounts, optional cache write tokens, and prices
    extended thinking tokens at the candidate output rate. Safely returns 0 values if usage is None.
    """
```

Cache-write token extraction keys in `calculate_token_spend()`:
- `cache_write_tokens`: `"cache_write_token_count"`, `"cache_write_tokens"`, `"cache_creation_input_tokens"`, `"cached_content_write_token_count"`

---

## 📝 Step-by-Step Implementation Steps

### Step 1: Update `MODEL_PRICING`, `calculate_token_spend()`, `write_token_usage_report()`, and `resolve_env_config()` in `helper.py`
- **Files to modify**:
  - `.github/scripts/helper.py`
- **Changes needed**:
  1. Update `MODEL_PRICING` (lines 1171–1234) with the exact Post-Feb 2027 Standard Global table above, moving `gemini-4-hydrogen` under `# Gemini 4 series`, adding `gemini-4-neon`, `gemini-4-neon-cyber`, and `gemini-3.7-flash`, updating `gemini-4-carbon`, `gemini-4-argon`, `gemini-3.8-flash`, `gemini-3.6-flash`, and `default`.
  2. Add `get_model_pricing(model_name: Optional[str] = None) -> dict[str, float]`.
  3. Update `resolve_env_config()` (lines 232–234):
     ```python
     if resolved_spend_usd is not None and resolved_spend_usd > 0:
         model_rates = get_model_pricing(resolved_model)
         output_rate = float(model_rates.get("output_per_m", 7.50))
         if output_rate > 0:
             spend_derived_tokens = int((resolved_spend_usd / output_rate) * 1_000_000)
             resolved_total_tokens = min(resolved_total_tokens, spend_derived_tokens)
     ```
  4. Update `calculate_token_spend()` (lines 1237–1312):
     - Return `"cache_write_tokens": 0` in the `usage is None` branch.
     - Extract `cache_write_tokens = _extract_val(usage, "cache_write_token_count", "cache_write_tokens", "cache_creation_input_tokens", "cached_content_write_token_count")`.
     - Resolve rates via `rate = get_model_pricing(model_name)`, `default_rate = MODEL_PRICING["default"]`, `input_rate = rate.get("input_per_m", default_rate["input_per_m"])`, `output_rate = rate.get("output_per_m", default_rate["output_per_m"])`, `cached_rate = rate.get("cached_per_m", default_rate["cached_per_m"])`, `cache_write_rate = rate.get("cache_write_per_m") or input_rate`.
     - Compute `net_input = max(0, prompt_tokens - cached_tokens - cache_write_tokens)`.
     - Compute:
       ```python
       cost = (
           (net_input * (input_rate / 1_000_000.0))
           + (cached_tokens * (cached_rate / 1_000_000.0))
           + (cache_write_tokens * (cache_write_rate / 1_000_000.0))
           + (output_tokens * (output_rate / 1_000_000.0))
       )
       ```
     - Include `"cache_write_tokens": cache_write_tokens` in the returned dict.
     - Update docstring to remove hardcoded `$3.75/1M` reference.
  5. Update `write_token_usage_report()` (lines 1395–1409):
     - Preserve all existing keys; if `int(usage_data.get("cache_write_tokens", 0)) > 0`, add `payload["cache_write_tokens"] = int(usage_data["cache_write_tokens"])`.
- **Implementation Notes**: Keep `total_tokens` fallback unchanged (`prompt_tokens + candidate_tokens + thought_tokens`) when `total_token_count` is omitted. Ensure `get_model_pricing` handles `None` or unknown model strings safely by returning `MODEL_PRICING["default"]`.
- **Status**: `- [x]`

### Step 2: Remove Hardcoded Legacy Rate Fallbacks in `eval_runner.py` and Update `metrics.py` Docstring
- **Files to modify**:
  - `.github/scripts/tests/eval/eval_runner.py`
  - `.github/scripts/tests/eval/metrics.py`
- **Changes needed**:
  1. In `.github/scripts/tests/eval/eval_runner.py` (lines 299–303):
     Replace:
     ```python
     rate = MODEL_PRICING.get(summary.model_name, MODEL_PRICING["default"])
     input_rate = rate.get("input_per_m", 0.75)
     cached_rate = rate.get("cached_per_m", 0.075)
     output_rate = rate.get("output_per_m", 3.75)
     ```
     With:
     ```python
     default_rate = MODEL_PRICING["default"]
     rate = MODEL_PRICING.get(summary.model_name, default_rate)
     input_rate = rate.get("input_per_m", default_rate["input_per_m"])
     cached_rate = rate.get("cached_per_m", default_rate["cached_per_m"])
     output_rate = rate.get("output_per_m", default_rate["output_per_m"])
     ```
  2. In `.github/scripts/tests/eval/metrics.py` (lines 125–132):
     Update `calculate_total_and_average_spend` docstring to state that per-case `cost_usd` values are computed via `helper.calculate_token_spend()` using `helper.MODEL_PRICING` (post-Feb 2027 Standard Global Model Garden rates).
- **Implementation Notes**: `PROMPT_COST_PER_MILLION`, `CACHED_COST_PER_MILLION`, and `OUTPUT_COST_PER_MILLION` in `metrics.py` already source from `MODEL_PRICING["default"]`, so they automatically update to `1.50`, `0.075`, and `7.50`.
- **Status**: `- [x]`

### Step 3: Sync `.agents/skills/antigravity-session-cost/config/rate_card.json`
- **Files to modify**:
  - `.agents/skills/antigravity-session-cost/config/rate_card.json`
- **Changes needed**:
  1. Update `"updated_at"` to `"2026-12-09"`.
  2. Add `"cache_write": 1.875` to `gemini-4-hydrogen` and `"cache_write": 3.75` to `gemini-4-neon`.
  3. Update `gemini-3.8-flash` to `"input": 1.50, "output": 7.50, "cache_read": 0.15` (post-Jan 1, 2027 standard rate).
  4. Add `gemini-3.7-flash` (`match: ["gemini-3.7-flash", "3.7-flash"]`) and `gemini-3.6-flash` (`match: ["gemini-3.6-flash", "3.6-flash"]`) with `"input": 1.50, "output": 7.50, "cache_read": 0.15`.
- **Implementation Notes**: Preserve `schema_version`, `currency`, `global_discount_pct`, `default_tier_threshold_tokens`, and all non-Gemini entries untouched. Validate JSON syntax after editing.
- **Status**: `- [x]`

### Step 4: Update & Expand Automated Tests Across Unit, Contract, Eval, and Replay Suites
- **Files to modify**:
  - `.github/scripts/tests/test_helper.py`
  - `.github/scripts/tests/test_pr_reviewer_agent.py`
  - `.github/scripts/tests/test_eval_metrics_and_runner.py`
  - `.github/scripts/tests/eval/test_replay_pipeline.py`
- **Changes needed**:
  1. In `.github/scripts/tests/test_helper.py`:
     - Update `test_calculate_token_spend_standard_usage`:
       - `gemini-4-hydrogen`: `100k * 1.50/1M + 20k * 0.075/1M + 20k * 7.50/1M = 0.3015`
       - `gemini-3.8-flash`: `100k * 1.50/1M + 20k * 0.15/1M + 20k * 7.50/1M = 0.303`
       - `gemini-4-neon` & `gemini-4-neon-cyber`: `100k * 3.00/1M + 20k * 0.15/1M + 20k * 15.00/1M = 0.603`
       - `gemini-4-carbon`, `gemini-4-carbon-cyber-permissive`, `gemini-4-argon`, `gemini-4-argon-cyber-permissive`: `100k * 4.00/1M + 20k * 0.20/1M + 20k * 20.00/1M = 0.804`
       - `gemini-3.5-flash`: remains `0.333`
     - Add `test_calculate_token_spend_cache_write_tokens`:
       - Verify `prompt_token_count=120_000, cached_content_token_count=20_000, cache_write_token_count=40_000, candidates_token_count=10_000, thoughts_token_count=10_000`:
         - `net_input = 60_000`
         - `gemini-4-hydrogen`: `60k * 1.50/1M (0.09) + 20k * 0.075/1M (0.0015) + 40k * 1.875/1M (0.075) + 20k * 7.50/1M (0.15) = 0.3165`
         - `gemini-4-neon`: `60k * 3.00/1M (0.18) + 20k * 0.15/1M (0.003) + 40k * 3.75/1M (0.15) + 20k * 15.00/1M (0.30) = 0.633`
         - `gemini-4-carbon` (N/A cache write falls back to `input_per_m=4.00`): `60k * 4.00/1M (0.24) + 20k * 0.20/1M (0.004) + 40k * 4.00/1M (0.16) + 20k * 20.00/1M (0.40) = 0.804`
     - Update `test_resolve_env_config_max_spend_usd_derived_ceiling`:
       - Default (`gemini-4-hydrogen`, `output_per_m=7.50`) with `MAX_SPEND_USD="0.375"` → `50_000` tokens.
       - Explicit `model="gemini-4-neon"` (`output_per_m=15.00`) with `MAX_SPEND_USD="0.375"` → `25_000` tokens.
       - Explicit `model="gemini-4-carbon"` (`output_per_m=20.00`) with `MAX_SPEND_USD="0.40"` → `20_000` tokens.
  2. In `.github/scripts/tests/test_pr_reviewer_agent.py`:
     - Update line 1393 in `test_run_pr_review_budget_halt_flow`: `assert usage_data["total_cost_usd"] == 0.3015`.
  3. In `.github/scripts/tests/test_eval_metrics_and_runner.py`:
     - Update `test_evaluate_case_assertions_clean_pr_success`:
       - Default `gemini-4-hydrogen`: `assert abs(metric.cost_usd - 0.002415) < 1e-6`.
       - `gemini-4-argon`: `assert abs(metric_argon.cost_usd - 0.00644) < 1e-6`.
       - Add assertions for `gemini-4-neon` (`0.00483`) and `gemini-4-carbon` (`0.00644`).
     - Update `test_generate_markdown_summary_with_default_and_custom_thresholds`:
       - Verify `gemini-4-argon` table rows show `$4.00`, `$0.20`, `$20.00`, `$20.00`.
       - Add checks for `gemini-4-hydrogen` (`$1.50`, `$0.075`, `$7.50`) and `gemini-4-neon` (`$3.00`, `$0.15`, `$15.00`).
  4. In `.github/scripts/tests/eval/test_replay_pipeline.py`:
     - Update `test_offline_token_spend_calculation_zero_network` (lines 529–531):
       `expected_cost = (1420 * 1.50 / 1_000_000.0) + ((315 + 128) * 7.50 / 1_000_000.0)`.
- **Status**: `- [x]`

### Step 5: Update Tokenomics Documentation in `.github/CI_CD.md`
- **Files to modify**:
  - `.github/CI_CD.md`
- **Changes needed**:
  1. **Section 5.1**: Update model list to include `gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-neon-cyber`, `gemini-4-carbon`, `gemini-4-carbon-cyber-permissive`, `gemini-4-argon`, `gemini-4-argon-cyber-permissive` under Gemini 4, and add `cache_write_per_m` to the metric rate key table plus a concise Standard Global Post-Feb 2027 rate table.
  2. **Section 5.2 (Dynamic Dollar Cap Derivation)**: Update formula from hardcoded `3.75` to `spend_derived_tokens = floor((MAX_SPEND_USD / output_per_m) * 1,000,000)` using the active model's `output_per_m` rate (`$7.50` for Hydrogen, `$15.00` for Neon, `$20.00` for Carbon/Argon).
  3. **Section 5.3 (Cost Scenarios & Upper Bounds for `gemini-4-hydrogen`)**:
     - Absolute Worst-Case (0% cache): `800k @ $1.50/1M ($1.20) + 200k @ $7.50/1M ($1.50) = $2.70 USD`.
     - Typical Context Caching (~85% cache): `680k @ $0.075/1M ($0.051) + 120k @ $1.50/1M ($0.180) + 200k @ $7.50/1M ($1.50) = ~$1.73 USD`.
     - High Context Caching (~95% cache): `760k @ $0.075/1M ($0.057) + 40k @ $1.50/1M ($0.060) + 200k @ $7.50/1M ($1.50) = ~$1.62 USD`.
     - Routine Clean / Moderate PR: `$0.02 – $0.10 USD`.
  4. **Section 5.4**: Update cache read discount note to reflect Gemini 4's 95% cache read discount (`$0.075/1M` for Hydrogen).
  5. **Section 9.3 (item 5 — Total Evaluated Cost)**: Replace hardcoded `$0.75 / $0.075 / $3.75` formula with the model-aware `MODEL_PRICING` formula (`input_per_m`, `cached_per_m`, `cache_write_per_m`, `output_per_m`).
- **Status**: `- [x]`

---

## 🧪 Verification & Testing Strategy

### Unit, Contract & Replay Tests
Run all CI/CD script unit tests, contract tests, and offline cassette replay tests:
```bash
# 1. Run helper unit tests (pricing math, cache-write, model-aware MAX_SPEND_USD)
PYTHONPATH=. uv run pytest .github/scripts/tests/test_helper.py -v

# 2. Run eval metrics, runner, and cassette replay tests
PYTHONPATH=. uv run pytest .github/scripts/tests/test_eval_metrics_and_runner.py .github/scripts/tests/eval/test_replay_pipeline.py -v

# 3. Run full CI/CD agent & acceptance test suite
PYTHONPATH=. uv run pytest .github/scripts/tests/ .github/tests/ -v

# 4. Validate rate_card.json is valid JSON
python -m json.tool .agents/skills/antigravity-session-cost/config/rate_card.json > /dev/null
```

### Expected Results
- 100% of unit, contract, acceptance, and Tier 2 cassette replay tests pass with zero failures and zero network calls.
- `calculate_token_spend()` returns exact post-Feb 2027 USD totals for `gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-neon-cyber`, `gemini-4-carbon`, `gemini-4-carbon-cyber-permissive`, `gemini-4-argon`, `gemini-4-argon-cyber-permissive`, and `gemini-3.8/3.7/3.6-flash`.
- `resolve_env_config()` scales `max_total_tokens` proportionally to the selected model's `output_per_m` when `MAX_SPEND_USD` is set.
- `eval_runner.py` renders exact post-Feb 2027 per-1M rates in `eval-summary.md` for all Gemini 4 models.

---

## 🎯 Success Criteria
1. `.github/scripts/helper.py::MODEL_PRICING` accurately reflects all post-Feb 2027 Standard Global Model Garden rates for Gemini 4 (`hydrogen`, `neon`, `neon-cyber`, `carbon`, `carbon-cyber-permissive`, `argon`, `argon-cyber-permissive`), `default` (aligned to `gemini-4-hydrogen`), and post-Jan 2027 Gemini 3.x Flash (`3.8`, `3.7`, `3.6`), including optional `cache_write_per_m`.
2. `calculate_token_spend()` supports optional `cache_write_tokens` extraction without double-billing and remains 100% backwards-compatible when cache-write counts are absent (`0`).
3. `resolve_env_config()` computes `MAX_SPEND_USD` token ceilings dynamically using the resolved model's `output_per_m` rate instead of hardcoded `$3.75`.
4. `.github/scripts/tests/eval/eval_runner.py`, `.github/scripts/tests/eval/metrics.py`, `.agents/skills/antigravity-session-cost/config/rate_card.json`, and `.github/CI_CD.md` contain zero stale pre-2027 rate literals.
5. All tests under `.github/scripts/tests/` and `.github/tests/` pass cleanly via `PYTHONPATH=. uv run pytest`.
