import sys
import time
import torch
import numpy as np
from pathlib import Path

sys.path.append("/content/wdb-rl-bot")
from src.env.node_env import NodeEnv
from src.agent.ppo import PPO, RolloutBuffer

def train():
    print("=== Starting PPO Training ===")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")

    K = 4 # Number of parallel environments
    OBS_DIM = 122
    N_ACTIONS = 32
    MAX_STEPS = 1000 # Total steps to train for this test

    # Initialize PPO Agent
    agent = PPO(state_dim=OBS_DIM, action_dim=N_ACTIONS, lr=3e-4, device=device)
    
    # Load BC Weights
    bc_path = "/content/bc_best.pt"
    if Path(bc_path).exists():
        agent.load(bc_path)
    else:
        print("WARNING: No BC model found. Starting from random weights.")

    # Initialize Environments
    print(f"Starting {K} Node Environments...")
    env = NodeEnv(bridge_dir="/content/wdb-rl-bot/bridge", K=K)
    env.start()

    try:
        # Reset all environments
        # Note: In a real curriculum, we'd rotate different resets. For now, we just replay.
        resets = [{"kind": "replay", "path": "replays/321746.json", "tick": 0} for _ in range(K)]
        obs_frame = env.reset(resets)
        current_obs = obs_frame["obs"] # Shape: (K, 122)

        buffer = RolloutBuffer()
        timestep = 0
        
        while timestep < MAX_STEPS:
            actions = []
            for i in range(K):
                # Select action using PPO agent
                action_id, logprob = agent.select_action(current_obs[i])
                actions.append(action_id)
                
                # Store in buffer (we need tensors for PyTorch later)
                buffer.states.append(torch.FloatTensor(current_obs[i]))
                buffer.actions.append(torch.tensor(action_id))
                buffer.logprobs.append(torch.tensor(logprob))

            # Step environments
            step_frame = env.step(actions)
            
            rewards = step_frame["reward"]
            dones = step_frame["done"]
            current_obs = step_frame["obs"]

            for i in range(K):
                buffer.rewards.append(rewards[i])
                buffer.is_terminals.append(dones[i] > 0)

            timestep += K
            
            if timestep % 100 == 0:
                print(f"Step {timestep}/{MAX_STEPS} | Mean Reward (last step): {np.mean(rewards):.2f}")
                
            # If any env is done, we should ideally reset it. 
            # For this simple test, if all are done, we break.
            if all(dones):
                print("All environments finished.")
                break

        # Update PPO
        print("Buffer full. Running PPO update...")
        agent.update(buffer)
        print("Update complete!")
        
        # Save the new PPO model
        os.makedirs("/content/checkpoints", exist_ok=True)
        agent.save("/content/checkpoints/ppo_step1.pt")

    except Exception as e:
        print(f"Error during training: {e}")
    finally:
        env.close()

if __name__ == "__main__":
    import os
    train()
