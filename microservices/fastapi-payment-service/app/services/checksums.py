"""CRC-16 and MD5 written by hand for KHQR. Neither protects a secret; do not use them for security."""
import math

MASK = 0xFFFFFFFF
# RFC 1321: left-rotation amounts and the constants floor(2^32 * |sin(i + 1)|)
ROTATIONS = [7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4 + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4
CONSTANTS = [int(abs(math.sin(i + 1)) * 2**32) & MASK for i in range(64)]


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE, required by EMV QR: polynomial 0x1021, initial value 0xFFFF."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def md5(data: bytes) -> str:
    """MD5 as in RFC 1321. Bakong identifies a payment by the MD5 of its QR text."""
    bits = len(data) * 8 % 2**64
    # Pad with 0x80 and zeros to 56 bytes modulo 64, then append the length in bits.
    data += b"\x80" + b"\x00" * ((55 - len(data)) % 64) + bits.to_bytes(8, "little")
    state = [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476]
    for start in range(0, len(data), 64):
        words = [int.from_bytes(data[i:i + 4], "little") for i in range(start, start + 64, 4)]
        a, b, c, d = state
        for i in range(64):
            if i < 16:
                mix, word = (b & c) | (~b & d), i
            elif i < 32:
                mix, word = (d & b) | (~d & c), (5 * i + 1) % 16
            elif i < 48:
                mix, word = b ^ c ^ d, (3 * i + 5) % 16
            else:
                mix, word = c ^ (b | (~d & MASK)), 7 * i % 16
            total = (a + mix + CONSTANTS[i] + words[word]) & MASK
            turn = ROTATIONS[i]
            rotated = ((total << turn) | (total >> (32 - turn))) & MASK
            a, b, c, d = d, (b + rotated) & MASK, b, c
        state = [(old + new) & MASK for old, new in zip(state, (a, b, c, d))]
    return b"".join(part.to_bytes(4, "little") for part in state).hex()
