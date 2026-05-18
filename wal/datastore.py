# wal/datastore.py

import json       # for reading and writing the data file as JSON
import os         # for file existence checks and atomic rename
import threading  # for thread safety

class DataStore:
    def __init__(self, data_path: str):
        # path to the persistent JSON data file on disk
        self.data_path = data_path

        # thread lock — only one thread can read/write the file at a time
        self._lock = threading.RLock()

        # load existing data from disk if the file already exists
        # this happens on startup before recovery runs
        self._data = self._load_from_disk()

    def _load_from_disk(self) -> dict:
        # read the current data file from disk
        # returns empty dict if file doesn't exist yet
        if not os.path.exists(self.data_path):
            return {}

        try:
            with open(self.data_path, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            # if file is corrupted or unreadable, start fresh
            # WAL recovery will rebuild the correct state
            return {}

    def _write_to_disk(self, data: dict):
        # atomic write using a temp file + rename
        # this prevents a half-written data file if we crash mid-write
        # rename is atomic on all major operating systems
        # meaning: the file either fully exists or fully doesn't — never half-written

        # write to a temporary file first
        temp_path = self.data_path + '.tmp'

        with open(temp_path, 'w') as f:
            json.dump(data, f, indent=2)  # indent=2 makes it human-readable
            f.flush()
            os.fsync(f.fileno())  # force OS to flush to physical disk

        # atomically replace the real data file with the temp file
        # on Windows this needs the destination removed first
        if os.path.exists(self.data_path):
            os.remove(self.data_path)
        os.rename(temp_path, self.data_path)

    def flush(self, data: dict):
        # called by checkpoint to persist the current buffer state to disk
        # receives the full snapshot from buffer.get_all()
        with self._lock:
            self._data = data.copy()
            self._write_to_disk(self._data)

    def get(self, key: str) -> str | None:
        # read a value directly from disk state
        # normally reads go through buffer — this is used during recovery
        with self._lock:
            return self._data.get(key, None)

    def get_all(self) -> dict:
        # returns full snapshot of what's currently persisted on disk
        # used by recovery manager to restore buffer state on startup
        with self._lock:
            return self._data.copy()

    def exists(self) -> bool:
        # check if a data file exists on disk at all
        return os.path.exists(self.data_path)