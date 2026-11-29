"""
PyTorch model for WDB Behavior Cloning.
Takes a flat observation vector and outputs logits for each discrete action.
"""

import torch
import torch.nn as nn

class WDBPolicy(nn.Module):
    def __init__(self, obs_dim: int = 16, hidden_dim: int = 256, num_actions: int = 5):
        super().__init__()
        
        # Shared feature extractor
        self.shared_net = nn.Sequential(
            nn.Linear(obs_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU()
        )
        
        # Multi-head output (or one flat head for multi-label classification)
        # We output a single vector of size num_actions, representing logits
        self.action_head = nn.Linear(hidden_dim // 2, num_actions)
        
        # Optional: Value head for later PPO fine-tuning
        self.value_head = nn.Linear(hidden_dim // 2, 1)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        features = self.shared_net(x)
        action_logits = self.action_head(features)
        value = self.value_head(features)
        return action_logits, value
