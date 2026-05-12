"""
LSB Steganography - hide text inside the least significant bits of an image.

Payload format (bits laid out across pixel LSBs in row-major R,G,B order):

    MAGIC (32 bits)   = 0x53 0x54 0x47 0x31  ("STG1")  - lets decode confirm
                                                          there IS a message
    VERSION (8 bits)  = 0x01
    FLAGS   (8 bits)  = bit0 = zlib-compressed payload
    LENGTH  (32 bits) = payload byte count (big-endian)
    PAYLOAD (LENGTH * 8 bits) = UTF-8 text, optionally zlib-compressed

Notes:
  - 3 LSBs per pixel (R, G, B). RGB images only.
  - We compress with zlib by default. Text/code shrinks 60-80%, so we touch
    fewer pixels, which keeps the PNG smaller.
  - numpy makes encode/decode fast even on 20MP images.
"""

from __future__ import annotations

import zlib
from typing import Optional, Tuple

import numpy as np
from PIL import Image


MAGIC = b"STG1"
VERSION = 1
FLAG_COMPRESSED = 0x01
HEADER_BYTES = 4 + 1 + 1 + 4  # magic + version + flags + length = 10 bytes
HEADER_BITS = HEADER_BYTES * 8


def capacity_bits(image: Image.Image) -> int:
    """Max bits available for the full payload (header + message)."""
    w, h = image.size
    return w * h * 3


def capacity_bytes_for_message(image: Image.Image) -> int:
    """Max raw message bytes (after compression) that fit. Header excluded."""
    return (capacity_bits(image) - HEADER_BITS) // 8


def _bytes_to_bits(data: bytes) -> np.ndarray:
    """Unpack bytes into a flat numpy array of bits (MSB first per byte)."""
    arr = np.frombuffer(data, dtype=np.uint8)
    return np.unpackbits(arr)


def _bits_to_bytes(bits: np.ndarray) -> bytes:
    """Pack a flat bit array back into bytes (MSB first)."""
    # Pad to a multiple of 8 just in case
    pad = (-len(bits)) % 8
    if pad:
        bits = np.concatenate([bits, np.zeros(pad, dtype=np.uint8)])
    return np.packbits(bits).tobytes()


def encode(image: Image.Image, message: str, compress: bool = True) -> Tuple[Image.Image, dict]:
    """
    Embed `message` into the LSBs of `image`. Returns (new_image, info_dict).

    Raises ValueError if the message is too large.
    """
    img = image.convert("RGB")
    arr = np.array(img, dtype=np.uint8)  # shape (h, w, 3)

    raw = message.encode("utf-8")
    if compress:
        body = zlib.compress(raw, level=9)
        flags = FLAG_COMPRESSED
    else:
        body = raw
        flags = 0

    header = MAGIC + bytes([VERSION, flags]) + len(body).to_bytes(4, "big")
    payload = header + body
    payload_bits = _bytes_to_bits(payload)

    capacity = capacity_bits(img)
    if len(payload_bits) > capacity:
        raise ValueError(
            f"Message too large: needs {len(payload_bits)} bits, "
            f"image holds {capacity}."
        )

    # Flatten channel data, overwrite LSBs in-place, reshape back
    flat = arr.reshape(-1).copy()
    flat[: len(payload_bits)] = (flat[: len(payload_bits)] & 0xFE) | payload_bits
    new_arr = flat.reshape(arr.shape)

    info = {
        "raw_bytes": len(raw),
        "stored_bytes": len(body),
        "compressed": bool(flags & FLAG_COMPRESSED),
        "compression_ratio": (len(body) / len(raw)) if raw else 1.0,
        "capacity_bytes": capacity_bytes_for_message(img),
        "image_size": img.size,
    }
    return Image.fromarray(new_arr, mode="RGB"), info


def decode(image: Image.Image) -> Tuple[str, dict]:
    """
    Extract the hidden message. Returns (message, info_dict).

    Raises ValueError if no valid STG1 message is found.
    """
    img = image.convert("RGB")
    arr = np.array(img, dtype=np.uint8)
    flat = arr.reshape(-1)

    # Pull header bits first
    header_bits = flat[:HEADER_BITS] & 1
    header = _bits_to_bytes(header_bits)

    if header[:4] != MAGIC:
        raise ValueError("No hidden message found (magic header mismatch).")

    version = header[4]
    if version != VERSION:
        raise ValueError(f"Unsupported stego version: {version}")

    flags = header[5]
    body_len = int.from_bytes(header[6:10], "big")
    total_bits = HEADER_BITS + body_len * 8

    if total_bits > len(flat):
        raise ValueError("Declared payload exceeds image capacity. Image was modified.")

    body_bits = flat[HEADER_BITS:total_bits] & 1
    body = _bits_to_bytes(body_bits)

    if flags & FLAG_COMPRESSED:
        try:
            raw = zlib.decompress(body)
        except zlib.error as e:
            raise ValueError(f"Payload is compressed but failed to decompress: {e}")
    else:
        raw = body

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError(f"Payload is not valid UTF-8: {e}")

    info = {
        "stored_bytes": len(body),
        "raw_bytes": len(raw),
        "compressed": bool(flags & FLAG_COMPRESSED),
        "image_size": img.size,
    }
    return text, info


def detect_format_warning(pil_format: Optional[str]) -> Optional[str]:
    """
    Return a warning string if the source format is bad for stego, else None.
    """
    if not pil_format:
        return None
    fmt = pil_format.upper()
    if fmt in ("JPEG", "JPG"):
        return (
            "Source is JPEG. The output PNG will likely be much larger than the "
            "original because JPEG compression artifacts don't compress well as "
            "PNG. For best results, use PNG, BMP, or TIFF as input."
        )
    if fmt in ("GIF",):
        return "GIF will be converted to RGB. Animation and palette will be lost."
    return None
