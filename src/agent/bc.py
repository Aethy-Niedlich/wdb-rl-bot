import os
import sys
import json
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from pathlib import Path
from tqdm import tqdm
import numpy as np
import random

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from src.data.parse_wdb_tool import parse_log_file
from src.agent.model import WDBPolicy
from src.agent.action_codec import keys_to_mask, mask_to_id, VOCAB_SIZE
from src.env.observation import ObservationBuilder

class WDBDataset(Dataset):
    def __init__(self, file_paths: list):
        self.samples = []
        obs_builder = ObservationBuilder()
        
        for file_path in file_paths:
            # Read the first line to detect format
            with open(file_path, 'r', encoding='utf-8') as f:
                first_line = f.readline().strip()
                
            is_tensor_format = False
            if first_line:
                try:
                    data = json.loads(first_line)
                    if isinstance(data, dict) and "obs" in data and "action" in data:
                        is_tensor_format = True
                except:
                    pass
            
            if is_tensor_format:
                # Bonkverse Tensor Format
                with open(file_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line: continue
                        try:
                            data = json.loads(line)
                            obs = np.array(data["obs"], dtype=np.float32)
                            label_id = mask_to_id(data["action"])
                            self.samples.append((obs, label_id))
                        except:
                            pass
            else:
                # wdb-tool Format
                parsed = parse_log_file(str(file_path))
                if not parsed["ticks"]:
                    continue
                    
                for tick in parsed["ticks"]:
                    feat = obs_builder.build(tick, ego_id=0, ball_id=6)
                    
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

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        feat, label_id = self.samples[idx]
        return torch.tensor(feat, dtype=torch.float32), torch.tensor(label_id, dtype=torch.long)


def train_bc(data_dir: str, epochs: int = 30, batch_size: int = 256, lr: float = 1e-4):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")

    data_path = Path(data_dir)
    all_files = list(data_path.glob("*.jsonl")) + list(data_path.glob("*.json"))
    
    if not all_files:
        print("Error: No data found.")
        return

    random.seed(42)
    random.shuffle(all_files)
    split_idx = int(0.8 * len(all_files))
    train_files = all_files[:split_idx]
    val_files = all_files[split_idx:]

    print(f"Train files: {len(train_files)} | Val files: {len(val_files)}")

    train_dataset = WDBDataset(train_files)
    val_dataset = WDBDataset(val_files)
    
    print(f"Train Ticks: {len(train_dataset)} | Val Ticks: {len(val_dataset)}")
    if len(train_dataset) == 0 or len(val_dataset) == 0:
        print("Error: Not enough data to split.")
        return

    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True, num_workers=2)
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False, num_workers=2)

    model = WDBPolicy(obs_dim=122, vocab_size=VOCAB_SIZE).to(device)
    
    all_labels = [train_dataset[i][1].item() for i in range(len(train_dataset))]
    counts = np.bincount(all_labels, minlength=VOCAB_SIZE)
    weights = len(all_labels) / (VOCAB_SIZE * (counts + 1)) 
    weights_tensor = torch.tensor(weights, dtype=torch.float32).to(device)
    
    criterion = nn.CrossEntropyLoss(weight=weights_tensor)
    optimizer = optim.Adam(model.parameters(), lr=lr)

    best_val_loss = float('inf')
    patience = 3
    patience_counter = 0
    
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
            patience_counter = 0
            os.makedirs("checkpoints", exist_ok=True)
            torch.save(model.state_dict(), "checkpoints/bc_ultimate.pt")
            print(f"  -> Saved new best model to checkpoints/bc_ultimate.pt")
        else:
            patience_counter += 1
            print(f"  -> Val loss didn't improve. Patience: {patience_counter}/{patience}")
            if patience_counter >= patience:
                print("Early stopping triggered. Model stopped improving.")
                break

if __name__ == "__main__":
    DATA_DIR = "data/raw" 
    os.makedirs(DATA_DIR, exist_ok=True)
    train_bc(data_dir=DATA_DIR, epochs=30, batch_size=256, lr=1e-4)
