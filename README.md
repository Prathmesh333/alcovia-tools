# Alcovia assistant tools

Teens, parents and coaches use eight HTTP tools to check progress, find policies and manage bookings. The service runs locally on synthetic data. It sends no messages.

## Run and test

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run the command below. uv selects Python 3.11 or later and installs the locked dependencies.

```sh
uv run --locked uvicorn main:app
```

Open [GET /tools](http://127.0.0.1:8000/tools) for descriptions and argument schemas. Try this read-only request in a second Bash terminal.

```sh
curl -s http://127.0.0.1:8000/tools/list_students -H 'Content-Type: application/json' -d '{"caller_id":"P004","role":"parent","args":{}}'
```

Expect `ok: true` and two students in `data.students`, ST005 and ST006.

Run `uv run --locked python -m pytest -q` for the [full suite](tests). Tests use temporary logs. Add `-k shared_family` to check that both parents see a booking change.

## Architecture

The host authenticates the caller. Each `POST /tools/<tool_name>` request contains `caller_id`, `role` and `args`. The service checks access on every call.

```mermaid
flowchart LR
    api(["FastAPI<br/>Tool request"]) --> gate["Validate input<br/>and check access"]
    gate --> read("<b>Student records · 4 tools</b><br/>Select permitted fields")
    gate --> faq("<b>FAQ search · 1 tool</b><br/>Rank visible policies")
    gate --> act("<b>Actions · 3 tools</b><br/>Log successful changes")
    read --> result(["JSON<br/>response"])
    faq --> result
    act --> result

    classDef endpoint fill:#183153,stroke:#6288B5,color:#FFFFFF,stroke-width:2px
    classDef access fill:#FFF1CC,stroke:#BC7900,color:#623C00
    classDef records fill:#DBEAFE,stroke:#3975C6,color:#123E77
    classDef policy fill:#EDE5FF,stroke:#8555CD,color:#4C2681
    classDef action fill:#D1FAED,stroke:#13846C,color:#064F42
    class api,result endpoint
    class gate access
    class read records
    class faq policy
    class act action
    linkStyle default stroke:#788BA4,stroke-width:2px
```

Check `ok` before reporting success. If it is false, read `error.code` and `error.message`. Stop on `forbidden`. Ask for more detail on `needs_clarification`. Rejected actions leave the log unchanged.

## Choose a tool

See the [eight sample requests and responses](data/sample_calls.json). To move a booking, get the session ID from `list_sessions`. Send the ID and the new time with its UTC offset to `reschedule_session`.

| Tool | Behavior and assumptions |
|---|---|
| `list_students` | Teens see themselves. Parent and coach links must agree in both rosters. If several students match a name, ask the caller to choose one. |
| `get_roadmap` · `get_progress` | Progress dates are optional and inclusive. L057 conflicts with ST002’s roadmap. Each tool preserves its dated record. |
| `list_sessions` | The [fixed clock](data/meta.json) puts S006 in the past. S057 appears once. Responses exclude private notes, including the instruction in S010. |
| `search_faqs` | Only coaches see internal FAQs. Search checks the latest visible policies for exact matches, then ranks alternatives by word rarity and spelling similarity. Close scores can trigger `needs_clarification`. |
| `reschedule_session` | F017 requires 12 hours of notice before the current start. Each successful move counts toward the student’s limit of three in the request month. Student and mentor bookings can touch but cannot overlap. F016 blocks new times from December 30 through January 3. |
| `escalate_to_coach` · `log_feedback` | Escalation creates a task for the assigned coach. Feedback records a comment. |

Use one local worker so all requests share the same schedule. The service replays `actions_log.jsonl` at startup. **The unauthenticated test endpoint `POST /reset` clears the log and restores the original data.**
