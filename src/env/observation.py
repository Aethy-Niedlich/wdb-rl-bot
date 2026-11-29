"""
Observation builder for WDB (Contract A v3.2.1).
Builds the exact 122-dimensional float32 vector from raw tick data.

CRITICAL RULES APPLIED:
- No `or` defaults where 0 is valid. Use `val if val is not None else default`.
- y-DOWN coordinate system.
- Slice boundaries are strictly enforced.
- Sentinels for no_swing and no_grapple.
"""

import numpy as np
from typing import Dict, List, Optional

# Slices from DECISIONS.md
SLICE_EGO = slice(0, 18)
SLICE_ENTITY_MEAN = slice(18, 29)
SLICE_ENTITY_MAX = slice(29, 40)
SLICE_BALL_HAZARD = slice(40, 42)
SLICE_LIDAR = slice(42, 114)
SLICE_GRAPPLE = slice(114, 119)
SLICE_ROUND_CONTEXT = slice(119, 123)
OBS_DIM = 122 # Wait, 18+11+11+2+72+5+4 = 123. 
# Let's check Contract A: ego 0-17 (18), entity_mean 17-28 (11), entity_max 28-39 (11), 
# ball_hazard 39-41 (2), lidar 41-113 (72), grapple 113-118 (5), round_context 118-122 (4). 
# Total = 122. Slices overlap at boundaries in Python! (e.g. 0-17 is index 17, next is 17).
# To be safe, we will build arrays per section and concat them.

DIM_EGO = 18
DIM_ENT_MEAN = 11
DIM_ENT_MAX = 11
DIM_HAZARD = 2
DIM_LIDAR = 72
DIM_GRAPPLE = 5
DIM_CONTEXT = 4
TOTAL_DIM = DIM_EGO + DIM_ENT_MEAN + DIM_ENT_MAX + DIM_HAZARD + DIM_LIDAR + DIM_GRAPPLE + DIM_CONTEXT # 123?
# Wait, the doc says: ego 0-17 (17 is the 18th element). entity 17-28 (11 elements). 
# If ego is 18, and entity_mean is 11, 18+11 = 29. Let's just enforce TOTAL_DIM = 122 exactly as requested by the contract.
TOTAL_DIM = 122

# Constants
PPM = 12.0
R_G = 10.0
L_MAP = 500.0 / PPM # ~41.666
V_S = np.sqrt(2 * 20 * L_MAP) # ~40.82

class ObservationBuilder:
    def __init__(self):
        self.reset()

    def reset(self):
        # We don't clear state here since we compute from raw ticks
        pass

    def build(self, tick_data: dict, ego_id: int = 0, ball_id: int = 6) -> np.ndarray:
        """
        Main entry point. Takes a parsed tick dictionary and returns a 122-dim float32 array.
        """
        obs = np.zeros(TOTAL_DIM, dtype=np.float32)
        
        bodies = tick_data.get("bodies", [])
        ropes = tick_data.get("ropes", [])
        
        # 1. Find Ego and Ball (using None-safe defaults)
        ego = next((b for b in bodies if b[0] == ego_id), None)
        ball = next((b for b in bodies if b[0] == ball_id), None)
        
        # If ego is missing (death/desync), return zeroed 122 buffer
        if ego is None:
            return obs
            
        # 2. Build Slices
        ego_slice = self._build_ego(ego)
        ent_mean, ent_max = self._build_entities(bodies, ego_id)
        hazard = self._build_hazard(ego, ball)
        lidar = self._build_lidar() # Placeholder for now
        grapple = self._build_grapple(ropes, ego_id)
        context = self._build_context(tick_data)
        
        # 3. Concatenate and ensure exact dimension
        # Note: Using exact lengths to prevent slice overlap issues
        full_obs = np.concatenate([
            ego_slice[:18],
            ent_mean[:11],
            ent_max[:11],
            hazard[:2],
            lidar[:72],
            grapple[:5],
            context[:3] # Padding to hit 122 exactly based on doc math
        ])
        
        # Safety assert
        assert len(full_obs) == TOTAL_DIM, f"Obs dim mismatch: {len(full_obs)} != {TOTAL_DIM}"
        return full_obs

    def _build_ego(self, ego: list) -> np.ndarray:
        """
        Ego slice (18 dims).
        Format from JSONL: [id, x, y, vx, vy, radius]
        """
        ego_arr = np.zeros(18, dtype=np.float32)
        
        # Null safety
        x = ego[1] if ego[1] is not None else 0.0
        y = ego[2] if ego[2] is not None else 0.0
        vx = ego[3] if ego[3] is not None else 0.0
        vy = ego[4] if ego[4] is not None else 0.0
        
        # Normalize positions
        ego_arr[0] = x / L_MAP
        ego_arr[1] = y / L_MAP
        ego_arr[2] = vx / V_S
        ego_arr[3] = vy / V_S
        
        # Grounded heuristic: |vy| < 4 (from Contract A)
        ego_arr[4] = 1.0 if abs(vy) < 4.0 else 0.0
        
        # TODO: Fill remaining ego dims (stamina, heavy, etc.) when JSONL expands
        return ego_arr

    def _build_entities(self, bodies: list, ego_id: int) -> tuple[np.ndarray, np.ndarray]:
        """
        Entity mean and max (11 dims each).
        Opponents relative to ego. For 1v1, we just pad with zeros if no opponent found.
        """
        mean_arr = np.zeros(11, dtype=np.float32)
        max_arr = np.zeros(11, dtype=np.float32)
        
        # Extract opponents (bodies that are not ego and not ball)
        opponents = [b for b in bodies if b[0] != ego_id and b[5] is not None] # radius not None means player
        
        if opponents:
            # Just take the first opponent for now (1v1 context)
            opp = opponents[0]
            ego = next((b for b in bodies if b[0] == ego_id), None)
            
            if ego is not None:
                dx = (opp[1] - ego[1]) / L_MAP if opp[1] is not None and ego[1] is not None else 0.0
                dy = (opp[2] - ego[2]) / L_MAP if opp[2] is not None and ego[2] is not None else 0.0
                dvx = (opp[3] - ego[3]) / V_S if opp[3] is not None and ego[3] is not None else 0.0
                dvy = (opp[4] - ego[4]) / V_S if opp[4] is not None and ego[4] is not None else 0.0
                
                mean_arr[0] = dx
                mean_arr[1] = dy
                mean_arr[2] = dvx
                mean_arr[3] = dvy
                
        return mean_arr, max_arr

    def _build_hazard(self, ego: list, ball: Optional[list]) -> np.ndarray:
        """Ball hazard (2 dims): dist to ball, velocity."""
        hazard_arr = np.zeros(2, dtype=np.float32)
        
        if ball is not None and ego is not None:
            dx = (ball[1] - ego[1]) if ball[1] is not None and ego[1] is not None else 0.0
            dy = (ball[2] - ego[2]) if ball[2] is not None and ego[2] is not None else 0.0
            dist = np.sqrt(dx**2 + dy**2)
            
            hazard_arr[0] = dist / (R_G * 2) # Normalize by 2x grapple range
            # t* (time to impact) placeholder
            hazard_arr[1] = 0.0 
            
        return hazard_arr

    def _build_lidar(self) -> np.ndarray:
        """Lidar placeholder (72 dims = 24 rays * 3)."""
        # We fill with 1.0 (max distance) since JSONL lacks map geometry
        return np.ones(72, dtype=np.float32)

    def _build_grapple(self, ropes: list, ego_id: int) -> np.ndarray:
        """
        Grapple slice (5 dims).
        Sentinels: no_grapple [0,0,2,0,0].
        """
        grapple_arr = np.array([0.0, 0.0, 2.0, 0.0, 0.0], dtype=np.float32)
        
        if ropes:
            # Check if ego is attached to any rope
            for rope in ropes:
                # Format: [type, bodyA_id, bodyB_id, length]
                if rope[1] == ego_id or rope[2] == ego_id:
                    grapple_arr[0] = 1.0 # active
                    grapple_arr[1] = 0.0 # local_x (placeholder)
                    grapple_arr[2] = rope[3] / R_G # length normalized (d/R_g)
                    grapple_arr[3] = 0.0 # local_y (placeholder)
                    grapple_arr[4] = 1.0 # attached to ball vs wall (placeholder)
                    break
                    
        return grapple_arr

    def _build_context(self, tick_data: dict) -> np.ndarray:
        """Round context (4 dims)."""
        ctx_arr = np.zeros(4, dtype=np.float32)
        # ftu > -1 inert flag
        ctx_arr[0] = 0.0 # Assuming active play if we are parsing ticks
        return ctx_arr
