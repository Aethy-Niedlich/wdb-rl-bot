"""
PyTorch model for WDB Policy.
Obs: 122-dim (Contract A v3.2.1).
Action: Single Categorical(32).
"""

import torch
import torch.nn as nn

class WDBPolicy(nn.Module):
    def __init__(self, obs_dim: int = 122, hidden_dim: int = 256, vocab_size: int = 32):
        super().__init__()
        
        self.obs_dim = obs_dim
        self.vocab_size = vocab_size
        
        # Feature extractor
        self.shared_net = nn.Sequential(
            nn.Linear(obs_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU()
        )
        
        # Action head (Single Categorical over 32 vocab)
        self.policy_head = nn.Linear(hidden_dim // 2, vocab_size)
        
        # Value head (for PPO later)
        self.value_head = nn.Linear(hidden_dim // 2, 1)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """
        Returns:
            action_logits: (batch, vocab_size)
            value: (batch, 1)
        """
        features = self.shared_net(x)
        action_logits = self.policy_head(features)
        value = self.value_head(features)
        return action_logits, value
