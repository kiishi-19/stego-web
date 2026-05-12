"""
Ground-truth evaluation of stegdetect against known clean and stego images.

Generates:
  - 5 clean images (synthetic photo-like noise + smooth gradients)
  - 5 stego images with payload sizes from tiny (10 bytes) to large (10 KB)

Runs the detector on each, prints a confusion matrix and per-image scores.
"""

import io
from pathlib import Path

import numpy as np
from PIL import Image

import stego
import stegdetect


def make_synthetic_photo(seed: int, size=(800, 600)) -> Image.Image:
    """Generate a photo-like RGB image: smooth gradient + perlin-ish noise."""
    rng = np.random.default_rng(seed)
    h, w = size[1], size[0]

    # Smooth gradient base
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = 128 + 80 * np.sin(xx / 100) + 30 * np.cos(yy / 80)
    g = 100 + 60 * np.cos(xx / 120) + 50 * np.sin(yy / 90)
    b = 150 + 40 * np.sin((xx + yy) / 70)
    img = np.stack([r, g, b], axis=-1)

    # Add low-frequency noise (simulates photo grain)
    noise = rng.normal(0, 8, (h, w, 3))
    img = np.clip(img + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(img, "RGB")


def make_stego_image(seed: int, payload_bytes: int) -> Image.Image:
    """Same base image, but with a payload of `payload_bytes` random text hidden."""
    base = make_synthetic_photo(seed)
    # Use ASCII so compression doesn't shrink it (we want to test the detector
    # against a known payload size)
    payload = ("A" * payload_bytes)
    encoded, _ = stego.encode(base, payload, compress=False)
    return encoded


def run() -> None:
    print("=" * 72)
    print("STEGDETECT GROUND-TRUTH EVALUATION")
    print("=" * 72)

    cases = []  # (label, image, true_class)
    for i in range(5):
        cases.append((f"clean_{i}", make_synthetic_photo(seed=100 + i), "clean"))

    payload_sizes = [10, 100, 1_000, 10_000, 50_000]
    for i, size in enumerate(payload_sizes):
        cases.append((f"stego_{i}_{size}B", make_stego_image(seed=200 + i, payload_bytes=size), "stego"))

    print(f"\nGenerated {len(cases)} test images "
          f"({sum(1 for _,_,t in cases if t=='clean')} clean, "
          f"{sum(1 for _,_,t in cases if t=='stego')} stego)\n")

    print(f"{'Image':<22} {'Truth':<8} {'Verdict':<12} {'Score':<7} "
          f"{'Magic':<7} {'ChiSq':<7} {'SPA':<7}")
    print("-" * 72)

    tp = fp = tn = fn = 0
    for label, img, truth in cases:
        r = stegdetect.analyze(img, path=label)
        det = {d.name: d.suspicion for d in r.detectors}
        predicted_stego = r.verdict in ("STEGO", "SUSPICIOUS")
        actual_stego = truth == "stego"

        if predicted_stego and actual_stego:
            tp += 1
        elif predicted_stego and not actual_stego:
            fp += 1
        elif not predicted_stego and not actual_stego:
            tn += 1
        else:
            fn += 1

        print(f"{label:<22} {truth:<8} {r.verdict:<12} "
              f"{r.overall_suspicion:<7.2f} "
              f"{det.get('magic_header', 0):<7.2f} "
              f"{det.get('chi_square', 0):<7.2f} "
              f"{det.get('sample_pair', 0):<7.2f}")

    print("-" * 72)
    print(f"\nConfusion matrix:")
    print(f"  True positives  (stego correctly flagged): {tp}")
    print(f"  True negatives  (clean correctly cleared): {tn}")
    print(f"  False positives (clean wrongly flagged):   {fp}")
    print(f"  False negatives (stego missed):            {fn}")

    total = tp + fp + tn + fn
    if total > 0:
        acc = (tp + tn) / total
        print(f"\nAccuracy: {acc*100:.1f}%")
        if tp + fn > 0:
            print(f"Recall (stego detection rate): {tp/(tp+fn)*100:.1f}%")
        if tp + fp > 0:
            print(f"Precision: {tp/(tp+fp)*100:.1f}%")


if __name__ == "__main__":
    run()
