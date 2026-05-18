# wal/logger.py

import struct    # for packing data into raw bytes (binary format)
import time      # for timestamps on each log entry
import os        # for file operations and fsync
import json      # for serializing the operation payload
import threading # for thread safety — multiple writes can't corrupt the log

from wal.checksum import compute_checksum  # our checksum module

# binary format for the fixed-size header of each log entry
# > = big-endian byte order (consistent across platforms)
# I = unsigned int 4 bytes (LSN)
# d = double 8 bytes (timestamp)
# I = unsigned int 4 bytes (length of the operation payload)
HEADER_FORMAT = '>IdI'
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)  # will be 16 bytes

# binary format for the checksum appended at the end of each entry
# I = unsigned int 4 bytes
CHECKSUM_FORMAT = '>I'
CHECKSUM_SIZE = struct.calcsize(CHECKSUM_FORMAT)  # will be 4 bytes


class WALLogger:
    def __init__(self, log_path: str):
        # path to the log file on disk
        self.log_path = log_path

        # LSN starts at 0, increments with every write
        self.current_lsn = 0

        # lock ensures only one thread writes at a time
        # without this, two concurrent writes could interleave and corrupt the log
        self.lock = threading.Lock()

        # open the log file in append+binary mode
        # 'ab' = append binary — never overwrites existing entries
        # this is critical: WAL entries are immutable once written
        self.log_file = open(log_path, 'ab')

        # load the highest LSN already in the log (if file exists from before)
        self._recover_lsn()

    def _recover_lsn(self):
        # on startup, scan the existing log to find the last LSN used
        # so we continue from where we left off, not from 0
        entries = self.read_all_entries()
        if entries:
            # last entry has the highest LSN
            self.current_lsn = entries[-1]['lsn'] + 1

    def append(self, operation: str, key: str, value: str = None) -> int:
        # this is the main method — call this to write anything to the WAL
        # returns the LSN assigned to this entry

        with self.lock:  # acquire lock — no other thread can write until we're done
            lsn = self.current_lsn  # assign current LSN to this entry

            # build the operation payload as a JSON string then encode to bytes
            # JSON makes it human-readable when we inspect the log file
            payload = json.dumps({
                'operation': operation,  # e.g. 'SET', 'DELETE', 'CHECKPOINT'
                'key': key,
                'value': value
            }).encode('utf-8')  # encode string → bytes for binary writing

            timestamp = time.time()  # unix timestamp as a float (8 bytes as double)

            # pack the fixed header into binary bytes
            # struct.pack converts Python values into raw binary using the format string
            header = struct.pack(HEADER_FORMAT, lsn, timestamp, len(payload))

            # compute checksum over header + payload combined
            # this ensures both the metadata and the data are integrity-checked
            checksum = compute_checksum(header + payload)
            checksum_bytes = struct.pack(CHECKSUM_FORMAT, checksum)

            # write to disk: header + payload + checksum
            # this is ONE atomic sequence — all three parts together form one entry
            self.log_file.write(header + payload + checksum_bytes)

            # fsync forces the OS to flush its write buffer to physical disk
            # without fsync, data sits in OS memory and dies in a crash
            # this is expensive but guarantees durability — the whole point of WAL
            self.log_file.flush()
            os.fsync(self.log_file.fileno())

            self.current_lsn += 1  # increment LSN for the next entry
            return lsn  # return the LSN so the caller knows which entry was written

    def read_all_entries(self) -> list:
        # reads every valid entry from the log file from the beginning
        # used by recovery manager and for debugging
        entries = []

        # if the log file doesn't exist yet, return empty list
        if not os.path.exists(self.log_path):
            return entries

        # open in read+binary mode — separate from our write handle
        with open(self.log_path, 'rb') as f:
            while True:
                # try to read the fixed-size header
                header_bytes = f.read(HEADER_SIZE)

                # if we got fewer bytes than a full header, we've hit end of file
                # or a partial write from a previous crash — stop reading
                if len(header_bytes) < HEADER_SIZE:
                    break

                # unpack header bytes back into Python values
                lsn, timestamp, payload_length = struct.unpack(HEADER_FORMAT, header_bytes)

                # read exactly payload_length bytes for the operation data
                payload_bytes = f.read(payload_length)
                if len(payload_bytes) < payload_length:
                    break  # partial payload — corrupted entry, stop

                # read the 4-byte checksum at the end
                checksum_bytes = f.read(CHECKSUM_SIZE)
                if len(checksum_bytes) < CHECKSUM_SIZE:
                    break  # partial checksum — corrupted entry, stop

                # unpack the stored checksum value
                stored_checksum = struct.unpack(CHECKSUM_FORMAT, checksum_bytes)[0]

                # verify integrity: recompute checksum over header+payload
                # compare against what was stored when this entry was written
                if compute_checksum(header_bytes + payload_bytes) != stored_checksum:
                    # checksum mismatch = corruption detected
                    # skip this entry and stop — everything after may also be corrupt
                    break

                # decode the JSON payload back into a Python dict
                payload = json.loads(payload_bytes.decode('utf-8'))

                entries.append({
                    'lsn': lsn,
                    'timestamp': timestamp,
                    'operation': payload['operation'],
                    'key': payload['key'],
                    'value': payload['value']
                })

        return entries

    def close(self):
        # always close the file handle cleanly when shutting down
        self.log_file.close()