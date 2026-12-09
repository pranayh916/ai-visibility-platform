# Seven-Agent Architecture (`Module H`)

Implemented in `platform/core/truth_sync/agents.py` with Pydantic v2 structured outputs:
1. **MasterOrchestrator** — Coordinates Agents 2–7 within tenant, RBAC, and RLS boundaries.
2. **SourceMonitoringAgent** — Executes conditional HTTP checks on enabled `TruthSource`s.
3. **FactExtractionAgent** — Aggregates structured observations extracted from source snapshots.
4. **DriftDetectionAgent** — Combines source value/missing drifts with stale & unsupported fact checks.
5. **EvidenceAnalysisAgent** — Evaluates source authority scopes and identifies evidence gaps on open drifts.
6. **AiAnswerTruthAgent** — Compares Phase 1 `ExtractedClaim`s against verified Phase 2 `Fact`s.
7. **ReconciliationAgent** — Prepares human reviewer briefs and recommended actions (`requires_human_approval=True`).

Strict guardrails: agents delegate to deterministic services, never bypass RLS/RBAC, never self-approve, and never auto-overwrite verified facts.
