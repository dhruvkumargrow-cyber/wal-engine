# WAL Engine

A Write-Ahead Log (WAL) engine built from scratch in Python — implementing the core durability mechanism used inside PostgreSQL, MySQL, and Amazon DynamoDB.

## What is a Write-Ahead Log?

The fundamental rule of WAL:
> **Write to the log BEFORE writing to data. Always.**

If the system crashes mid-write, on restart it replays the log and recovers perfectly. No data loss. This is how every production database guarantees durability.

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   WAL ENGINE                        │
│                                                     │
│  ┌──────────┐    ┌──────────┐    ┌──────────────┐  │
│  │  Client  │───▶│WAL Logger│───▶│   Log File   │  │
│  │   API    │    │          │    │  (on disk)   │  │
│  └──────────┘    └──────────┘    └──────────────┘  │
│                       │                             │
│                       ▼                             │
│                 ┌──────────┐    ┌──────────────┐   │
│                 │  Buffer  │───▶│  Data Store  │   │
│                 │ (memory) │    │  (on disk)   │   │
│                 └──────────┘    └──────────────┘   │
│                                                     │
│  ┌─────────────────────────────────────────────┐   │
│  │         Recovery Manager                    │   │
│  │   (reads log → replays → restores data)     │   │
│  └─────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────┘
```

## Core Components

| Component | File | What it does |
|---|---|---|
| WAL Logger | `wal/logger.py` | Appends every operation to disk before memory update. LSN-ordered, fsync on every write |
| Buffer | `wal/buffer.py` | In-memory key-value store. Tracks dirty keys for checkpoint |
| Data Store | `wal/datastore.py` | Persistent JSON store on disk. Atomic writes via temp file + rename |
| Recovery Manager | `wal/recovery.py` | On startup, replays all WAL entries after last checkpoint |
| Checkpoint Manager | `wal/checkpoint.py` | Flushes buffer to disk, writes CHECKPOINT marker, truncates old log |
| Checksum | `wal/checksum.py` | CRC32 integrity check on every log entry — detects corruption |

## Key Features

- **LSN ordering** — every entry gets a monotonically increasing Log Sequence Number
- **CRC32 checksums** — corruption detected on every read
- **fsync on every write** — data hits physical disk, not just OS buffer
- **Atomic data file writes** — temp file + rename prevents half-written files on crash
- **Checkpoint + log compaction** — old entries discarded, recovery stays fast
- **Auto-checkpoint** — background timer triggers checkpoint every 60 seconds
- **Thread-safe** — RLock on all shared state
- **26 automated tests** — checksum, WAL, buffer, and recovery coverage

## Crash Recovery — Live Proof

```
[RECOVERY] Starting recovery process...
[RECOVERY] Loaded 1 keys from data store
[RECOVERY] Last checkpoint at LSN: 2
[RECOVERY] Replayed SET user1 = Dhruv (LSN 3)
[RECOVERY] Replayed SET user2 = Harsh (LSN 4)
[RECOVERY] Replayed SET order1 = MacBook (LSN 5)
[RECOVERY] Replayed SET city = Dehradun (LSN 6)
[RECOVERY] Replayed SET price = 199999 (LSN 7)
[RECOVERY] Recovery complete — 5 operations replayed
[ENGINE] Started — 5 operations recovered from WAL
```

5 keys written. Engine killed (no checkpoint). Restarted cold. All 5 recovered. Zero data loss.

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Engine status, buffer size, checkpoint count |
| POST | `/set` | Write key-value — WAL written before memory update |
| GET | `/get/<key>` | Read from in-memory buffer |
| DELETE | `/delete/<key>` | Delete key — WAL written before memory update |
| POST | `/checkpoint` | Manual checkpoint + log compaction |
| GET | `/log` | View all raw WAL entries on disk |
| GET | `/keys` | List all keys currently in buffer |

## Running Locally

```bash
# Install dependencies
pip install flask pytest requests locust

# Run the engine
python -m api.app

# Run all tests
python -m pytest tests/ -v

# Write a key
curl -X POST http://localhost:5000/set \
  -H "Content-Type: application/json" \
  -d '{"key":"name","value":"Dhruv"}'

# Read it back
curl http://localhost:5000/get/name

# View WAL log
curl http://localhost:5000/log

# Trigger checkpoint
curl -X POST http://localhost:5000/checkpoint
```

## Test Results

```
tests/test_checksum.py::test_checksum_returns_positive_integer  PASSED
tests/test_checksum.py::test_checksum_consistent                PASSED
tests/test_checksum.py::test_checksum_different_inputs          PASSED
tests/test_checksum.py::test_verify_checksum_valid              PASSED
tests/test_checksum.py::test_verify_checksum_corrupted_data     PASSED
tests/test_checksum.py::test_verify_checksum_wrong_checksum     PASSED
tests/test_checksum.py::test_checksum_empty_bytes               PASSED
tests/test_checksum.py::test_checksum_large_data                PASSED
tests/test_recovery.py::test_recovery_replays_set_operations    PASSED
tests/test_recovery.py::test_recovery_replays_delete_operations PASSED
tests/test_recovery.py::test_recovery_skips_operations_before_checkpoint PASSED
tests/test_recovery.py::test_recovery_no_log_file              PASSED
tests/test_recovery.py::test_recovery_empty_log                PASSED
tests/test_recovery.py::test_is_recovery_needed_true           PASSED
tests/test_recovery.py::test_is_recovery_needed_false_no_log   PASSED
tests/test_wal.py::test_append_returns_lsn                     PASSED
tests/test_wal.py::test_lsn_increments                         PASSED
tests/test_wal.py::test_read_all_entries                        PASSED
tests/test_wal.py::test_lsn_persists_across_restart            PASSED
tests/test_wal.py::test_empty_log_returns_empty_list           PASSED
tests/test_wal.py::test_buffer_set_and_get                     PASSED
tests/test_wal.py::test_buffer_delete                          PASSED
tests/test_wal.py::test_buffer_delete_nonexistent              PASSED
tests/test_wal.py::test_buffer_dirty_tracking                  PASSED
tests/test_wal.py::test_buffer_mark_clean                      PASSED
tests/test_wal.py::test_buffer_load_does_not_mark_dirty        PASSED

26 passed in 0.33s
```

## Tech Stack

Python · Flask · pytest · CRC32 · fsync · GitHub Actions CI/CD

## Why This Project

WAL is the core durability mechanism inside PostgreSQL, MySQL, LevelDB, and Amazon DynamoDB. Most developers use these databases without understanding how crash recovery actually works. This project implements that mechanism from scratch — binary log format, LSN ordering, checksum verification, log compaction, and automatic crash recovery — without using any database library.