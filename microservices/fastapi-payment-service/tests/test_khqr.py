import base64
from app.schemas.khqr import Order
from app.services.khqr_service import checksum, generate, parse
from .helpers import ROOT, settings, reply, order, check


def test_qr(api):
    p = order(api, phone="012345678", terminal="T1", store="Shop")
    fields = parse(p["qr"])
    assert fields["54"] == "2.50" and fields["53"] == "840"
    assert parse(fields["99"])["01"] == str(p["expires_ms"])
    assert parse(fields["62"])["02"] == "012345678"
    assert checksum("123456789") == "29B1"
    assert p["qr"][-4:] == checksum(p["qr"][:-4])
    response = api.post(ROOT+"/khqr/generate-image", json={"payment_id":p["payment_id"]})
    assert response.content == base64.b64decode(p["image_base64"])
    assert response.content.startswith(b"\x89PNG")
    assert order(api, phone="012345678", terminal="T1", store="Shop") == p


def test_static_and_corporate():
    cfg = settings(merchant_id="123", acquiring_bank="ABC")
    payment = generate(cfg, Order(mode="static", currency="KHR"))
    fields = parse(payment.qr)
    assert fields["01"] == "11" and "54" not in fields
    assert parse(fields["99"]) == {"00": str(payment.created_ms)}
    assert parse(fields["30"]) == {"00":"shop@bank","01":"123","02":"ABC"}
    assert fields["53"] == "116"
    assert parse(generate(cfg, Order(product="book", currency="KHR")).qr)["54"] == "10000"


def test_link_and_cancel(api):
    p = order(api)
    api.answers.append(reply({"shortLink":"https://example.org/pay"}))
    assert api.post(ROOT+"/khqr/deeplink",json={"payment_id":p["payment_id"]}).is_success
    assert api.calls[-1] == ("/v1/generate_deeplink_by_qr",{"qr":p["qr"]},None)
    assert api.post(ROOT+"/payments/"+p["payment_id"]+"/cancel").is_success
    assert check(api,p).json()["status"] == "CANCELLED"


def test_nbc_sdk_crc_example():
    prefix = ("00020101021229190015john_smith@devb5204599953038405405100.05802KH"
              "5910John Smith6010Phnom Penh6304")
    assert checksum(prefix) == "BF30"
