"""
Playwright environment for WDB.
Launches a headless Chromium browser, injects a Box2D hook to read physics state,
and provides methods to step the environment and send keyboard actions.
"""

import asyncio
import logging
from playwright.async_api import async_playwright

logger = logging.getLogger(__name__)

class BrowserEnv:
    def __init__(self, room_url: str, headless: bool = True):
        self.room_url = room_url
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.page = None
        self.last_tick = -1
        self.desync_threshold = 10 # Max ticks to fall behind before error

    async def start(self):
        self.playwright = await async_playwright().start()
        
        # We launch with flags to prevent background tab throttling (critical for Kaggle/Colab)
        self.browser = await self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--no-sandbox",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows",
                "--disable-gpu" # Helpful for headless
            ]
        )
        self.page = await self.browser.new_page()
        
        # We MUST inject the hook before the page loads its scripts.
        # add_init_script ensures our hook runs before the game logic starts.
        await self._inject_hooks()
        
        logger.info(f"Navigating to {self.room_url}...")
        await self.page.goto(self.room_url)
        
        # Wait for the game canvas/engine to initialize (adjust timeout as needed)
        await self.page.wait_for_timeout(5000)
        logger.info("Browser env started and Box2D hooks injected.")

    async def _inject_hooks(self):
        """
        Injects a JavaScript payload that wraps b2World.prototype.Step.
        Captures state into window.__wdb_state on every physics tick.
        """
        js_code = """
        window.__wdb_state = { tick: 0, bodies: [], ropes: [] };
        
        // We wait for the window to load to ensure b2World is defined
        window.addEventListener('load', () => {
            if (typeof b2World === 'undefined') {
                console.error("b2World not found. Cannot hook.");
                return;
            }
            
            const originalStep = b2World.prototype.Step;
            b2World.prototype.Step = function(dt, velocityIterations, positionIterations) {
                // Call the original physics step
                originalStep.call(this, dt, velocityIterations, positionIterations);
                
                // Extract state
                let state = { tick: window.__wdb_state.tick++, bodies: [], ropes: [] };
                
                // 1. Extract Bodies (Players and Ball)
                for (let b = this.GetBodyList(); b; b = b.GetNext()) {
                    if (!b.IsActive()) continue;
                    
                    let pos = b.GetPosition();
                    let vel = b.GetLinearVelocity();
                    let radius = null;
                    
                    // Try to get radius from the fixture
                    if (b.GetFixtureList()) {
                        let shape = b.GetFixtureList().GetShape();
                        if (shape && shape.GetRadius) {
                            radius = shape.GetRadius();
                        }
                    }
                    
                    // Format: [id, x, y, vx, vy, radius]
                    // Note: UserData usually holds the entity ID in Bonk.io
                    state.bodies.push([b.GetUserData(), pos.x, pos.y, vel.x, vel.y, radius]);
                }
                
                // 2. Extract Joints (Grapple Ropes)
                for (let j = this.GetJointList(); j; j = j.GetNext()) {
                    // e_distanceJoint = 3 in Box2D
                    if (j.GetType() === 3) {
                        let length = j.GetLength();
                        let bodyA = j.GetBodyA().GetUserData();
                        let bodyB = j.GetBodyB().GetUserData();
                        // Format: [type, bodyA_id, bodyB_id, length]
                        state.ropes.push([3, bodyA, bodyB, length]);
                    }
                }
                
                window.__wdb_state = state;
            };
        });
        """
        await self.page.add_init_script(js_code)

    async def get_state(self) -> dict:
        """Fetches the current physics state from the browser."""
        state = await self.page.evaluate("() => window.__wdb_state")
        
        # Desync check
        if self.last_tick != -1:
            tick_delta = state["tick"] - self.last_tick
            if tick_delta > self.desync_threshold:
                logger.warning(f"Desync detected! Jumped {tick_delta} ticks.")
            elif tick_delta == 0:
                logger.debug("No tick advance.")
        
        self.last_tick = state["tick"]
        return state

    async def send_action(self, action_mask: dict):
        """
        Sends keyboard inputs to the browser.
        action_mask format: {"left": bool, "right": bool, "up": bool, "down": bool, "grapple": bool}
        """
        keys = {
            "left": "KeyA",
            "right": "KeyD",
            "up": "KeyW",
            "down": "KeyS",
            "grapple": "KeyT"
        }
        
        # Note: Playwright keyboard.down/up is slow (IPC overhead).
        # Once the input array is found (see DECISIONS.md Phase 4), we will replace this
        # with a direct JS injection to modify the input state instantly.
        for action_name, is_pressed in action_mask.items():
            key_code = keys.get(action_name)
            if not key_code: continue
            
            if is_pressed:
                await self.page.keyboard.down(key_code)
            else:
                await self.page.keyboard.up(key_code)

    async def close(self):
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

# Example usage loop (for testing later)
async def main():
    env = BrowserEnv(room_url="https://bonk.io/", headless=False) # Headless=False for visual debugging
    await env.start()
    
    try:
        for _ in range(10):
            state = await env.get_state()
            print(f"Tick: {state['tick']} | Bodies: {len(state['bodies'])}")
            await asyncio.sleep(1/30)
    finally:
        await env.close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
