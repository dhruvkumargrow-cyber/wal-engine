# tests/test_wal.py

import os
import pytest
import tempfile

from wal.logger import WALLogger
from wal.buffer import Buffer

@pytest.fixture
def tmp_log(tmp_path):
    # creates a temporary log file path for each test
    # tmp_path is a pytest built-in that gives a fresh temp directory
    return str(tmp_path / "test_wal.log")

def test_append_returns_lsn(tmp_log):
    # first write must return LSN 0
    logger = WALLogger(tmp_log)
    lsn = logger.append('SET', 'key1', 'value1')
    assert lsn == 0
    logger.close()

def test_lsn_increments(tmp_log):
    # each write must increment LSN by 1
    logger = WALLogger(tmp_log)
    lsn0 = logger.append('SET', 'a', '1')
    lsn1 = logger.append('SET', 'b', '2')
    lsn2 = logger.append('SET', 'c', '3')
    assert lsn0 == 0
    assert lsn1 == 1
    assert lsn2 == 2
    logger.close()

def test_read_all_entries(tmp_log):
    # written entries must be readable back correctly
    logger = WALLogger(tmp_log)
    logger.append('SET', 'name', 'dhruv')
    logger.append('SET', 'city', 'dehradun')
    logger.append('DELETE', 'name', None)
    entries = logger.read_all_entries()
    assert len(entries) == 3
    assert entries[0]['operation'] == 'SET'
    assert entries[0]['key'] == 'name'
    assert entries[0]['value'] == 'dhruv'
    assert entries[2]['operation'] == 'DELETE'
    logger.close()

def test_lsn_persists_across_restart(tmp_log):
    # after closing and reopening, LSN must continue from where it left off
    logger = WALLogger(tmp_log)
    logger.append('SET', 'x', '1')
    logger.append('SET', 'y', '2')
    logger.close()

    # reopen — simulates restart
    logger2 = WALLogger(tmp_log)
    lsn = logger2.append('SET', 'z', '3')
    assert lsn == 2  # must be 2, not 0
    logger2.close()

def test_empty_log_returns_empty_list(tmp_log):
    # reading from a fresh log must return empty list
    logger = WALLogger(tmp_log)
    entries = logger.read_all_entries()
    assert entries == []
    logger.close()

def test_buffer_set_and_get():
    # buffer must store and retrieve values correctly
    buf = Buffer()
    buf.set('user', 'dhruv')
    assert buf.get('user') == 'dhruv'

def test_buffer_delete():
    # delete must remove key from buffer
    buf = Buffer()
    buf.set('key', 'value')
    result = buf.delete('key')
    assert result is True
    assert buf.get('key') is None

def test_buffer_delete_nonexistent():
    # deleting a key that doesn't exist must return False
    buf = Buffer()
    result = buf.delete('nonexistent')
    assert result is False

def test_buffer_dirty_tracking():
    # set must mark key as dirty
    buf = Buffer()
    buf.set('k', 'v')
    assert 'k' in buf.get_dirty_keys()

def test_buffer_mark_clean():
    # mark_clean must remove keys from dirty set
    buf = Buffer()
    buf.set('k1', 'v1')
    buf.set('k2', 'v2')
    buf.mark_clean({'k1'})
    dirty = buf.get_dirty_keys()
    assert 'k1' not in dirty
    assert 'k2' in dirty

def test_buffer_load_does_not_mark_dirty():
    # load() is used during recovery — must not mark anything dirty
    buf = Buffer()
    buf.load({'key1': 'val1', 'key2': 'val2'})
    assert len(buf.get_dirty_keys()) == 0
    assert buf.get('key1') == 'val1'