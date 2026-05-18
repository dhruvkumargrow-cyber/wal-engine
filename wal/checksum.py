# wal/checksum.py

import zlib  # built-in Python library, provides CRC32

def compute_checksum(data: bytes) -> int:
    # zlib.crc32 computes a 32-bit checksum of raw bytes
    # & 0xFFFFFFFF forces it to always be a positive integer (unsigned)
    # without this, Python can return negative values on some platforms
    return zlib.crc32(data) & 0xFFFFFFFF

def verify_checksum(data: bytes, expected: int) -> bool:
    # recompute checksum on the data we just read from disk
    # compare against what was stored when we originally wrote it
    # if they match → data is intact
    # if they don't → corruption detected, entry must be discarded
    actual = compute_checksum(data)
    return actual == expected