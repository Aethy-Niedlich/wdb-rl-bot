import json
import base64
import struct
import logging
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from src.env.node_env import NodeEnv

logger = logging.getLogger(__name__)

def decode_inputs(b64_str):
    """Decodes the base64 input string from Bonkverse into a dictionary by tick."""
    buf = base64.b64decode(b64_str)
    off = 0
    count = struct.unpack('>H', buf[off:off+2])[0]; off += 2
    by_tick = {}
    for _ in range(count):
        slot = struct.unpack('>H', buf[off:off+2])[0]; off += 2
        tick = struct.unpack('>I', buf[off:off+4])[0]; off += 4
        flags = buf[off]; off += 1
        if tick not in by_tick:
            by_tick[tick] = {}
        by_tick[tick][slot] = {
            'left': bool(flags & 1),
            'right': bool(flags & 2),
            'up': bool(flags & 4),
            'down': bool(flags & 8),
            'action': bool(flags & 16),
            'action2': bool(flags & 32)
        }
    return by_tick

def harvest_replay(json_path: str, output_dir: str, ego_slot: int = 0):
    print(f"Harvesting {json_path}...")
    with open(json_path, 'r') as f:
        replay = json.load(f)
        
    inputs = decode_inputs(replay['inputs'])
    settings = replay['gameSettings']
    
    # Initialize Node environment to simulate the physics
    env = NodeEnv(bridge_dir="/content/wdb-rl-bot/bridge", K=1)
    env.start()
    
    try:
        # Load the starting state directly into the bridge
        # (We'll need a custom reset descriptor for this)
        desc = {
            "kind": "bonkverse",
            "startingState": replay['startingState'],
            "ego_slot": ego_slot
        }
        
        # Note: You need to add "kind": "bonkverse" to bridge_worker.mjs's buildEnvFromReset!
        obs_frame = env.reset([desc])
        
        # We are going to simulate the match and write to a .jsonl file
        out_lines = []
        meta = {
            "type": "meta", 
            "tool": "bonkverse-harvester", 
            "ticks": 0, 
            "keyLines": "k = down or up, code = physical key, n = tick"
        }
        out_lines.append(json.dumps(meta))
        
        current_bodies = obs_frame["obs"] # Not enough, we need raw bodies
        
        # Since Python doesn't easily get raw bodies from NodeEnv right now,
        # we need the Node bridge to return the JSONL format directly.
        # This is complex to do entirely in Python. 
        
        print("NOTE: To fully harvest Bonkverse, the Node bridge needs to output the raw `wdb-tool` format.")
        
    finally:
        env.close()

# WARNING: This is a stub. We need to modify bridge_worker.mjs to output JSONL for harvesters.
