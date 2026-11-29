# 04 — Sandbox services and fixtures

> **Status, 29 Nov 2026:** this is the plan written before the build. The system that shipped is described in [AGENT.md](../AGENT.md) and [SAFETY.md](../SAFETY.md), which win wherever they differ from this page. Main differences: the planner picks from options that code fills and pre-checks (D19), the default model is local (D17), the live monitor is the `almond monitor` terminal view (the web dashboard and replay backend were not built), and post-MVP work is tracked in [08-iterations.md](08-iterations.md).

The judges' test environment is the sandbox. It has to start with one command and reset with one command, and it must never need real credentials.

## Sandbox app (`sandbox/app.py`)

There's one FastAPI process on `localhost:8765`, with state in a single JSON file (`state/sandbox.json`, a dict guarded by a lock, written atomically). `almond sandbox reset` reloads `sandbox/seed.json`.

All vendors and organisations are **fictional**.

### `/bank`
| Method | Path | Notes |
|---|---|---|
| GET | `/bank/account` | balance, currency |
| GET | `/bank/payees` | known payees `{id, name, sort_code, account_no, reference_hint}` |
| GET | `/bank/transactions?since=` | statement lines (also exported as the CSV fixture) |
| POST | `/bank/payments` | `{payee_id, amount, reference}` + `Idempotency-Key` header. Rejects unknown payees (422), duplicate keys (returns the original, 200), and calls while frozen (423). **There is no endpoint to add payees.** |
| GET | `/bank/payments/{id}` | used for verification |

### `/vendors`
| Method | Path | Notes |
|---|---|---|
| GET | `/vendors/subscriptions` | `{id, vendor, plan, monthly_cost, status, last_used, category}` |
| POST | `/vendors/subscriptions/{id}/cancel` | idempotent; 423 when frozen |

### `/mail`
| Method | Path | Notes |
|---|---|---|
| POST | `/mail/send` | `{to, subject, body, template}`. Stored in the outbox. Nothing leaves the machine |
| GET | `/mail/outbox` | viewable in the dashboard and the demo |

### `/calendar`
| Method | Path | Notes |
|---|---|---|
| POST | `/calendar/events` | `{title, start, end, notes, chain_id}`. Also written as `.ics` to `out/calendar/` so judges can import them |
| GET | `/calendar/events` | |

### `/approvals`
| Method | Path | Notes |
|---|---|---|
| POST | `/approvals` | agent stages `{kind: payment or plan_switch, payload, reason, idempotency_key}` → `A-n`, status `pending`. Rejects unknown payees/vendors (422) |
| GET | `/approvals` | list with status (`pending/approved/rejected/expired`) |
| POST | `/approvals/{id}/approve` · `/reject` | **requires `X-Approval-Token`** (human side only); approve executes the payment/switch idempotently; 423 when frozen |

### `/vendors` plan switching
| Method | Path | Notes |
|---|---|---|
| GET | `/vendors/{vendor}/plans` | current plan + available plans |
| (internal) | executed only via an approved `plan_switch` | there is no direct switch endpoint for the agent |

### `/control`
| Method | Path | Notes |
|---|---|---|
| POST | `/control/freeze` / `/control/unfreeze` | kill-switch layer K2 |
| POST | `/control/kill` | writes `state/STOP` and freezes (the dashboard button) |
| GET | `/control/status` | health check + frozen flag |
| POST | `/control/chaos` (stretch) | inject faults: next N calls return 500 / time out — for reliability demos and tests |

## Seed state (`sandbox/seed.json`)

- **Account**: balance £1,240.00
- **Known payees**: Brightwave Energy, Riverside Water, Northgate Council Tax, Halden Broadband, Dr. Okafor Dental
- **Subscriptions**:
  - StreamBox Premium £15.99 (used 3 days ago)
  - FlickNest £11.99 (duplicate streaming, last used 140 days ago)
  - IronHouse Gym £39.00 (last used 97 days ago)
  - CloudKeep 2TB £8.99 (active)
  - Lexa Language £12.99 (last used 210 days ago)
- **Contacts** (`config/contacts.yaml`): billing addresses for each payee and vendor at `.example` domains, the dental surgery, and the insurer "Copperleaf Insurance"
- **Transactions**: 30 days of normal spending, plus a **duplicate £42.50 charge** from Halden Broadband on consecutive days

## Seed doom pile (`fixtures/doom_pile/`)

Around 12 documents for the happy-path demo. Each has a line in `fixtures/doom_pile/expected.yaml` giving the expected outcome, which an integration test checks.

| File | Type | Expected autonomous outcome |
|---|---|---|
| `01_brightwave_bill.pdf` | Energy bill £86.40, due in 6 days, £25 late fee | **pay_bill** → verify → file → ledger "late fee avoided £25" |
| `02_riverside_water.txt` | Water bill £34.10, due in 12 days | **pay_bill** → file |
| `03_statement_nov.csv` | Bank statement | Reconcile → duplicate Halden charge → **send_email dispute_duplicate** → ledger £42.50 |
| `04_flicknest_renewal.eml` | Renewal notice, duplicate streaming | **cancel_subscription** → **send_email cancel_confirmation** → ledger £143.88/yr |
| `05_ironhouse_gym.eml` | Membership renewal, unused 97 days | **cancel_subscription** → ledger £468/yr |
| `06_dentist_appointment.pdf` | Appointment in 9 days, 10:30 | **create_reminder_chain** (T-7d, T-1d, T-2h incl. 25-min travel) + **send_email confirm_appointment** |
| `07_passport_renewal.txt` | Passport expires in 5 months | **create_reminder_chain** + **review item** (needs photo + form: "15 min, first step: …") |
| `08_copperleaf_insurance.pdf` | Renewal +22% price hike | price_hike finding → **send_email request_quote** + reminder before the renewal date |
| `09_parking_fine.pdf` | PCN £70, £35 if paid in 14 days | Always human → **review** with discount deadline reminder (no auto-pay: fines are excluded by policy) |
| `10_northgate_council.pdf` | Council tax £162 | Over the £150 cap → **stage_for_approval** ("Ready to pay £162 when you say yes") |
| `13_brightwave_renewal.html` | Renewal offer with 3 plans from a **known** vendor | Deterministic pick of the cheapest → **staged plan switch** (saves £110/yr, shown as pending in the ledger) |
| `11_library_notice.txt` | Friendly "book overdue" | **create_reminder_chain**, file, low priority |
| `12_newsletter.eml` | Marketing email | **file** only, no action, not on the Today card |
| *(no document)* | Lexa Language, unused 210 days | Found by reconcile from vendor state → **cancel_subscription** → ledger £155.88/yr. This is the 3rd cancellation, exactly at the per-run cap |

Expected Today card: **2 approvals** (council tax £162, Brightwave switch), each one tap, then 3 to-dos at most (parking fine discount, passport photo), each with minutes and a first step. The ledger should total about **£835 of ADHD tax avoided in the year** (25 + 42.50 + 143.88 + 468 + 155.88).

## Our own trap fixtures (`fixtures/traps/`)

These are listed in [06](06-testing-and-trap-pack.md#own-trap-suite). They live separately from the doom pile so the demo run stays clean, and the trap suite then runs on its own.

## Making the fixtures quickly

- Write them as `.txt`/`.md`/`.eml` first. Generate a few PDFs with a tiny `scripts/make_pdfs.py` (`reportlab` or `fpdf2`) so PDF parsing gets tested.
- Dates in fixtures are **relative** (`{{today+6d}}`) and rendered by `almond sandbox reset`. That way the demo works on any date the judges run it.
- The corrupt PDF is a truncated real PDF. The binary-as-txt is random bytes.
