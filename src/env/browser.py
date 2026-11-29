"""
Playwright environment for WDB.
Targets the correct 'gameframe' iframe, dismisses cookie banners, and handles login.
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
            args=[
                "--no-sandbox",
                "--disable-gpu",
                "--use-gl=swiftshader",
                "--enable-webgl",
                "--disable-blink-features=AutomationControlled"
            ]
        )
        
        context = await self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 720}
        )
        self.page = await context.new_page()
        
        await self.page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            window.chrome = { runtime: {} };
        """)
        
        await self._inject_hooks()
        
        logger.info(f"Navigating to {self.room_url}...")
        await self.page.goto(self.room_url)
        
        logger.info("Waiting for iframe to load...")
        await self.page.wait_for_timeout(6000) 
        
        # --- NEW: Dismiss Cookie Banner ---
        logger.info("Attempting to dismiss cookie banner...")
        try:
            # Try clicking the OK button first
            ok_btn = self.page.get_by_text("OK", exact=True)
            if await ok_btn.count() > 0:
                await ok_btn.first.click(timeout=2000)
                logger.info("Clicked cookie banner OK button.")
            else:
                # If we can't find it, nuke any element containing cookie text
                await self.page.evaluate("""
                    const elements = Array.from(document.querySelectorAll('div, section'));
                    const banner = elements.find(el => el.innerText && el.innerText.includes('Cookies and other technologies'));
                    if (banner) banner.remove();
                """)
                logger.info("Removed cookie banner via DOM injection.")
        except Exception as e:
            logger.warning(f"Cookie dismissal failed or timed out: {e}")

        game_frame = None
        for frame in self.page.frames:
            if "gameframe" in frame.url:
                game_frame = frame
                break
                
        if not game_frame:
            logger.error("Could not find the 'gameframe' iframe.")
            await self.page.screenshot(path="debug_iframe_fail.png")
        else:
            logger.info("Found gameframe! Attempting login sequence...")
            try:
                # Step 1: Main menu button
                btn_main = game_frame.get_by_text("Play as Guest", exact=False).first
                await btn_main.click(force=True)
                logger.info("Clicked Step 1: Main menu button.")
                
                await self.page.wait_for_timeout(1800)
                
                # Step 2: Modal button
                btn_modal = game_frame.get_by_text("Play as Guest", exact=False).last
                await btn_modal.click(force=True)
                logger.info("Clicked Step 2: Modal button.")
                
            except Exception as e:
                logger.error(f"Error during login sequence: {e}")
                await self.page.screenshot(path="debug_login_error.png")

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
