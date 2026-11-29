import subprocess
import json
import logging

logger = logging.getLogger(__name__)

class NodeEnv:
    def __init__(self, bridge_dir: str = "bridge"):
        self.bridge_dir = bridge_dir
        self.process = None

    def start(self):
        logger.info("Starting Node.js Physics Bridge...")
        # Launch the node process
        self.process = subprocess.Popen(
            ["node", "bridge_worker.mjs"],
            cwd=self.bridge_dir,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1 # Line buffered
        )
        
        # Wait for the "Node Bridge Ready." message
        init_line = self.process.stdout.readline()
        logger.info(f"Bridge output: {init_line.strip()}")

    def step(self, action_id: int) -> tuple:
        """Sends action to Node, returns (obs, reward, done)."""
        if not self.process:
            raise RuntimeError("Environment not started.")
            
        # Send action
        cmd = json.dumps({"cmd": "step", "action_id": action_id}) + "\n"
        self.process.stdin.write(cmd)
        self.process.stdin.flush()
        
        # Read response
        response_line = self.process.stdout.readline()
        if not response_line:
            raise RuntimeError("Node process died.")
            
        data = json.loads(response_line)
        return data["obs"], data["reward"], data["done"]

    def close(self):
        if self.process:
            self.process.terminate()
            self.process.wait()
