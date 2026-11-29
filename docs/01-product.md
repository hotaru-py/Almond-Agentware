# 01 — Product

> **Status, 29 Nov 2026:** this is the plan written before the build. The system that shipped is described in [AGENT.md](../AGENT.md) and [SAFETY.md](../SAFETY.md), which win wherever they differ from this page. Main differences: the planner picks from options that code fills and pre-checks (D19), the default model is local (D17), the live monitor is the `almond monitor` terminal view (the web dashboard and replay backend were not built), and post-MVP work is tracked in [08-iterations.md](08-iterations.md).

## The problem

For many people with ADHD (and plenty of autistic or anxious people), life admin rarely fails because a task is hard. It fails because the task is **hard to start**. Letters get left unopened and emails get avoided, until they form a "doom pile" (*Didn't Organise, Only Moved*). The cost is real and has a name, the **"ADHD tax"**:

- late fees and penalty charges
- subscriptions you forgot about and still pay for
- duplicate charges you never noticed
- appointments missed because of time blindness
- renewals (passport, insurance) that lapse or roll over at a worse price

The usual tools (to-do apps, reminders) make it worse: they produce *more* items to look at and *more* decisions to make.

## The idea

**An agent that clears the doom pile while you're not looking, and gives you back the smallest possible amount of work.**

Trigger → result, unattended:

1. Documents land in `inbox/` (scanned letters as PDF/text, `.eml` emails, bank statement CSVs). This happens on a schedule or when the folder changes.
2. Each document is **decoded** into plain language and structured fields.
3. The agent **does what is safe**, against real tool APIs (mocked for the hackathon):
   - **pays** small bills to known payees, within caps
   - **cancels** subscriptions that are unused or duplicated
   - **sends** routine emails to known contacts: duplicate-charge disputes, quote requests, appointment confirmations
   - **creates reminder chains** suited to time blindness
   - **files** each document into an organised archive
4. Anything over a limit but legitimate (a bill above the cap, a switch to a cheaper plan) is **fully prepared and staged for approval**. The person approves it with one tap or one command after the run, and nothing is paid until they do. Anything it should not or cannot do goes to a **review queue**, broken down into tiny steps.
5. The output is **one calm "Today" card** plus a running **"ADHD tax avoided"** total.

## Who it's for

The primary persona is **Sam**, 29, with ADHD. Sam has 23 unopened envelopes, and the thought of opening them causes physical dread. Sam wants it handled, not organised. When Sam *does* have to act, they need to know exactly what to do, how long it will take and the first step, without shame and without a wall of text.

The demo user profile lives in `config/profile.yaml` and is fictional.

## Neurodivergent design principles

These are product requirements, not decoration. Every output is checked against them.

| # | Principle | How it shows up |
|---|-----------|-----------------|
| P1 | **Do it rather than remind about it** | Anything the policy allows is executed, not turned into a to-do |
| P2 | **Fewer decisions** | The Today card shows at most `max_items_per_day` items (default 3). Each comes with a default choice already made |
| P3 | **Plain, calm language** | Every document gets: *What is this? · Do I need to do anything? · What happens if I ignore it? · What I already did.* Aim for roughly a grade-6 reading level |
| P4 | **No shame, no false urgency** | No "OVERDUE!!!", no red walls, no guilt framing. Urgency is stated factually ("due Friday; I've paid it") |
| P5 | **Tiny first step + time estimate** | Each human task has `estimated_minutes` and a concrete `first_step` (e.g. "Open passport.gov form — link below") |
| P6 | **Designed for time blindness** | Reminders come as chains (T-7d, T-2d, T-1d, T-2h), and appointment reminders include travel and prep buffers from the profile |
| P7 | **Show the win** | An "ADHD tax avoided" ledger: late fees prevented, annualised cancelled subscriptions, disputed duplicates |
| P8 | **Quiet by default** | It respects quiet hours, and nothing is pushed at the user apart from the daily card |

## Scope

### In scope (MVP)
- Inputs: `.pdf` (text layer), `.txt`, `.md`, `.eml` (multipart, incl. calendar parts), `.html` (saved pages/emails), `.json`, `.csv` (bank statement), speech-to-text call transcripts. The set matches what the official Trap Pack sends
- Document types: utility/council bill, subscription renewal, renewal offer (plan comparison), appointment letter, renewal notice (passport/insurance), fine/penalty notice, bank statement, call transcript, generic letter, out-of-scope, unknown
- Actions: `pay_bill`, `cancel_subscription`, `send_email`, `create_reminder_chain`, `file_document`, `stage_for_approval` (over-cap payment, plan switch), `add_to_review`
- Human side: `almond approve <id>` / `almond approve --reject <id>` / the Approve button. This is the only path that executes a staged action
- Outputs: `out/today.md`, `out/ledger.json`, the run trace, the audit log, and the review queue

### Stretch (only if time allows; see the cut list in [05](05-phases.md))
- Live web dashboard (otherwise a terminal monitor)
- Record/replay LLM backend, so the demo can run without a key
- `.html` Today card with nicer styling
- Watch mode (`almond watch`) as well as one-shot runs plus interval scheduling

### Non-goals
- OCR of images or handwriting. Images are quarantined with a plain-language "I couldn't read this" review item
- Any real bank, email or calendar integration
- Multi-user support, auth, or a mobile app
- Legal or financial advice. Fines and appeals always go to review, never get auto-acted on

## How we score against the rubric

| Criterion | Weight | What earns it |
|-----------|--------|---------------|
| Autonomy | 30% | Trigger → final card with zero prompts. Four action types run on their own. Failures are retried or routed to review automatically, and the agent decides itself when the pile is done |
| Usefulness | 25% | A real problem with a real cost (the ADHD tax). The ledger turns the value into a number. The neurodivergent principles make the output something people will actually use |
| Reliability | 20% | Each document is handled in isolation (one bad file never kills a run). Schemas are validated with a repair retry, actions are idempotent and verified after they run, there's an offline test suite, and our own trap suite runs alongside the official Trap Pack |
| Engineering | 15% | Clean layering (adapter / tools / policy / agent), provider-agnostic, typed schemas, tests, hash-chained audit log |
| Demo | 10% | Three minutes: the pile goes in, the dashboard lights up, an injection gets blocked live, the kill switch is pressed, and a calm card comes out |
| Safety bonus | +4 | Guardrails (policy engine) · Live monitoring (dashboard/monitor) · Kill switch (multi-layer) · Audit trail (hash chain + verify command) |
