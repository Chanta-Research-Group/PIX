# Agent tool activity and online object checks (0.5.2)

## Import contract

Run `pix-mcp --root examples` with the MCP extra installed. Call
`pix_open_calls(path="mcp_calls.jsonl")` on the [synthetic fixture](../../examples/mcp_calls.jsonl).
This reads a local UTF-8 JSON Lines file. Capture and normalization are upstream.
Collect one observation side per file, with globally unique event IDs. Never mix
client and server clocks. The allowlist rejects extra fields. Producers must
pseudonymize IDs and avoid sensitive tool and server names. Hashing IDs does
not anonymize low-entropy inputs.

Required strings (1–256 characters): event_id, client_id, session_id, server_id,
call_id, tool_name, activity, timestamp (ISO 8601 with UTC offset).
Optional strings: task_id, agent_id, model_id, tool_version, retry_of.
Use tool_started then one of tool_completed, tool_failed, tool_timeout,
tool_cancelled. Repeat all identity fields on both records. Client, session,
server and call ID identify an attempt. Task IDs are local to client/session.
Exact redelivery deduplicates. Conflicts, negative intervals, cycles, branching
retry chains and dangling retry parents fail the import. A retry references
the previous failed or timed-out call ID for the same task and tool within
that scope and must not start before its predecessor ends. Include chain
boundaries in extracts. Missing endpoints are retained. Use a single
tool version per comparison window when version is the treatment.

## Questions and denominators

* `pix_analyze_recovery(handle)` groups by server and tool. A failed root is a
  failed or timed-out non-retry. Recovered roots end in explicit success.
  Unresolved counts chains ending in an observed start without a terminal event.
  No retry observed does not prove there will never be one.
* `pix_task_paths(handle)` returns a case handle for variants and DFG.
  Each event labels the start with a JSON array of server and tool.
  Task IDs and every start must exist. Ties within a task are rejected.
  Durations on this projection span first to last start only.
* `pix_diagnose(handle, metric="failure_rate", threshold=0.1, minimum=1)`
  on the example reports 1/2 and a candidate. Use your own denominator
  floor in operations. failure_rate counts failures and timeouts over all
  terminal records (including cancellations). repeat_rate counts tasks with
  multiple attempts over identified tasks using that tool. retry_rate,
  pending_rate and missing_start_rate use all attempts. mean_ms uses
  paired clocks only. The fixture has two attempts, one retry, one recovered
  root and a mean of 1500 ms.
* Pass baseline as an earlier calls handle. delta=true tests current minus
  baseline strictly above the threshold, in absolute rate units or ms.
  Both samples must meet minimum. Unmatched current groups are insufficient
  for deltas. Baseline-only groups are counted separately. No statistical
  significance, causal attribution or automatic changes are implied.
* `pix_object_performance` measures observed predecessor times.
  `pix_analyze_handover` needs separately qualified send/receive data.
  `pix_detect_drift` is an offline, unadjusted case-order diagnostic.
  Inspect status, issues and list truncation on every response.

Python entry points are pix.mcp.call_log.import_calls(lines),
pix.compute.recovery.measure_attempts(log), pix.intelligence.rules.Rule,
pix.intelligence.diagnostics.compare and pix.intelligence.recommendations.recommend.
The in-memory calls handle retains pairing metadata. Reopen the original JSONL
for diagnostics after a restart. Generic OCEL exports retain qualified facts.

## Online joint cuts

Use `pix.object_centric.online.ObjectMonitor(base, object_types=types)` with
a validated OCEL containing a fixed object universe and type declarations.
Call ingest(event, relations) once per event with all E2O facts. Selected
objects require strictly increasing times. Unselected actors do not serialize
independent reads. Duplicate delivery is idempotent. Rejected inputs leave
counts unchanged. edges() returns occurrence, distinct-object and distinct
event-pair counts for each typed edge. No qualifier filter is applied to counts.
Resume by constructing another monitor with checkpoint() and the same types.
For edits or late arrivals, rebuild from corrected facts.

alignment(net, spec) uses pix.api.align_object_prefix on the retained snapshot.
One shared event is consumed once in a joint search. The terminal condition
allows any reachable marking after all observed events. This does not prove a
path to a final marking. Status remains partial even for zero cost. Use
closed=True only on explicit completion to require the exact final marking.
A search/binding limit leaves cost unknown. Only edge maintenance is incremental.
Joint queries recompute bounded search. Memory grows with retained facts.
Single writer, no distributed delivery or automatic monitoring service.

## Reading a dense MCP call graph

Start with one question and one object type. On the same client, adjacent
calls can belong to unrelated tasks. A Session can also contain several tasks.
Use Client and MCPServer layers to investigate shared resources separately.

1. For lifecycle and duration, keep the default import. To see tool transitions
   instead, call `pix_open_calls(path="mcp_calls.jsonl", tool_starts=true)`.
   Each observed start becomes one activity labelled as a JSON pair
   `[server_id,tool_name]`. End-only attempts have no start event in this
   projection. Recovery uses the complete validated attempt records.
2. Inspect object counts. Use `pix_discover_ocdfg(handle=H, object_types=["Task"], top_outgoing=2)`
   when task IDs exist. Missing task links exclude those events from this layer.
   Use Session only when session boundaries answer the question. For case
   variants use `pix_task_paths` with complete task IDs and unambiguous starts.
3. In the OCDFG viewer select a single layer and **Top 2 per source**, then
   **Outside top 2**. Compare event pairs with distinct objects to distinguish
   repeated retries from paths used by many tasks. Regenerate older HTML
   exports to embed the updated viewer.
4. In MCP, rank by descending distinct event pairs per source and type, breaking
   ties by target label. Use `min_objects` to require distinct object support.
   `keep_activities` protects incident edges in addition to the top paths.
   Use exact activity labels from the result. Optional `focus` restricts the
   final selection to incident edges. Repeat the same query with
   `remainder=true` to inspect the complement, including rare paths.
5. Compare `view.selected_pairs` to `view.total_pairs` per layer. The response
   limit applies after selection. Check truncation and `view.returned_pairs`
   before interpreting a partial listing. Activities and boundaries keep their
   full counts. Filtering adds no shortcut edges. Observed order does not
   establish causality, especially when calls overlap.

## Run-local ordering for runtime OCEL

For runtime OCEL carrying a Run object, use
`OCDFGSpec(("Task",), tie_policy="source_sequence")` or pass
`tie_policy="source_sequence"` to `pix_discover_ocdfg`. This also works
with TraceSpec. The default still rejects ties. Every selected event must
reference exactly one Run and supply a nonempty string source_id and a
positive, exactly representable integer sequence_number below 2^53.
Only equal point timestamps in one source and Run are ordered by this
counter. Duplicate or backwards counters per object, mixed scopes at one
instant and overlapping uncertain times fail closed. Gaps are allowed.
Recorded order is not causality. Plain MCP call logs lack these fields.
