"""Train the Crop Doctor leaf-disease model and export it to ONNX.

Data: PlantVillage colour images (38 classes, 14 crops), from
https://huggingface.co/datasets/mohanty/PlantVillage (data.zip -> raw/color, leaf_grouping/leaf-map.json).

Split: PlantVillage has several photos of the same leaf. Photos are split 80/10/10 by *leaf* where
leaf-map.json knows the leaf (76% of photos), otherwise by photo, so test leaves are never seen in
training. Accuracy is still optimistic for real farm photos (plain backgrounds, lab lighting); the
heavy augmentation below and the app's low-confidence rule ("show it to your KVK") are the
mitigations.

Model: MobileNetV3-Large (ImageNet weights) fine-tuned at 224x224 -> ~16 MB ONNX, ~15 ms on CPU.

Run (from backend/, with the training venv):
    training/.venv/bin/python training/train_leaf.py --data data/plantvillage --epochs 6
Writes models/leaf_disease.onnx, models/leaf_disease.json (labels, preprocessing, metrics).
"""
import argparse
import hashlib
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
SIZE = 224
OUT_DIR = Path(__file__).resolve().parents[1] / "models"


def bucket(key: str) -> str:
    h = int(hashlib.sha1(key.encode()).hexdigest(), 16) % 100
    return "train" if h < 80 else "val" if h < 90 else "test"


def build_splits(data: Path) -> tuple[list[str], dict[str, list[tuple[str, int]]]]:
    color = data / "raw" / "color"
    classes = sorted(p.name for p in color.iterdir() if p.is_dir())
    leaf_map_path = data / "leaf-map.json"
    leaf_map = json.loads(leaf_map_path.read_text()) if leaf_map_path.exists() else {}
    splits: dict[str, list[tuple[str, int]]] = defaultdict(list)
    grouped = 0
    for idx, cls in enumerate(classes):
        for f in sorted((color / cls).iterdir()):
            if f.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            key = f.name.split("___", 1)[-1].rsplit(".", 1)[0].lower().replace("_final_masked", "").strip()
            group = leaf_map.get(key, [None])[0]
            grouped += group is not None
            splits[bucket(group or f"{cls}/{f.name}")].append((str(f), idx))
    total = sum(len(v) for v in splits.values())
    print(f"{len(classes)} classes, {total} images ({grouped / total:.0%} grouped by leaf): "
          + ", ".join(f"{k}={len(v)}" for k, v in sorted(splits.items())))
    return classes, splits


class Leaves(Dataset):
    def __init__(self, items, tf):
        self.items, self.tf = items, tf

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        path, label = self.items[i]
        with Image.open(path) as img:
            return self.tf(img.convert("RGB")), label


def train_tf():
    # Push the model away from PlantVillage's plain backgrounds and even light.
    return transforms.Compose([
        transforms.RandomResizedCrop(SIZE, scale=(0.5, 1.0), ratio=(0.75, 1.33)),
        transforms.RandomHorizontalFlip(),
        transforms.RandomVerticalFlip(),
        transforms.RandomRotation(25),
        transforms.ColorJitter(0.35, 0.35, 0.3, 0.04),
        transforms.RandomApply([transforms.GaussianBlur(5, sigma=(0.1, 2.0))], p=0.3),
        transforms.RandomGrayscale(p=0.03),
        transforms.ToTensor(),
        transforms.Normalize(MEAN, STD),
        transforms.RandomErasing(p=0.25, scale=(0.02, 0.15)),
    ])


def eval_tf():
    return transforms.Compose([
        transforms.Resize(256), transforms.CenterCrop(SIZE), transforms.ToTensor(), transforms.Normalize(MEAN, STD),
    ])


@torch.no_grad()
def evaluate(model, loader, device, n_classes):
    model.eval()
    correct = total = 0
    per_class = Counter()
    per_class_total = Counter()
    for x, y in loader:
        x, y = x.to(device), y.to(device)
        pred = model(x).argmax(1)
        correct += (pred == y).sum().item()
        total += y.numel()
        for t, p in zip(y.tolist(), pred.tolist()):
            per_class_total[t] += 1
            per_class[t] += t == p
    return correct / max(total, 1), {c: per_class[c] / per_class_total[c] for c in per_class_total}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="use only N training images (quick smoke run)")
    args = ap.parse_args()

    torch.manual_seed(0)
    random.seed(0)
    device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    classes, splits = build_splits(args.data)
    train_items = splits["train"]
    if args.limit:
        random.shuffle(train_items)
        train_items = train_items[: args.limit]

    dl = dict(batch_size=args.batch, num_workers=args.workers, persistent_workers=args.workers > 0)
    train_loader = DataLoader(Leaves(train_items, train_tf()), shuffle=True, drop_last=True, **dl)
    val_loader = DataLoader(Leaves(splits["val"], eval_tf()), **dl)
    test_loader = DataLoader(Leaves(splits["test"], eval_tf()), **dl)

    model = models.mobilenet_v3_large(weights=models.MobileNet_V3_Large_Weights.IMAGENET1K_V2)
    model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    model.to(device)

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    steps = args.epochs * len(train_loader)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=steps, pct_start=0.15)
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.1)

    best_acc, best_state = 0.0, None
    print(f"training on {device}: {len(train_items)} images, {args.epochs} epochs, {len(train_loader)} steps/epoch")
    for epoch in range(1, args.epochs + 1):
        model.train()
        started, seen, run_loss = time.time(), 0, 0.0
        for step, (x, y) in enumerate(train_loader, 1):
            x, y = x.to(device), y.to(device)
            opt.zero_grad(set_to_none=True)
            loss = loss_fn(model(x), y)
            loss.backward()
            opt.step()
            sched.step()
            seen += y.numel()
            run_loss += loss.item() * y.numel()
            if step % 100 == 0:
                print(f"  epoch {epoch} step {step}/{len(train_loader)} loss {run_loss / seen:.3f} "
                      f"{seen / (time.time() - started):.0f} img/s", flush=True)
        val_acc, _ = evaluate(model, val_loader, device, len(classes))
        print(f"epoch {epoch}: train loss {run_loss / seen:.3f}, val acc {val_acc:.4f}, "
              f"{time.time() - started:.0f}s", flush=True)
        if val_acc > best_acc:
            best_acc, best_state = val_acc, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    model.load_state_dict(best_state)
    test_acc, per_class = evaluate(model, test_loader, device, len(classes))
    print(f"best val acc {best_acc:.4f}; test acc {test_acc:.4f}")
    weakest = sorted(per_class.items(), key=lambda kv: kv[1])[:5]
    print("weakest classes:", ", ".join(f"{classes[c]} {a:.3f}" for c, a in weakest))

    OUT_DIR.mkdir(exist_ok=True)
    model.eval().cpu()
    dummy = torch.randn(1, 3, SIZE, SIZE)
    onnx_path = OUT_DIR / "leaf_disease.onnx"
    torch.onnx.export(
        model, dummy, str(onnx_path), input_names=["image"], output_names=["logits"],
        dynamic_axes={"image": {0: "batch"}, "logits": {0: "batch"}}, opset_version=17, dynamo=False,
    )
    meta = {
        "classes": classes,
        "input_size": SIZE,
        "resize": 256,
        "mean": MEAN,
        "std": STD,
        "architecture": "mobilenet_v3_large",
        "dataset": "PlantVillage colour (mohanty/PlantVillage), leaf-grouped 80/10/10 split",
        "val_accuracy": round(best_acc, 4),
        "test_accuracy": round(test_acc, 4),
        "per_class_test_accuracy": {classes[c]: round(a, 4) for c, a in sorted(per_class.items())},
        "epochs": args.epochs,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (OUT_DIR / "leaf_disease.json").write_text(json.dumps(meta, indent=2))
    print(f"wrote {onnx_path} ({onnx_path.stat().st_size / 1e6:.1f} MB) and leaf_disease.json")


if __name__ == "__main__":
    main()
