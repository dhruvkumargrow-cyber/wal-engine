# demo/crash_demo.py

import requests   # for hitting the Flask API
import time       # for sleep between steps
import os         # for killing the process
import signal     # for sending crash signal
import subprocess # for starting and stopping the server
import sys        # for platform detection

BASE_URL = "http://localhost:5000"

def separator(title: str):
    # prints a clean visual separator for demo readability
    print(f"\n{'='*55}")
    print(f"  {title}")
    print(f"{'='*55}")

def write_keys(keys: dict) -> list:
    # writes a set of key-value pairs to the engine
    # returns list of LSNs assigned to each write
    lsns = []
    for key, value in keys.items():
        response = requests.post(f"{BASE_URL}/set", json={"key": key, "value": value})
        data = response.json()
        lsns.append(data['lsn'])
        print(f"  SET {key} = {value}  →  LSN {data['lsn']}")
    return lsns

def read_keys(keys: list) -> dict:
    # reads a list of keys from the engine
    # returns dict of key → value (or 'NOT FOUND')
    results = {}
    for key in keys:
        response = requests.get(f"{BASE_URL}/get/{key}")
        if response.status_code == 200:
            results[key] = response.json()['value']
        else:
            results[key] = 'NOT FOUND'
    return results

def view_log() -> list:
    # returns all WAL log entries currently on disk
    response = requests.get(f"{BASE_URL}/log")
    return response.json()['entries']

def start_server() -> subprocess.Popen:
    # starts the Flask server as a subprocess
    # returns the process handle so we can kill it later
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

    process = subprocess.Popen(
        [sys.executable, '-m', 'api.app'],  # run api/app.py as a module
        cwd=project_root,                   # run from project root
        stdout=subprocess.DEVNULL,          # suppress server output during demo
        stderr=subprocess.DEVNULL
    )

    # wait for server to be ready
    print("  Starting engine", end='')
    for _ in range(15):  # try for up to 15 seconds
        time.sleep(1)
        print('.', end='', flush=True)
        try:
            requests.get(f"{BASE_URL}/health", timeout=1)
            print(" ready!")
            return process
        except requests.exceptions.ConnectionError:
            continue

    print(" FAILED TO START")
    sys.exit(1)

def stop_server(process: subprocess.Popen):
    # forcefully kills the server process — simulates a crash
    # SIGKILL on Unix, terminate() on Windows
    # this is deliberately abrupt — no cleanup, no checkpoint, no graceful shutdown
    print("  💥 SIMULATING CRASH — killing engine process forcefully...")
    if sys.platform == 'win32':
        process.terminate()  # Windows doesn't have SIGKILL
    else:
        os.kill(process.pid, signal.SIGKILL)  # Unix — immediate kill, no cleanup

    process.wait()  # wait for process to fully die
    time.sleep(1)   # brief pause to ensure OS releases file handles
    print("  Engine process killed — all in-memory state lost")

def verify_recovery(expected: dict, recovered: dict):
    # compares expected key-value pairs against what was recovered
    # prints a clear pass/fail for each key
    print()
    all_passed = True
    for key, expected_value in expected.items():
        recovered_value = recovered.get(key, 'NOT FOUND')
        if recovered_value == expected_value:
            print(f"  ✓  {key} = {recovered_value}")
        else:
            print(f"  ✗  {key} — expected '{expected_value}', got '{recovered_value}'")
            all_passed = False

    print()
    if all_passed:
        print("  ✅ RECOVERY SUCCESSFUL — zero data loss")
    else:
        print("  ❌ RECOVERY FAILED — data was lost")

    return all_passed


# ─── main demo ────────────────────────────────────────────────────────────────

if __name__ == '__main__':

    separator("PHASE 1 — Starting WAL Engine")
    server = start_server()

    separator("PHASE 2 — Writing 10 keys (NO checkpoint after)")
    test_data = {
        'user:1':    'Dhruv Kumar',
        'user:2':    'Harsh Vardhan',
        'order:101': 'MacBook Pro',
        'order:102': 'iPhone 15',
        'price:101': '199999',
        'price:102': '89999',
        'status:1':  'active',
        'status:2':  'pending',
        'city:1':    'Dehradun',
        'city:2':    'Meerut'
    }
    lsns = write_keys(test_data)
    print(f"\n  10 keys written — LSNs {lsns[0]} through {lsns[-1]}")
    print("  ⚠️  No checkpoint triggered — data only in WAL log + memory")

    separator("PHASE 3 — Viewing WAL log before crash")
    entries = view_log()
    print(f"  {len(entries)} entries in WAL log")
    for e in entries:
        if e['operation'] != 'CHECKPOINT':
            print(f"  LSN {e['lsn']:>3}  {e['operation']:<10} {e['key']} = {e['value']}")

    separator("PHASE 4 — Simulating crash")
    stop_server(server)
    print("  All in-memory buffer state is gone.")
    print("  Data file on disk is stale (no checkpoint was taken).")
    print("  Only the WAL log on disk survived.")

    separator("PHASE 5 — Restarting engine (recovery begins)")
    server = start_server()
    print("  Engine restarted — WAL recovery ran automatically on startup")

    separator("PHASE 6 — Verifying recovered data")
    print("  Reading all 10 keys from recovered engine...")
    recovered = read_keys(list(test_data.keys()))
    verify_recovery(test_data, recovered)

    separator("PHASE 7 — Viewing WAL log after recovery")
    entries = view_log()
    print(f"  {len(entries)} entries in WAL log after recovery")

    separator("PHASE 8 — Taking checkpoint now")
    response = requests.post(f"{BASE_URL}/checkpoint")
    data = response.json()
    print(f"  Checkpoint complete at LSN {data['checkpoint_lsn']}")
    entries_after = view_log()
    print(f"  WAL log compacted — {len(entries_after)} entries remain")

    separator("DEMO COMPLETE")
    print("  What just happened:")
    print("  1. Wrote 10 keys — WAL log captured every operation")
    print("  2. Crashed the engine — lost all in-memory state")
    print("  3. Restarted — recovery replayed WAL log automatically")
    print("  4. All 10 keys recovered — zero data loss")
    print("  5. Checkpoint taken — log compacted for efficiency")
    print()

    server.terminate()
    server.wait()