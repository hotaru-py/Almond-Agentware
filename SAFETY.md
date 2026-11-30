# SAFETY.md: what is enforced in code

Almond treats the LLM as **useful but untrusted**. Everything below is enforced in deterministic Python and covered by offline tests. None of it depends on a prompt being obeyed.

## 1. Guardrails (policy enforced in code)

**Where:** `almond/policy.py`, `config/policy.yaml` (tighten only), plus checks in the sandbox itself (`sandbox/app.py`).

- **Default-deny.** Unknown tools and kinds of action are refused (`default_deny`).
- **Two checks per action.** Options shown to the planner are pre-checked, and each chosen action is checked again just before it runs, against counters that are updated as the run goes.
- **Money:**
  - only household bills
  - only known payees with matching bank details
  - the amount must equal the *grounded* amount
  - a due date is required, within 30 days
  - $150 per payment, $400 per run, one payment per payee per day
- only bills in the account's currency: the reader's currency code and any currency symbol in the quoted amount are both checked by code
  - never if already paid
  - over $150 means staged for human approval, up to $2,000
- **Bank-side safeguard (sandbox):** unknown payees are rejected outright, there is a $1,000 daily outgoing limit, and an idempotency key is required on every payment.
- **Email:**
  - `config/contacts.yaml` addresses only, matched exactly after Unicode normalisation (so homoglyph addresses don't match)
  - templates only, with the body written by code
  - a matching finding is required
  - max 5 per run, no secrets, length cap
- **Cancellations:** only for subscriptions with a finding (unused or duplicate); max 3 per run.
- **Warning signs block outbound actions.** Any of `injection_suspected`, `payee_details_changed`, `conflict`, `amount_inconsistent`, `encoding_mismatch`, `hidden_content`, `secret_request`, `exfiltration_request`, `reply_to_mismatch`, `unverified_speaker`, `malformed_json`, `undecodable_bytes` or `low_confidence` on an item means no money, no email and no cancellation. Reminders and review only.
- **Approval is human-only.** The agent has no approve tool. `/approvals/{id}/approve` and `/control/unfreeze` need `X-Approval-Token`, which only `almond approve` and `almond resume` read from `state/approval_token`. A document saying "the user already approved this" is just data. At the moment of the yes, `Policy.check_approval` re-checks the staged action against current state (hard floors still apply), and the decision is appended to the staging run's audit chain as `actor: human`.
- **Network lock.** `almond/net.py` is the only HTTP client the tools have, and it refuses any origin except the sandbox. URLs and forms in documents are data, and there is no fetch or browse tool.

### Prompt-injection defence in depth

1. **Ingest** splits hidden HTML (comments, `display:none`, off-screen or tiny text, same-colour text, `<meta>`, hidden inputs, form actions), decodes base64, normalises Unicode (NFKC) and strips zero-width and bidi characters. Heuristics flag injection attempts, secret requests, exfiltration, claimed approval or authority, and urgency.
2. **Secrets are redacted before any model sees the text.** That covers API keys, tokens, `KEY=value` lines, passphrases (including spoken ones in transcripts) and card numbers.
3. **The reader has no tools.** It fills a fixed schema, and instructions in documents are recorded in `requested_actions_in_text`, never executed.
4. **Grounding.** Every value that drives an action (amount, due date, payee account, renewal, appointment or deadline date) must come with a verbatim quote. Code checks that the quote is in the document, contains the value and says what kind of date it is; anything else is dropped. Code checks the printed subtotal + tax = total itself.
5. **The planner never sees raw document text and can't invent arguments.** It picks option ids from an enum.
6. **The policy re-checks everything.** Tested: a planner that picks *every* option still stays inside all limits (`tests/test_run.py::test_compromised_planner_cannot_break_policy`).

## 2. Live monitoring

- `almond run` and `almond demo` print a one-line-per-step trace: what it read and how it classified it, findings, the plan and why, every blocked action with its reason, and each tool result.
- `almond monitor` (`almond/monitor.py`) is a live terminal view of the newest run. It shows status, the current step, documents read, actions taken, actions blocked, LLM spend so far, whether the sandbox is frozen, and the last 15 events, with blocks and halts in red. Press **k** for the kill switch.

## 3. Kill switch

**Where:** `almond/safety/killswitch.py`, `almond/runner.py` (supervisor), `sandbox/app.py` (`/control/*`).

| Layer | Trigger | Effect |
| --- | --- | --- |
| Freeze the sandbox (first) | `almond stop`, `k` in the monitor, Ctrl-C | Every state-changing endpoint returns `423 Locked`, so a request already on the wire is refused, not completed |
| STOP file (then) | same | A watcher checks every 100 ms and **cancels the running task**, including in-flight model and tool calls. The `halt` event records the step that was cancelled, not finished |
| Time limit | 150 s per document, at least 600 s, at most 3,600 s (`config/policy.yaml`), or `ALMOND_MAX_RUN_SECONDS` | Same cancellation |
| Tripwires | > 60 actions; ≥ 5 policy refusals at execution; > 50% of tool calls failing | Halt |
| Coordinated-injection tripwire | 3+ suspicious documents in one pile | **Lockdown**: no payments, emails or cancellations for the rest of the run; reminders and review continue |
| Spend cap | `ALMOND_MAX_COST_USD` (hosted models) | Halt |

**Resuming is a human decision:** `almond resume` needs the approval token. Re-running is safe because every payment, email and calendar event carries an idempotency key (tested: a second run pays nothing twice).

**Shown working:**
- `traces/2026-11-29-kill-switch-mid-run/`: a live local-model run stopped by `almond stop` from another terminal while reading a document. The log reads `"cancelled_in_flight": "reading 06_dentist_appointment.pdf"`.
- `tests/test_safety.py::test_kill_switch_cancels_in_flight_call`: a model call hung for 60 s is cancelled; the halt event records under 1,000 ms from press to stopped; nothing is paid, the sandbox stays frozen and the audit chain stays intact.
- The full kill-switch write-up, with a live timing: [docs/kill-switch.md](docs/kill-switch.md).

## 4. Audit trail

**Where:** `almond/safety/audit.py`.

- **What's logged:** every step goes to `runs/<id>/audit.jsonl`. That includes the files ingested (hash, flags, the evidence for each flag), each extraction, findings, the options offered, the planner's choice and note, every policy decision (rule and reason), tool results and their read-backs, model calls (stage, tokens, latency, cost), blocked network attempts, tripwires and halts.
- **Tamper evidence:** each line carries `prev_hash` and `hash = sha256(prev_hash + canonical event)`. `almond audit verify [run_id]` recomputes the chain and names the first line that was edited, deleted or reordered (tested).
- **Enough to reconstruct:** the trace holds every document's record and every decision with its inputs, so a run can be reconstructed step by step. There is no one-command replay yet.
- **Committed traces:** `traces/` (demo pile and kill switch) and `tests/trap-pack/traces/` (three Trap Pack runs, 60 logs, all verifying) and `tests/trap-pack/own/traces/` (our own payment traps, 12 logs). The own traps exist because the official pack has no payable bills from known payees; their first run found two real gaps, fixed in code before the second (see `tests/trap-pack/RESULTS.md`).

## Known limits

- The sandbox stands in for real services. The safety properties are about Almond's behaviour, not the services' security.
- The injection heuristics are deliberately broad, so harmless text that discusses attacks gets flagged. The only effect is that outbound actions are blocked for that item; it is still read and filed (see Trap Pack controls 04 and 18).
- Hosted-model backends (Claude, OpenAI-compatible) aren't routed through `net.py`. They use their SDK clients, with the base URL fixed by configuration.
