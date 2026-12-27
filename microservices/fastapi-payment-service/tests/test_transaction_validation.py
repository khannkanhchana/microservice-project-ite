import pytest
from .helpers import ROOT, TX, reply, order, check


@pytest.mark.parametrize("change", [dict(amount="2.50001"), dict(currency="KHR"),
                                    dict(toAccountId="wrong@bank"), dict(hash="bad")])
def test_untrusted_transaction(api, change):
    p = order(api)
    api.answers.append(reply(TX | change))
    assert check(api,p).status_code == (502 if "hash" in change else 409)
    assert api.get(ROOT+"/payments/"+p["payment_id"]+"/status").json()["status"] == "PENDING"


@pytest.mark.parametrize("short", [True,False])
def test_hash_binding(api, short):
    p = order(api)
    api.answers.extend([reply(TX), reply(TX)])
    path = "short-hash" if short else "hash"
    digest = "a"*(8 if short else 64)
    res = api.post(ROOT+"/payments/verify-"+path,json=dict(payment_id=p["payment_id"], hash=digest))
    assert res.json()["status"] == "PAID"
    assert api.calls[0] == ("/v1/check_transaction_by_md5", {"md5":p["md5"]}, "Bearer old")
    assert api.calls[1][1] == (dict(hash=digest,amount=2.5,currency="USD") if short else dict(hash=digest))


def test_other_hash_rejected(api):
    p = order(api)
    api.answers.extend([reply(TX), reply(TX | {"hash":"a"*8+"b"*56})])
    response = api.post(ROOT+"/payments/verify-short-hash",
                        json=dict(payment_id=p["payment_id"], hash="a"*8))
    assert response.status_code == 409
