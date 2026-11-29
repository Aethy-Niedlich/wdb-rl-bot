import readline from 'readline';
import { BonkSession } from 'bonktools';
import { step } from './bonk-core.mjs';

const rl = readline.createInterface({ input: process.stdin, terminal: false });

const roomUrl = process.argv[2];
let session;

let gameState = {
    players: [],
    ball: { id: 6, x: 30, y: 20, vx: 0, vy: 0 },
    tick: 0
};

let tick = 0;
let latestActions = 0;

async function connectToRoom() {
    console.log("Connecting to room via bonktools...");
    
    // Create a guest session
    session = new BonkSession({
        auth: { type: 'guest', guestName: 'WDBBot' }
    });
    
    // Join the room (roomUrl is the full share link)
    const room = await session.joinRoom(roomUrl);
    
    console.log("Joined room!");
    gameState.players = room.players || [];
    
    // Listen for game state updates
    room.on('tick', (data) => {
        if (data.ball) gameState.ball = data.ball;
        if (data.players) gameState.players = data.players;
        
        // Send our bot's current input to the server
        room.sendInput(latestActions);
    });
    
    room.on('disconnect', () => {
        console.error("Disconnected from room.");
    });
}

connectToRoom().catch(err => {
    console.error("Failed to connect:", err.message);
    process.exit(1);
});

rl.on('line', (line) => {
    try {
        const msg = JSON.parse(line);
        
        if (msg.cmd === "step") {
            latestActions = msg.action_mask;
            
            if (gameState.players && gameState.players.length > 0) {
                gameState.players[0].inputs = latestActions;
            }

            try {
                gameState = step(gameState, [], {}, 30, {}, 1);
            } catch (e) {}
            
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
