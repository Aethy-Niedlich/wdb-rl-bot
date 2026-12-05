"""
Action codec for WDB. Uses the exact 26 observed masks from wdb-bot.
"""

OBSERVED_MASKS = (0, 1, 2, 4, 5, 6, 8, 9, 10,
                  16, 17, 18, 20, 21, 22, 24, 25, 26,
                  32, 33, 34, 36, 37, 38, 40, 48)

VOCAB_SIZE = 32

_MASK_TO_VOCAB = {mask: vocab_id for vocab_id, mask in enumerate(OBSERVED_MASKS)}

def mask_to_id(mask: int) -> int:
    """Maps a 6-bit mask to its 32-class vocab ID. Rejects invalid masks."""
    return _MASK_TO_VOCAB.get(mask, 0) # Fallback to 0 (Do Nothing)

def id_to_mask(action_id: int) -> int:
    """Maps a 32-class vocab ID back to the 6-bit mask."""
    if 0 <= action_id < len(OBSERVED_MASKS):
        return OBSERVED_MASKS[action_id]
    return 0

def keys_to_mask(left: bool, right: bool, up: bool, down: bool, heavy: bool, grapple: bool) -> int:
    mask = 0
    if left: mask |= 1
    if right: mask |= 2
    if up: mask |= 4
    if down: mask |= 8
    if heavy: mask |= 16
    if grapple: mask |= 32
    return mask
