"""
Playwright environment for WDB.
Uses force-click and iframe traversal to bypass UI overlays.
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

    async def start(self):
        self.playwright = await async_playwright().start()
        
        self.browser = await self.playwright.chromium.launch(
            headless=self.headless,
            args=["--no-sandbox", "--disable-gpu", "--use-gl=swiftshader", "--enable-webgl"]
        )
        
        context = await self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 720}
        )
        self.page = await context.new_page()
        
        await self._inject_hooks()
        
        logger.info(f"Navigating to {self.room_url}...")
        await self.page.goto(self.room_url)
        await self.page.wait_for_timeout(5000)
        
        # Traverse all frames (Bonk.io sometimes puts the UI in an iframe)
        for frame in self.page.frames:
            try:
                # Step 1: Main menu
                if await frame.locator("text='Play without an account'").count() > 0:
                    await frame.locator("text='Play without an account'").first.click(force=True)
                    logger.info("Clicked Step 1: Play without an account")
                elif await frame.locator("text='Play as Guest'").count() > 0:
                    await frame.locator("text='Play as Guest'").first.click(force=True)
                    logger.info("Clicked Step 1: Play as Guest")

                await self.page.wait_for_timeout(2000)
                await self.page.screenshot(path="debug_step2.png")
                
                # Step 2: Modal
                if await frame.locator("text='Play as Guest'").count() > 0:
                    await frame.locator("text='Play as Guest'").last.click(force=True)
                    logger.info("Clicked Step 2: Modal Play as Guest")
            except Exception as e:
                pass # Ignore if this frame is cross-origin or restricted

        logger.info("Waiting for canvas...")
        await self.page.wait_for_timeout(5000)
        await self.page.screenshot(path="debug_step3.png")

    async def _inject_hooks(self):
        js_code = """
        window.__wdb_state = { tick: 0, bodies: [], ropes: [] };
        const hookInterval = setInterval(() => {
            if (typeof b2World !== 'undefined') {
                clearInterval(hookInterval);
                const originalStep = b2World.prototype.Step;
                b2World.prototype.Step = function(dt, velocityIterations, positionIterations) {
                    originalStep.call(this, dt, velocityIterations, positionIterations);
                    let state = { tick: window.__wdb_state.tick++, bodies: [], ropes: [] };
                    for (let b = this.GetBodyList(); b; b = b.GetNext()) {
                        if (!b.IsActive()) continue;
                        let pos = b.GetPosition(); let vel = b.GetLinearVelocity(); let radius = null;
                        if (b.GetFixtureList()) { let shape = b.GetFixtureList().GetShape(); if (shape && shape.GetRadius) radius = shape.GetRadius(); }
                        state.bodies.push([b.GetUserData(), pos.x, pos.y, vel.x, vel.y, radius]);
                    }
                    for (let j = this.GetJointList(); j; j = j.GetNext()) {
                        if (j.GetType() === 3) { state.ropes.push([3, j.GetBodyA().GetUserData(), j.GetBodyB().GetUserData(), j.GetLength()]); }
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
            if is_pressed: await self.page.keyboard.down(keys[action_name])
            else: await self.page.keyboard.up(keys[action_name])

    async def close(self):
        if self.browser: await self.browser.close()
        if self.playwright: await self.playwright.stop()
