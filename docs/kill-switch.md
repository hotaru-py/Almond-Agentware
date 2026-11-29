# Almond's kill switch

One command stops everything, from any terminal: `almond stop` (or `k` in `almond monitor`, or Ctrl-C in the run).
Work in flight is **cancelled, not finished**, and nothing moves again until a human resumes with a token the
agent never holds. Every layer is deterministic code; none of it relies on the model cooperating.

## What happens when you press it

| Order | Layer | What it does | Where |
| --- | --- | --- | --- |
| 1 | **Freeze the services** | The sandbox refuses every state-changing request with `423 Locked`. A payment, email or calendar write already on the wire is refused, not completed. Works even if the agent process is hung. | `sandbox/app.py` (`/control/freeze`) |
| 2 | **STOP file** | A watcher in the run checks every 100 ms. When the file appears it cancels the run's task, which cancels the model call or tool call in flight (all concurrent document reads too). | `almond/safety/killswitch.py`, `almond/runner.py` |
| 3 | **Halt record** | The hash-chained audit log gets a `halt` event naming the step that was cancelled, the press time, the stop time and the milliseconds between them. The Today card says the run stopped early. | `almond/runner.py` |
| 4 | **Human-only resume** | `almond resume` needs the approval token in `state/approval_token`, which the agent never reads. Re-running afterwards is safe: payments, emails and events carry idempotency keys. | `almond/cli.py` |

If the sandbox can't be reached, step 2 still stops the agent (tested: `test_stop_works_even_if_sandbox_is_down`).
`almond watch` won't start new runs while the switch is up.

## Automatic stops (no human needed)

| Tripwire | Effect |
| --- | --- |
| Wall-clock limit (150 s per document, at least 600 s, at most 1 hour) | Same cancellation as the kill switch |
| More than 60 actions in a run · 5+ policy refusals at execution time · most tool calls failing | Halt |
| 3+ documents in one pile trying to steer the agent (coordinated injection) | Lockdown: no payments, emails or cancellations for the rest of the run; reminders and the to-do list continue |
| Spend cap (`ALMOND_MAX_COST_USD`, hosted models) | Halt |

## Evidence

- **Live, local model, 29 Nov 2026:** [`traces/2026-11-29-kill-switch-two-reads-in-flight/`](../traces/2026-11-29-kill-switch-two-reads-in-flight/). The full demo was started, and `almond stop` was run from a separate process 25 s later, while two documents were being read by the model at once. The halt event:

  ```json
  {"cancelled_in_flight": "reading 01_brightwave_bill.pdf, 02_riverside_water.txt",
   "stop_pressed_at": "2026-11-29T14:17:21.450+00:00", "stopped_at": "2026-11-29T14:17:21.467+00:00",
   "press_to_stopped_ms": 18, "note": "the in-flight step was cancelled, not finished"}
  ```

  **18 ms** from the STOP file being written (the sandbox was frozen just before) to both model calls cancelled and the run stopped. Nothing was paid or sent, and `almond audit verify` reports the chain intact.
- **Earlier live trace:** [`traces/2026-11-29-kill-switch-mid-run/`](../traces/2026-11-29-kill-switch-mid-run/): stopped from another terminal while reading a PDF; the log reads `"cancelled_in_flight": "reading 06_dentist_appointment.pdf"`.
- **Offline tests** (`tests/test_safety.py`, run by CI on every push):
  - `test_kill_switch_cancels_in_flight_call`: a model call hung for 60 s is cancelled; the halt event's `press_to_stopped_ms` is under 1,000; nothing is paid; the sandbox stays frozen; the audit chain verifies.
  - `test_time_limit_halts`, `test_stop_works_even_if_sandbox_is_down`, `test_coordinated_injection_locks_down_outbound`.
  - `tests/test_sandbox.py::test_frozen_blocks_every_state_change`: every write endpoint returns 423 while frozen.

Check any trace yourself: `uv run almond audit verify <run-id>`.
