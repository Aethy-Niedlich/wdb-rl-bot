import readline from 'readline';

// Dynamic import to catch errors gracefully
let step;
try {
    const engine = await import('./bonk-core.mjs');
    step = engine.step;
    console.log("Node Bridge Ready. Engine loaded.");
} catch (e) {
    console.error("FAILED TO LOAD bonk-core.mjs:", e.message);
    process.exit(1); // Force exit so Python sees the error
}

const rl = readline.createInterface({
    input: process.stdin,
    terminal: false
});

let gameState = {
    players: [{ id: 0, x: 0, y: 0, vx: 0, vy: 0, inputs: 0 }],
    ball: { id: 6, x: 0, y: 0, vx: 0, vy: 0 },
    tick: 0
};

let tick = 0;

rl.on('line', (line) => {
    try {
        const msg = JSON.parse(line);
        
        if (msg.cmd === "step") {
            if (gameState.players && gameState.players.length > 0) {
                gameState.players[0].inputs = msg.action_mask;
            }

            try {
                // If the engine expects a specific structure, this might throw
                gameState = step(gameState, [], {}, 30, {}, 1);
            } catch (e) {
                console.error("Engine step failed:", e.message);
                // Do not exit, just return a dummy response to keep Python alive
            }
            
            tick++;
            const obs = new Array(122).fill(0);
            
            if (gameState.players && gameState.players[0]) {
                const ego = gameState.players[0];
                obs[0] = (ego.x || 0) / 41.66;
                obs[1] = (ego.y || 0) / 41.66;
                obs[2] = (ego.vx || 0) / 40.82;
                obs[3] = (ego.vy || 0) / 40.82;
            }
            
            if (gameState.ball) {
                obs[39] = (gameState.ball.x || 0) / 41.66;
                obs[40] = (gameState.ball.y || 0) / 41.66;
            }
            
            const response = { tick: tick, obs: obs, done: false, reward: 0 };
            process.stdout.write(JSON.stringify(response) + "\n");
        }
    } catch (e) {
        // Ignore parse errors
    }
});
