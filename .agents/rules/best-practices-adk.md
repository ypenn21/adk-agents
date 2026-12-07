# Best Practices for ADK Python Agents

For detailed ADK patterns (Agent, Tool, Session, Runner, Evaluation), load the `adk-developer` skill on demand.

## Project-Specific Invariants

- **Model preservation:** Preserve existing `model` configs unless explicitly asked to change them; for new agents, use the current recommended project model.
- **Execution:** Run Python scripts and tests with `uv run` (e.g., `uv run pytest`).
- **Deployment:** Run tests before deploying, and never deploy to dev or production without explicit user sign-off.
