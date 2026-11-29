import subprocess
import json
import logging

logger = logging.getLogger(__name__)

class NodeEnv:
    def __init__(self, bridge_dir: str = "bridge", room_url: str = ""):
        self.bridge_dir = bridge_dir
        self.room_url = room_url
        self.process = None

    def start(self):
        logger.info(f"Starting Node.js Bridge for room: {self.room_url}")
        # Pass the room_url as a command-line argument to Node
        self.process = subprocess.Popen(
            ["node", "bridge_worker.mjs", self.room_url],
            cwd=self.bridge_dir,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        
        init_line = self.process.stdout.readline()
        if not init_line:
            error_msg = self.process.stderr.read()
            logger.error(f"Node crashed on startup! Error:\n{error_msg}")
            raise RuntimeError("Node failed to start.")
            
        logger.info(f"Bridge output: {init_line.strip()}")

    def step(self, action_mask: int) -> tuple:
        if not self.process:
            raise RuntimeError("Environment not started.")
            
        cmd = json.dumps({"cmd": "step", "action_mask": action_mask}) + "\n"
        try:
            self.process.stdin.write(cmd)
            self.process.stdin.flush()
        except BrokenPipeError:
            logger.error(f"Node crashed! Error:\n{self.process.stderr.read()}")
            raise RuntimeError("Node process died.")
        
        response_line = self.process.stdout.readline()
        if not response_line:
            logger.error(f"Node died! Error:\n{self.process.stderr.read()}")
            raise RuntimeError("Node process died.")
            
        data = json.loads(response_line)
        return data["obs"], data["reward"], data["done"]

    def close(self):
        if self.process:
            self.process.terminate()
            self.process.wait()
