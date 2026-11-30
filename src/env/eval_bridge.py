import sys
import time
import torch
import numpy as np
from pathlib import Path

sys.path.append("/content/wdb-rl-bot")
from src.env.node_env import NodeEnv
from src.agent.model import WDBPolicy

def run_evaluation():
    print("Loading BC Model...")
    device = torch.device("cpu")
    model = WDBPolicy(obs_dim=122, vocab_size=32).to(device)
    model_path = "/content/bc_best.pt"
    
    if not Path(model_path).exists():
        print(f"ERROR: Model not found at {model_path}. Upload it to Colab root!")
        return
        
    model.load_state_dict(torch.load(model_path, map_location=device))
    model.eval()
    print("Model loaded successfully.")

    print("Starting Node Environment...")
    # Initialize with K=1 (single environment) for this test
    env = NodeEnv(bridge_dir="/content/wdb-rl-bot/bridge", K=1)
    env.start()

    try:
        # Reset using the replay file to get a valid starting state
        print("Resetting environment...")
        obs_frame = env.reset([{"kind": "replay", "path": "replays/321746.json", "tick": 0}])
        
        obs_tensor = torch.tensor(obs_frame["obs"], dtype=torch.float32).to(device)
        
        print("Running policy...")
        for step in range(100):
            with torch.no_grad():
                logits, _ = model(obs_tensor)
                action_id = torch.argmax(logits, dim=1).item()
            
            # Step the environment
            obs_frame = env.step([action_id])
            
            obs = obs_frame["obs"]
            reward = obs_frame["reward"][0]
            done = obs_frame["done"][0]
            rl = obs_frame["rl"][0]
            
            obs_tensor = torch.tensor(obs, dtype=torch.float32).to(device)
            
            if step % 10 == 0:
                print(f"Step {step:03d} | Action: {action_id:02d} | Reward: {reward:.2f} | Done: {done} | RL: {rl}")
                
            if done:
                print(f"Episode finished at step {step}.")
                break
                
    except Exception as e:
        print(f"Error during evaluation: {e}")
    finally:
        env.close()
        print("Environment closed.")

if __name__ == "__main__":
    run_evaluation()
