import sys
import os
import torch
import numpy as np
from pathlib import Path

sys.path.append("/content/wdb-rl-bot")
from src.env.node_env import NodeEnv
from src.agent.ppo import PPO, RolloutBuffer

def train():
    print("=== Starting PPO Training (Extended Run) ===")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    K = 4
    OBS_DIM = 122
    N_ACTIONS = 32
    MAX_STEPS = 20000       # Increased from 2000 to 20000
    UPDATE_TIMESTEP = 512   # Update slightly less frequently for better batches

    agent = PPO(state_dim=OBS_DIM, action_dim=N_ACTIONS, lr=3e-4, device=device)
    
    bc_path = "/content/bc_best.pt"
    if Path(bc_path).exists():
        agent.load(bc_path)

    env = NodeEnv(bridge_dir="/content/wdb-rl-bot/bridge", K=K)
    env.start()

    try:
        resets = [{"kind": "round_start", "ego_team": 2} for _ in range(K)]
        obs_frame = env.reset(resets)
        current_obs = obs_frame["obs"]

        buffer = RolloutBuffer()
        timestep = 0
        episode_rewards = np.zeros(K)
        
        # Tracking for moving average
        all_ep_rewards = []
        
        while timestep < MAX_STEPS:
            actions = []
            for i in range(K):
                action_id, logprob = agent.select_action(current_obs[i])
                actions.append(action_id)
                
                buffer.states.append(torch.FloatTensor(current_obs[i]))
                buffer.actions.append(torch.tensor(action_id))
                buffer.logprobs.append(torch.tensor(logprob))

            step_frame = env.step(actions)
            rewards = step_frame["reward"]
            dones = step_frame["done"]
            current_obs = step_frame["obs"]

            for i in range(K):
                buffer.rewards.append(rewards[i])
                buffer.is_terminals.append(dones[i] > 0)
                episode_rewards[i] += rewards[i]

            timestep += K
            
            # Reset logic
            reset_descs = []
            reset_needed = False
            for i in range(K):
                if dones[i]:
                    reset_descs.append({"kind": "round_start", "ego_team": 2})
                    reset_needed = True
                    
                    # Save episode reward for tracking
                    all_ep_rewards.append(episode_rewards[i])
                    if len(all_ep_rewards) > 100:
                        all_ep_rewards.pop(0)
                        
                    # Print with moving average
                    avg_reward = np.mean(all_ep_rewards) if all_ep_rewards else 0.0
                    print(f"Step {timestep} | Env {i} finished. Ep Reward: {episode_rewards[i]:.2f} | Avg (last 100): {avg_reward:.2f}")
                    
                    episode_rewards[i] = 0 
                else:
                    reset_descs.append(None)
                    
            if reset_needed:
                reset_frame = env.reset(reset_descs)
                for i in range(K):
                    if dones[i]:
                        current_obs[i] = reset_frame["obs"][i]

            if timestep % 1000 == 0:
                print(f"--- Step {timestep}/{MAX_STEPS} | Current Step Rewards: {rewards} ---")

            if timestep % UPDATE_TIMESTEP == 0:
                print(f"Running PPO update at step {timestep}...")
                agent.update(buffer)
                os.makedirs("/content/checkpoints", exist_ok=True)
                agent.save(f"/content/checkpoints/ppo_step_{timestep}.pt")

        print("Extended training finished.")

    except Exception as e:
        print(f"Error during training: {e}")
    finally:
        env.close()

if __name__ == "__main__":
    train()
