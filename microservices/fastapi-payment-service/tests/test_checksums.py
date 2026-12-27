import binascii
import hashlib
import os

from app.services.checksums import crc16, md5


def test_published_vectors():
    assert crc16(b"123456789") == 0x29B1
    assert md5(b"") == "d41d8cd98f00b204e9800998ecf8427e"  # RFC 1321
    assert md5(b"abc") == "900150983cd24fb0d6963f7d28e17f72"
    assert md5(b"message digest") == "f96b697d7cb7938d525a2f31aaf161d0"


def test_match_python_for_every_padding_length():
    for size in range(300):
        data = os.urandom(size)
        assert md5(data) == hashlib.md5(data, usedforsecurity=False).hexdigest(), data.hex()
        assert crc16(data) == binascii.crc_hqx(data, 0xFFFF), data.hex()
