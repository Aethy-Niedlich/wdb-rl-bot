import readline from 'readline';

// Setup standard input reading
const rl = readline.createInterface({
    input: process.stdin,
    terminal: false
});

// Initialize the physics engine (placeholder for bonk-core.mjs)
let tick = 0;

console.log("Node Bridge Ready.");

// Listen for actions from Python
rl.on('line', (line) => {
    try {
        const msg = JSON.parse(line);
        
        if (msg.cmd === "step") {
            // 1. Apply action (msg.action_id)
            // 2. Step the physics engine
            tick++;
            
            // 3. Generate a dummy 122-dim observation array
            const obs = new Array(122).fill(0);
            
            // 4. Send back to Python
            const response = {
                tick: tick,
                obs: obs,
                done: false,
                reward: 0
            };
            
            // Using process.stdout.write for fast IPC
            process.stdout.write(JSON.stringify(response) + "\n");
        }
    } catch (e) {
        // Ignore parse errors from startup logs
    }
});
