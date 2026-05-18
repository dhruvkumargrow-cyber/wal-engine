# wal/recovery.py

import os         # for file existence checks
import json       # for reading log entries

from wal.logger import WALLogger      # to read all log entries
from wal.buffer import Buffer         # to restore in-memory state
from wal.datastore import DataStore   # to read last persisted state


class RecoveryManager:
    def __init__(self, log_path: str, data_path: str):
        # path to the WAL log file
        self.log_path = log_path

        # path to the persistent data file
        self.data_path = data_path

    def recover(self, buffer: Buffer, datastore: DataStore) -> int:
        # main recovery function — call this on engine startup
        # returns the number of operations replayed from the log
        # so we can report "recovered N operations" in the demo

        print("[RECOVERY] Starting recovery process...")

        # step 1: load the last checkpointed state from disk into the buffer
        # this is our baseline — the last known good state before any crash
        disk_state = datastore.get_all()
        buffer.load(disk_state)
        print(f"[RECOVERY] Loaded {len(disk_state)} keys from data store")

        # step 2: if no log file exists, nothing to replay — we're done
        if not os.path.exists(self.log_path):
            print("[RECOVERY] No WAL log found — clean start")
            return 0

        # step 3: read all valid entries from the WAL log
        # read_all_entries() already handles corruption — stops at first bad entry
        logger = WALLogger(self.log_path)
        all_entries = logger.read_all_entries()
        logger.close()

        if not all_entries:
            print("[RECOVERY] WAL log is empty — nothing to replay")
            return 0

        # step 4: find the last CHECKPOINT entry in the log
        # everything BEFORE the last checkpoint is already in the data file
        # we only need to replay operations AFTER the last checkpoint
        last_checkpoint_lsn = -1  # -1 means no checkpoint found

        for entry in all_entries:
            if entry['operation'] == 'CHECKPOINT':
                # keep updating — we want the LAST checkpoint, not the first
                last_checkpoint_lsn = entry['lsn']

        print(f"[RECOVERY] Last checkpoint at LSN: {last_checkpoint_lsn}")

        # step 5: replay all operations after the last checkpoint
        replayed = 0

        for entry in all_entries:
            # skip everything up to and including the last checkpoint
            # those operations are already reflected in the data file
            if entry['lsn'] <= last_checkpoint_lsn:
                continue

            # skip CHECKPOINT entries themselves — they're markers, not data ops
            if entry['operation'] == 'CHECKPOINT':
                continue

            # replay SET operations — restore the key-value pair into buffer
            if entry['operation'] == 'SET':
                buffer.set(entry['key'], entry['value'])
                replayed += 1
                print(f"[RECOVERY] Replayed SET {entry['key']} = {entry['value']} (LSN {entry['lsn']})")

            # replay DELETE operations — remove the key from buffer
            elif entry['operation'] == 'DELETE':
                buffer.delete(entry['key'])
                replayed += 1
                print(f"[RECOVERY] Replayed DELETE {entry['key']} (LSN {entry['lsn']})")

        print(f"[RECOVERY] Recovery complete — {replayed} operations replayed")
        return replayed

    def is_recovery_needed(self) -> bool:
        # quick check — is there a WAL log with entries beyond the last checkpoint?
        # used to decide whether to print "recovery needed" on startup

        if not os.path.exists(self.log_path):
            return False

        logger = WALLogger(self.log_path)
        entries = logger.read_all_entries()
        logger.close()

        if not entries:
            return False

        # find last checkpoint LSN
        last_checkpoint_lsn = -1
        for entry in entries:
            if entry['operation'] == 'CHECKPOINT':
                last_checkpoint_lsn = entry['lsn']

        # check if any operations exist after the last checkpoint
        for entry in entries:
            if entry['lsn'] > last_checkpoint_lsn and entry['operation'] != 'CHECKPOINT':
                return True

        return False