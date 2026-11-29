"""
Live Evaluation Script.
Loads a trained BC model and connects to a live Bonk.io room via Playwright.
"""

import asyncio
import torch
import logging
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from src.env.browser import BrowserEnv
from src.env.observation import ObservationBuilder
from src.agent.model import WDBPolicy

logger = logging.getLogger(__name__)

def id_to_action_dict(action_id: int) -> dict:
    """Converts a discrete action ID (0-31) back to a dictionary of key presses."""
    return {
        "left": bool(action_id & 1),
        "right": bool(action_id & 2),
        "up": bool(action_id & 4),
        "down": bool(action_id & 8),
        "grapple": bool(action_id & 32)
    }

async def run_live_bot(room_url: str, model_path: str):
    # 1. Load Model
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = WDBPolicy(obs_dim=122, vocab_size=32).to(device)
    if Path(model_path).exists():
        model.load_state_dict(torch.load(model_path, map_location=device))
        print(f"Loaded model from {model_path}")
    else:
        print(f"WARNING: Model not found at {model_path}. Using random weights.")
    model.eval()
    
    obs_builder = ObservationBuilder()
    
    # 2. Start Environment
    env = BrowserEnv(room_url=room_url, headless=True)
    await env.start()
    
    try:
        print("Bot is running! Watching for game ticks...")
        last_processed_tick = -1
        
        while True:
            # Get state from browser
            state = await env.get_state()
            
            # Only act if the tick has advanced (roughly 30 times per second)
            if state["tick"] > last_processed_tick:
                last_processed_tick = state["tick"]
                
                # Format state for the ObservationBuilder
                # The JS hook outputs 'bodies' and 'ropes', which matches the JSONL format exactly!
                tick_data = {
                    "bodies": state.get("bodies", []),
                    "ropes": state.get("ropes", [])
                }
                
                # Build 122-dim observation
                obs = obs_builder.build(tick_data, ego_id=0, ball_id=6)
                
                # Convert to tensor
                obs_tensor = torch.tensor(obs, dtype=torch.float32).unsqueeze(0).to(device)
                
                # Predict action
                with torch.no_grad():
                    logits, _ = model(obs_tensor)
                    action_id = torch.argmax(logits, dim=1).item()
                
                # Send to browser
                action_dict = id_to_action_dict(action_id)
                await env.send_action(action_dict)
                
                if state["tick"] % 30 == 0:
                    print(f"Tick {state['tick']} | Action ID: {action_id}")
            
            # Sleep just a tiny bit to prevent CPU pegging
            await asyncio.sleep(0.01)
            
    except KeyboardInterrupt:
        print("Stopping bot...")
    finally:
        await env.close()

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", type=str, required=True, help="Bonk.io room URL")
    parser.add_argument("--model", type=str, default="checkpoints/bc_best.pt", help="Path to model checkpoint")
    args = parser.parse_args()
    
    asyncio.run(run_live_bot(args.url, args.model))
