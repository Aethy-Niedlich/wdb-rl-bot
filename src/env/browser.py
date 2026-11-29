"""
Playwright environment for WDB.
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
                "--disable-gpu",
                "--use-gl=swiftshader", # Forces software WebGL rendering on Kaggle
                "--enable-webgl"
            ]
        )
        
        # Create a context with a real User-Agent to avoid "headless" bot detection
        context = await self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 720}
        )
        self.page = await context.new_page()
        
        await self._inject_hooks()
        
        logger.info(f"Navigating to room...")
        await self.page.goto(self.room_url)
        
        # --- Handle the Two-Step Guest Login ---
        logger.info("Waiting for room to load...")
        await self.page.wait_for_timeout(5000) # Give Kaggle CPU time to load assets
        
        # Take a screenshot in case it fails
        await self.page.screenshot(path="/kaggle/working/debug_step1.png")
        
        try:
            # Playwright's locator waits up to 5s for the element to exist
            btn_main = self.page.get_by_text("Play without an account", exact=False)
            if await btn_main.count() > 0:
                await btn_main.first.click()
                logger.info("Clicked Step 1: 'Play without an account'")
            else:
                btn_main = self.page.get_by_text("Play as Guest", exact=False)
                await btn_main.first.click()
                logger.info("Clicked Step 1: 'Play as Guest'")

            # Wait for the Guest Settings modal
            await self.page.wait_for_timeout(2000)
            await self.page.screenshot(path="/kaggle/working/debug_step2.png")
            
            # The second button is also "Play as Guest", usually inside the modal
            btn_modal = self.page.get_by_text("Play as Guest", exact=True)
            if await btn_modal.count() > 0:
                await btn_modal.last.click()
                logger.info("Clicked Step 2: 'Play as Guest' modal button")
                
        except Exception as e:
            logger.warning(f"Error during login sequence: {e}")
            
        logger.info("Waiting for game canvas to initialize...")
        await self.page.wait_for_timeout(5000)
        await self.page.screenshot(path="/kaggle/working/debug_step3.png")
        logger.info("Browser env started and Box2D hooks injected.")

    async def _inject_hooks(self):
        js_code = """
        window.__wdb_state = { tick: 0, bodies: [], ropes: [] };
        const hookInterval = setInterval(() => {
            if (typeof b2World !== 'undefined') {
                clearInterval(hookInterval);
                console.log("Box2D found! Hooking Step function...");
                const originalStep = b2World.prototype.Step;
                b2World.prototype.Step = function(dt, velocityIterations, positionIterations) {
                    originalStep.call(this, dt, velocityIterations, positionIterations);
                    let state = { tick: window.__wdb_state.tick++, bodies: [], ropes: [] };
                    for (let b = this.GetBodyList(); b; b = b.GetNext()) {
                        if (!b.IsActive()) continue;
                        let pos = b.GetPosition();
                        let vel = b.GetLinearVelocity();
                        let radius = null;
                        if (b.GetFixtureList()) {
                            let shape = b.GetFixtureList().GetShape();
                            if (shape && shape.GetRadius) radius = shape.GetRadius();
                        }
                        state.bodies.push([b.GetUserData(), pos.x, pos.y, vel.x, vel.y, radius]);
                    }
                    for (let j = this.GetJointList(); j; j = j.GetNext()) {
                        if (j.GetType() === 3) {
                            state.ropes.push([3, j.GetBodyA().GetUserData(), j.GetBodyB().GetUserData(), j.GetLength()]);
                        }
                    }
                    window.__wdb_state = state;
                };
            }
        }, 100);
        """
        await self.page.add_init_script(js_code)

    async def get_state(self) -> dict:
        state = await self.page.evaluate("() => window.__wdb_state")
        self.last_tick = state["tick"]
        return state

    async def send_action(self, action_mask: dict):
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
