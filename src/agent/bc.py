"""
Behavior Cloning training script (Weighted & Combined).
Loads all .jsonl logs, applies class weights to prioritize grappling, and trains.
"""

import os
import sys
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from pathlib import Path
from tqdm import tqdm
import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from src.data.parse_wdb_tool import parse_log_file
from src.agent.model import WDBPolicy
from src.agent.action_codec import keys_to_mask, mask_to_id

class WDBDataset(Dataset):
    def __init__(self, data_dir: str):
        self.samples = []
        data_path = Path(data_dir)
        from src.env.observation import ObservationBuilder
        obs_builder = ObservationBuilder()
        
        print(f"Loading data from {data_path}...")
        for file_path in list(data_path.glob("*.jsonl")) + list(data_path.glob("*.json")): # Deepseek didn't even stop to think whether or not to search for both jsonl and json files lol
            parsed = parse_log_file(str(file_path))
            if not parsed["ticks"]:
                continue
                
            for tick in parsed["ticks"]:
                feat = obs_builder.build(tick, ego_id=0, ball_id=6)
                
                # Extract labels
                actions = tick["actions"]
                mask = keys_to_mask(
                    left=actions.get("left", False),
                    right=actions.get("right", False),
                    up=actions.get("up", False),
                    down=actions.get("down", False),
                    heavy=actions.get("heavy", False), 
                    grapple=actions.get("grapple", False)
                )
                label_id = mask_to_id(mask)
                
                self.samples.append((feat, label_id))
                
        print(f"Loaded {len(self.samples)} ticks total.")

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        feat, label_id = self.samples[idx]
        return torch.tensor(feat, dtype=torch.float32), torch.tensor(label_id, dtype=torch.long)


def train_bc(data_dir: str, epochs: int = 30, batch_size: int = 256, lr: float = 1e-4):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")

    dataset = WDBDataset(data_dir)
    if len(dataset) == 0:
        print("Error: No data found.")
        return
        
    train_size = int(0.9 * len(dataset))
    val_size = len(dataset) - train_size
    train_dataset, val_dataset = torch.utils.data.random_split(dataset, [train_size, val_size])
    
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False)

    model = WDBPolicy(obs_dim=122, vocab_size=32).to(device)
    
    # --- CLASS WEIGHTS ---
    # We calculate weights based on how often each action appears. 
    # Rare actions (like grappling) get higher weights so the model doesn't ignore them.
    print("Calculating class weights...")
    all_labels = [dataset[i][1].item() for i in range(len(dataset))]
    counts = np.bincount(all_labels, minlength=32)
    # Weight = Total Samples / (Number of Classes * Count of Class)
    # Add 1 to count to avoid division by zero
    weights = len(all_labels) / (32 * (counts + 1)) 
    weights_tensor = torch.tensor(weights, dtype=torch.float32).to(device)
    
    criterion = nn.CrossEntropyLoss(weight=weights_tensor)
    optimizer = optim.Adam(model.parameters(), lr=lr)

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
        correct = 0
        total = 0
        
        with torch.no_grad():
            for feats, labels in val_loader:
                feats, labels = feats.to(device), labels.to(device)
                logits, _ = model(feats)
                loss = criterion(logits, labels)
                val_loss += loss.item()
                
                preds = torch.argmax(logits, dim=1)
                correct += (preds == labels).sum().item()
                total += labels.size(0)
                
        avg_train_loss = train_loss / len(train_loader)
        avg_val_loss = val_loss / len(val_loader)
        val_acc = correct / total
        
        print(f"Epoch {epoch+1} | Train Loss: {avg_train_loss:.4f} | Val Loss: {avg_val_loss:.4f} | Val Acc: {val_acc*100:.2f}%")
        
        if avg_val_loss < best_val_loss:
            best_val_loss = avg_val_loss
            os.makedirs("checkpoints", exist_ok=True)
            torch.save(model.state_dict(), "checkpoints/bc_ultimate.pt")
            print(f"  -> Saved new best model to checkpoints/bc_ultimate.pt")

if __name__ == "__main__":
    DATA_DIR = "data/raw" 
    os.makedirs(DATA_DIR, exist_ok=True)
    train_bc(data_dir=DATA_DIR, epochs=30, batch_size=256, lr=1e-4)
