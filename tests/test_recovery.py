# tests/test_recovery.py

import os
import pytest

from wal.logger import WALLogger
from wal.buffer import Buffer
from wal.datastore import DataStore
from wal.recovery import RecoveryManager

@pytest.fixture
def tmp_paths(tmp_path):
    # returns temporary paths for log and data files
    return str(tmp_path / "wal.log"), str(tmp_path / "data.json")

def test_recovery_replays_set_operations(tmp_paths):
    log_path, data_path = tmp_paths

    # write some operations to the WAL
    logger = WALLogger(log_path)
    logger.append('SET', 'name', 'dhruv')
    logger.append('SET', 'city', 'dehradun')
    logger.close()

    # run recovery on a fresh buffer and empty datastore
    buffer = Buffer()
    datastore = DataStore(data_path)
    recovery = RecoveryManager(log_path, data_path)
    replayed = recovery.recover(buffer, datastore)

    # both SET operations must be replayed
    assert replayed == 2
    assert buffer.get('name') == 'dhruv'
    assert buffer.get('city') == 'dehradun'

def test_recovery_replays_delete_operations(tmp_paths):
    log_path, data_path = tmp_paths

    logger = WALLogger(log_path)
    logger.append('SET', 'key1', 'value1')
    logger.append('DELETE', 'key1', None)
    logger.close()

    buffer = Buffer()
    datastore = DataStore(data_path)
    recovery = RecoveryManager(log_path, data_path)
    recovery.recover(buffer, datastore)

    # key1 was set then deleted — must not exist after recovery
    assert buffer.get('key1') is None

def test_recovery_skips_operations_before_checkpoint(tmp_paths):
    log_path, data_path = tmp_paths

    # write operations, then a checkpoint, then more operations
    logger = WALLogger(log_path)
    logger.append('SET', 'before', 'checkpoint')  # LSN 0 — before checkpoint
    logger.append('CHECKPOINT', '__checkpoint__', None)  # LSN 1 — checkpoint marker
    logger.append('SET', 'after', 'checkpoint')   # LSN 2 — after checkpoint
    logger.close()

    buffer = Buffer()
    datastore = DataStore(data_path)

    # simulate: 'before' key is already in datastore (checkpointed to disk)
    datastore.flush({'before': 'checkpoint'})

    recovery = RecoveryManager(log_path, data_path)
    replayed = recovery.recover(buffer, datastore)

    # only 1 operation replayed (the SET after checkpoint)
    assert replayed == 1
    assert buffer.get('before') == 'checkpoint'  # from datastore
    assert buffer.get('after') == 'checkpoint'   # from WAL replay

def test_recovery_no_log_file(tmp_paths):
    log_path, data_path = tmp_paths

    # no log file at all — recovery must handle gracefully
    buffer = Buffer()
    datastore = DataStore(data_path)
    recovery = RecoveryManager(log_path, data_path)
    replayed = recovery.recover(buffer, datastore)

    assert replayed == 0

def test_recovery_empty_log(tmp_paths):
    log_path, data_path = tmp_paths

    # empty log file — recovery must return 0
    logger = WALLogger(log_path)
    logger.close()

    buffer = Buffer()
    datastore = DataStore(data_path)
    recovery = RecoveryManager(log_path, data_path)
    replayed = recovery.recover(buffer, datastore)

    assert replayed == 0

def test_is_recovery_needed_true(tmp_paths):
    log_path, data_path = tmp_paths

    # write operations without checkpoint — recovery is needed
    logger = WALLogger(log_path)
    logger.append('SET', 'k', 'v')
    logger.close()

    recovery = RecoveryManager(log_path, data_path)
    assert recovery.is_recovery_needed() is True

def test_is_recovery_needed_false_no_log(tmp_paths):
    log_path, data_path = tmp_paths

    # no log file — no recovery needed
    recovery = RecoveryManager(log_path, data_path)
    assert recovery.is_recovery_needed() is False