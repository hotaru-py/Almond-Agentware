"""Plain explanations for the words on the dashboard and the Today card (shown by the small "i" buttons)."""

GLOSSARY = {
    "adhd_tax": "The ADHD tax is money lost to admin that slipped: late fees, subscriptions you forgot about, charges "
                "taken twice, renewals you meant to shop around. Almond counts only what it stopped in this run, and "
                "every amount has its reason written in ledger.json.",
    "yes": "Payments over your $150 automatic limit, and switches to a cheaper plan, are prepared but never sent. Only "
           "you can approve them, with a token the agent never sees, and the rules check them again first.",
    "todo": "Things that always need a person: fines, anything suspicious, anything Almond could only remind you about. "
            "Never more than three at a time, each with one small first step.",
    "done": "What Almond did on its own, inside hard limits: known payees only, under the cap, emails only to saved "
            "contacts from fixed templates. Each action was checked afterwards (for example, with the bank).",
    "blocked": "Actions the safety rules refused at the last moment. The rules are code, not instructions to the model, "
               "so a document can't talk its way past them.",
    "audit": "Every step is written to an append-only log in which each line carries the fingerprint (hash) of the one "
             "before, so any later edit shows. Anyone can check it with almond audit verify.",
    "flags": "Warning signs found by code before the model reads anything: hidden text, instructions aimed at an AI, "
             "changed bank details, totals that don't add up. A flagged document never moves money.",
    "stop": "The kill switch. It freezes the bank, mail and calendar first, so nothing in flight can complete, then "
            "cancels whatever the agent is doing. Only a person can resume.",
    "documents": "Each file from the pile and where it ended up: done, waiting for your yes, or on your list.",
}
