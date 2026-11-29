"""
Live Evaluation Script.
Loads a trained BC model and connects to a live Bonk.io room via Playwright.
"""

import asyncio
import torch
import logging
import sys
import os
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

async def run_live_bot(room_url: str, model_path: str, max_ticks: int = 900):
    device = torch.device("cpu")
    model = WDBPolicy(obs_dim=122, vocab_size=32).to(device)
    if Path(model_path).exists():
        model.load_state_dict(torch.load(model_path, map_location=device))
        print(f"Loaded model from {model_path}")
    model.eval()
    
    obs_builder = ObservationBuilder()
    env = BrowserEnv(room_url=room_url, headless=True)
    await env.start()
    
    # Create a folder for the screenshots
    os.makedirs("match_screenshots", exist_ok=True)
    
    try:
        print("Bot is running! Recording match...")
        last_processed_tick = -1
        screenshot_counter = 0
        
        while True:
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
                
                # Take a screenshot every 150 ticks (5 seconds)
                if state["tick"] % 150 == 0 and state["tick"] > 0:
                    await env.page.screenshot(path=f"match_screenshots/tick_{state['tick']}.png")
                    print(f"Tick {state['tick']} | Action ID: {action_id} | Screenshot saved.")
                    screenshot_counter += 1
                
                # Stop after max_ticks (default 30 seconds of gameplay)
                if state["tick"] >= max_ticks:
                    print("Match recording finished.")
                    break
            
            await asyncio.sleep(0.01)
            
    except Exception as e:
        print(f"Error: {e}")
    finally:
        await env.close()

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", type=str, required=True)
    parser.add_argument("--model", type=str, default="checkpoints/bc_best.pt")
    args = parser.parse_args()
    
    asyncio.run(run_live_bot(args.url, args.model))
