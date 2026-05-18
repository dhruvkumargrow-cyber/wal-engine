# tests/test_checksum.py

import pytest
from wal.checksum import compute_checksum, verify_checksum

def test_checksum_returns_positive_integer():
    # checksum must always be a positive integer (unsigned 32-bit)
    result = compute_checksum(b"hello world")
    assert isinstance(result, int)
    assert result >= 0

def test_checksum_consistent():
    # same input must always produce same checksum
    data = b"wal engine test data"
    assert compute_checksum(data) == compute_checksum(data)

def test_checksum_different_inputs():
    # different inputs must produce different checksums
    assert compute_checksum(b"key1") != compute_checksum(b"key2")

def test_verify_checksum_valid():
    # valid data + correct checksum → True
    data = b"dhruv kumar wal engine"
    checksum = compute_checksum(data)
    assert verify_checksum(data, checksum) is True

def test_verify_checksum_corrupted_data():
    # corrupted data + original checksum → False
    data = b"original data"
    checksum = compute_checksum(data)
    corrupted = b"corrupted data"
    assert verify_checksum(corrupted, checksum) is False

def test_verify_checksum_wrong_checksum():
    # correct data + wrong checksum → False
    data = b"some data"
    assert verify_checksum(data, 99999999) is False

def test_checksum_empty_bytes():
    # empty bytes input must not crash — must return valid integer
    result = compute_checksum(b"")
    assert isinstance(result, int)
    assert result >= 0

def test_checksum_large_data():
    # large payload must produce consistent checksum
    data = b"x" * 100000
    assert compute_checksum(data) == compute_checksum(data)