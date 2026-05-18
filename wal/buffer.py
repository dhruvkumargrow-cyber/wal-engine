# wal/buffer.py

import threading  # for thread-safe reads and writes to shared memory

class Buffer:
    def __init__(self):
        # main in-memory store — a simple dictionary
        # key → value, both strings
        self._store = {}

        # dirty set — tracks keys that have been modified but not yet
        # flushed to the persistent data store on disk
        # when checkpoint runs, it flushes all dirty keys and clears this set
        self._dirty = set()

        # read-write lock — allows multiple concurrent readers OR one writer
        # using RLock (reentrant lock) so the same thread can acquire it twice
        # without deadlocking (needed when methods call each other internally)
        self._lock = threading.RLock()

    def set(self, key: str, value: str):
        # write a key-value pair into memory
        with self._lock:
            self._store[key] = value
            # mark this key as dirty — it needs to be flushed to disk eventually
            self._dirty.add(key)

    def get(self, key: str) -> str | None:
        # read a value from memory
        # returns None if the key doesn't exist
        with self._lock:
            return self._store.get(key, None)

    def delete(self, key: str) -> bool:
        # remove a key from memory
        # returns True if key existed and was deleted, False if it wasn't there
        with self._lock:
            if key in self._store:
                del self._store[key]
                # mark as dirty so the deletion gets flushed to disk too
                self._dirty.add(key)
                return True
            return False

    def get_dirty_keys(self) -> set:
        # returns a copy of the dirty set
        # copy is important — we don't want the checkpoint to modify
        # the set while we're iterating over it
        with self._lock:
            return self._dirty.copy()

    def mark_clean(self, keys: set):
        # called by checkpoint after successfully flushing keys to disk
        # removes those keys from the dirty set
        with self._lock:
            self._dirty -= keys  # set subtraction — removes all keys in the argument

    def get_all(self) -> dict:
        # returns a full snapshot of the current in-memory store
        # used by checkpoint and datastore to persist everything
        with self._lock:
            return self._store.copy()  # copy so caller can't mutate our internal state

    def load(self, data: dict):
        # called during recovery to restore the buffer from disk state
        # replaces current store with recovered data
        # does NOT mark anything as dirty — this data is already on disk
        with self._lock:
            self._store = data.copy()
            self._dirty = set()  # clean slate — nothing needs flushing

    def size(self) -> int:
        # returns number of keys currently in memory
        with self._lock:
            return len(self._store)