# WDB RL Bot

Reinforcement Learning bot for Bonk.io Weird Death Ball (WDB), trained on Kaggle/Colab and running headless via Playwright.

## Pipeline
1. **Data Collection:** wdb-tool JSONL logs (per-tick states, actions, grapple events).
2. **Behavior Cloning (BC):** Imitate the recorder.
3. **DAgger:** Fix compounding errors by labeling student states with the teacher.
4. **PPO Curriculum:** Fine-tune against an opponent ladder (Dummy -> Rule-Based -> Self-Play).

## Repository Structure
- `src/data/` - Parsing and processing wdb-tool JSONL files.
- `src/env/` - Playwright browser environment and Box2D hook.
- `src/agent/` - PyTorch models (MLP, BC, DAgger, PPO).
- `notebooks/` - Kaggle/Colab setup scripts.

## Notes & Leads
- Opponent inputs may be extractable via breakpoints on grapple creation in `alpha2s.js` (credit: Qwen). This is deferred to Phase 4.
