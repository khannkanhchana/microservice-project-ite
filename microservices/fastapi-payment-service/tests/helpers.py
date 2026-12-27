import os

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
import httpx
from app.core.config import Settings


ROOT = "/api/v1"
TX = dict(hash="a"*64, fromAccountId="student@bank", toAccountId="shop@bank",
          currency="USD", amount=2.5)
KEY = "x"*32
ADMIN = "y"*32


def settings(**kwargs):
    kwargs.setdefault("check_delay_seconds", 0)
    return Settings(_env_file=None, bakong_email="test@example.com", bakong_token="old",
                    bakong_account_id="shop@bank", api_key=KEY, admin_key=ADMIN,
                    merchant_name="Campus", merchant_city="Phnom Penh", **kwargs)


def reply(data=None, code=None):
    return httpx.Response(200, json=dict(responseCode=int(bool(code)), responseMessage="result",
                                         errorCode=code, data=data))


def order(api, **kwargs):
    res = api.post(ROOT+"/khqr/generate?include_base64=true",
                   json={"currency":"USD", "product":"book", **kwargs})
    assert res.status_code == 200, res.text
    return res.json()


def check(api, p):
    return api.post(ROOT+"/payments/verify-md5", json={"payment_id":p["payment_id"], "md5":p["md5"]})


def database_url(path) -> str:
    """SQLite by default. TEST_DATABASE_URL runs the same tests on PostgreSQL and erases that database."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        return f"sqlite:///{path.as_posix()}"
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        raise RuntimeError("TEST_DATABASE_URL must name a database ending in _test, because the tests erase it")
    if path.exists():  # Same test, restarted app: keep its data.
        return url
    path.touch()
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP SCHEMA public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
    engine.dispose()
    return url
