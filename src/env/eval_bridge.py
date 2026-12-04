import sys
import time
import torch
import numpy as np
from pathlib import Path

sys.path.append("/content/wdb-rl-bot")
from src.env.node_env import NodeEnv
from src.agent.model import WDBPolicy

def run_evaluation():
    print("Loading Ultimate BC Model...")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = WDBPolicy(obs_dim=122, vocab_size=32).to(device)
    model_path = "/content/checkpoints/bc_ultimate.pt"
    
    if not Path(model_path).exists():
        print(f"ERROR: Model not found at {model_path}.")
        return
        
    model.load_state_dict(torch.load(model_path, map_location=device))
    model.eval()
    print("Model loaded successfully.")

    print("Starting Node Environment...")
    env = NodeEnv(bridge_dir="/content/wdb-rl-bot/bridge", K=1)
    env.start()

    try:
        print("Resetting environment with fresh round start...")
        obs_frame = env.reset([{"kind": "round_start", "ego_team": 2}])
        
        obs_tensor = torch.tensor(obs_frame["obs"], dtype=torch.float32).to(device)
        
        print("Running policy (1000 steps)...")
        total_reward = 0
        for step in range(1000):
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
            total_reward += reward
            
            if step % 30 == 0:
                print(f"Step {step:03d} | Action: {action_id:02d} | Reward: {reward:.2f} | RL: {rl}")
                
            if done:
                print(f"Episode finished at step {step}. Total Reward: {total_reward:.2f}")
                break
                
    except Exception as e:
        print(f"Error during evaluation: {e}")
    finally:
        env.close()
        print("Environment closed.")

if __name__ == "__main__":
    run_evaluation()
