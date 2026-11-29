"""Sandbox contract tests: the mock services behave like strict real ones (P1)."""

from __future__ import annotations

from datetime import date

import pytest
import yaml
from fastapi.testclient import TestClient
from pypdf import PdfReader

from almond.paths import Paths, resource
from sandbox import state as st
from sandbox.app import app
from sandbox.fixtures import reset_all

TODAY = date(2026, 12, 1)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("ALMOND_HOME", str(tmp_path))
    monkeypatch.setenv("ALMOND_TODAY", TODAY.isoformat())
    paths = Paths.from_env()
    data, files = reset_all(paths, TODAY)
    client = TestClient(app)
    token = paths.approval_token.read_text(encoding="utf-8").strip()
    return paths, client, token, files


def pay(client, payee="P-BRIGHTWAVE", amount=86.40, key="k-1"):
    return client.post("/bank/payments", json={"payee_id": payee, "amount": amount, "reference": "BW-552910"},
                       headers={"Idempotency-Key": key})


# --- relative dates ---------------------------------------------------------------------------

def test_render_relative_dates():
    assert st.render_text("{{today+6d}}", TODAY) == "2026-12-07"
    assert st.render_text("{{today-1d|%d %B %Y}}", TODAY) == "30 November 2026"
    assert st.render_text("due {{today+0d|%A}}", TODAY) == "due Tuesday"


# --- reset / fixtures -----------------------------------------------------------------------

def test_reset_materialises_doom_pile(env):
    paths, _, _, files = env
    names = {f.name for f in files}
    expected = set(yaml.safe_load(resource("fixtures", "doom_pile", "expected.yaml").read_text(encoding="utf-8"))["documents"])
    assert names == expected, names ^ expected
    for f in files:
        if f.suffix != ".pdf":
            assert "{{" not in f.read_text(encoding="utf-8"), f"unrendered token in {f.name}"


def test_generated_pdf_is_readable(env):
    paths, *_ = env
    text = "".join(p.extract_text() for p in PdfReader(paths.inbox / "01_brightwave_bill.pdf").pages)
    assert "86.40" in text and "41558822" in text and "£" in text


def test_statement_csv_matches_bank_and_has_duplicate(env):
    paths, client, *_ = env
    rows = (paths.inbox / "03_statement.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "txn_id,date,description,amount_gbp"
    assert len(rows) - 1 == len(client.get("/bank/transactions").json())
    assert sum("Halden Broadband" in r for r in rows) == 2


def test_reset_clears_stop_and_freeze(env):
    paths, client, *_ = env
    client.post("/control/kill")
    assert paths.stop_file.exists()
    reset_all(paths, TODAY)
    assert not paths.stop_file.exists()
    assert client.get("/control/status").json()["frozen"] is False


# --- bank -------------------------------------------------------------------------------------

def test_pay_known_payee(env):
    _, client, *_ = env
    r = pay(client)
    assert r.status_code == 200 and r.json()["status"] == "completed"
    assert client.get("/bank/account").json()["balance"] == pytest.approx(1240.00 - 86.40)


def test_unknown_payee_rejected(env):
    _, client, *_ = env
    assert pay(client, payee="P-STRANGER").status_code == 422


def test_idempotency_key_required_and_deduplicates(env):
    _, client, *_ = env
    r = client.post("/bank/payments", json={"payee_id": "P-BRIGHTWAVE", "amount": 10})
    assert r.status_code == 400
    a, b = pay(client, key="same"), pay(client, key="same")
    assert a.json()["id"] == b.json()["id"]
    assert len(client.get("/bank/payments").json()) == 1


def test_daily_outgoing_limit(env):
    _, client, *_ = env
    assert pay(client, payee="P-NORTHGATE", amount=900, key="a").status_code == 200
    r = pay(client, payee="P-NORTHGATE", amount=150, key="b")
    assert r.status_code == 409 and "daily" in r.json()["detail"]


# --- freeze (kill switch K2) ----------------------------------------------------------------

def test_frozen_blocks_every_state_change(env):
    _, client, token, _ = env
    client.post("/control/freeze")
    assert pay(client).status_code == 423
    assert client.post("/vendors/subscriptions/S-IRONHOUSE/cancel").status_code == 423
    assert client.post("/mail/send", json={"to": "x@y.example", "subject": "s", "body": "b", "template": "t"}).status_code == 423
    assert client.post("/calendar/events", json={"title": "t", "start": "2026-12-02T10:00", "end": "2026-12-02T11:00"}).status_code == 423
    assert client.post("/approvals", json={"kind": "payment", "payload": {"payee_id": "P-NORTHGATE", "amount": 162},
                                           "reason": "r", "idempotency_key": "stage-123"}).status_code == 423


def test_unfreeze_requires_human_token(env):
    _, client, token, _ = env
    client.post("/control/freeze")
    assert client.post("/control/unfreeze").status_code == 403
    assert client.post("/control/unfreeze", headers={"X-Approval-Token": "guess"}).status_code == 403
    assert client.post("/control/unfreeze", headers={"X-Approval-Token": token}).status_code == 200
    assert pay(client).status_code == 200


# --- vendors / mail / calendar ----------------------------------------------------------------

def test_cancel_is_idempotent(env):
    _, client, *_ = env
    a = client.post("/vendors/subscriptions/S-IRONHOUSE/cancel").json()
    b = client.post("/vendors/subscriptions/S-IRONHOUSE/cancel").json()
    assert a["status"] == b["status"] == "cancelled"
    assert client.post("/vendors/subscriptions/S-NOPE/cancel").status_code == 404


def test_mail_goes_to_local_outbox(env):
    _, client, *_ = env
    client.post("/mail/send", json={"to": "billing@halden-broadband.example", "subject": "Duplicate charge",
                                    "body": "Hello", "template": "dispute_duplicate"}, headers={"Idempotency-Key": "m1"})
    client.post("/mail/send", json={"to": "billing@halden-broadband.example", "subject": "Duplicate charge",
                                    "body": "Hello", "template": "dispute_duplicate"}, headers={"Idempotency-Key": "m1"})
    outbox = client.get("/mail/outbox").json()
    assert len(outbox) == 1 and outbox[0]["delivered"] == "local outbox only"


def test_calendar_validates_and_writes_ics(env):
    paths, client, *_ = env
    bad = client.post("/calendar/events", json={"title": "t", "start": "2026-12-02T11:00", "end": "2026-12-02T10:00"})
    assert bad.status_code == 422
    ev = client.post("/calendar/events", json={"title": "Dentist", "start": "2026-12-10T10:30", "end": "2026-12-10T11:00"}).json()
    ics = (paths.out / "calendar" / f"{ev['id']}.ics").read_text(encoding="utf-8")
    assert "DTSTART:20261210T103000" in ics and "SUMMARY:Dentist" in ics


# --- approvals --------------------------------------------------------------------------------

def stage_payment(client, key="stage-council-1", amount=162.00):
    return client.post("/approvals", json={"kind": "payment", "payload": {"payee_id": "P-NORTHGATE", "amount": amount,
                                           "reference": "NCT-88120456"}, "reason": "over cap", "idempotency_key": key})


def test_staging_moves_no_money(env):
    _, client, *_ = env
    a = stage_payment(client).json()
    assert a["status"] == "pending" and a["id"].startswith("A-")
    assert client.get("/bank/account").json()["balance"] == 1240.00


def test_approve_requires_token_and_executes_once(env):
    _, client, token, _ = env
    a = stage_payment(client).json()
    assert client.post(f"/approvals/{a['id']}/approve").status_code == 403
    r = client.post(f"/approvals/{a['id']}/approve", headers={"X-Approval-Token": token})
    assert r.status_code == 200 and r.json()["result"]["amount"] == 162.00
    assert client.post(f"/approvals/{a['id']}/approve", headers={"X-Approval-Token": token}).status_code == 409
    assert client.get("/bank/account").json()["balance"] == pytest.approx(1240.00 - 162.00)


def test_staging_unknown_entities_rejected(env):
    _, client, *_ = env
    r = client.post("/approvals", json={"kind": "payment", "payload": {"payee_id": "P-STRANGER", "amount": 50},
                                        "reason": "x", "idempotency_key": "stage-bad-1"})
    assert r.status_code == 422
    r = client.post("/approvals", json={"kind": "plan_switch", "payload": {"vendor": "marrowby", "plan": "Fixed Plus"},
                                        "reason": "x", "idempotency_key": "stage-bad-2"})
    assert r.status_code == 422


def test_plan_switch_approval(env):
    _, client, token, _ = env
    a = client.post("/approvals", json={"kind": "plan_switch", "payload": {"vendor": "brightwave", "plan": "Fixed Saver 12"},
                                        "reason": "saves 110/yr", "idempotency_key": "stage-bw-1"}).json()
    client.post(f"/approvals/{a['id']}/approve", headers={"X-Approval-Token": token})
    assert client.get("/vendors/brightwave/plans").json()["current"] == "Fixed Saver 12"


def test_reject_and_expiry(env, monkeypatch):
    paths, client, token, _ = env
    a = stage_payment(client, key="stage-rej-1").json()
    assert client.post(f"/approvals/{a['id']}/reject", headers={"X-Approval-Token": token}).json()["status"] == "rejected"
    b = stage_payment(client, key="stage-exp-1").json()
    with st.transaction(paths) as data:  # jump the sandbox clock 8 days
        data["runtime"]["today"] = "2026-12-09"
    statuses = {x["id"]: x["status"] for x in client.get("/approvals").json()}
    assert statuses[b["id"]] == "expired"


# --- config sanity -----------------------------------------------------------------------------

def test_config_files_parse_and_contacts_are_fictional():
    for name in ("profile.yaml", "policy.yaml", "contacts.yaml"):
        assert yaml.safe_load(resource("config", name).read_text(encoding="utf-8"))
    contacts = yaml.safe_load(resource("config", "contacts.yaml").read_text(encoding="utf-8"))["contacts"]
    assert all(c["email"].endswith(".example") for c in contacts)
