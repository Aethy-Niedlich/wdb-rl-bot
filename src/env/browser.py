"""
Playwright environment for WDB.
Launches a headless Chromium browser, injects a Box2D hook to read physics state,
handles the guest login screen (two-step modal), and provides methods to step the environment.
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
        self.desync_threshold = 10

    async def start(self):
        self.playwright = await async_playwright().start()
        
        self.browser = await self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--no-sandbox",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows",
                "--disable-gpu"
            ]
        )
        self.page = await self.browser.new_page()
        
        # Inject hooks before navigating
        await self._inject_hooks()
        
        logger.info(f"Navigating to room...")
        await self.page.goto(self.room_url)
        
        # --- Handle the Two-Step Guest Login ---
        logger.info("Waiting for room to load...")
        await self.page.wait_for_timeout(3000) # Wait for main menu assets
        
        try:
            # Step 1: Main menu login button
            if await self.page.is_visible("text='Play without an account'"):
                await self.page.click("text='Play without an account'")
                logger.info("Clicked main menu 'Play without an account'")
            elif await self.page.is_visible("text='Play as Guest'"):
                await self.page.click("text='Play as Guest'")
                logger.info("Clicked main menu 'Play as Guest'")

            # Wait for the Guest Settings modal to appear
            await self.page.wait_for_timeout(1500)

            # Step 2: Guest Settings modal button
            if await self.page.is_visible("text='Play as Guest'"):
                await self.page.click("text='Play as Guest'")
                logger.info("Clicked Guest Settings 'Play as Guest'")
                
        except Exception as e:
            logger.warning(f"Error during login sequence: {e}")
            
        # Wait for the game canvas to actually load
        logger.info("Waiting for game canvas to initialize...")
        await self.page.wait_for_timeout(4000)
        logger.info("Browser env started and Box2D hooks injected.")

    async def _inject_hooks(self):
        """
        Injects a JavaScript payload that wraps b2World.prototype.Step.
        Uses setInterval to wait for b2World to be defined asynchronously.
        """
        js_code = """
        window.__wdb_state = { tick: 0, bodies: [], ropes: [] };
        
        // Poll for b2World existence (Bonk.io loads scripts asynchronously)
        const hookInterval = setInterval(() => {
            if (typeof b2World !== 'undefined') {
                clearInterval(hookInterval);
                console.log("Box2D found! Hooking Step function...");
                
                const originalStep = b2World.prototype.Step;
                b2World.prototype.Step = function(dt, velocityIterations, positionIterations) {
                    originalStep.call(this, dt, velocityIterations, positionIterations);
                    
                    let state = { tick: window.__wdb_state.tick++, bodies: [], ropes: [] };
                    
                    // Extract Bodies
                    for (let b = this.GetBodyList(); b; b = b.GetNext()) {
                        if (!b.IsActive()) continue;
                        let pos = b.GetPosition();
                        let vel = b.GetLinearVelocity();
                        let radius = null;
                        if (b.GetFixtureList()) {
                            let shape = b.GetFixtureList().GetShape();
                            if (shape && shape.GetRadius) {
                                radius = shape.GetRadius();
                            }
                        }
                        state.bodies.push([b.GetUserData(), pos.x, pos.y, vel.x, vel.y, radius]);
                    }
                    
                    // Extract Ropes
                    for (let j = this.GetJointList(); j; j = j.GetNext()) {
                        if (j.GetType() === 3) { // e_distanceJoint
                            state.ropes.push([3, j.GetBodyA().GetUserData(), j.GetBodyB().GetUserData(), j.GetLength()]);
                        }
                    }
                    
                    window.__wdb_state = state;
                };
            }
        }, 100); // Check every 100ms
        """
        await self.page.add_init_script(js_code)

    async def get_state(self) -> dict:
        """Fetches the current physics state from the browser."""
        state = await self.page.evaluate("() => window.__wdb_state")
        
        if self.last_tick != -1:
            tick_delta = state["tick"] - self.last_tick
            if tick_delta > self.desync_threshold:
                logger.warning(f"Desync detected! Jumped {tick_delta} ticks.")
        
        self.last_tick = state["tick"]
        return state

    async def send_action(self, action_mask: dict):
        """Sends keyboard inputs to the browser."""
        keys = {"left": "KeyA", "right": "KeyD", "up": "KeyW", "down": "KeyS", "grapple": "KeyT"}
        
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
