# wal/checkpoint.py

import os         # for file operations and log truncation
import threading  # for background checkpoint timer

from wal.logger import WALLogger      # to write CHECKPOINT marker and truncate log
from wal.buffer import Buffer         # to get dirty keys and full snapshot
from wal.datastore import DataStore   # to flush buffer state to disk


class CheckpointManager:
    def __init__(self, logger: WALLogger, buffer: Buffer, datastore: DataStore):
        # store references to all three core components
        self.logger = logger
        self.buffer = buffer
        self.datastore = datastore

        # track how many checkpoints have been taken
        self.checkpoint_count = 0

        # background timer for automatic checkpointing
        # None means auto-checkpoint is not running
        self._timer = None

        # lock to prevent two checkpoints running simultaneously
        self._lock = threading.Lock()

    def checkpoint(self) -> int:
        # main checkpoint function — call this to trigger a checkpoint
        # returns the LSN of the CHECKPOINT marker written to the log
        # returns -1 if another checkpoint is already in progress

        # try to acquire lock — if we can't, a checkpoint is already running
        if not self._lock.acquire(blocking=False):
            print("[CHECKPOINT] Checkpoint already in progress, skipping")
            return -1

        try:
            print("[CHECKPOINT] Starting checkpoint...")

            # step 1: get full snapshot of current buffer state
            # this is everything currently in memory
            current_state = self.buffer.get_all()

            # step 2: get dirty keys — these are what changed since last checkpoint
            dirty_keys = self.buffer.get_dirty_keys()
            print(f"[CHECKPOINT] Flushing {len(dirty_keys)} dirty keys to disk")

            # step 3: flush the entire buffer state to the data file on disk
            # after this call, the data file reflects current memory state
            self.datastore.flush(current_state)

            # step 4: mark all dirty keys as clean in the buffer
            # they're now safely on disk so we don't need to track them anymore
            self.buffer.mark_clean(dirty_keys)

            # step 5: write a CHECKPOINT marker entry into the WAL log
            # this marks the point up to which everything is safely persisted
            # recovery will use this marker to know where to start replaying
            lsn = self.logger.append('CHECKPOINT', '__checkpoint__', None)
            print(f"[CHECKPOINT] CHECKPOINT marker written at LSN {lsn}")

            # step 6: truncate the log — remove all entries before this checkpoint
            # those entries are now redundant — the data file has their effect
            self._truncate_log_before(lsn)

            self.checkpoint_count += 1
            print(f"[CHECKPOINT] Checkpoint #{self.checkpoint_count} complete")

            return lsn

        finally:
            # always release the lock even if something crashed mid-checkpoint
            self._lock.release()

    def _truncate_log_before(self, checkpoint_lsn: int):
        # remove all log entries with LSN strictly less than checkpoint_lsn
        # the checkpoint entry itself and everything after must be kept

        print(f"[CHECKPOINT] Truncating log entries before LSN {checkpoint_lsn}")

        # read all current entries from the log
        all_entries = self.logger.read_all_entries()

        # keep only entries at or after the checkpoint LSN
        # these are the ones recovery might still need
        entries_to_keep = [e for e in all_entries if e['lsn'] >= checkpoint_lsn]

        # close current log file handle before truncating
        self.logger.log_file.close()

        # delete the existing log file entirely
        if os.path.exists(self.logger.log_path):
            os.remove(self.logger.log_path)

        # reopen the log file fresh (empty)
        self.logger.log_file = open(self.logger.log_path, 'ab')

        # re-append only the entries we want to keep
        # we write them back directly to preserve their original LSNs
        import struct
        import json
        from wal.checksum import compute_checksum

        HEADER_FORMAT = '>IdI'
        CHECKSUM_FORMAT = '>I'

        for entry in entries_to_keep:
            # rebuild the payload bytes
            payload = json.dumps({
                'operation': entry['operation'],
                'key': entry['key'],
                'value': entry['value']
            }).encode('utf-8')

            # rebuild the header with the original LSN and timestamp
            header = struct.pack(HEADER_FORMAT, entry['lsn'], entry['timestamp'], len(payload))

            # recompute checksum
            checksum = compute_checksum(header + payload)
            checksum_bytes = struct.pack(CHECKSUM_FORMAT, checksum)

            # write back to the fresh log file
            self.logger.log_file.write(header + payload + checksum_bytes)

        # flush and sync the rewritten log to disk
        self.logger.log_file.flush()
        import os as _os
        _os.fsync(self.logger.log_file.fileno())

        kept = len(entries_to_keep)
        discarded = len(all_entries) - kept
        print(f"[CHECKPOINT] Log truncated — kept {kept} entries, discarded {discarded}")

    def start_auto_checkpoint(self, interval_seconds: int = 30):
        # start a background timer that triggers checkpoint automatically
        # every interval_seconds — so you don't have to call it manually
        print(f"[CHECKPOINT] Auto-checkpoint enabled every {interval_seconds}s")
        self._schedule_next(interval_seconds)

    def _schedule_next(self, interval_seconds: int):
        # internal — schedules the next checkpoint timer
        self._timer = threading.Timer(interval_seconds, self._auto_checkpoint, args=[interval_seconds])
        self._timer.daemon = True  # daemon thread dies when main program exits
        self._timer.start()

    def _auto_checkpoint(self, interval_seconds: int):
        # called by the timer — runs checkpoint then schedules the next one
        self.checkpoint()
        self._schedule_next(interval_seconds)  # reschedule for next interval

    def stop_auto_checkpoint(self):
        # stop the background timer cleanly
        if self._timer:
            self._timer.cancel()
            self._timer = None
            print("[CHECKPOINT] Auto-checkpoint stopped")