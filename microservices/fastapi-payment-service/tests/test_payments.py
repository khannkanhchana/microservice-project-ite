import httpx
import pytest
from pydantic import ValidationError
from app.core.exceptions import Problem
from .helpers import ROOT, TX, settings, reply, order, check


def test_validation(api):
    path = ROOT+"/khqr/generate"
    assert api.post(path, json=dict(currency="USD", product="pen", amount=0)).status_code == 422
    order(api)
    assert api.post(path, json=dict(currency="USD", product="pen")).status_code == 409
    api.headers.pop("X-API-Key")
    assert api.get(ROOT+"/bakong/health").status_code == 401
    with pytest.raises(ValidationError):
        settings(bakong_base_url="https://untrusted.example")


def test_settle_once(api):
    p = order(api)
    api.answers.extend([reply(code=1), reply(TX), reply(TX)])
    assert check(api,p).json()["status"] == "PENDING"
    assert check(api,p).json()["status"] == "PAID"
    assert check(api,p).json()["status"] == "PAID"
    api.headers["Idempotency-Key"] = "order-002"
    assert check(api,order(api)).status_code == 409
    assert len(api.calls) == 3


def test_expired(api, monkeypatch):
    p = order(api)
    monkeypatch.setattr("app.repositories.payment_repository.now", lambda: p["expires_ms"])
    status = ROOT+"/payments/"+p["payment_id"]+"/status"
    assert api.get(status).json()["status"] == "EXPIRED"
    api.answers.extend([reply(code=1), httpx.Response(500), reply(TX | {"amount": 1}), reply(TX)])
    assert check(api, p).json()["status"] == "EXPIRED"
    assert check(api, p).status_code == 502
    assert check(api, p).status_code == 409
    assert api.get(status).json()["status"] == "EXPIRED"
    # Paid in time but first confirmed after the local deadline.
    assert check(api, p).json()["status"] == "PAID"
    assert api.get(status).json()["status"] == "PAID"


def test_failed(api):
    api.answers.append(reply(code=3))
    assert check(api, order(api)).json()["status"] == "FAILED"


def test_stale_verifier(api):
    p = order(api)
    store = api.app.state.store
    payment, version = store.read(p["payment_id"])
    store.transition(payment, version, payment.status)
    with pytest.raises(Problem) as exc:
        store.transition(payment, version, payment.status)
    assert exc.value.status == 409
