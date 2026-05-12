"""
Harder evaluation: bypass the magic-header detector.

Encode payloads WITHOUT our STG1 header (raw LSB embedding) so we force
chi-square and SPA to actually do the detection work. This is closer to what
you'd face if an attacker used a custom or modified stego tool.
"""

import numpy as np
from PIL import Image

import stegdetect
from test_detector import make_synthetic_photo


def encode_raw_lsb(img: Image.Image, payload: bytes) -> Image.Image:
    """LSB-embed `payload` with NO magic header, NO length, NO compression."""
    arr = np.array(img.convert("RGB"), dtype=np.uint8)
    flat = arr.reshape(-1).copy()

    bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))
    if len(bits) > len(flat):
        raise ValueError("Payload too big for image")

    flat[: len(bits)] = (flat[: len(bits)] & 0xFE) | bits
    return Image.fromarray(flat.reshape(arr.shape), "RGB")


def run() -> None:
    print("=" * 78)
    print("HARDER EVALUATION: header-less LSB embedding (chi-square + SPA only)")
    print("=" * 78)

    cases = []
    for i in range(5):
        cases.append((f"clean_{i}", make_synthetic_photo(seed=300 + i), "clean"))

    # Use random bytes so payload looks indistinguishable from noise (worst case
    # for chi-square because random LSBs already match the "embedded" pattern
    # AND because they don't have a magic header)
    rng = np.random.default_rng(42)
    for i, n in enumerate([100, 1_000, 10_000, 50_000, 150_000]):
        base = make_synthetic_photo(seed=400 + i)
        payload = bytes(rng.integers(0, 256, n, dtype=np.uint8))
        cases.append((f"stego_raw_{n}B", encode_raw_lsb(base, payload), "stego"))

    print(f"\n{'Image':<22} {'Truth':<8} {'Verdict':<12} {'Score':<7} "
          f"{'Magic':<7} {'ChiSq':<7} {'SPA':<7}")
    print("-" * 78)

    tp = fp = tn = fn = 0
    for label, img, truth in cases:
        r = stegdetect.analyze(img, path=label)
        det = {d.name: d.suspicion for d in r.detectors}
        predicted_stego = r.verdict in ("STEGO", "SUSPICIOUS")
        actual_stego = truth == "stego"

        tp += int(predicted_stego and actual_stego)
        fp += int(predicted_stego and not actual_stego)
        tn += int(not predicted_stego and not actual_stego)
        fn += int(not predicted_stego and actual_stego)

        print(f"{label:<22} {truth:<8} {r.verdict:<12} "
              f"{r.overall_suspicion:<7.2f} "
              f"{det.get('magic_header', 0):<7.2f} "
              f"{det.get('chi_square', 0):<7.2f} "
              f"{det.get('sample_pair', 0):<7.2f}")

    print("-" * 78)
    print(f"\nTP={tp}  TN={tn}  FP={fp}  FN={fn}")
    total = tp + tn + fp + fn
    if total:
        print(f"Accuracy: {(tp+tn)/total*100:.1f}%")
        if tp + fn:
            print(f"Recall (catch rate on stego): {tp/(tp+fn)*100:.1f}%")
        if tp + fp:
            print(f"Precision: {tp/(tp+fp)*100:.1f}%")

    print("\nNote: payload sizes that fill <5% of the image are genuinely hard to")
    print("detect with these classical methods. Modern stego often hides this little.")


if __name__ == "__main__":
    run()
