"""Expose the tool catalog, tool calls and test reset through FastAPI."""

import json
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from contract import Call, Problem, catalog
from service import Service


def unique_fields(pairs):
    # A repeated field can change the caller or the action during JSON decoding.
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


async def check_json(request: Request):
    # FastAPI keeps only the last value. Check the original bytes before dispatch.
    try:
        json.loads(await request.body(), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        raise RequestValidationError([]) from None


def error(code, message, status=200):
    """Return a consistent error body for tool refusals and HTTP failures."""
    return JSONResponse(
        {"ok": False, "error": {"code": code, "message": message}}, status_code=status
    )


def create_app(service):
    """Attach routes to a service instance so tests can use a separate action log."""
    app = FastAPI()

    @app.exception_handler(HTTPException)
    async def transport_error(request, exc):
        if exc.status_code == 400:
            return error("invalid_request", "Send a valid JSON object.")
        return error(
            "not_found", "Check the endpoint and HTTP method.", exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def malformed(request, exc):
        return error(
            "invalid_request",
            "Supply caller_id, role and args once each. Use unique JSON fields.",
        )

    @app.exception_handler(OSError)
    async def storage_error(request, exc):
        return error(
            "invalid_request",
            "The service cannot save the action. Check the log before you retry.",
            503,
        )

    @app.get("/tools")
    def tools():
        return catalog()

    @app.post("/reset")
    def reset():
        service.reset()
        return {"ok": True, "data": {}}

    @app.post("/tools/{name}", dependencies=[Depends(check_json)])
    def invoke(name: str, call: Call):
        try:
            return {"ok": True, "data": service.call(name, call)}
        except Problem as exc:
            return error(exc.code, exc.message)
        except ValidationError as exc:
            # Report expected field names without repeating caller input.
            keys = sorted(
                {
                    item["loc"][0]
                    for item in exc.errors()
                    if item["type"] != "extra_forbidden" and item["loc"]
                }
            )
            detail = ", ".join(keys) or "unexpected fields"
            return error("invalid_request", f"Check {detail} against the tool schema.")
        except (ValueError, OverflowError):
            return error("invalid_request", "Use a valid calendar date and time.")

    return app


app = create_app(Service(Path("actions_log.jsonl")))
