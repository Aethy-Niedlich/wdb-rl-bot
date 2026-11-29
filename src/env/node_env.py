import subprocess
import struct
import json
import logging
import numpy as np
import os

logger = logging.getLogger(__name__)

class NodeEnv:
    def __init__(self, bridge_dir: str = "bridge", K: int = 1):
        self.bridge_dir = bridge_dir
        self.K = K
        self.process = None
        self.obs_dim = 122  # Default from Contract A
        
        # Binary protocol tags from bridge_worker.mjs
        self.TAG_STEP = 0x01
        self.TAG_RESET = 0x02
        self.TAG_OBS = 0x03
        self.TAG_STATS = 0x04

    def start(self):
        logger.info(f"Starting Node.js Binary Bridge (K={self.K})...")
        
        # Launch node with the --serve flag
        self.process = subprocess.Popen(
            ["node", "bridge_worker.mjs", "--serve", "--K", str(self.K)],
            cwd=self.bridge_dir,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0 # Unbuffered binary mode
        )
        
        # Read the initial TAG_STATS frame to get metadata
        frame = self._read_frame()
        if not frame or frame["tag"] != self.TAG_STATS:
            raise RuntimeError("Did not receive initial metadata frame from Node bridge.")
            
        meta = json.loads(frame["payload"].decode('utf-8'))
        self.obs_dim = meta.get("obs_dim", 122)
        logger.info(f"Bridge initialized! Obs Dim: {self.obs_dim}, K: {self.K}")

    def _read_frame(self):
        """Reads a single length-prefixed frame from stdout."""
        # Read 4 bytes for total length (UInt32LE)
        len_bytes = self.process.stdout.read(4)
        if not len_bytes or len(len_bytes) < 4:
            return None
            
        total_len = struct.unpack('<I', len_bytes)[0]
        
        # Read the rest of the frame (tag + payload)
        # total_len includes the 1-byte tag
        frame_data = self.process.stdout.read(total_len)
        if not frame_data or len(frame_data) < total_len:
            return None
            
        tag = frame_data[0]
        payload = frame_data[1:]
        return {"tag": tag, "payload": payload}

    def reset(self, descriptors: list):
        """
        Sends reset descriptors. 
        descriptors: list of dicts (len K). Use {"kind":"replay", "path":"..."} 
        """
        # Payload: K bytes of flags (1 for reset, 0 for no reset), followed by length-prefixed JSON strings
        flags = bytearray(self.K)
        json_data = bytearray()
        
        for i, desc in enumerate(descriptors):
            if desc is not None:
                flags[i] = 1
                json_str = json.dumps(desc).encode('utf-8')
                json_data.extend(struct.pack('<I', len(json_str)))
                json_data.extend(json_str)
                
        payload = bytes(flags) + bytes(json_data)
        
        # Construct frame: UInt32LE(1 + len(payload)), UInt8(tag), payload
        frame = struct.pack('<I', 1 + len(payload)) + struct.pack('<B', self.TAG_RESET) + payload
        self.process.stdin.write(frame)
        self.process.stdin.flush()
        
        # Node responds immediately with an OBS frame
        return self._parse_obs_frame()

    def step(self, actions: list):
        """Sends an array of action IDs (length K) and returns the OBS frame."""
        # Payload is K Int32 actions
        payload = struct.pack(f'<{self.K}i', *actions)
        
        frame = struct.pack('<I', 1 + len(payload)) + struct.pack('<B', self.TAG_STEP) + payload
        self.process.stdin.write(frame)
        self.process.stdin.flush()
        
        # Read the resulting OBS frame
        return self._parse_obs_frame()

    def _parse_obs_frame(self):
        """Reads and parses the TAG_OBS binary payload."""
        frame = self._read_frame()
        if not frame or frame["tag"] != self.TAG_OBS:
            if frame and frame["tag"] == self.TAG_STATS:
                logger.warning(f"Bridge stats: {frame['payload'].decode('utf-8')}")
            raise RuntimeError(f"Expected OBS frame, got tag {hex(frame['tag']) if frame else 'None'}")
            
        p = frame["payload"]
        
        # Calculate byte lengths
        obs_bytes = self.K * self.obs_dim * 4
        rew_bytes = self.K * 4
        done_bytes = self.K
        trunc_bytes = self.K
        rl_bytes = self.K * 4
        
        offset = 0
        
        obs = np.frombuffer(p[offset:offset+obs_bytes], dtype=np.float32).reshape(self.K, self.obs_dim).copy()
        offset += obs_bytes
        
        rew = np.frombuffer(p[offset:offset+rew_bytes], dtype=np.float32).copy()
        offset += rew_bytes
        
        done = np.frombuffer(p[offset:offset+done_bytes], dtype=np.uint8).copy()
        offset += done_bytes
        
        trunc = np.frombuffer(p[offset:offset+trunc_bytes], dtype=np.uint8).copy()
        offset += trunc_bytes
        
        rl = np.frombuffer(p[offset:offset+rl_bytes], dtype=np.int32).copy()
        
        return {
            "obs": obs,
            "reward": rew,
            "done": done,
            "truncated": trunc,
            "rl": rl
        }

    def close(self):
        if self.process:
            self.process.terminate()
            self.process.wait()