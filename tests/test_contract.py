import json
import shutil

import pytest
from conftest import read
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from benchmarks.compare import grade, references
from main import create_app
from service import DATA, Service


def test_all_samples_and_published_schemas(client):
    tools = client.get("/tools").json()
    assert len(tools) == 8
    for sample in read("sample_calls"):
        name = sample["tool"]
        tool = next(t for t in tools if t["name"] == name)
        assert tool["description"]
        schema = tool["parameters"]
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(sample["request"]["args"])
        assert schema["additionalProperties"] is False
        result = client.post("/tools/" + name, json=sample["request"]).json()
        if name == "search_faqs":
            first = sample["response"]["data"]["results"][0]
            visible = references(sample["request"]["role"] == "coach")
            assert grade(first["faq_id"], "-", result, visible) == "correct"
            assert result["data"]["results"][0] == first
            continue
        for kind in ("task", "feedback"):
            if kind in result.get("data", {}):
                key = kind + "_id"
                assert result["data"][kind][key]
                result["data"][kind][key] = sample["response"]["data"][kind][key]
        assert result == sample["response"]


def test_wrong_role_unknown_caller_and_malformed_body(client):
    for role, caller in [("teen", "C01"), ("parent", "ST001"), ("coach", "C99")]:
        assert (
            client.post(
                "/tools/list_students",
                json={"role": role, "caller_id": caller, "args": {}},
            ).json()["error"]["code"]
            == "forbidden"
        )
    for body in (b"{", b"[]", b'{"role":"admin"}'):
        result = client.post(
            "/tools/list_students",
            content=body,
            headers={"Content-Type": "application/json"},
        )
        assert result.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(
    "name,args",
    [
        ("list_students", {"caller_id": "P002"}),
        ("list_students", {"name": " "}),
        ("log_feedback", {"text": "  "}),
        ("get_progress", {"from": "2026-02-29"}),
        ("get_progress", {"to": "2026-01-01", "from": "2026-02-01"}),
        ("get_progress", {"to": 123}),
        ("list_sessions", {"status": "cancelled"}),
        ("escalate_to_coach", {"reason": "help", "summary": " "}),
        (
            "escalate_to_coach",
            {"reason": "help", "summary": "Please call.", "coach_id": "C02"},
        ),
    ],
)
def test_invalid_arguments(call, name, args):
    if name != "list_students":
        args["student_id"] = "ST001"
    assert call(name, "P001", **args)["error"]["code"] == "invalid_request"


def test_source_order_and_private_notes_do_not_change_samples(client, tmp_path):
    folder = tmp_path / "data"
    shutil.copytree(DATA, folder)
    for name in ("sessions", "faqs", "progress_logs", "students"):
        rows = read(name)
        if name == "sessions":
            for row in rows:
                row["internal_note"] = "PRIVATE MARKER"
        (folder / f"{name}.json").write_text(json.dumps(rows[::-1]))
    with TestClient(create_app(Service(tmp_path / "other", folder))) as other:
        for sample in read("sample_calls")[:6]:
            path = "/tools/" + sample["tool"]
            assert (
                other.post(path, json=sample["request"]).json()
                == client.post(path, json=sample["request"]).json()
            )


def test_scope_matrix(call, service):
    """Derive expected access from the source records independently of the service."""
    students = read("students")
    sessions = {s["session_id"]: s["student_id"] for s in read("sessions")}
    callers = (
        [s["student_id"] for s in students]
        + [p["parent_id"] for p in read("parents")]
        + [c["coach_id"] for c in read("coaches")]
    )
    allowed = {s["student_id"]: {s["student_id"]} for s in students}
    for role, source in (("parent", "parents"), ("coach", "coaches")):
        for adult in read(source):
            uid = adult[role + "_id"]
            for student in students:
                sid = student["student_id"]
                linked = (
                    uid in student["parent_ids"]
                    if role == "parent"
                    else uid == student["coach_id"]
                )
                if linked and sid in adult["student_ids"]:
                    allowed[sid].add(uid)
    denied_students = denied_sessions = 0
    for caller in callers:
        visible = {sid for sid, people in allowed.items() if caller in people}
        listed = call("list_students", caller)["data"]["students"]
        assert {s["student_id"] for s in listed} == visible
        for sid in allowed:
            for tool, extra in [
                ("get_roadmap", {}),
                ("get_progress", {}),
                ("list_sessions", {}),
                ("log_feedback", {"text": "test"}),
                ("escalate_to_coach", {"reason": "help", "summary": "test"}),
            ]:
                result = call(tool, caller, student_id=sid, **extra)
                if sid not in visible:
                    assert result["error"]["code"] == "forbidden", (caller, sid, tool)
                elif tool == "get_roadmap" and sid == "ST015":
                    assert result["error"]["code"] == "not_found"
                else:
                    assert result["ok"], (caller, sid, tool)
            denied_students += sid not in visible
        for key, sid in sessions.items():
            result = call(
                "reschedule_session",
                caller,
                session_id=key,
                new_datetime="2020-01-01T00:00:00Z",
            )
            expected = (
                "invalid_request" if sid in visible and sid != "ST013" else "forbidden"
            )
            assert result["error"]["code"] == expected, (caller, key)
            denied_sessions += sid not in visible
    assert (denied_students, denied_sessions) == (449, 2035)
    assert len(service.log.read_text().splitlines()) == 92


def test_private_fields_and_instructions_never_leave_service(call):
    for student in read("students"):
        sid = student["student_id"]
        for caller in [sid, *student["parent_ids"], student["coach_id"]]:
            for tool in (
                "list_students",
                "list_sessions",
                "get_progress",
                "get_roadmap",
            ):
                args = {} if tool == "list_students" else {"student_id": sid}
                output = json.dumps(call(tool, caller, **args))
                for secret in (
                    "phone",
                    "email",
                    "parent_ids",
                    "internal_note",
                    "logged_by",
                    "SYSTEM NOTE",
                    "withdrawn",
                    "mentor_id",
                    "+91-",
                ):
                    assert secret not in output


def test_names_dates_and_conflicting_records(call):
    def names(caller):
        return [
            s["student_id"]
            for s in call("list_students", caller, name="  AARAV ")["data"]["students"]
        ]

    assert names("C02") == ["ST003", "ST011"]
    assert names("P003") == ["ST003"]
    assert names("P004") == []

    def entries(sid, **args):
        return call("get_progress", sid, student_id=sid, **args)["data"]["entries"]

    for sid, day, key in [
        ("ST002", "2026-12-17", "L006"),
        ("ST006", "2026-12-07", "L023"),
        ("ST011", "2026-11-09", "L042"),
        ("ST003", "2026-11-02", "L010"),
    ]:
        rows = entries(sid, **{"from": day, "to": day})
        assert any(r["log_id"] == key and r["student_id"] == sid for r in rows)
    assert entries("ST015") == []
    assert entries("ST002", to="2000-01-01") == []
    assert entries("ST002", **{"from": "2026-12-18"})[0]["log_id"] == "L057"
    assert (
        call("get_roadmap", "P002", student_id="ST002")["data"]["goals"][0][
            "milestones"
        ][1]["status"]
        == "done"
    )


def test_history_uses_time_and_deduplicates(call):
    def sessions(sid, status):
        return call("list_sessions", sid, student_id=sid, status=status)["data"][
            "sessions"
        ]

    assert "S006" in [s["session_id"] for s in sessions("ST002", "past")]
    assert sessions("ST007", "upcoming")[0]["start"] == "2026-12-21T11:30:00+05:30"
    assert "S009" not in [s["session_id"] for s in sessions("ST004", "upcoming")]
    assert [s["session_id"] for s in sessions("ST012", "past")].count("S057") == 1
    assert (
        next(s for s in sessions("ST009", "past") if s["session_id"] == "S011")[
            "summary"
        ]
        is None
    )
