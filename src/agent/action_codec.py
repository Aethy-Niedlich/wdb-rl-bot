"""
Maps the 6-bit action mask (L/R/U/D/Heavy/Grapple) to a discrete categorical ID (0-31).
"""

# The 6 bits: 1/2/4/8/16/32 = L/R/U/D/Heavy/Grapple
BIT_LEFT = 1
BIT_RIGHT = 2
BIT_UP = 4
BIT_DOWN = 8
BIT_HEAVY = 16
BIT_GRAPPLE = 32

# In the real game, there are only 26 valid combinations (e.g., you can't press Left and Right at the exact same time effectively).
# We will use a vocab of size 32, with the 26 most common masks mapped to IDs 0-25, and the rest to 26-31.
# For this baseline script, we assume a standard 32-vocab space and map 6-bit masks directly to IDs 0-63 internally,
# but the model outputs a 32-dim distribution. We will freeze the vocab based on the dataset later.
VOCAB_SIZE = 32

def mask_to_id(mask: int) -> int:
    """
    Converts a 6-bit integer mask to a discrete action ID.
    Currently uses modulo 32 to fit the Categorical(32) head.
    (Will be replaced with the exact 26-mask lookup table from DECISIONS.md once extracted).
    """
    return mask % VOCAB_SIZE

def id_to_mask(action_id: int) -> int:
    """Converts a discrete action ID back to a 6-bit mask."""
    return action_id # Reverse mapping once vocab is frozen

def keys_to_mask(left: bool, right: bool, up: bool, down: bool, heavy: bool, grapple: bool) -> int:
    mask = 0
    if left: mask |= BIT_LEFT
    if right: mask |= BIT_RIGHT
    if up: mask |= BIT_UP
    if down: mask |= BIT_DOWN
    if heavy: mask |= BIT_HEAVY
    if grapple: mask |= BIT_GRAPPLE
    return mask
