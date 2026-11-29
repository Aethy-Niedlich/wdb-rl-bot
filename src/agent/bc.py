"""
Behavior Cloning training script.
Loads wdb-tool JSONL logs, extracts features, and trains the WDBPolicy.
"""

import os
import sys
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from pathlib import Path
from tqdm import tqdm

# Add the project root to path so we can import our modules
sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from src.data.parse_wdb_tool import parse_log_file
from src.agent.model import WDBPolicy

class WDBDataset(Dataset):
    def __init__(self, data_dir: str):
        self.samples = []
        data_path = Path(data_dir)
        
        print(f"Loading data from {data_path}...")
        for file_path in data_path.glob("*.jsonl"):
            parsed = parse_log_file(str(file_path))
            if not parsed["ticks"]:
                continue
                
            for tick in parsed["ticks"]:
                feat = self._extract_features(tick)
                label = self._extract_labels(tick)
                self.samples.append((feat, label))
                
        print(f"Loaded {len(self.samples)} ticks.")

    def _extract_features(self, tick: dict) -> torch.Tensor:
        # Constants for normalization (approximate map bounds and max velocities)
        MAP_SCALE = 50.0
        VEL_SCALE = 10.0
        
        bodies = tick["bodies"]
        
        # Find player (id 0 based on logs)
        me = next((b for b in bodies if b[0] == 0), [0, 0.0, 0.0, 0.0, 0.0, 0.0])
        
        # Find ball (radius is None/0, typically id 6)
        ball = next((b for b in bodies if b[5] is None or b[5] == 0), [0, 0.0, 0.0, 0.0, 0.0, 0.0])
        
        features = [
            me[1] / MAP_SCALE, me[2] / MAP_SCALE, me[3] / VEL_SCALE, me[4] / VEL_SCALE,
            ball[1] / MAP_SCALE, ball[2] / MAP_SCALE, ball[3] / VEL_SCALE, ball[4] / VEL_SCALE,
        ]
        
        # Rope length
        rope_len = tick["ropes"][0][3] if tick["ropes"] else 0.0
        features.append(rope_len / VEL_SCALE)
        
        # Pad to 16 dimensions
        while len(features) < 16:
            features.append(0.0)
            
        return torch.tensor(features, dtype=torch.float32)

    def _extract_labels(self, tick: dict) -> torch.Tensor:
        # Action order: [left, right, up, down, grapple]
        actions = tick["actions"]
        labels = [
            float(actions.get("left", False)),
            float(actions.get("right", False)),
            float(actions.get("up", False)),
            float(actions.get("down", False)),
            float(actions.get("grapple", False))
        ]
        return torch.tensor(labels, dtype=torch.float32)

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        return self.samples[idx]


def train_bc(data_dir: str, epochs: int = 10, batch_size: int = 128, lr: float = 1e-3):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")

    # 1. Load Dataset
    dataset = WDBDataset(data_dir)
    if len(dataset) == 0:
        print("Error: No data found. Exiting.")
        return
        
    # Split into train/val (80/20)
    train_size = int(0.8 * len(dataset))
    val_size = len(dataset) - train_size
    train_dataset, val_dataset = torch.utils.data.random_split(dataset, [train_size, val_size])
    
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False)

    # 2. Init Model, Loss, Optimizer
    model = WDBPolicy(obs_dim=16, num_actions=5).to(device)
    criterion = nn.BCEWithLogitsLoss() # Multi-label classification
    optimizer = optim.Adam(model.parameters(), lr=lr)

    # 3. Training Loop
    best_val_loss = float('inf')
    
    for epoch in range(epochs):
        model.train()
        train_loss = 0.0
        
        loop = tqdm(train_loader, desc=f"Epoch {epoch+1}/{epochs} [Train]")
        for feats, labels in loop:
            feats, labels = feats.to(device), labels.to(device)
            
            optimizer.zero_grad()
            logits, _ = model(feats)
            loss = criterion(logits, labels)
            loss.backward()
            optimizer.step()
            
            train_loss += loss.item()
            loop.set_postfix(loss=loss.item())
            
        # Validation
        model.eval()
        val_loss = 0.0
        correct_actions = 0
        total_actions = 0
        
        with torch.no_grad():
            for feats, labels in val_loader:
                feats, labels = feats.to(device), labels.to(device)
                logits, _ = model(feats)
                loss = criterion(logits, labels)
                val_loss += loss.item()
                
                # Calculate accuracy (probs > 0.5 means key pressed)
                preds = (torch.sigmoid(logits) > 0.5).float()
                correct_actions += (preds == labels).sum().item()
                total_actions += labels.numel()
                
        avg_train_loss = train_loss / len(train_loader)
        avg_val_loss = val_loss / len(val_loader)
        val_acc = correct_actions / total_actions
        
        print(f"Epoch {epoch+1} | Train Loss: {avg_train_loss:.4f} | Val Loss: {avg_val_loss:.4f} | Val Acc: {val_acc*100:.2f}%")
        
        # Save best model
        if avg_val_loss < best_val_loss:
            best_val_loss = avg_val_loss
            os.makedirs("checkpoints", exist_ok=True)
            torch.save(model.state_dict(), "checkpoints/bc_best.pt")
            print(f"  -> Saved new best model to checkpoints/bc_best.pt")

if __name__ == "__main__":
    # Point this to the directory where you will upload your .jsonl files
    # On Kaggle, this might be '/kaggle/input/wdb-logs/'
    DATA_DIR = "data/raw" 
    
    # Create the dummy directory if it doesn't exist for easy testing
    os.makedirs(DATA_DIR, exist_ok=True)
    
    train_bc(data_dir=DATA_DIR, epochs=15, batch_size=256)
