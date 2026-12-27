import json
import tempfile
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from .helpers import database_url, KEY, settings


@pytest.fixture
def tmp_path():
    # Avoid pytest's shared per-user folder, which another account may own.
    with tempfile.TemporaryDirectory(prefix="bakong-test-") as folder:
        yield Path(folder)


@pytest.fixture
def api(tmp_path):
    calls = []
    answers = []

    def handler(req):
        calls.append((req.url.path, json.loads(req.content), req.headers.get("authorization")))
        return answers.pop(0)

    cfg = settings(database_url=database_url(tmp_path/'test.db'))
    with TestClient(create_app(cfg, httpx.MockTransport(handler))) as client:
        client.headers.update({"X-API-Key": KEY, "Idempotency-Key": "order-001"})
        client.calls, client.answers = calls, answers
        yield client
