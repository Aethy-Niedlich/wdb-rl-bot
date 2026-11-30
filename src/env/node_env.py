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
        self.obs_dim = 122
        
        self.TAG_STEP = 0x01
        self.TAG_RESET = 0x02
        self.TAG_OBS = 0x03
        self.TAG_STATS = 0x04

    def start(self):
        logger.info(f"Starting Node.js Binary Bridge (K={self.K})...")
        
        self.process = subprocess.Popen(
            ["node", "bridge_worker.mjs", "--serve", "--K", str(self.K)],
            cwd=self.bridge_dir,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0
        )
        
        frame = self._read_frame()
        if not frame or frame["tag"] != self.TAG_STATS:
            raise RuntimeError("Did not receive initial metadata frame from Node bridge.")
            
        meta = json.loads(frame["payload"].decode('utf-8'))
        self.obs_dim = meta.get("obs_dim", 122)
        logger.info(f"Bridge initialized! Obs Dim: {self.obs_dim}, K: {self.K}")

    def _read_frame(self):
        len_bytes = self.process.stdout.read(4)
        if not len_bytes or len(len_bytes) < 4:
            return None
            
        total_len = struct.unpack('<I', len_bytes)[0]
        frame_data = self.process.stdout.read(total_len)
        if not frame_data or len(frame_data) < total_len:
            return None
            
        tag = frame_data[0]
        payload = frame_data[1:]
        return {"tag": tag, "payload": payload}

    def reset(self, descriptors: list):
        flags = bytearray(self.K)
        json_data = bytearray()
        
        for i, desc in enumerate(descriptors):
            if desc is not None:
                flags[i] = 1
                json_str = json.dumps(desc).encode('utf-8')
                json_data.extend(struct.pack('<I', len(json_str)))
                json_data.extend(json_str)
                
        payload = bytes(flags) + bytes(json_data)
        frame = struct.pack('<I', 1 + len(payload)) + struct.pack('<B', self.TAG_RESET) + payload
        self.process.stdin.write(frame)
        self.process.stdin.flush()
        
        return self._parse_obs_frame()

    def step(self, actions: list):
        payload = struct.pack(f'<{self.K}i', *actions)
        frame = struct.pack('<I', 1 + len(payload)) + struct.pack('<B', self.TAG_STEP) + payload
        self.process.stdin.write(frame)
        self.process.stdin.flush()
        
        return self._parse_obs_frame()

    def _parse_obs_frame(self):
        """Reads frames, skipping stats frames until it gets an OBS frame."""
        while True:
            frame = self._read_frame()
            if not frame:
                raise RuntimeError("Node process died or closed stdout.")
                
            if frame["tag"] == self.TAG_STATS:
                # Ignore periodic stats frames during the loop
                continue
                
            if frame["tag"] != self.TAG_OBS:
                raise RuntimeError(f"Expected OBS frame, got tag {hex(frame['tag'])}")
                
            # If we reach here, it's an OBS frame, so we parse it
            p = frame["payload"]
            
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
