import readline from 'readline';
import { Client } from 'bonktools';
import { step } from './bonk-core.mjs';

const rl = readline.createInterface({ input: process.stdin, terminal: false });

// The room URL is passed via command line arguments
const roomUrl = process.argv[2];
let client;

let gameState = {
    players: [],
    ball: { id: 6, x: 30, y: 20, vx: 0, vy: 0 }, // Default center
    tick: 0
};

let tick = 0;
let latestActions = 0; // 6-bit mask for our bot

async function connectToRoom() {
    console.log("Connecting to room via bonktools...");
    client = new Client(roomUrl);
    
    client.on('join', (data) => {
        console.log("Joined room!");
        gameState.players = data.players; // Sync real players
    });

    client.on('tick', (data) => {
        // Update ball and opponent positions from the live server
        if (data.ball) gameState.ball = data.ball;
        if (data.players) gameState.players = data.players;
        
        // Send our bot's current input to the server
        client.sendInput(latestActions);
    });
    
    await client.connect();
}

// Start connection
connectToRoom().catch(err => {
    console.error("Failed to connect:", err);
    process.exit(1);
});

rl.on('line', (line) => {
    try {
        const msg = JSON.parse(line);
        
        if (msg.cmd === "step") {
            latestActions = msg.action_mask; // Store action for next network tick
            
            if (gameState.players && gameState.players.length > 0) {
                gameState.players[0].inputs = latestActions;
            }

            try {
                // Step the physics engine
                gameState = step(gameState, [], {}, 30, {}, 1);
            } catch (e) {
                // Ignore engine crashes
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
    } catch (e) {}
});
