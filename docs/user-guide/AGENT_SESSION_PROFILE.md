# Agent session OCEL profile (`agent-session-contract/0.1`)

Status: draft companion to [Agent session contract v0.1](../specifications/AGENT_SESSION_CONTRACT_V0_1.md).  
Synthetic fixtures: `tests/fixtures/agent_session/two_agents.ocel.json`, `two_boots_terminal_scope.ocel.json`.  
Example: `examples/agent_session_states.py`.

This profile describes how terminal coding agent session lifecycle facts from contract section 4 become a PIX object-centric event log (OCEL 2.0). It does not import schemas, code, or data from any repository outside PIX.

## Event types (contract section 4)

| PM event label | Declared PIX `EventType` | Notes |
|---|---|---|
| `session_started` | `session_started` | First row for a new `session_id`. |
| `session_exited` | `session_exited` | Process exit; working/blocked root records cleared on wire. |
| `session_interrupted` | `session_interrupted` | Supervisor marks loss after restart. |
| `session_resumed` | `session_resumed` | Attribute `resume_source` (`reported` \| `kind-default`). |
| `session_resume_failed` | `session_resume_failed` | Resume could not start a replacement run. |
| `session_discarded` | `session_discarded` | Session row discarded without exit telemetry. |
| `status_idle` | `status_idle` | From `agent.status.transition` only. |
| `status_working` | `status_working` | Same. |
| `status_done` | `status_done` | Same. |
| `status_blocked` | `status_blocked` | Attributes `blocked_kind`, `status_source`. |
| `status_error` | `status_error` | Same. |
| `status_unknown` | `status_unknown` | Emitted only for an **observed** `agent.status.transition` to `unknown` or another explicitly derived supervisor fact (contract §4). |
| `status_cleared` | `status_cleared` | Root record cleared. |
| `prompt_queued` | `prompt_queued` | Dispatch receipt waiting for `idle`. |
| `prompt_delivered` | `prompt_delivered` | Digest-bound write confirmed. |
| `prompt_delivery_unknown` | `prompt_delivery_unknown` | Write outcome not confirmed. |

Contract rows marked “not mapped in v0.1” (`agent.resume.*`) are omitted from the log.

### `status_unknown` and silence

- **Emit** `status_unknown` only when the supervisor records a transition (or equivalent derived fact) to `unknown`.
- **Do not** synthesize `status_unknown` from elapsed time, session age, or absence of events alone.
- **Silence** (no accepted status report yet, gaps between observations) is **missing telemetry**, not an PM event. Analyses see only events that were written.

Example: `sess_…05` goes `session_started` → `status_working` with no intervening `status_unknown`, even though the session could have been unreported for a second in wall time.

## Object types (contract section 5)

| Object type | Identifier | Typical E2O qualifier | Role |
|---|---|---|---|
| `session` | `session_id` (`sess_<32 lowercase hex>`) | `subject` | Primary case object for session-scoped analysis (stable). |
| `agent` | `agent_id` | `actor` | Registered external CLI member executing the session. |
| `terminal` | `{boot_id}::{terminal_id}` | `source` | PTY scoped to one supervisor **boot**; see below. |
| `org` | `org_id` | `host` | Organization container. |
| `worktree` | `worktree_id` | `workspace` | Optional; omit all `workspace` E2O when no worktree. |
| `persona` | `persona_agent_id` (UUID) | `binding` | Optional; omit all `binding` E2O when unbound. |

### Terminal objects across boots

Contract `terminal_id` is valid only for one `boot_id`. When one OCEL aggregates multiple boots, **scope the PIX object id** as `{boot_id}::{terminal_id}` (both segments opaque, neutral fixture example `boot-1::term-a`). Reusing the same wire `terminal_id` on another boot must create a **different** terminal object so executions, traces, and graphs do not join unrelated runs. Fixture: `two_boots_terminal_scope.ocel.json`.

### E2O qualifier rationale (beyond contract literals)

- **`host` (`org`)**: Organization that owns the session context.
- **`workspace` (`worktree`)**: Optional checkout scope; only linked when `worktree_id` is present.
- **`binding` (`persona`)**: Optional identity-store binding; only linked when `persona_agent_id` is present.

Keep **`session` / `subject`** stable per contract. Optional qualifiers are omitted entirely when the underlying id is absent—not empty objects.

### Object-to-object relations

- **`resumed_from`**: Directed `O2O(new_session, prior_session, "resumed_from")`. Sessions remain distinct objects; lineage is explicit and does not merge histories.

## Event attributes

| Attribute | Event type(s) | Values |
|---|---|---|
| `blocked_kind` | `status_blocked` | `permission`, `question`, or `auth` |
| `status_source` | `status_blocked` | `agent-reported` or `unknown` |
| `resume_source` | `session_resumed` | `reported` or `kind-default` |

Other contract fields (payload digests, dispatch receipt ids, `request_id`) stay outside the OCEL slice.

## Time handling

- All event times are timezone-aware UTC, serialized with a `Z` suffix in interchange JSON.
- Contract wire transitions use **second** precision. The fixture keeps one timestamp per distinct second; when two facts share a second on the same session, **tie order** follows ascending `event.id` (lexicographic) under `tie_policy="event_id"` in native analyses.
- One second equals **1,000,000 microseconds**. For second-rounded observations, use `TimePrecision(granularity_microseconds=1_000_000)` where analyses accept `time_precision` (not `1_000_000_000`, which is 1,000 seconds).

### Inter-event gaps (not state duration)

`measure_temporal` reports **time between consecutive observed events** on a session trace. A gap is not the duration of the source activity state unless independent coverage assumptions hold. Interpreting a long gap as “still `unknown`” without a `status_unknown` event is **not** valid for this profile.

## What is not represented

- Message bodies, chat titles, tool stdout, or prompt text (only digests exist on the wire).
- Per-state duplicate lines (`agent.status.<state>`) — only `agent.status.transition` maps to PM events.
- Inferred `status_unknown` from silence or elapsed time.
- Resume token material, environment variables, or OSC 7577 payloads.
- Identity-store forwarding events (`단계완료`, `오류`, layer-2 approvals).
- Supervisor `running` / `exited` row states as separate PM labels (mapped via session and status events above).

## Fixture narrative (`two_agents.ocel.json`)

Two agents (`agent-a`, `agent-b`) in `org-1`, terminals `boot-1::term-a` / `boot-1::term-b`:

1. **`sess_…01` (`agent-a`)**: explicit `unknown` → working → `permission` block → working → done → queued prompt → idle → delivered → cleared (worktree + persona binding on start only in fixture).
2. **`sess_…02` (`agent-b`)**: explicit `unknown`, working, then `session_interrupted`.
3. **`sess_…03` (`agent-b`)**: `session_resumed` with `resumed_from` → `sess_…02`; completes through idle and exit.
4. **`sess_…04` (`agent-a`)**: explicit `unknown`, then working and exit.
5. **`sess_…05` (`agent-a`)**: `session_started` → `status_working` (no synthesized `unknown`).
6. **`sess_…06` (`agent-b`)**: working → idle → `prompt_delivery_unknown`.
7. **`sess_…07` (`agent-a`)**: `session_discarded` (no worktree E2O).
8. **`sess_…08` (`agent-b`)**: `session_resume_failed`.

## Promised PIX analyses (v0.5.1)

This profile **promises** only the analyses demonstrated in `examples/agent_session_states.py` and locked in `expected_analysis.json`:

| Analysis | PIX function | Scope |
|---|---|---|
| Session directly-follows | `discover_ocdfg(log, OCDFGSpec(("session",), qualifiers=("subject",), tie_policy="event_id"))` | Pair counts per activity edge on session objects. |
| Inter-event gaps | `measure_temporal(log, TemporalSpec("session", qualifiers=("subject",), tie_policy="event_id"))` | Microseconds between **observations** on a session trace. |
| Session variants | `discover_variants(discover_executions(..., leading_object_type="session"), VariantSpec())` | Exact incidence variants per session execution. |

Also supported for I/O and validation: `import_ocel`, `read_ocel`, `pix.ocel.validate`, `export_ocel`.

**Deferred / not promised:** `discover_handover` (no carrier mapping in this slice), `reconstruct_traces` as a published metric, `discover_ocpn` / `discover_process_tree`, `pix.projection.process_state` (unimplemented placeholder).

Exact expected values: `tests/fixtures/agent_session/expected_analysis.json`.

## Building logs

Prefer constructing components with `pix.ocel.build.build` from typed `Event`, `Object`, `E2O`, and `O2O` values, then `export_ocel`. Helpers: `_build_fixture.py`, `_build_two_boots_fixture.py`. Any hand-edited file must pass `pix.ocel.validate`.