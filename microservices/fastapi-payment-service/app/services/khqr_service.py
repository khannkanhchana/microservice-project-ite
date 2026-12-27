import base64
import binascii
import hashlib
import io
import time
from decimal import Decimal
from uuid import uuid4

import qrcode
from app.core.exceptions import Problem
from app.schemas.payment import Payment


# Prices belong to the backend. Replace with the university's catalog.
PRICES = {"book": {"USD": Decimal("2.50"), "KHR": Decimal("10000")},
          # Smallest practical amounts, for scanning with a real bank app.
          "test": {"USD": Decimal("0.01"), "KHR": Decimal("100")},
          "pen": {"USD": Decimal("0.50"), "KHR": Decimal("2000")}}


def now():
    return time.time_ns() // 1_000_000


def tlv(tag, value):
    length = len(value.encode("ascii"))
    if not 1 <= length <= 99:
        raise Problem(422, f"Invalid length for tag {tag}")
    return f"{tag}{length:02}{value}"


def checksum(prefix):
    return f"{binascii.crc_hqx(prefix.encode('ascii'), 0xffff):04X}"


def parse(value):
    fields = {}
    while value:
        tag, size = value[:2], value[2:4]
        if len(size) != 2 or not (tag + size).isdigit() or tag in fields or not 0 < int(size) <= len(value)-4:
            raise Problem(500, "Invalid generated TLV")
        fields[tag] = value[4:4+int(size)]
        value = value[4+int(size):]
    return fields


def generate(settings, order, amount=None):
    uid = uuid4()
    start = now()
    dynamic = order.mode == "dynamic"
    end = start + 1000 * (order.ttl_seconds or 300) if dynamic else None
    if order.product:
        amount = PRICES[order.product][order.currency]
    if dynamic and not amount:
        raise Problem(500, "Dynamic QR requires an amount")
    bill = order.bill or (uid.hex[:24] if dynamic else None)
    merchant = {"00": settings.bakong_account_id}
    tag = "29"
    if settings.merchant_id:
        tag = "30"
        merchant.update({"01": settings.merchant_id, "02": settings.acquiring_bank})
    fields = {"00": "01", "01": "12" if dynamic else "11",
              tag: "".join(tlv(k, v) for k, v in merchant.items()),
              "52": "5999", "53": "840" if order.currency == "USD" else "116"}
    if dynamic:
        fields["54"] = format(amount, "f")
    fields.update({"58": "KH", "59": settings.merchant_name, "60": settings.merchant_city})
    extra = {"01": bill, "02": order.phone, "03": order.store, "07": order.terminal}
    extra = {k: v for k, v in extra.items() if v}
    if extra:
        fields["62"] = "".join(tlv(k, v) for k, v in extra.items())
    times = {"00": str(start)}
    if dynamic:
        times["01"] = str(end)
    fields["99"] = "".join(tlv(k, v) for k, v in times.items())
    prefix = "".join(tlv(k, v) for k, v in fields.items()) + "6304"
    qr = prefix + checksum(prefix)
    decoded = parse(qr)
    if (decoded.pop("63") != checksum(qr[:-4]) or decoded != fields
            or parse(decoded[tag]) != merchant or parse(decoded.get("62", "")) != extra
            or parse(decoded["99"]) != times):
        raise Problem(500, "QR validation failed")
    return Payment(payment_id=uid, order=order, amount=amount, receiver=merchant["00"],
                   bill=bill, created_ms=start, expires_ms=end, qr=qr,
                   md5=hashlib.md5(qr.encode(), usedforsecurity=False).hexdigest())


def png(qr):
    stream = io.BytesIO()
    qrcode.make(qr).save(stream, format="PNG")
    return stream.getvalue()


def encoded(qr):
    return base64.b64encode(png(qr)).decode("ascii")
