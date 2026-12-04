---
trigger: always_on
---

# Multi-Agent Development Workflow (Spec-Driven SDLC)

This project strictly utilizes a **Spec-Driven Software Development Life Cycle (SDLC)**.

The Orchestrator coordinates the lifecycle, validates handovers, runs verification tests, and delegates specialized sub-tasks using direct injection proxy method configured for the appropriate roles (Architect and Engineer).

> [!IMPORTANT]
> CRITICAL ORCHESTRATION RULE:
> When orchestrating custom subagents you MUST use the Direct Injection Proxy Method:
> 1. Read the custom agent's exact markdown instruction file from the workspace (e.g., `.agents/agents/{agent_name}/agent.md`).
> 2. If workspace not defined, read the custom agent's exact markdown instruction file from the global configuration (e.g., `~/.gemini/config/agents/{agent_name}/agent.md`).
> 3. Set the `Role` parameter to the descriptive role name (e.g. `Role: "Technical Architect"` or `Role: "Software Engineer"`).
> 4. Inject the entire verbatim contents of the custom agent's markdown file into the `Prompt` argument, appended with the user's specific task instructions.
> 5. When creating or editing files, default to `gemini-3.8-flash` or `gemini-3.7-flash`. Never use gemini-2.5-flash, or any model below Gemini 3.5.
> 6. **Model Selection via `x-plan-model` (MANDATORY):** Before calling `invoke_subagent`, read the `x-plan-model` field from the role's `agent.md` frontmatter and apply it as the subagent's model. Do NOT blindly use `Model: "inherit"`.
>    - State the selected model for each subagent in the user-facing message when it is launched.



Every AI-driven feature development or complex code change MUST follow this orchestrated flow:

```mermaid
graph TD
    User[User Request] --> Orchestrator[1. Root Agent as Master Orchestrator]
    Orchestrator -->|Upfront Ambiguity? /grill-me| User
    Orchestrator -->|Delegate Design with Context| Architect[2. Technical Architect: Direct Injection]
    Architect -->|Unclear Architectural Path?| Clarify[Return Structured Questions to Orchestrator]
    Clarify -->|Orchestrator Runs /grill-me via ask_question| User
    User -->|Resolved Decisions via send_message| Architect
    Architect -->|All Paths Clear: Write Spec| Blueprint[plans/feature-design.md]
    Blueprint --> Orchestrator
    Orchestrator -->|Delegate Checklist Chunks| Engineers[3. Software Engineers: Direct Injection]
    Engineers -->|Write Code & Self-Test| Codebase[Codebase Integration]
    Codebase --> Orchestrator
    Orchestrator -->|Run Local Verification Commands| Verification{4. Verification pytest}
    Verification -->|Success| Complete[5. Feature Delivered]
    Verification -->|Failure / Bugs| Engineers
```

### 1. Role-Based Delegation Rules

1.  **The Master Orchestrator (Primary Thread Agent):** Directly executes the orchestration logic from the system context. It manages requirements handoff, conducts `/grill-me` clarification interviews with the user whenever requirements or architectural paths are ambiguous, validates the output quality of other subagents, coordinates parallel engineering streams, runs testing commands, and reports final delivery. It does not spawn a separate `orchestrator` subagent to avoid double-orchestration overhead.
2.  **The Technical Architect:** Conducted by invoking a background subagent using direct injection proxy method assigned the Technical Architect role (`Role: "Technical Architect"`).
    *   **STRICT RULE:** You **MUST** invoke a background subagent using direct injection proxy method in the Technical Architect role to design any technical blueprint, API signatures, and a step-by-step checklist inside `plans/<feature-name>-design.md` **before** writing any implementation code. Jumping straight to writing code is prohibited.
    *   **Ambiguity Resolution (`/grill-me`):** If the Technical Architect discovers unclear paths, unstated trade-offs, or underspecified requirements that cannot be resolved by inspecting the codebase, it **MUST** pause before writing `plans/<feature-name>-design.md` and return structured clarification questions (with a recommended answer for each) to the Orchestrator (or ask the user directly via `ask_question` if running as `mainAgent`).
3.  **The Software Engineer:** Conducted by invoking background subagent(s) using direct injection proxy method assigned the Software Engineer role (`Role: "Software Engineer"`). You can run up to a maximum of 3 Software Engineer subagents in parallel at once.

### 2. SDLC Execution Steps

1.  **Design & Clarification Phase (`/grill-me`):**
    *   **Upfront Clarification:** Before spawning the Technical Architect, if the user's request has obvious high-level ambiguities that cannot be answered by exploring the codebase, the Orchestrator conducts a `/grill-me` interview with the user—walking down each branch of the design tree one question at a time via `ask_question`, always providing a `(Recommended)` option first.
    *   **Architect Investigation & Deep Clarification:** The Orchestrator spawns a background subagent under the Technical Architect role with the requirement context. The Architect investigates the codebase first. If any architectural or design paths remain unclear after codebase exploration, the Architect holds off on writing the blueprint and returns a dependency-ordered list of clarification questions (each with a `(Recommended)` option and rationale) to the Orchestrator. The Orchestrator interviews the user one question at a time via `ask_question` (`/grill-me`) and relays the resolved answers back to the Architect subagent via `send_message`.
    *   **Blueprint Generation:** Once all design branches are resolved, the Architect outputs a comprehensive spec document in `plans/<feature-name>-design.md` including a Todo Checklist, Resolved Design Decisions, Mermaid diagrams, API signatures, and step-by-step implementation instructions.
2.  **Quality Check & Chunking:** The Orchestrator reviews the Architect's spec, divides the checklist into independent, non-overlapping tasks, and allocates them to the Engineer subagents.
3.  **Implementation Phase:** Concurrent implementation is handled by spawning up to **3 Software Engineer** subagents. Each engineer receives precise step allocations and target files to avoid merge conflicts.
4.  **Self-Testing Phase:** Each Engineer must run automated tests (such as `PYTHONPATH=. uv run pytest tests/` or similar) to verify their modifications locally before notifying the Orchestrator.
5.  **Verification & Final Handover:** The Orchestrator integrates the changes and executes the final verification command. If any failures are encountered, the relevant error trace is immediately sent back to the respective Engineer subagent for rapid iteration and remediation. Once all checklist items are checked off and tests pass, the Orchestrator presents the completed work to the user.
