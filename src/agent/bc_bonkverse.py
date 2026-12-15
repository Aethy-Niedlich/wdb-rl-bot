import os
import sys
import json
import random
from collections import Counter
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))
from src.agent.model import WDBPolicy
from src.agent.action_codec import mask_to_id, VOCAB_SIZE


class TensorDataset(Dataset):
    def __init__(self, files):
        self.samples = []
        for fp in files:
            with open(fp, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                        obs = np.array(d["obs"], dtype=np.float32)
                        label = mask_to_id(d["action"])
                        self.samples.append((obs, label))
                    except Exception:
                        pass

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        obs, label = self.samples[idx]
        return torch.tensor(obs, dtype=torch.float32), torch.tensor(label, dtype=torch.long)


def main():
    data_dir = Path("/content/data/raw")
    files = sorted(data_dir.glob("bonkverse-replay-*_tensors.jsonl"))
    print("Files:", [f.name for f in files])
    if not files:
        print("No bonkverse tensor files found.")
        return

    random.seed(42)
    random.shuffle(files)
    split = max(1, int(0.8 * len(files)))
    train_files, val_files = files[:split], files[split:]
    print(f"Train files: {len(train_files)} | Val files: {len(val_files)}")

    train_ds = TensorDataset(train_files)
    val_ds = TensorDataset(val_files)
    print(f"Train ticks: {len(train_ds)} | Val ticks: {len(val_ds)}")
    if len(train_ds) == 0 or len(val_ds) == 0:
        print("Not enough data.")
        return

    labels = [train_ds[i][1].item() for i in range(len(train_ds))]
    print("Train label counts:", Counter(labels))

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = WDBPolicy(obs_dim=122, vocab_size=VOCAB_SIZE).to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=3e-4)

    best_val = float("inf")
    patience = 0
    max_patience = 6
    out_path = "/content/wdb-rl-bot/checkpoints/bc_bonkverse.pt"
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    for epoch in range(60):
        model.train()
        train_loss = 0.0
        train_loader = DataLoader(train_ds, batch_size=128, shuffle=True)
        for feats, labs in train_loader:
            feats, labs = feats.to(device), labs.to(device)
            optimizer.zero_grad()
            logits, _ = model(feats)
            loss = criterion(logits, labs)
            loss.backward()
            optimizer.step()
            train_loss += loss.item()

        model.eval()
        val_loss = 0.0
        correct = 0
        total = 0
        val_loader = DataLoader(val_ds, batch_size=128, shuffle=False)
        with torch.no_grad():
            for feats, labs in val_loader:
                feats, labs = feats.to(device), labs.to(device)
                logits, _ = model(feats)
                val_loss += criterion(logits, labs).item()
                preds = torch.argmax(logits, dim=1)
                correct += (preds == labs).sum().item()
                total += labs.size(0)

        avg_train = train_loss / max(1, len(train_loader))
        avg_val = val_loss / max(1, len(val_loader))
        acc = correct / max(1, total)
        print(f"Epoch {epoch+1} | Train Loss: {avg_train:.4f} | Val Loss: {avg_val:.4f} | Val Acc: {acc*100:.2f}%")

        if avg_val < best_val:
            best_val = avg_val
            patience = 0
            torch.save(model.state_dict(), out_path)
            print(f"  -> Saved {out_path}")
        else:
            patience += 1
            print(f"  -> No improvement. Patience: {patience}/{max_patience}")
            if patience >= max_patience:
                print("Early stopping.")
                break

    # Sanity check: validation prediction distribution
    model.load_state_dict(torch.load(out_path, map_location=device))
    model.eval()
    preds_all = []
    with torch.no_grad():
        for feats, _ in DataLoader(val_ds, batch_size=256):
            feats = feats.to(device)
            logits, _ = model(feats)
            preds_all.extend(torch.argmax(logits, dim=1).cpu().tolist())
    print("Val pred action id counts:", Counter(preds_all))


if __name__ == "__main__":
    main()
