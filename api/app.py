# api/app.py

import os
import sys

# add project root to path so we can import from wal/
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from flask import Flask, request, jsonify

from wal.logger import WALLogger
from wal.buffer import Buffer
from wal.datastore import DataStore
from wal.recovery import RecoveryManager
from wal.checkpoint import CheckpointManager

app = Flask(__name__)

# ─── file paths ───────────────────────────────────────────────────────────────
BASE_DIR    = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LOG_PATH    = os.path.join(BASE_DIR, 'data', 'wal.log')
DATA_PATH   = os.path.join(BASE_DIR, 'data', 'datastore.json')

# create data directory if it doesn't exist
os.makedirs(os.path.join(BASE_DIR, 'data'), exist_ok=True)

# ─── initialise engine components ─────────────────────────────────────────────
logger      = WALLogger(LOG_PATH)
buffer      = Buffer()
datastore   = DataStore(DATA_PATH)
recovery    = RecoveryManager(LOG_PATH, DATA_PATH)
checkpoint  = CheckpointManager(logger, buffer, datastore)

# ─── run recovery on startup ───────────────────────────────────────────────────
# this replays any WAL entries written after the last checkpoint
# guarantees the buffer is in the correct state before serving requests
replayed = recovery.recover(buffer, datastore)
print(f"[ENGINE] Started — {replayed} operations recovered from WAL")

# start auto-checkpoint every 60 seconds
checkpoint.start_auto_checkpoint(interval_seconds=60)


# ─── endpoints ────────────────────────────────────────────────────────────────

@app.route('/health', methods=['GET'])
def health():
    # basic health check — confirms engine is running
    return jsonify({
        'status': 'ok',
        'buffer_size': buffer.size(),
        'checkpoint_count': checkpoint.checkpoint_count
    })


@app.route('/set', methods=['POST'])
def set_key():
    # write a key-value pair
    # WAL is written first, then buffer is updated
    # request body: { "key": "name", "value": "dhruv" }
    data = request.get_json()

    if not data or 'key' not in data or 'value' not in data:
        return jsonify({'error': 'key and value are required'}), 400

    key   = str(data['key'])
    value = str(data['value'])

    # step 1: write to WAL first — durability guaranteed before memory update
    lsn = logger.append('SET', key, value)

    # step 2: update in-memory buffer
    buffer.set(key, value)

    return jsonify({
        'status': 'ok',
        'lsn': lsn,
        'key': key,
        'value': value
    })


@app.route('/get/<key>', methods=['GET'])
def get_key(key):
    # read a value from the buffer (fast — no disk access)
    value = buffer.get(key)

    if value is None:
        return jsonify({'error': f'key "{key}" not found'}), 404

    return jsonify({
        'key': key,
        'value': value
    })


@app.route('/delete/<key>', methods=['DELETE'])
def delete_key(key):
    # delete a key
    # WAL entry written first, then buffer updated
    existing = buffer.get(key)
    if existing is None:
        return jsonify({'error': f'key "{key}" not found'}), 404

    # write DELETE to WAL first
    lsn = logger.append('DELETE', key, None)

    # remove from buffer
    buffer.delete(key)

    return jsonify({
        'status': 'deleted',
        'lsn': lsn,
        'key': key
    })


@app.route('/checkpoint', methods=['POST'])
def trigger_checkpoint():
    # manually trigger a checkpoint
    # flushes buffer to disk and truncates the WAL log
    lsn = checkpoint.checkpoint()

    if lsn == -1:
        return jsonify({'error': 'checkpoint already in progress'}), 409

    return jsonify({
        'status': 'checkpoint complete',
        'checkpoint_lsn': lsn,
        'checkpoint_count': checkpoint.checkpoint_count,
        'buffer_size': buffer.size()
    })


@app.route('/log', methods=['GET'])
def view_log():
    # returns all valid entries currently in the WAL log
    # useful for debugging and the interview demo
    entries = logger.read_all_entries()

    return jsonify({
        'total_entries': len(entries),
        'entries': entries
    })


@app.route('/keys', methods=['GET'])
def list_keys():
    # returns all keys currently in the buffer
    all_data = buffer.get_all()

    return jsonify({
        'total_keys': len(all_data),
        'keys': list(all_data.keys()),
        'data': all_data
    })


# ─── run ──────────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    app.run(debug=False, port=5000)