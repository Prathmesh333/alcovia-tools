from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
Day = Annotated[
    str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", json_schema_extra={"format": "date"})
]


class Problem(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message


def invalid(message):
    raise Problem("invalid_request", message)


def deny():
    raise Problem("forbidden", "You cannot access this resource. Stop this request.")


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Call(Strict):
    caller_id: Text
    role: Literal["teen", "parent", "coach"]
    args: dict


class Students(Strict):
    name: Text | None = Field(None, description="Use a full name or part of a name.")


class Student(Strict):
    student_id: Text = Field(description="Use an ID from list_students.")


class Sessions(Student):
    status: Literal["past", "upcoming"] | None = None


class Progress(Student):
    start: Day | None = Field(None, alias="from", description="First date to include.")
    to: Day | None = Field(None, description="Last date to include.")


class Search(Strict):
    query: Text = Field(description="Ask one question about the program.")


class Move(Strict):
    session_id: Text = Field(description="Use the session ID from list_sessions.")
    new_datetime: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$",
        description="Use local date and time with an offset, such as 2026-12-28T17:30:00+05:30. You can also use UTC with Z.",
    )


class Task(Student):
    reason: Text = Field(description="Give a short reason, such as mentor_change.")
    summary: Text = Field(description="Describe the issue and the requested action.")


class Feedback(Student):
    text: Text = Field(description="Use the caller's comment or complaint.")


TOOLS = {
    "list_students": (
        Students,
        "Find students the caller can access. If several names match, ask the caller to select one. Never guess an ID.",
    ),
    "get_roadmap": (
        Student,
        "Read goals and milestones as of updated_at. For current status, compare later progress entries. If records disagree, report the conflict. If no plan exists, say so.",
    ),
    "list_sessions": (
        Sessions,
        "Find a session before you move it. Use upcoming for future bookings or past for history. Omit status to include cancelled sessions. Times use India Standard Time.",
    ),
    "get_progress": (
        Progress,
        "Read progress entries in date order. Both date limits are inclusive and optional. An empty list means no entries for that period.",
    ),
    "search_faqs": (
        Search,
        "Find the current program policy for the caller. If no answer matches, say so. If the question is ambiguous, ask for one topic.",
    ),
    "reschedule_session": (
        Move,
        "Move one session only when the caller requests a specific time. Confirm the session and time if unclear. If the time conflicts, ask for another time.",
    ),
    "escalate_to_coach": (
        Task,
        "Create a task for the assigned coach when the caller requests help. This action does not send a message.",
    ),
    "log_feedback": (
        Feedback,
        "Record feedback when the caller asks you to do so. This action does not create a coach task. Use escalate_to_coach for a separate request for help.",
    ),
}


def catalog():
    return [
        {
            "name": name,
            "description": description
            + " If access is forbidden, stop. If the request is invalid, correct the arguments before you retry.",
            "parameters": model.model_json_schema(),
        }
        for name, (model, description) in TOOLS.items()
    ]
