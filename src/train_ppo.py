import sys
import time
import os
import torch
import numpy as np
from pathlib import Path

sys.path.append("/content/wdb-rl-bot")
from src.env.node_env import NodeEnv
from src.agent.ppo import PPO, RolloutBuffer

def train():
    print("=== Starting PPO Training (Round Start Resets) ===")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")

    K = 4 # Parallel environments
    OBS_DIM = 122
    N_ACTIONS = 32
    MAX_STEPS = 2000 # Run for 2000 total steps across all envs
    UPDATE_TIMESTEP = 256 # Run PPO update every 256 steps

    # 1. Initialize PPO Agent
    agent = PPO(state_dim=OBS_DIM, action_dim=N_ACTIONS, lr=3e-4, device=device)
    
    # Load BC Weights (if you have it uploaded)
    bc_path = "/content/bc_best.pt"
    if Path(bc_path).exists():
        agent.load(bc_path)
    else:
        print("WARNING: No BC model found. Training from scratch.")

    # 2. Initialize Environments
    print(f"Starting {K} Node Environments...")
    env = NodeEnv(bridge_dir="/content/wdb-rl-bot/bridge", K=K)
    env.start()

    try:
        # Initial Reset: Create K new round starts
        resets = [{"kind": "round_start"} for _ in range(K)]
        obs_frame = env.reset(resets)
        current_obs = obs_frame["obs"] # Shape: (K, 122)

        buffer = RolloutBuffer()
        timestep = 0
        episode_rewards = np.zeros(K)
        
        while timestep < MAX_STEPS:
            actions = []
            for i in range(K):
                action_id, logprob = agent.select_action(current_obs[i])
                actions.append(action_id)
                
                # Store in buffer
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
                episode_rewards[i] += rewards[i]

            timestep += K
            
            # --- AUTO RESET LOGIC ---
            # If an environment finished, we add it to the reset list. 
            # If it didn't finish, we pass None so it keeps running.
            reset_descs = []
            reset_needed = False
            for i in range(K):
                if dones[i]:
                    reset_descs.append({"kind": "round_start"})
                    reset_needed = True
                else:
                    reset_descs.append(None)
                    
            if reset_needed:
                print(f"Step {timestep} | Resetting {sum(dones)} finished envs. Mean Ep Reward: {np.mean(episode_rewards):.2f}")
                episode_rewards = np.zeros(K) # Reset our tracking
                reset_frame = env.reset(reset_descs)
                # Update observations ONLY for the environments that reset
                for i in range(K):
                    if dones[i]:
                        current_obs[i] = reset_frame["obs"][i]

            if timestep % 100 == 0:
                print(f"Step {timestep}/{MAX_STEPS} | Mean Reward: {np.mean(rewards):.2f}")

            # --- PPO UPDATE ---
            if timestep % UPDATE_TIMESTEP == 0:
                print(f"Running PPO update at step {timestep}...")
                agent.update(buffer)
                
                # Save checkpoint
                os.makedirs("/content/checkpoints", exist_ok=True)
                agent.save(f"/content/checkpoints/ppo_step_{timestep}.pt")

        print("Training finished.")

    except Exception as e:
        print(f"Error during training: {e}")
    finally:
        env.close()

if __name__ == "__main__":
    train()
