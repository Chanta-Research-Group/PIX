# Agent session OCEL profile (`agent-session-contract/0.1`)

Status: draft companion to [Agent session contract v0.1](../specifications/AGENT_SESSION_CONTRACT_V0_1.md).  
Synthetic fixture: `tests/fixtures/agent_session/two_agents.ocel.json`.  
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
| `status_unknown` | `status_unknown` | Derived supervisor state before first accepted report or after clear. |
| `status_cleared` | `status_cleared` | Root record cleared. |
| `prompt_queued` | `prompt_queued` | Dispatch receipt waiting for `idle`. |
| `prompt_delivered` | `prompt_delivered` | Digest-bound write confirmed. |
| `prompt_delivery_unknown` | `prompt_delivery_unknown` | Write outcome not confirmed. |

Contract rows marked “not mapped in v0.1” (`agent.resume.*`) are omitted from the log.

## Object types (contract section 5)

| Object type | Identifier | Typical E2O qualifier | Role |
|---|---|---|---|
| `session` | `session_id` (`sess_<32 lowercase hex>`) | `subject` | Primary case object for session-scoped analysis. |
| `agent` | `agent_id` | `actor` | Registered external CLI member executing the session. |
| `terminal` | `terminal_id` | `source` | PTY where the session runs (valid per `boot_id`). |
| `org` | `org_id` | `host` | Organization container; scopes agents and sessions. |
| `worktree` | `worktree_id` | `workspace` | Optional checkout/worktree tied to the session. |
| `persona` | `persona_agent_id` (UUID) | `binding` | Optional identity-store binding; only when present on registration. |

### E2O qualifier rationale (beyond contract literals)

- **`host` (`org`)**: Sessions and agents belong to one organization; `host` matches PIX’s pattern of naming the container object that owns execution context (compare `target` on orders).
- **`workspace` (`worktree`)**: Optional filesystem scope; separated from `terminal` because one terminal can switch worktrees across sessions.
- **`binding` (`persona`)**: Distinguishes optional long-lived persona identity from the supervisor’s `agent` actor reference.

### Object-to-object relations

- **`resumed_from`**: `O2O(new_session, prior_session, "resumed_from")` links a resumed run to the interrupted session. Analysis treats this as lineage between session objects; it does not merge their event histories.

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
- `TimePrecision(granularity_microseconds=1_000_000_000)` can be passed where analyses accept `time_precision`, to align gaps with second-rounded observations.

## What is not represented

- Message bodies, chat titles, tool stdout, or prompt text (only digests exist on the wire).
- Per-state duplicate lines (`agent.status.<state>`) — only `agent.status.transition` maps to PM events.
- Resume token material, environment variables, or OSC 7577 payloads.
- Identity-store forwarding events (`단계완료`, `오류`, layer-2 approvals).
- Supervisor `running` / `exited` row states as separate PM labels (mapped via session and status events above).

## Fixture narrative (`two_agents.ocel.json`)

Two agents (`agent-a`, `agent-b`) in `org-1`:

1. **`sess_…01` (`agent-a`)**: `unknown` → working → `permission` block → working → done → queued prompt → idle → delivered → cleared.
2. **`sess_…02` (`agent-b`)**: working, then `session_interrupted`.
3. **`sess_…03` (`agent-b`)**: `session_resumed` with `resumed_from` → `sess_…02`; completes through idle and exit.
4. **`sess_…04` (`agent-a`)**: `unknown` window then working and exit.
5. **`sess_…05` (`agent-a`)**: working → `status_error` → exit.
6. **`sess_…06` (`agent-b`)**: idle dispatch with `prompt_delivery_unknown`.
7. **`sess_…07` (`agent-a`)**: `session_discarded`.
8. **`sess_…08` (`agent-b`)**: `session_resume_failed`.

## PIX functions and review questions

| Question | PIX entry points | Status in PIX 0.5.1 |
|---|---|---|
| Load and validate fixture | `import_ocel`, `read_ocel`, `pix.ocel.validate`, `export_ocel` | Supported |
| Per-session activity order | `reconstruct_traces(log, TraceSpec("session", qualifiers=("subject",), tie_policy="event_id"))` | Supported |
| Directly-follows between status/session labels | `discover_ocdfg(log, OCDFGSpec(("session",), qualifiers=("subject",), tie_policy="event_id"))` | Supported (see example) |
| Gaps between consecutive session events | `measure_temporal(log, TemporalSpec("session", qualifiers=("subject",), tie_policy="event_id"))` | Supported (see example) |
| Session-scoped execution shapes | `discover_executions` with `leading_object_nearest_type` / `leading_object_type="session"` | Supported (see example) |
| Variant families of session executions | `discover_variants(discover_executions(...), VariantSpec())` | Supported (fixture: 8 sessions → 8 variant groups) |
| Handover between `agent` objects | `discover_handover` | **Not profiled** — requires a separate carrier mapping; not demonstrated on this log |
| Process-state projection | `pix.projection.process_state` | **Not implemented** (placeholder module) |
| OCPN / classical discovery on session traces | `discover_ocpn`, `discover_process_tree` | Callable, but not promised for this profile |

Exact function names mirrored in `examples/agent_session_states.py` and locked by `tests/test_agent_session_profile.py` against `tests/fixtures/agent_session/expected_analysis.json`.

## Building logs

Prefer constructing components with `pix.ocel.build.build` from typed `Event`, `Object`, `E2O`, and `O2O` values, then `export_ocel`. The repository includes `tests/fixtures/agent_session/_build_fixture.py` as a reproducible builder for the committed JSON. Any hand-edited file must pass `pix.ocel.validate`.