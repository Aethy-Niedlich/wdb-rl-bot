"""
Live Evaluation Script.
Loads a trained BC model and connects to a live Bonk.io room via Playwright.
"""

import asyncio
import torch
import logging
import sys
import os
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from src.env.browser import BrowserEnv
from src.env.observation import ObservationBuilder
from src.agent.model import WDBPolicy

logger = logging.getLogger(__name__)

def id_to_action_dict(action_id: int) -> dict:
    return {
        "left": bool(action_id & 1),
        "right": bool(action_id & 2),
        "up": bool(action_id & 4),
        "down": bool(action_id & 8),
        "grapple": bool(action_id & 32)
    }

async def run_live_bot(room_url: str, model_path: str, max_seconds: int = 60):
    device = torch.device("cpu")
    model = WDBPolicy(obs_dim=122, vocab_size=32).to(device)
    if Path(model_path).exists():
        model.load_state_dict(torch.load(model_path, map_location=device))
        print(f"Loaded model from {model_path}", flush=True)
    model.eval()
    
    obs_builder = ObservationBuilder()
    env = BrowserEnv(room_url=room_url, headless=True)
    await env.start()
    
    os.makedirs("match_screenshots", exist_ok=True)
    
    try:
        print("Bot is running! Recording match...", flush=True)
        last_processed_tick = -1
        start_time = time.time()
        
        while True:
            # Safety timeout: Quit after X seconds even if ticks aren't advancing
            if time.time() - start_time > max_seconds:
                print(f"Timeout reached ({max_seconds}s). Stopping.", flush=True)
                break

            state = await env.get_state()
            
            if state["tick"] > last_processed_tick:
                last_processed_tick = state["tick"]
                
                tick_data = {
                    "bodies": state.get("bodies", []),
                    "ropes": state.get("ropes", [])
                }
                
                obs = obs_builder.build(tick_data, ego_id=0, ball_id=6)
                obs_tensor = torch.tensor(obs, dtype=torch.float32).unsqueeze(0).to(device)
                
                with torch.no_grad():
                    logits, _ = model(obs_tensor)
                    action_id = torch.argmax(logits, dim=1).item()
                
                await env.send_action(id_to_action_dict(action_id))
                
                if state["tick"] % 150 == 0 and state["tick"] > 0:
                    await env.page.screenshot(path=f"match_screenshots/tick_{state['tick']}.png")
                    print(f"Tick {state['tick']} | Action ID: {action_id} | Screenshot saved.", flush=True)
            
            await asyncio.sleep(0.01)
            
    except Exception as e:
        print(f"Error: {e}", flush=True)
    finally:
        # Always take a final screenshot to see where it ended up
        await env.page.screenshot(path="match_screenshots/final_state.png")
        await env.close()

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", type=str, required=True)
    parser.add_argument("--model", type=str, default="checkpoints/bc_best.pt")
    args = parser.parse_args()
    
    asyncio.run(run_live_bot(args.url, args.model))
