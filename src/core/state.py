"""Persistent state store (.state/state.json) with automatic NEW-PACK (>=4 messages) vs UPDATE (1-3 messages) detection and archiving."""
import json, os, shutil, time

STATE_DIR = ".state"
STATE_FILE = os.path.join(STATE_DIR, "state.json")
ARCHIVE_DIR = os.path.join(STATE_DIR, "archive")


def empty_state():
    return {
        "seen_hashes": [],
        "messages": [],
        "facts": [],
        "plan": None,
        "checks": [],
        "trace": [],
        "runs": [],
        "assumptions": [],
        "open_issues": [],
        "last_error": None,
    }


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return empty_state()


def save_state(st):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2, ensure_ascii=False)


def archive_and_reset():
    """Archive existing .state/state.json before starting a fresh pack so stale state never contaminates a new pack."""
    if os.path.exists(STATE_FILE):
        os.makedirs(ARCHIVE_DIR, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        shutil.copy2(STATE_FILE, os.path.join(ARCHIVE_DIR, f"state_{ts}.json"))
    st = empty_state()
    save_state(st)
    return st


def classify_invocation(st, segments):
    """Determine 'new_pack' vs 'update' without CLI flags:
    - If no existing plan OR incoming file has >= 4 unseen messages (and no overlap, or >=4 total messages of a fresh pack):
       Wait: handle BOTH:
        (a) Fresh pack file (>=4 messages where none are in seen_hashes) -> NEW PACK (archive old state if any).
        (b) Same pack file with 1-3 new messages appended at the bottom -> UPDATE (only unseen segments!).
        (c) Standalone 1-3 message file when state exists -> UPDATE.
    """
    seen = set(st.get("seen_hashes") or [])
    unseen = [s for s in segments if s["hash"] not in seen]
    if st.get("plan") is None:
        return "new_pack", segments
    # If none of the segments were seen before and there are >= 4 messages, this is a brand-new pack!
    if len(segments) >= 4 and len(unseen) == len(segments):
        return "new_pack", segments
    # Otherwise, process only unseen messages (supports both 1-3 message update files and appended pack files)
    return "update", unseen
