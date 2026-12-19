"""Check access, read student records and record changes to shared bookings."""

import json
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from uuid import uuid4
from zoneinfo import ZoneInfo

import faq
from contract import TOOLS, Problem, deny, invalid

DATA = Path(__file__).parent / "data"
NOTICE = timedelta(hours=12)
MONTHLY_LIMIT = 3


def fields(row, names):
    """Copy only the fields that the tool can return."""
    return {key: row[key] for key in names.split()}


def public_session(row):
    """Use the family summary for every role. Never substitute an internal note."""
    return fields(
        row, "session_id student_id type mentor_name start duration_min status"
    ) | {"summary": row["summary_for_family"] or None}


def interval(row):
    """Calculate the end from the actual duration of this session."""
    start = datetime.fromisoformat(row["start"])
    return start, start + timedelta(minutes=row["duration_min"])


def roadmap(row):
    """Keep the recorded milestone status even when a later progress entry differs."""
    goals = []
    for goal in row["goals"]:
        milestones = [
            fields(m, "milestone_id title status due_date") for m in goal["milestones"]
        ]
        goals.append(fields(goal, "goal_id title") | {"milestones": milestones})
    return fields(row, "student_id updated_at") | {"goals": goals}


def clean_name(name):
    """Ignore case and extra spaces during search. Preserve the name for display."""
    return " ".join(name.casefold().split())


class Service:
    """Keep one shared schedule and one action log for a single server process."""

    def __init__(self, log, data=DATA):
        """Index the original records, then replay changes from previous runs."""
        self.lock = Lock()
        self.log = log

        def read(name):
            return json.loads((data / f"{name}.json").read_text(encoding="utf8"))

        meta = read("meta")
        self.zone = ZoneInfo(meta["timezone"])
        self.now = datetime.fromisoformat(meta["now"]).astimezone(self.zone)
        students = {s["student_id"]: s for s in read("students")}
        # The roster needs relationship IDs only while we build the access list.
        self.students = {
            sid: fields(s, "student_id name grade coach_id status")
            for sid, s in students.items()
        }
        # A parent or coach needs a matching link in both records.
        self.scope = {("teen", sid): {sid} for sid in self.students}
        for role, roster in (("parent", "parents"), ("coach", "coaches")):
            for person in read(roster):
                caller = person[role + "_id"]
                self.scope[role, caller] = {
                    sid
                    for sid in person["student_ids"]
                    if sid in self.students
                    and (
                        caller in students[sid]["parent_ids"]
                        if role == "parent"
                        else caller == self.students[sid]["coach_id"]
                    )
                }

        self.plans = {r["student_id"]: roadmap(r) for r in read("roadmaps")}
        self.entries = defaultdict(list)
        for item in read("progress_logs"):
            entry = fields(item, "log_id student_id date text")
            # L010 uses a lowercase ID. Correct only the stored reference.
            sid = entry["student_id"] = entry["student_id"].upper()
            if "/" in entry["date"]:
                entry["date"] = (
                    datetime.strptime(entry["date"], "%d/%m/%Y").date().isoformat()
                )
            self.entries[sid].append(entry)
        for rows in self.entries.values():
            rows.sort(key=lambda e: (e["date"], e["log_id"]))

        questions = read("faqs")
        self.faqs = {coach: faq.current(questions, coach) for coach in (True, False)}
        self.original = {}
        self.by_student = defaultdict(set)
        self.by_mentor = defaultdict(set)
        for source in read("sessions"):
            # Retain the mentor ID for overlap checks. Drop private notes at ingestion.
            row = fields(
                source,
                "session_id student_id mentor_id type mentor_name start duration_min status summary_for_family",
            )
            key = row["session_id"]
            row["start"] = (
                datetime.fromisoformat(row["start"]).astimezone(self.zone).isoformat()
            )
            # S057 appears twice. Only identical records can share a session ID.
            if self.original.setdefault(key, row) != row:
                raise ValueError("The source contains conflicting session records.")
            self.by_student[row["student_id"]].add(key)
            self.by_mentor[row["mentor_id"]].add(key)
        self.sessions = self.original.copy()
        self.moves = Counter()
        if log.exists():
            with log.open(encoding="utf8") as events:
                for line in events:
                    if not line.endswith("\n"):
                        raise ValueError(
                            "The action log ends with an incomplete event."
                        )
                    self.apply(json.loads(line))

    def reset(self):
        """Restore the original schedule and clear all actions and move counts."""
        with self.lock:
            self.log.write_bytes(b"")
            self.sessions = self.original.copy()
            self.moves.clear()

    def apply(self, event):
        """Update the schedule and quota without writing the event a second time."""
        if event["tool"] == "reschedule_session":
            key = event["args"]["session_id"]
            self.sessions[key] = self.sessions[key] | {"start": event["new_start"]}
            self.moves[event["student_id"], event["timestamp"][:7]] += 1

    def append(self, event):
        """Save one event before the service reports success."""
        payload = (json.dumps(event, allow_nan=False) + "\n").encode()
        with self.log.open("ab", buffering=0) as stream:
            offset = stream.tell()
            try:
                if stream.write(payload) != len(payload):
                    raise OSError("The action log is incomplete.")
                os.fsync(stream.fileno())
            except OSError:
                # Remove a partial write so the next startup can replay earlier events.
                stream.truncate(offset)
                raise

    def call(self, name, call):
        """Check the caller and arguments before dispatching a tool request."""
        scope = self.scope.get((call.role, call.caller_id))
        if scope is None:
            deny()
        if name not in TOOLS:
            raise Problem("not_found", "Select a tool from GET /tools.")
        args = TOOLS[name][0].model_validate(call.args)
        if name == "search_faqs":
            return faq.search(self.faqs[call.role == "coach"], args.query)
        if name == "list_students":
            match = clean_name(args.name or "")
            return {
                "students": [
                    fields(self.students[sid], "student_id name grade coach_id status")
                    for sid in sorted(scope)
                    if match in clean_name(self.students[sid]["name"])
                ]
            }

        # Check ownership before the caller can learn the session status or availability.
        with self.lock:
            if name == "reschedule_session":
                # Derive the student ID from the stored booking.
                sid = self.sessions.get(args.session_id, {}).get("student_id")
            else:
                sid = args.student_id
            if sid not in scope:
                deny()
            if name == "get_roadmap":
                if sid not in self.plans:
                    raise Problem("not_found", "This student has no recorded roadmap.")
                return self.plans[sid]
            if name == "get_progress":
                low = date.fromisoformat(args.start) if args.start else date.min
                high = date.fromisoformat(args.to) if args.to else date.max
                if low > high:
                    invalid("The first date must be on or before the last date.")
                return {
                    "entries": [
                        e
                        for e in self.entries[sid]
                        if low.isoformat() <= e["date"] <= high.isoformat()
                    ]
                }
            if name == "list_sessions":
                return self.list_sessions(sid, args.status)
            return self.action(name, call, sid, args)

    def list_sessions(self, sid, status):
        """Sort by start time. Include cancellations only when no filter applies."""
        result = []
        for key in self.by_student[sid]:
            row = self.sessions[key]
            start, _ = interval(row)
            # S006 still says scheduled even though its start time has passed.
            if status == "upcoming" and (
                row["status"] != "scheduled" or start <= self.now
            ):
                continue
            if status == "past" and (row["status"] == "cancelled" or start > self.now):
                continue
            result.append(public_session(row))
        return {
            "sessions": sorted(
                result,
                key=lambda r: (datetime.fromisoformat(r["start"]), r["session_id"]),
            )
        }

    def action(self, name, call, sid, args):
        """Prepare one authorized change while the caller holds the schedule lock."""
        event = {
            "tool": name,
            "timestamp": self.now.isoformat(),
            "student_id": sid,
            **call.model_dump(),
        }
        if name == "reschedule_session":
            row = self.sessions[args.session_id]
            moved = self.move(row, args.new_datetime)
            event.update(old_start=row["start"], new_start=moved["start"])
            result = {"session": public_session(moved)}
        elif name == "escalate_to_coach":
            coach = self.students[sid]["coach_id"]
            if sid not in self.scope.get(("coach", coach), set()):
                raise Problem("not_found", "No coach assignment is confirmed.")
            result = {
                "task": {
                    "task_id": "T-" + uuid4().hex,
                    "student_id": sid,
                    "coach_id": coach,
                    "reason": args.reason,
                }
            }
            event.update(result)
        else:
            result = {
                "feedback": {"feedback_id": "FB-" + uuid4().hex, "student_id": sid}
            }
            event.update(result)
        # A failed log write must leave the booking and monthly count unchanged.
        self.append(event)
        self.apply(event)
        return result

    def move(self, row, value):
        """Check the new time and return a copy of the booking."""
        sid = row["student_id"]
        if self.students[sid]["status"] != "active":
            deny()
        current, _ = interval(row)
        if row["status"] != "scheduled" or current <= self.now:
            invalid("Select a future scheduled session.")
        # We apply the notice period in F017 to the current start time.
        if current - self.now < NOTICE:
            invalid("You must give at least 12 hours of notice.")
        # All callers share the student's quota for the month of the request.
        if self.moves[sid, self.now.strftime("%Y-%m")] >= MONTHLY_LIMIT:
            invalid("The student has used all three changes for this month.")
        start = datetime.fromisoformat(value).astimezone(self.zone)
        end = start + timedelta(minutes=row["duration_min"])
        if start <= self.now or start == current:
            invalid("Select a different time in the future.")
        # A session may end exactly when the winter break starts.
        for day in (start, end - timedelta(microseconds=1)):
            if (day.month, day.day) >= (12, 30) or (day.month, day.day) <= (1, 3):
                invalid("The winter break runs from December 30 through January 3.")
        for key in self.by_student[sid] | self.by_mentor[row["mentor_id"]]:
            other = self.sessions[key]
            if key == row["session_id"] or other["status"] != "scheduled":
                continue
            left, right = interval(other)
            # Strict comparisons allow back-to-back sessions for either participant.
            if start < right and left < end:
                invalid("This time is unavailable. Select another time.")
        return row | {"start": start.isoformat()}
