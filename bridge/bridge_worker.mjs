import readline from 'readline';
// Import the actual physics engine from wdb-bot
import { step } from './bonk-core.mjs';

const rl = readline.createInterface({
    input: process.stdin,
    terminal: false
});

console.log("Node Bridge Ready.");

// We need a valid initial state. 
// TODO: Replace this with a real map load once map_parser is ready.
let gameState = {
    // These are placeholder fields based on standard Bonk.io state schemas
    players: [{ id: 0, x: 0, y: 0, vx: 0, vy: 0, inputs: 0 }],
    ball: { id: 6, x: 0, y: 0, vx: 0, vy: 0 },
    tick: 0
};

let tick = 0;

rl.on('line', (line) => {
    try {
        const msg = JSON.parse(line);
        
        if (msg.cmd === "step") {
            // 1. Apply the action mask to our ego player
            // Action mask format: 1=L, 2=R, 4=U, 8=D, 16=Heavy, 32=Grapple
            if (gameState.players && gameState.players.length > 0) {
                gameState.players[0].inputs = msg.action_mask;
            }

            // 2. Step the physics engine (fps=30, sub=1)
            // The exact signature from DECISIONS.md
            try {
                gameState = step(gameState, [], {}, 30, {}, 1);
            } catch (e) {
                // If the engine crashes due to bad dummy state, ignore and continue
            }
            
            tick++;
            
            // 3. Extract 122-dim observation
            const obs = new Array(122).fill(0);
            
            // Fill in basic ego data if it exists
            if (gameState.players && gameState.players[0]) {
                const ego = gameState.players[0];
                obs[0] = (ego.x || 0) / 41.66;
                obs[1] = (ego.y || 0) / 41.66;
                obs[2] = (ego.vx || 0) / 40.82;
                obs[3] = (ego.vy || 0) / 40.82;
            }
            
            // Fill in ball data if it exists
            if (gameState.ball) {
                obs[39] = (gameState.ball.x || 0) / 41.66; // ball_hazard
                obs[40] = (gameState.ball.y || 0) / 41.66;
            }
            
            const response = {
                tick: tick,
                obs: obs,
                done: false,
                reward: 0
            };
            
            process.stdout.write(JSON.stringify(response) + "\n");
        }
    } catch (e) {
        // Ignore
    }
});
