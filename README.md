# Alcovia assistant tools

[Assignment](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md) · [Original data](https://github.com/gaurav-alcovia/sde-intern-take-home/tree/main/data) · [Eight example calls](data/sample_calls.json) · [FAQ architecture](#how-faq-search-works) · [Nine-method comparison](#faq-evaluation) · [Tests](tests) · [MiniLM experiment](https://github.com/Prathmesh333/alcovia-tools/pull/1)

This FastAPI service gives Alcovia’s assistant eight tools to help teens, parents and coaches. The assistant can check a student’s progress, find program policies, reschedule sessions, record feedback and request help from a coach.

The host app authenticates the caller and supplies `caller_id` and `role`. The service uses those values to decide which records the caller can access and which actions they can take.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and open the repository root. Choose one command below. Both commands work in PowerShell and Bash. uv creates the Python environment and installs the versions in [uv.lock](uv.lock) from the dependencies in [pyproject.toml](pyproject.toml).

**Default service · lexical search**

Use this mode for the assignment examples. It runs with one worker and needs no model files.

```sh
uv run --locked uvicorn main:app
```

**Optional service · MiniLM with relevance reranking**

This mode scored highest across our 456 questions. The first run downloads about 183 MB of model files in addition to the Python packages. The [setup script](model_files.py) verifies the files and starts the API with `FAQ_MODE=rerank`.

```sh
uv run --locked --extra semantic python model_files.py --serve
```

The models run locally. The setup script reuses verified files in `~/.cache/alcovia`. Set `FAQ_MODELS` to choose a different directory. Omit `--serve` to prepare the files without starting the API. Stop a running server with Ctrl+C before switching modes.

### Try a policy lookup

Open [GET /tools](http://127.0.0.1:8000/tools) to see the arguments each tool accepts. In a second Bash terminal, look up the rescheduling policy.

```sh
curl -s http://127.0.0.1:8000/tools/search_faqs -H 'Content-Type: application/json' \
  -d '{"caller_id":"P004","role":"parent","args":{"query":"How do I reschedule a session?"}}'
```

The response should contain `F017` in `data.results[0].faq_id`. The [FAQ data](data/faqs.json) contains two versions of this policy. The older version (F002) required 24 hours’ notice and allowed two changes per month. **F017 requires at least 12 hours’ notice and allows three changes per student per month.** This lookup leaves the booking unchanged.

## Architecture

[FastAPI](main.py) checks the format of each `POST /tools/<tool_name>` request. The [service](service.py) checks the caller’s ID and role, then validates the [tool arguments](contract.py). Before it checks availability, the service verifies that the caller can access the booking.

<details>
<summary><strong>How an assistant should handle a rescheduling request</strong></summary>

1. **Identify the student.** In the sample data, parent `P004` has two children, `ST005` and `ST006`. If the parent does not specify a child, the assistant should use `list_students` and ask which child they mean.
2. **Identify the booking.** The assistant calls `list_sessions` with the student ID and `status: "upcoming"`. If several sessions match, the assistant asks the parent to choose one.
3. **Request the change.** If the new date or time is unclear, the assistant asks the parent for it. The assistant sends the session ID and the new date and time, including the UTC offset, to `reschedule_session`.

The session must be at least 12 hours away when the parent requests the change. The service compares the scheduled start time with the [fixed clock](data/meta.json). Each successful change counts toward the student’s limit for the month of the request. All callers share that limit.

The service rejects times that overlap another booking for the student or mentor. It also rejects sessions that overlap the winter break from December 30 through January 3 (F016).

</details>

<details>
<summary><strong>How the service handles access, conflicting records and private notes</strong></summary>

- **Access.** Teens can see only their own records. A parent or coach can access a student’s records only if both the adult’s roster and the student’s record confirm the relationship.
- **Progress.** ST002’s December 1 roadmap marks the first prototype as complete. The December 18 progress entry (L057) says it is still pending. `get_roadmap` and `get_progress` preserve both accounts so the assistant can explain the discrepancy.
- **Sessions.** The start time of S006 has passed, although its status is still `scheduled`. The service lists S006 under `past`, returns the duplicate session S057 only once and excludes private notes such as the instruction in S010.
- **Requests for help.** `escalate_to_coach` creates a task for the assigned coach. `log_feedback` records a comment or complaint. Neither tool sends a message.

</details>

**Why one worker?** Each worker would have its own copy of the schedule in memory. A lock prevents two requests from booking the same mentor at the same time. The service writes each successful action to `actions_log.jsonl` before it reports success. After a restart, it reads the log to restore the schedule and each student’s monthly count.

## How FAQ search works

`search_faqs` keeps the latest version of each question that the caller can see. Only coaches can search internal policies. [Lexical search](faq.py) first checks for an exact match. The matcher groups related word forms, corrects minor spelling errors and gives rare terms more weight. It favors policies that address the question directly. It also checks time expressions. A two-week wait for a mentor change does not establish whether a temporary assignment is available.

The solid arrows show the default lexical search. In reranking mode, the dashed path runs before the service returns `not_found`. Only an unresolved query of up to 240 characters reaches the models. Both models run locally.

```mermaid
flowchart LR
    visible["<b>FAQs for this role</b><br/>Latest versions"] --> rank["<b>Lexical search</b><br/>Check key terms"]
    rank -->|Clear match| answer(["Return policy"])
    rank -->|Close scores| ask(["Ask for clarification"])
    rank -->|No match| miss(["Return not_found"])
    rank -.->|No match| model["MiniLM<br/>Top five visible policies"]
    model -.-> cross["Cross-encoder<br/>Score each query and policy pair"]
    cross -.-> gate{"Score, margin and evidence"}
    gate -.->|Pass| answer
    gate -.->|Fail| miss

    classDef source fill:#173252,stroke:#6288B5,color:#FFFFFF
    classDef search fill:#DBEAFE,stroke:#3975C6,color:#123E77
    classDef found fill:#D1FAED,stroke:#13846C,color:#064F42
    classDef clarify fill:#FFF1CC,stroke:#BC7900,color:#623C00
    classDef absent fill:#FFE4E7,stroke:#C94F68,color:#81243B
    classDef trial fill:#EDE5FF,stroke:#8555CD,color:#4C2681,stroke-dasharray:5 3
    class visible source
    class rank search
    class answer found
    class ask clarify
    class miss absent
    class model,cross,gate trial
    linkStyle default stroke:#788BA4,stroke-width:2px
```

### Proposed parallel retrieval design

This design combines lexical and semantic candidates before making a decision. The [parallel experiment](https://github.com/Prathmesh333/alcovia-tools/tree/codex/parallel-minilm) ran both searches concurrently and gave lexical matches priority. The supporting-evidence response below is a proposed extension. The current API returns a matching FAQ, requests clarification or reports `not_found`.

```mermaid
flowchart TD
    A[User question] --> B[Filter policies by role and version]
    B --> C[Lexical retrieval]
    B --> D[MiniLM retrieval]
    C --> E[Combine and rank candidates]
    D --> E
    E --> F{Evidence quality}
    F -->|Strong| G[Return matching FAQ]
    F -->|Relevant but incomplete| H[Return supporting FAQ evidence]
    F -->|Unrelated| I[Return not_found]
    F -->|Multiple topics| J[Request clarification]

    style A fill:#DBEAFE,stroke:#2563EB,color:#172554
    style B fill:#173252,stroke:#6288B5,color:#FFFFFF
    style C fill:#D1FAE5,stroke:#059669,color:#064E3B
    style D fill:#EDE9FE,stroke:#7C3AED,color:#4C1D95
    style E fill:#DBEAFE,stroke:#2563EB,color:#172554
    style F fill:#FEF3C7,stroke:#D97706,color:#78350F
    style G fill:#DCFCE7,stroke:#16A34A,color:#14532D
    style H fill:#E0F2FE,stroke:#0284C7,color:#0C4A6E
    style I fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    style J fill:#FEF3C7,stroke:#D97706,color:#78350F
```

## FAQ evaluation

We created **456 FAQ cases** from the supplied policies. MiniLM with relevance reranking met expectations in **363 of 456 cases (79.6%)**. It gained 32 correct outcomes over lexical search on the historical set. Both methods scored 24 of 60 on the blind set. We kept lexical search as the default because it matched that blind score without a model download.

MiniLM alone led the blind set with 36 of 60 expected outcomes. It retrieved 26 correct policies but also returned 13 partial and two incorrect results.

We froze the [implementation](https://github.com/Prathmesh333/alcovia-tools/commit/3550cc1) before writing the [60 blind questions](benchmarks/relevance_blind.tsv). We committed the expected results before running the comparison. The same author designed the system and the questions. These local results measure performance on this sample.

| Method | Historical (396) | Blind (60) | Total (456) | Blind correct policies | Blind partial | Blind incorrect |
|---|---:|---:|---:|---:|---:|---:|
| MiniLM with relevance reranking | **339** | 24 | **363 (79.6%)** | 1 | 0 | 0 |
| Parallel lexical + MiniLM | 310 | 24 | 334 (73.2%) | 1 | 0 | 0 |
| Revised lexical (default) | 307 | 24 | 331 (72.6%) | 1 | 0 | 0 |
| Original lexical | 223 | 23 | 246 (53.9%) | 0 | 0 | 0 |
| MiniLM alone | 261 | **36** | 297 (65.1%) | 26 | 13 | 2 |
| Full-precision hybrid | 257 | 25 | 282 (61.8%) | 4 | 2 | 0 |
| 8-bit hybrid | 233 | 23 | 256 (56.1%) | 0 | 0 | 0 |
| MiniLM with term checks | 234 | 23 | 257 (56.4%) | 0 | 0 | 0 |
| MiniLM with natural language inference | 243 | 24 | 267 (58.6%) | 1 | 0 | 0 |

The [grader](benchmarks/compare.py) counts correct policy matches, appropriate refusals and requests for clarification on multi-topic questions. Partial matches earn no credit. It checks every result against the latest policy visible to the caller. All nine methods passed the 20 service checks. None returned an unsafe record.

The historical set combines [276 earlier cases](benchmarks/previous.tsv), [60 follow-up questions](benchmarks/fresh.tsv) and [60 cases from the parallel experiment](benchmarks/parallel_blind.tsv). The manual review changed two expected policies to F019 for school access and F015 for the second child discount. Five ambiguous cases retain their earlier labels. These questions informed development.

### Why the reranker missed relevant policies

The reranker’s blind score includes one correct policy, 20 appropriate refusals and three clarifications. The service missed 35 single-policy questions and one multi-topic request.

1. Lexical search answered one of the 36 single-policy questions directly.
2. MiniLM included the expected policy in its top five for all 35 remaining questions.
3. The MS MARCO MiniLM cross-encoder ranked the expected policy first in 31 of those 35 cases.
4. The final checks rejected all 35 candidates. For 26, the only failed check was term coverage.

For example, the question “Can I request a refund 21 days after the programme started?” needs F018. The cross-encoder ranked F018 first. The final check rejected the word “started” even though the policy specifies the programme start date.

[The reranker](faq.py) requires a nonnegative cross-encoder score, a cosine similarity of at least 0.32 and a lead of at least two score units. It also checks the requested time interval and remaining terms. This last step still rejects ordinary paraphrases. Removing all checks would also admit unrelated results.

### Reproduce the comparison

Use a full Git clone with the experiment branches available. The [runner](benchmarks/parallel.py) reads each frozen retrieval implementation from Git and uses the same service and benchmark files for all methods.

The first command prepares all nine methods, including the quantized model and the natural language inference model. The model files total about 302 MB. The second command writes each question, expected policy, result and grade to a new CSV file. Choose another filename if `comparison.csv` already exists.

```sh
uv run --locked --extra semantic python model_files.py --all
uv run --locked --extra semantic python -m benchmarks.parallel comparison.csv
```

## Run the tests

The first command runs the test suite with temporary action logs. The second runs 20 service checks and scores the current mode on all 456 questions. Review the JSON counts for missed and partial matches even if the command succeeds.

```sh
uv run --locked python -m pytest -q
uv run --locked python -m benchmarks.compare
```

<details>
<summary><strong>Test the optional reranker in PowerShell or Bash</strong></summary>

First run `uv run --locked --extra semantic python model_files.py` to prepare the models.

In PowerShell, use a new terminal to set the mode for the session.

```powershell
$env:FAQ_MODE = "rerank"
uv run --locked --extra semantic python -m pytest -q
uv run --locked --extra semantic python -m benchmarks.compare
Remove-Item Env:FAQ_MODE
```

In Bash, set the mode for each command.

```sh
FAQ_MODE=rerank uv run --locked --extra semantic python -m pytest -q
FAQ_MODE=rerank uv run --locked --extra semantic python -m benchmarks.compare
```

</details>

Add `-k shared_family` to run the [shared booking test](tests/test_actions.py). It checks that both parents see the updated time, another family cannot change the booking and a reset restores the original schedule.

<details>
<summary><strong>How an assistant should handle errors</strong></summary>

Check `ok` before reporting success. If `ok` is false, read `error.code` and `error.message`.

| Error code | Assistant response |
|---|---|
| `forbidden` | Stop the request. |
| `invalid_request` | Check the error message and the arguments before retrying. |
| `needs_clarification` | Ask the caller to clarify the request. |
| `not_found` | Tell the caller which record or policy the service could not find. |

</details>

**Local testing only.** `POST /reset` requires no authentication. It clears the action log and restores the original synthetic data.
