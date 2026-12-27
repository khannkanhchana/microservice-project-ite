import asyncio
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from app.clients.bakong_client import Client
from app.core.exceptions import Problem
from app.main import create_app
from app.repositories.payment_repository import Store
from .helpers import database_url, KEY, ROOT, TX, settings, reply, order, check

PENDING = ROOT+"/payments/verify-pending"


def orders(api, count):
    result = []
    for number in range(count):
        api.headers["Idempotency-Key"] = f"batch-{number:03}"
        result.append(order(api))
    return result


def row(payment, status="SUCCESS", **change):
    data = TX | {"hash": payment["md5"]*2} | change if status == "SUCCESS" else None
    return dict(md5=payment["md5"], status=status, message="result", data=data)


def test_list_and_reference_operations():
    seen = []

    def handler(req):
        seen.append((req.url.path, req.content.decode(), req.headers["authorization"]))
        return reply([dict(status="NOT_FOUND")] if req.url.path.endswith("_list") else TX)

    async def scenario():
        async with httpx.AsyncClient(base_url="https://test", transport=httpx.MockTransport(handler)) as http:
            client, token = Client(http), SecretStr("t")
            assert (await client.md5_list(token, ["a"*32]))[0].status == "NOT_FOUND"
            await client.full_list(token, ["b"*64])
            assert (await client.instruction_ref(token, "ref-1")).hash == TX["hash"]
            await client.external_ref(token, "ref-2")
            for size in (0, 51):
                with pytest.raises(ValueError):
                    await client.md5_list(token, ["a"*32]*size)
    asyncio.run(scenario())
    prefix = "/v1/check_transaction_by_"
    assert [(path, body.replace(" ", ""), auth) for path, body, auth in seen] == [
        (prefix+"md5_list", f'["{"a"*32}"]', "Bearer t"),
        (prefix+"hash_list", f'["{"b"*64}"]', "Bearer t"),
        (prefix+"instruction_ref", '{"instructionRef":"ref-1"}', "Bearer t"),
        (prefix+"external_ref", '{"externalRef":"ref-2"}', "Bearer t")]


def test_batch_validates_each_transaction(api):
    good, unpaid, wrong_amount, wrong_receiver, wrong_currency = orders(api, 5)
    api.answers.append(reply([row(good), row(unpaid, "NOT_FOUND"), row(wrong_amount, amount=1),
                              row(wrong_receiver, toAccountId="other@bank"), row(wrong_currency, currency="KHR")]))
    result = api.post(PENDING).json()
    assert result["checked"] == 5 and result["paid"] == [good["payment_id"]]
    assert set(result["mismatched"]) == {p["payment_id"] for p in (wrong_amount, wrong_receiver, wrong_currency)}
    assert len(api.calls) == 1 and len(api.calls[0][1]) == 5
    states = [api.get(f"{ROOT}/payments/{p['payment_id']}/status").json()["status"] for p in (good, unpaid, wrong_amount)]
    assert states == ["PAID", "PENDING", "PENDING"]


def test_batch_success_without_details_is_looked_up(api):
    p, = orders(api, 1)
    api.answers.extend([reply([dict(md5=p["md5"], status="SUCCESS")]), reply(TX)])
    assert api.post(PENDING).json()["paid"] == [p["payment_id"]]
    assert api.calls[1][0] == "/v1/check_transaction_by_md5"


def test_batch_failure_releases_payments(api):
    p, = orders(api, 1)
    api.answers.extend([httpx.Response(500), reply(code=1), reply([row(p)])])
    assert api.post(PENDING).status_code == 502
    assert api.post(PENDING).json()["paid"] == []
    assert api.post(PENDING).json()["paid"] == [p["payment_id"]]
    assert api.post(PENDING).json()["checked"] == 0
    assert len(api.calls) == 3


def test_http_401_renews_and_resends_once(api):
    p = order(api)
    api.answers.extend([httpx.Response(401), reply({"token": "new"}), reply(TX)])
    assert check(api, p).json()["status"] == "PAID"
    assert [call[2] for call in api.calls] == ["Bearer old", None, "Bearer new"]


def client(tmp_path, answers, calls, **kwargs):
    def handler(req):
        calls.append(req.url.path)
        return answers.pop(0)
    cfg = settings(database_url=database_url(tmp_path/'limit.db'), **kwargs)
    return TestClient(create_app(cfg, httpx.MockTransport(handler)),
                      headers={"X-API-Key": KEY, "Idempotency-Key": "order-001"})


def test_wait_doubles_between_checks(tmp_path, monkeypatch):
    clock = [1_800_000_000_000]
    for module in ("repositories.payment_repository", "services.khqr_service"):
        monkeypatch.setattr(f"app.{module}.now", lambda: clock[0])
    calls = []
    with client(tmp_path, [reply(code=1) for _ in range(9)], calls, check_delay_seconds=10) as api:
        p = order(api)
        for wait in (10_000, 20_000, 40_000):
            before = len(calls)
            assert check(api, p).json()["next_check_ms"] == clock[0] + wait
            clock[0] += wait - 1
            assert check(api, p).json()["status"] == "PENDING"
            assert api.post(PENDING).json()["checked"] == 0
            assert len(calls) == before + 1
            clock[0] += 1


def test_daily_limit_survives_restart_and_resets(tmp_path, monkeypatch):
    calls = []
    answers = [reply(code=1) for _ in range(9)]
    with client(tmp_path, answers, calls, bakong_daily_limit=2) as api:
        p = order(api)
        assert check(api, p).is_success and check(api, p).is_success
    with client(tmp_path, answers, calls, bakong_daily_limit=2) as api:
        assert check(api, p).status_code == 429
        assert len(calls) == 2
        assert api.get(ROOT+"/bakong/usage").json() == dict(limit=2, used=2, remaining=0)
        assert api.get(f"{ROOT}/payments/{p['payment_id']}/status").json()["status"] == "PENDING"
        monkeypatch.setattr("app.repositories.payment_repository.today", lambda: "2999-01-01")
        assert check(api, p).is_success


def test_limit_is_atomic(tmp_path):
    store = Store(settings(database_url=database_url(tmp_path/'atomic.db'), bakong_daily_limit=10))

    def attempt(_):
        try:
            store.reserve_request()
            return True
        except Problem as error:
            assert error.status == 429
            return False
    try:
        with ThreadPoolExecutor(8) as pool:
            assert sum(pool.map(attempt, range(30))) == 10
        assert store.requests_used() == 10
    finally:
        store.engine.dispose()
