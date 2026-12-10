# Plan Spec: Refactoring `.agents/AGENTS.md` and `.agents/rules/` for Gemini 4 Neon

**Reference:** [How my context engineering changed for Gemini 4 Neon](https://www.philschmid.de/gemini-4-neon-context-engineering) by Philipp Schmid

## 1. Executive Summary

Upgrading to frontier models like Gemini 4 Neon shifts context engineering from **accumulating defensive constraints** to **stripping away legacy workarounds, deduplicating instructions, and loading context on demand**.

Currently, `.agents/AGENTS.md` and `.agents/rules/` (`behavior.md`, `best-practices-adk.md`, `multi-agent-workflow.md`) are loaded into every session's context window. They contain rigid ban lists, duplicated instructions, and persistently loaded workflows that waste thinking tokens, risk contradicting user requests, and bloat the base prompt.

This spec outlines concrete, surgical changes across `.agents/AGENTS.md` and `.agents/rules/` aligned with the 5 principles from the article.

---

## 2. Principle-by-Principle Gap Analysis & Proposed Changes

### Principle 1: Remove Strict, Accumulated Rules
> *Bloated ban lists and reactive guardrails from older models contradict current requests, waste thinking tokens, and prevent the model from solving edge cases on its own.*

**Current Issues:**
- **`.agents/rules/behavior.md`**:
  - Contains rigid, micromanaging rules:
    - Step 1–2: Mandatory classification into `question | command | statement | mixture` with strict tool-call bans for `question` and `statement`.
    - Step 3: *"Never say 'I will', 'I am' [important], or similar first-person declarations."* and *"Do not use superlatives such as brilliant, pristine, perfectly, etc."*
    - Step 5: *"Do not mention which tool you are using or that you are using tools on user facing responses."*
- **`.agents/rules/best-practices-adk.md`**:
  - Hardcoded model version bans: *"Never use gemini-2.5-flash, or any model below Gemini 3.5."* and *"default to `gemini-3.8-flash` or `gemini-4-hydrogen`."*
- **`.agents/rules/multi-agent-workflow.md`**:
  - Same hardcoded model version rule repeated.

**Proposed Changes:**
- **`.agents/rules/behavior.md`**:
  - **Remove** the rigid input-classification state machine (Steps 1–2), first-person phrasing ban (`"I will"`, `"I am"`), superlative ban, and tool-mention ban.
  - **Keep only** high-signal collaboration principles: communicate rationale concisely, consult before large/ambiguous implementations, and stop/ask when blocked.
- **`.agents/rules/best-practices-adk.md` & `multi-agent-workflow.md`**:
  - **Replace** brittle model-version ban lists with a positive default: *"Preserve existing `model` configs unless asked; for new agents, use the current recommended project model."*

---

### Principle 2: State Tool Rules Once in Clear Interfaces
> *Instead of duplicating rules across system instructions and tool descriptions, define tool behavior cleanly and singly within its native schema.*

**Current Issues:**
- **`.agents/AGENTS.md`**:
  - Duplicates setup/runbook details (`uv sync`, `python manage.py runserver`, `gcloud` deployment notes) and restates multi-agent workflow rules in Section 10.
- **`.agents/rules/behavior.md` (Step 8) vs. `.agents/rules/multi-agent-workflow.md`**:
  - Both files define the **Direct Injection Proxy Method** (`view_file` / `read_file` on `.agents/agents/{role}/agent.md` and verbatim prompt injection). `behavior.md` also references `view_file` (an older tool name).

**Proposed Changes:**
- **`.agents/rules/behavior.md`**:
  - **Remove** Step 8 (Direct Injection Proxy Method) completely—it belongs solely in `multi-agent-workflow.md`.
- **`.agents/AGENTS.md`**:
  - **Trim** Section 2 (Getting Started) and Section 8 (Deployment) to brief pointers to `README.md`, keeping `AGENTS.md` focused on architecture, conventions, and key entrypoints.
  - **Keep** Section 10 as a single-line pointer to `multi-agent-workflow.md`.

---

### Principle 3: Load Skills and Guidelines on Demand
> *Keep peripheral procedures and specialized workflows out of the persistent base context; load them as modular skills only when required.*

**Current Issues:**
- **`.agents/rules/best-practices-adk.md`**:
  - Always loaded, even for non-ADK tasks (e.g., Django UI, CI/CD, docs), duplicating guidance already present in the `adk-developer` skill (`.agents/skills/adk-developer/SKILL.md`).
- **`.agents/rules/multi-agent-workflow.md`**:
  - Always loaded (~6.9 KB), even for simple 1-file fixes or questions, forcing heavy SDLC orchestration overhead onto trivial tasks.

**Proposed Changes:**
- **`.agents/rules/best-practices-adk.md`**:
  - **Slim down** to a lightweight trigger/pointer (or move into `adk-developer` skill), keeping only non-obvious project-specific invariants (e.g., *"Use `uv run` for Python; never deploy without explicit user sign-off"*). Remove stale `Makefile` references (`make install`, `make test`, `make eval`, `make playground`, `make deploy`) since no `Makefile` exists in this repo.
- **`.agents/rules/multi-agent-workflow.md`**:
  - **Scope activation**: Explicitly state that the Spec-Driven SDLC applies **only** to multi-file features or complex architectural changes—not trivial edits, bug fixes, or Q&A.
  - **Trim** verbose Mermaid diagram and repetitive prose; keep the checklist of roles, `x-plan-model` selection, and `plans/<feature>-design.md` requirement concise.

---

### Principle 4: Leverage Visual Checks for Verification
> *For UI or design tasks, have the agent render its output and inspect the actual visual result rather than relying purely on text.*

**Current Issues:**
- Neither `.agents/AGENTS.md` nor `.agents/rules/` mentions visual verification for web UI changes (`adk_bug_ticket_agent/templates/` or frontend work).

**Proposed Changes:**
- **`.agents/AGENTS.md` (Section 7: Testing)**:
  - Add a brief guideline: *"For UI/template changes, verify rendered output visually (e.g., via browser/Chrome DevTools) rather than relying solely on HTML/CSS inspection."*

---

### Principle 5: Use Handoff Files Instead of Automatic Compaction
> *When a phase changes, write a concise handoff file (goal, verified decisions, exact file paths) and spawn a fresh session rather than letting one thread grow infinitely.*

**Current Issues:**
- **`.agents/rules/multi-agent-workflow.md`**:
  - Encourages long-running single-thread orchestration across Design -> Chunking -> Implementation -> Verification without explicit phase-boundary handoffs.

**Proposed Changes:**
- **`.agents/rules/multi-agent-workflow.md`**:
  - Add a **Phase Handoff** pattern: after the Architect writes `plans/<feature>-design.md`, treat that spec (with resolved decisions, exact file paths, and checklist) as the canonical handoff artifact so implementation/verification can run cleanly in fresh subagent/session contexts without carrying design-exploration history.

---

## 3. Implementation Checklist

- [ ] **Step 1: Refactor `.agents/rules/behavior.md`**
  - Remove input classification state machine (Steps 1–2), phrasing/superlative/tool-mention bans (Steps 3, 5), and duplicated Direct Injection rule (Step 8).
  - Retain concise communication, rationale-sharing, and escalation rules.
- [ ] **Step 2: Slim `.agents/rules/best-practices-adk.md`**
  - Remove hardcoded `gemini-2.5-flash` / `gemini-3.8-flash` version rules.
  - Defer deep ADK patterns to the `adk-developer` skill; remove stale `Makefile` command references; keep only repo-specific execution/deployment guardrails (`uv run`, explicit sign-off for deployments).
- [ ] **Step 3: Scope & streamline `.agents/rules/multi-agent-workflow.md`**
  - Add explicit scope guard (complex/multi-file features only; skip for trivial edits/Q&A).
  - Remove duplicated model-version bans; keep `x-plan-model` and Direct Injection Proxy rules.
  - Document `plans/<feature>-design.md` as the phase-boundary handoff artifact.
- [ ] **Step 4: Trim & update `.agents/AGENTS.md`**
  - Condense Getting Started / Deployment sections to pointers (`README.md`).
  - Add visual verification note to Section 7 (Testing) for UI/template changes.
- [ ] **Step 5: Review**
  - Verify total token/byte footprint reduction across `.agents/AGENTS.md` and `.agents/rules/` and confirm no conflicting rules remain.
