import json

import pytest
from fastapi.testclient import TestClient

from main import create_app
from service import DATA, Service


def read(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf8"))


@pytest.fixture
def service(tmp_path):
    """Give each test its own log so a reset cannot erase the running service's data."""
    return Service(tmp_path / "actions_log.jsonl")


@pytest.fixture
def client(service):
    with TestClient(create_app(service)) as api:
        yield api


@pytest.fixture
def call(client):
    def invoke(tool, caller, **args):
        role = {"S": "teen", "C": "coach", "P": "parent"}[caller[0]]
        response = client.post(
            "/tools/" + tool, json={"role": role, "caller_id": caller, "args": args}
        )
        assert response.status_code == 200
        return response.json()

    return invoke
