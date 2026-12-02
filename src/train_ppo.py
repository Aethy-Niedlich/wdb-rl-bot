import sys
import os
import torch
import numpy as np
from pathlib import Path

sys.path.append("/content/wdb-rl-bot")
from src.env.node_env import NodeEnv
from src.agent.ppo import PPO, RolloutBuffer

def train():
    print("=== Starting PPO Training (Safe Attack Phase) ===")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    K = 4
    OBS_DIM = 122
    N_ACTIONS = 32
    MAX_STEPS = 50000       
    UPDATE_TIMESTEP = 512 

    agent = PPO(state_dim=OBS_DIM, action_dim=N_ACTIONS, lr=3e-4, device=device)
    
    checkpoint_path = "/content/checkpoints/ppo_pure_49664.pt"
    if Path(checkpoint_path).exists():
        agent.load(checkpoint_path)
        print("Loaded pure attack checkpoint! Proceeding to safe attack phase.")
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
        
        wins = 0
        deaths = 0
        timeouts = 0
        episodes_finished = 0
        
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
            truncated = step_frame["truncated"]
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
                    episodes_finished += 1
                    
                    # FIXED CLASSIFIER: Check death first, then win, then timeout
                    if rewards[i] <= -9.0:
                        deaths += 1
                        outcome = "DEATH"
                    elif rewards[i] >= 90.0:
                        wins += 1
                        outcome = "WIN"
                    elif truncated[i] == 1:
                        timeouts += 1
                        outcome = "TIMEOUT"
                    else:
                        outcome = "UNKNOWN"
                    
                    all_ep_rewards.append(episode_rewards[i])
                    if len(all_ep_rewards) > 100:
                        all_ep_rewards.pop(0)
                        
                    avg_reward = np.mean(all_ep_rewards) if all_ep_rewards else 0.0
                    print(f"Step {timestep} | Env {i} {outcome}. Ep Reward: {episode_rewards[i]:.2f} | Avg: {avg_reward:.2f}")
                    
                    episode_rewards[i] = 0 
                else:
                    reset_descs.append(None)
                    
            if reset_needed:
                reset_frame = env.reset(reset_descs)
                for i in range(K):
                    if dones[i]:
                        current_obs[i] = reset_frame["obs"][i]

            if timestep % 5000 == 0:
                print("\n" + "="*40)
                print(f"SUMMARY AT STEP {timestep}")
                print(f"Episodes Finished: {episodes_finished}")
                print(f"Wins:   {wins} ({wins/max(1,episodes_finished)*100:.1f}%)")
                print(f"Deaths: {deaths} ({deaths/max(1,episodes_finished)*100:.1f}%)")
                print(f"Timeouts: {timeouts} ({timeouts/max(1,episodes_finished)*100:.1f}%)")
                print(f"Overall Avg Reward: {np.mean(all_ep_rewards):.2f}")
                print("="*40 + "\n")
                wins, deaths, timeouts, episodes_finished = 0, 0, 0, 0

            if timestep % UPDATE_TIMESTEP == 0:
                agent.update(buffer)
                os.makedirs("/content/checkpoints", exist_ok=True)
                agent.save(f"/content/checkpoints/ppo_safe_{timestep}.pt")

        print("Safe attack training finished.")

    except Exception as e:
        print(f"Error during training: {e}")
    finally:
        env.close()

if __name__ == "__main__":
    train()
