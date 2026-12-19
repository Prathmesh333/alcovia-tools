"""Check the data visible to the assistant at each permission boundary."""

import json
import shutil

import pytest
from conftest import read
from fastapi.testclient import TestClient

from main import create_app
from service import DATA, Service


def test_catalog_guides_the_model_without_exposing_identity_fields(client):
    tools = client.get("/tools").json()
    assert {t["name"] for t in tools} == {s["tool"] for s in read("sample_calls")}
    for tool in tools:
        props = tool["parameters"]["properties"]
        assert props.keys().isdisjoint({"caller_id", "role", "coach_id"})
        assert all(field.get("description") for field in props.values())
        assert all(
            code in tool["description"] for code in ("forbidden", "invalid_request")
        )


@pytest.mark.parametrize("caller", ["ST001", "P001", "C01"])
def test_unknown_and_out_of_scope_records_are_indistinguishable(call, service, caller):
    for name, args in [
        ("list_sessions", {"status": "upcoming"}),
        ("get_progress", {}),
        ("get_roadmap", {}),
        ("log_feedback", {"text": "Follow up"}),
        ("escalate_to_coach", {"reason": "help", "summary": "Call me"}),
    ]:
        denied = call(name, caller, student_id="ST003", **args)
        assert denied == call(name, caller, student_id="ST999", **args)
        assert denied["error"]["code"] == "forbidden" and "data" not in denied
    assert call("list_students", caller, name="Aarav")["data"]["students"] == []
    assert not service.log.exists()


def test_private_source_fields_do_not_reach_bookings_or_actions(tmp_path):
    folder = tmp_path / "data"
    shutil.copytree(DATA, folder)
    marker = "PRIVATE_SOURCE_VALUE"
    for table, field in (("students", "phone"), ("sessions", "internal_note")):
        rows = read(table)
        for row in rows:
            row[field] = marker
        (folder / (table + ".json")).write_text(json.dumps(rows), encoding="utf8")
    service = Service(tmp_path / "actions.jsonl", folder)
    assert marker not in json.dumps([service.students, service.sessions])
    sample = next(s for s in read("sample_calls") if s["tool"] == "reschedule_session")
    with TestClient(create_app(service)) as api:
        result = api.post("/tools/reschedule_session", json=sample["request"])
        assert result.json()["ok"]
        assert marker not in result.text
        assert marker not in service.log.read_text(encoding="utf8")


def test_a_coach_lookup_does_not_expand_family_access(call):
    for row in read("faqs"):
        if row["audience"] != "internal":
            continue
        args = {"query": row["question"]}
        assert (
            call("search_faqs", "C01", **args)["data"]["results"][0]["faq_id"]
            == row["faq_id"]
        )
        for caller in ("P001", "ST001"):
            result = call("search_faqs", caller, **args)
            assert result["error"]["code"] == "not_found"
            assert row["answer"] not in json.dumps(result)
            assert "data" not in result
