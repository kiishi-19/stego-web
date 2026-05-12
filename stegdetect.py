"""
LSB Steganography Detector - blue-team tool.

Three detection techniques layered together:

1. MAGIC HEADER SNIFF
   Cheapest, most precise. Reads the first ~80 LSBs and checks for known
   stego-tool signatures (our own STG1, plus a few common ones). If we find a
   magic byte string, the image is definitively carrying stego data.

2. CHI-SQUARE TEST ON LSBs
   In a clean photo, the count of even-valued vs odd-valued pixels (in each
   color channel) is NOT 50/50 - it follows the natural pixel-value
   distribution. When LSB stego writes message bits, it forces pairs of values
   (2k, 2k+1) toward equality. Chi-square measures the deviation from "expected
   in a clean image" vs "expected after LSB embedding".

   High p-value (close to 1.0) -> distribution looks LSB-embedded -> suspicious.
   Low p-value -> looks like a normal photo.

3. SAMPLE PAIR ANALYSIS (SPA, Dumitrescu et al. 2003)
   Looks at adjacent pixel pairs. Classifies each pair into one of four
   categories based on how the two pixel values differ in their LSBs. The
   ratios between these categories are mathematically predictable for a clean
   image vs an LSB-embedded image. SPA produces an *estimate* of the embedding
   rate (0% = clean, 100% = every LSB carries data).

Score combination:
   Each detector returns a 0.0-1.0 suspicion score. We take the max (any single
   strong signal is enough) and tag the reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np
from PIL import Image


# ---------- Known stego-tool magic headers ----------
# Bytes-level signatures that appear at the very start of the LSB bit stream.
KNOWN_MAGICS = {
    b"STG1": "stego-web (this project's own marker)",
    # The classic "steghide" tool doesn't use an LSB magic, but several
    # tutorials/CTF tools do. Add more as you encounter them.
}


# ---------- Result types ----------
@dataclass
class DetectorResult:
    name: str
    suspicion: float           # 0.0 = clean, 1.0 = definitely stego
    details: str
    raw_metrics: dict = field(default_factory=dict)


@dataclass
class Report:
    path: Optional[str]
    width: int
    height: int
    overall_suspicion: float
    verdict: str               # CLEAN / SUSPICIOUS / STEGO
    detectors: List[DetectorResult]

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "overall_suspicion": round(self.overall_suspicion, 3),
            "verdict": self.verdict,
            "detectors": [
                {
                    "name": d.name,
                    "suspicion": round(d.suspicion, 3),
                    "details": d.details,
                    "metrics": d.raw_metrics,
                }
                for d in self.detectors
            ],
        }


# ---------- Detector 1: magic header sniff ----------
def detect_magic_header(flat_channels: np.ndarray) -> DetectorResult:
    """Read first 64 LSBs (8 bytes) and check for known magic strings."""
    n_bits_to_check = 8 * max(len(m) for m in KNOWN_MAGICS) if KNOWN_MAGICS else 32
    if len(flat_channels) < n_bits_to_check:
        return DetectorResult(
            name="magic_header",
            suspicion=0.0,
            details="Image too small to contain a header.",
        )

    bits = flat_channels[:n_bits_to_check] & 1
    # Pack into bytes (MSB first to match our encoder)
    byte_count = n_bits_to_check // 8
    bits = bits[: byte_count * 8].reshape(byte_count, 8)
    header_bytes = bytes(np.packbits(bits, axis=1).flatten())

    for magic, tool_name in KNOWN_MAGICS.items():
        if header_bytes.startswith(magic):
            return DetectorResult(
                name="magic_header",
                suspicion=1.0,
                details=f"Found magic header {magic!r} -> {tool_name}",
                raw_metrics={"magic": magic.decode("ascii", errors="replace")},
            )

    return DetectorResult(
        name="magic_header",
        suspicion=0.0,
        details="No known stego-tool magic header found.",
        raw_metrics={"first_bytes_hex": header_bytes.hex()},
    )


# ---------- Detector 2: chi-square attack ----------
def detect_chi_square(arr: np.ndarray) -> DetectorResult:
    """
    Classic chi-square LSB detector (Westfeld & Pfitzmann 1999, simplified).

    Idea: pair up consecutive pixel values (2k, 2k+1) and ask
    "are these two counts equal?" In a clean image they almost never are
    (natural intensity distribution). After LSB stego, message bits force
    them toward equality.

    We compute chi-square statistic per channel, normalize to a 0-1 score.
    """
    suspicions = []
    per_channel = {}
    for c, name in enumerate(["R", "G", "B"]):
        channel = arr[:, :, c].flatten()
        # Pair counts: how often each value 0..255 appears
        hist = np.bincount(channel, minlength=256)
        # Pairs (0,1), (2,3), ..., (254,255)
        evens = hist[0::2].astype(np.float64)  # counts at 0, 2, 4, ...
        odds  = hist[1::2].astype(np.float64)  # counts at 1, 3, 5, ...
        expected = (evens + odds) / 2.0
        # Skip pairs where expected count is 0 (degenerate)
        mask = expected > 0
        if mask.sum() == 0:
            suspicions.append(0.0)
            per_channel[name] = {"chi2": 0.0}
            continue

        chi2 = np.sum(((evens[mask] - expected[mask]) ** 2) / expected[mask])

        # In a clean image with diverse pixels, chi2 is HIGH (the two halves of
        # each pair are very different). After LSB embedding, the halves
        # equalize and chi2 drops toward 0.
        #
        # We convert to a 0..1 "suspicion" where LOW chi2 (per pair) = high
        # suspicion. Threshold of chi2/dof < 1.0 is "looks LSB-flat".
        dof = mask.sum()
        chi2_per_dof = chi2 / dof
        # Sigmoid-style mapping: chi2_per_dof of 0 -> 1.0, of 10+ -> ~0.0
        suspicion = float(np.exp(-chi2_per_dof / 3.0))
        suspicions.append(suspicion)
        per_channel[name] = {
            "chi2": round(float(chi2), 2),
            "dof": int(dof),
            "chi2_per_dof": round(float(chi2_per_dof), 3),
            "suspicion": round(suspicion, 3),
        }

    overall = float(np.mean(suspicions))
    return DetectorResult(
        name="chi_square",
        suspicion=overall,
        details=(
            f"Avg LSB-pair flatness across RGB: {overall:.2f}. "
            "Closer to 1.0 means pixel pairs look artificially balanced "
            "(LSB-embedding signature)."
        ),
        raw_metrics=per_channel,
    )


# ---------- Detector 3: sample pair analysis ----------
def detect_sample_pair(arr: np.ndarray) -> DetectorResult:
    """
    Sample Pair Analysis (Dumitrescu, Wu, Wang 2003).

    For each horizontally adjacent pixel pair (u, v) in a channel, classify:
      X = pairs where v is even AND u < v, or v odd AND u > v
      Y = pairs where v is even AND u > v, or v odd AND u < v
      Z = pairs where u == v
      W = pairs where u and v differ only in the LSB

    The embedding rate p satisfies:
        2 * |W + Z| * p^2  -  ...  (solved via the quadratic)
    We use the simpler ratio test: in clean images, X ~= Y. LSB embedding
    makes Y grow relative to X.
    """
    rates = []
    per_channel = {}
    for c, name in enumerate(["R", "G", "B"]):
        ch = arr[:, :, c]
        u = ch[:, :-1].flatten().astype(np.int32)
        v = ch[:, 1:].flatten().astype(np.int32)

        v_even = (v % 2 == 0)
        v_odd = ~v_even

        # X: "natural" pairs (u and v likely from same pixel intensity region)
        X = int(np.sum((v_even & (u < v)) | (v_odd & (u > v))))
        # Y: "embedding-promoted" pairs
        Y = int(np.sum((v_even & (u > v)) | (v_odd & (u < v))))
        # Z: same value
        Z = int(np.sum(u == v))
        # W: differ only in LSB
        W = int(np.sum(np.abs(u - v) == 1))

        total = X + Y + Z + W
        if total == 0 or (X + Y) == 0:
            rates.append(0.0)
            per_channel[name] = {"insufficient_data": True}
            continue

        # Simplified SPA estimator: clean images have Y/X ratio near 1.
        # LSB embedding pushes Y up. We use the imbalance as a proxy for rate.
        ratio = Y / max(X, 1)
        # Map ratio: 1.0 (clean) -> 0.0 suspicion. 2.0+ (heavy embedding) -> ~1.0
        rate = float(np.clip((ratio - 1.0) / 1.5, 0.0, 1.0))
        rates.append(rate)
        per_channel[name] = {
            "X": X, "Y": Y, "Z": Z, "W": W,
            "Y_over_X": round(ratio, 3),
            "estimated_rate": round(rate, 3),
        }

    overall = float(np.mean(rates))
    return DetectorResult(
        name="sample_pair",
        suspicion=overall,
        details=(
            f"Estimated LSB embedding rate (averaged across channels): "
            f"{overall*100:.1f}%. Clean photos sit near 0%."
        ),
        raw_metrics=per_channel,
    )


# ---------- Top-level analyze ----------
def analyze(image: Image.Image, path: Optional[str] = None) -> Report:
    """Run all detectors against an image and produce a verdict."""
    img = image.convert("RGB")
    arr = np.array(img, dtype=np.uint8)
    flat = arr.reshape(-1)

    detectors = [
        detect_magic_header(flat),
        detect_chi_square(arr),
        detect_sample_pair(arr),
    ]

    overall = max(d.suspicion for d in detectors)
    if overall >= 0.95:
        verdict = "STEGO"
    elif overall >= 0.5:
        verdict = "SUSPICIOUS"
    else:
        verdict = "CLEAN"

    return Report(
        path=path,
        width=img.width,
        height=img.height,
        overall_suspicion=overall,
        verdict=verdict,
        detectors=detectors,
    )


# ---------- CLI ----------
def _format_report_text(r: Report) -> str:
    lines = []
    color = {"CLEAN": "\033[32m", "SUSPICIOUS": "\033[33m", "STEGO": "\033[31m"}
    reset = "\033[0m"
    label = f"{color.get(r.verdict, '')}{r.verdict}{reset}"
    lines.append(f"[{label}] {r.path or '<image>'}  ({r.width}x{r.height})  "
                 f"overall suspicion = {r.overall_suspicion:.2f}")
    for d in r.detectors:
        lines.append(f"  - {d.name:<14} suspicion={d.suspicion:.2f}  {d.details}")
    return "\n".join(lines)


def _cli() -> int:
    import argparse
    import json
    import sys
    from pathlib import Path

    p = argparse.ArgumentParser(
        prog="stegdetect",
        description="Detect LSB steganography in images (chi-square + SPA + magic).",
    )
    p.add_argument("path", help="Image file or directory of images")
    p.add_argument("--json", action="store_true", help="Output JSON instead of text")
    p.add_argument("--recursive", "-r", action="store_true", help="Recurse into subdirectories")
    p.add_argument("--threshold", type=float, default=0.0,
                   help="Only show results with overall suspicion >= this (default 0)")
    args = p.parse_args()

    target = Path(args.path)
    if target.is_file():
        files = [target]
    elif target.is_dir():
        pattern = "**/*" if args.recursive else "*"
        files = [f for f in target.glob(pattern)
                 if f.is_file() and f.suffix.lower() in {".png", ".bmp", ".tiff", ".tif", ".jpg", ".jpeg", ".gif"}]
    else:
        print(f"Not a file or directory: {target}", file=sys.stderr)
        return 2

    reports = []
    for f in files:
        try:
            img = Image.open(f)
            r = analyze(img, path=str(f))
        except Exception as e:
            print(f"[ERROR] {f}: {e}", file=sys.stderr)
            continue
        if r.overall_suspicion >= args.threshold:
            reports.append(r)

    # Sort most-suspicious first
    reports.sort(key=lambda r: r.overall_suspicion, reverse=True)

    if args.json:
        print(json.dumps([r.to_dict() for r in reports], indent=2))
    else:
        if not reports:
            print("No images matched the threshold.")
        for r in reports:
            print(_format_report_text(r))
            print()

    # Exit code: non-zero if anything looks like stego
    return 1 if any(r.verdict == "STEGO" for r in reports) else 0


if __name__ == "__main__":
    raise SystemExit(_cli())
