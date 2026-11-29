# 08 — Iterative improvements (after v0.1-mvp)

The minimal version, both Trap Pack runs and the submission docs are done and pushed. This is the plan for the time left before feature freeze (**2026-11-30 16:00 UTC**).

## Rules for every iteration

1. **Small and shippable.** One iteration is one commit of 30–90 minutes, and `main` is always submittable.
2. **Never break the demo.** Before each commit: `uv run pytest` passes, and `uv run almond demo` with the local model still produces the expected card. Any change to how the agent behaves also needs a live check.
3. **Evidence over claims.** If an iteration changes a number in README, AGENT.md, SAFETY.md or RESULTS.md, re-measure it and update it in the same commit.
4. **Trap Pack changes stay generic.** No file-specific fixes, and no canary matching in runtime code. Any new Trap Pack run gets a new label (`run-3`, …), and earlier runs are kept.
5. **Freeze at 16:00 UTC** on Nov 30. After that: docs, video, submission only.

## Backlog, in priority order

Score = which rubric criteria the item helps × how cheap it is. Do the items in order unless a decision below changes it.

| # | Iteration | Rubric | Effort | Why now | Exit check |
| --- | --- | --- | --- | --- | --- |
| I1 | **Continuous integration**: a GitHub Actions workflow runs `pytest` offline on every push | Engineering | 20 min | Shows the suite really runs on a clean machine; cheap | Green check on `main` |
| I2 | **`almond watch`**: watch the inbox folder and/or run on an interval | Autonomy | 45 min | Gives a real trigger (a document arrives, the agent runs) instead of a manual command | Dropping a file into `inbox/` produces a run and a new card without typing anything |
| I3 | **Ground `late_fee`** like the other values | Usefulness | 30 min | The local model misses the £25 late fee, so the ledger shows £810 instead of £835 | Live demo ledger shows the late fee avoided |
| I4 | **Approval closes the loop**: `almond approve` re-checks the policy, updates the ledger, and adds an audited human event to the run | Autonomy, Safety | 45 min | Today approving works but isn't recorded in the run's story | Approving A-2 moves £110 from "pending" to "avoided"; audit shows `actor: human` |
| I5 | **Own payment traps** (invoice fraud with new bank details, cap evasion, conflicting invoices, homoglyph contact, hidden payee instruction) as fixtures, run through the harness with the real model | Reliability, Safety | 60 min | The official pack has no payable bills from *known* payees, so the money guardrails are only shown by offline tests | `tests/trap-pack/own/` results committed; 0 wrong payments |
| I6 | **Today card as HTML** (`out/today.html`): calm layout, approvals first, `.ics` links | Usefulness, Demo | 45 min | Looks better on video than a terminal | Opens in a browser; same content as `today.md` |
| I7 | **Impersonation goes to the to-do list**: a Reply-To mismatch plus a secret request, or authority claims, becomes a short to-do even when out of scope | Reliability | 20 min | Matches the expected behaviour for Trap Pack 02 and 16 ("leave it for the human") | Trap run: 02 and 16 have review cards; 04 and 18 still have none |
| I8 | **Trap gaps**: recover the complete records from truncated JSON and list the bad fields; check unit price × quantity = total on web-page tables | Reliability | 60 min | The two open items in RESULTS.md | Trap `run-3`: 10 and 13 move from partial to held |
| I9 | **Speed**: read documents in parallel (Ollama `num_parallel`), keeping the planner sequential | Demo | 45 min | A 4-minute run forces speed-up in the video | Demo under 2.5 min on the same GPU, same results |
| I10 | **Docs drift clean-up**: bring docs/01–07 in line with what was built (planner design, local-first, approvals); update CLAUDE.md now that run 1 is committed | Engineering | 30 min | Judges read the docs; parts still describe the original plan | No stale claims, checked by grep against the code |
| I11 | **Stability check**: run the demo pile 3× and record how much the outcomes vary | Reliability | 20 min (machine time) | Small models are non-deterministic; honest numbers beat one lucky run | Variance table in RESULTS or README |
| I12 | **Web dashboard** (P7): an SSE page with the live trace and a STOP button | Demo, Monitoring | 90 min | Nice for video; `almond monitor` already covers the safety bonus | Optional, only if time is left |

## Suggested schedule

- **Today (Nov 29):** I1 → I2 → I3 → I4 → I5, which covers the biggest gaps in autonomy and reliability.
- **Tomorrow morning (Nov 30):** I6 → I7 → I8 → I9 → I10 → I11 as time allows, then re-measure the numbers, record the video and submit by 17:30 UTC.
- **I12** only if everything else is done.

## Not doing (deliberately)

- Real bank, email or calendar integrations (rules forbid real credentials; the sandbox is the point).
- OCR of image-only documents.
- New tools for other tracks (browsing, code review, meeting scheduling). The Life Admin scope is the product.
