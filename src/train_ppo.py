import sys
import os
import torch
import numpy as np
from pathlib import Path

sys.path.append("/content/wdb-rl-bot")
from src.env.node_env import NodeEnv
from src.agent.ppo import PPO, RolloutBuffer

def train():
    print("=== Starting PPO Training (Attack Phase) ===")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    K = 4
    OBS_DIM = 122
    N_ACTIONS = 32
    MAX_STEPS = 50000       
    UPDATE_TIMESTEP = 512 

    agent = PPO(state_dim=OBS_DIM, action_dim=N_ACTIONS, lr=3e-4, device=device)
    
    # Load the best checkpoint from the survival phase
    checkpoint_path = "/content/checkpoints/ppo_step_49664.pt"
    if Path(checkpoint_path).exists():
        agent.load(checkpoint_path)
        print("Loaded survival checkpoint! Proceeding to attack phase.")
    else:
        print("WARNING: Checkpoint not found. Starting from scratch.")

    env = NodeEnv(bridge_dir="/content/wdb-rl-bot/bridge", K=K)
    env.start()

    try:
        resets = [{"kind": "round_start", "ego_team": 2} for _ in range(K)]
        obs_frame = env.reset(resets)
        current_obs = obs_frame["obs"]

        buffer = RolloutBuffer()
        timestep = 0
        episode_rewards = np.zeros(K)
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
            
            reset_descs = []
            reset_needed = False
            for i in range(K):
                if dones[i]:
                    reset_descs.append({"kind": "round_start", "ego_team": 2})
                    reset_needed = True
                    
                    all_ep_rewards.append(episode_rewards[i])
                    if len(all_ep_rewards) > 100:
                        all_ep_rewards.pop(0)
                        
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
                agent.update(buffer)
                os.makedirs("/content/checkpoints", exist_ok=True)
                # Save with a new prefix to show it's the attack phase
                agent.save(f"/content/checkpoints/ppo_attack_{timestep}.pt")

        print("Attack training finished.")

    except Exception as e:
        print(f"Error during training: {e}")
    finally:
        env.close()

if __name__ == "__main__":
    train()
