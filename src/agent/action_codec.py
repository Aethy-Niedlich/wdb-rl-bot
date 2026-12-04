"""
Maps the 6-bit action mask to a discrete categorical ID (0-63).
"""

BIT_LEFT = 1
BIT_RIGHT = 2
BIT_UP = 4
BIT_DOWN = 8
BIT_HEAVY = 16
BIT_GRAPPLE = 32

VOCAB_SIZE = 64  # 6 bits = 64 possible combinations

def mask_to_id(mask: int) -> int:
    """The ID is just the integer value of the mask."""
    return mask

def id_to_mask(action_id: int) -> int:
    """The mask is just the integer value of the ID."""
    return action_id

def keys_to_mask(left: bool, right: bool, up: bool, down: bool, heavy: bool, grapple: bool) -> int:
    mask = 0
    if left: mask |= BIT_LEFT
    if right: mask |= BIT_RIGHT
    if up: mask |= BIT_UP
    if down: mask |= BIT_DOWN
    if heavy: mask |= BIT_HEAVY
    if grapple: mask |= BIT_GRAPPLE
    return mask
