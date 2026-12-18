from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from contract import Call, Problem, catalog
from service import Service


def error(code, message, status=200):
    return JSONResponse(
        {"ok": False, "error": {"code": code, "message": message}}, status_code=status
    )


def create_app(service):
    app = FastAPI()

    @app.exception_handler(RequestValidationError)
    async def malformed(request, exc):
        return error(
            "invalid_request", "Supply caller_id, role and args in a JSON object."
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

    @app.post("/tools/{name}")
    def invoke(name: str, call: Call):
        try:
            return {"ok": True, "data": service.call(name, call)}
        except Problem as exc:
            return error(exc.code, exc.message)
        except ValidationError as exc:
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
