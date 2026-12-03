"""
Parser for wdb-tool JSONL logs.
Reads state (bodies, ropes) and key events (inputs) to produce per-tick sequences.
"""

import json
import logging
from collections import defaultdict
from pathlib import Path

logger = logging.getLogger(__name__)

# Standard WDB Controls (Updated by Aethy)
KEY_MAPPING = {
    "KeyA": "left", "ArrowLeft": "left",
    "KeyD": "right", "ArrowRight": "right",
    "KeyW": "up", "ArrowUp": "up",
    "KeyS": "down", "ArrowDown": "down",
    "KeyX": "heavy", "Space": "heavy", "ShiftLeft": "heavy", "ShiftRight": "heavy",
    "KeyZ": "grapple", "KeyY": "grapple", "KeyT": "grapple", # BTW, KeyT is my grapple bind so like, I added it there so my replays don't get lost :sob: -Aethy 3/12/26 5:29 PM
}

def parse_log_file(file_path: str) -> dict:
    """
    Parses a single wdb-tool JSONL file.
    Returns a dictionary with meta info, ticks, and episode events.
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    meta = {}
    ticks = []
    raw_events = []

    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                logger.debug(f"Failed to parse line: {line[:50]}...")
                continue
            
            # PREVENT CRASH ON BONKVERSE JSON FILES
            if not isinstance(data, dict):
                continue

            if data.get("type") == "meta":
                meta = data
            elif "n" in data and "b" in data:
                ticks.append(data)
            elif "k" in data and "code" in data:
                raw_events.append(data)

    if not ticks:
        logger.warning(f"No ticks found in {file_path.name}")
        return {"meta": meta, "ticks": [], "episodes": []}

    raw_events.sort(key=lambda x: x["n"])

    current_keys = set()
    event_idx = 0
    parsed_ticks = []

    for tick_data in ticks:
        n = tick_data["n"]
        
        while event_idx < len(raw_events) and raw_events[event_idx]["n"] <= n:
            ev = raw_events[event_idx]
            code = ev["code"]
            if code in KEY_MAPPING:
                if ev["k"] == "down":
                    current_keys.add(code)
                elif ev["k"] == "up":
                    current_keys.discard(code)
            event_idx += 1

        action_mask = {v: (k in current_keys) for k, v in KEY_MAPPING.items()}
        
        parsed_ticks.append({
            "tick": n,
            "time": tick_data["t"],
            "bodies": tick_data["b"],
            "ropes": tick_data.get("j", []),
            "actions": action_mask
        })

    episodes = []
    if "defence" in meta and "shots" in meta["defence"]:
        episodes = meta["defence"]["shots"]

    return {
        "meta": meta,
        "ticks": parsed_ticks,
        "episodes": episodes
    }
