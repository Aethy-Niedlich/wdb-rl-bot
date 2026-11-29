"""
Playwright environment for WDB.
Uses raw JS execution for clicking to bypass DOM overlay issues.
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
                "--use-gl=swiftshader",
                "--enable-webgl"
            ]
        )
        
        context = await self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 720}
        )
        self.page = await context.new_page()
        
        await self._inject_hooks()
        
        logger.info(f"Navigating to room...")
        await self.page.goto(self.room_url)
        
        logger.info("Waiting for room to load...")
        await self.page.wait_for_timeout(5000)
        
        # Use raw JS to click buttons (bypasses Playwright overlay checks)
        logger.info("Attempting login sequence...")
        
        js_click_script = """
        (function() {
            let btns = Array.from(document.querySelectorAll('button, input, div'));
            let target = btns.find(b => b.innerText && b.innerText.includes('Play without an account'));
            if (!target) {
                target = btns.find(b => b.innerText && b.innerText.trim() === 'Play as Guest');
            }
            if (target) {
                target.click();
                return true;
            }
            return false;
        })()
        """
        
        # Step 1: Click main menu login
        clicked1 = await self.page.evaluate(js_click_script)
        if clicked1:
            logger.info("Clicked Step 1: Login button")
        else:
            logger.warning("Could not find Step 1 login button.")

        # Wait for the Guest Settings modal
        await self.page.wait_for_timeout(2500)
        await self.page.screenshot(path="debug_step2.png")
        
        # Step 2: Click the Guest Settings modal button
        clicked2 = await self.page.evaluate(js_click_script)
        if clicked2:
            logger.info("Clicked Step 2: 'Play as Guest' modal button")
        else:
            logger.warning("Could not find Step 2 modal button.")
            
        logger.info("Waiting for game canvas to initialize...")
        await self.page.wait_for_timeout(6000)
        await self.page.screenshot(path="debug_step3.png")
        logger.info("Browser env started.")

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
