# Stego Web

Hide text, code, or shell scripts inside an image using LSB (Least Significant Bit) steganography.

The hidden content is stored as **inert text**. The decoder reads it back. Nothing
runs automatically — if you decode shell text and want to execute it, you copy it
into your terminal yourself.

## What's new in v2

- **zlib compression** of the payload (text/code shrinks ~60–99%, so we touch fewer pixels)
- **Magic header** `STG1` + version byte — decode now detects "no message here" instead of returning garbage
- **PNG output is optimized** (`optimize=True, compress_level=9`) — fixes huge output sizes
- **JPG input warning** — JPG decodes to noisy pixels that PNG can't compress well. The UI warns you.
- **numpy-backed encode/decode** — fast even on 20MP images
- **Monospace code editor**, char counter, copy button on decode, file-size readout

## Setup

```bash
cd ~/CF_projects/stego-web
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open <http://localhost:5000>.

## Why JPG input makes a huge output

If your input is a 2 MB JPG, the output PNG will usually be **larger than 2 MB**.
That's not a bug — it's physics:

1. JPG is lossy-compressed. A 2 MB JPG decodes to ~5–30 MB of raw pixels.
2. JPG compression introduces fine noise everywhere.
3. PNG is lossless, and lossless compressors can't compress noise well.

**For smallest output**: start with a PNG or BMP. The UI shows a warning when you
upload a JPG.

## Payload format

```
MAGIC   (4 bytes) = "STG1"
VERSION (1 byte)  = 1
FLAGS   (1 byte)  = bit0: zlib-compressed
LENGTH  (4 bytes) = payload size in bytes, big-endian
PAYLOAD (LENGTH bytes) = UTF-8 text, optionally zlib-compressed
```

Bits are laid out in row-major order across pixel LSBs (R, G, B per pixel).

## Capacity

- 3 bits per pixel
- 80 bits header overhead (10 bytes)
- 1000×1000 image → ~374 KB of uncompressed text capacity
- With zlib, repetitive code/text often fits 10–100× more

## Project layout

```
stego-web/
├── app.py                   # Flask routes
├── stego.py                 # Core encode/decode (numpy + zlib + magic header)
├── stegdetect.py            # LSB detection: chi-square + SPA + magic sniff
├── test_detector.py         # Ground-truth eval (easy: with our magic header)
├── test_detector_hard.py    # Ground-truth eval (hard: header-less random LSB)
├── requirements.txt
├── templates/index.html
└── static/
    ├── style.css
    └── app.js
```

## Blue-team: detecting LSB stego (`stegdetect.py`)

A separate tool that takes an image and produces a verdict: `CLEAN`, `SUSPICIOUS`, or `STEGO`.
Three detectors run in parallel and the highest suspicion score wins:

1. **Magic header sniff** — checks the first ~80 LSBs for known stego-tool signatures (`STG1`, etc.). Precise when it fires, useless against custom tools.
2. **Chi-square attack** (Westfeld & Pfitzmann 1999) — LSB embedding equalizes pairs of pixel values `(2k, 2k+1)`. Chi-square measures the deviation from the expected "clean photo" distribution.
3. **Sample Pair Analysis** (Dumitrescu et al. 2003) — looks at horizontally adjacent pixel pairs and estimates the embedding rate from their LSB relationships.

### CLI usage

```bash
# Single image
.venv/bin/python stegdetect.py path/to/image.png

# Whole directory, JSON output, only show suspicious
.venv/bin/python stegdetect.py images/ --recursive --threshold 0.5 --json
```

Exit code is **1** if any image is flagged as STEGO. Useful in CI / batch scanning.

### Honest detection results

Two test harnesses ship with this repo. Run them yourself:

```bash
.venv/bin/python test_detector.py        # easy case
.venv/bin/python test_detector_hard.py   # adversarial case
```

| Scenario | Recall | Why |
|---|---|---|
| Stego made by **this tool** (has `STG1` magic header) | **100%** | Magic sniff catches it instantly |
| Stego made with **raw LSB embedding** (no header, random payload) | **20%** | Chi-square only fires when the image is heavily filled (>30% capacity) |

**The lesson**: classical statistical stego detection is good at catching *bulk* LSB embedding (think: someone hiding a 1 MB document in a 5 MB image). It's bad at catching *targeted* small payloads (think: a 500-byte command-and-control beacon). Real-world detectors like StegExpose and ML-based tools stack many more features on top.

This is the same lesson that applies to **Cloudflare Email Security**: signature-based detection is fast but bypassable, statistical/behavioral detection catches bulk threats, and stopping the long tail requires layered controls (sandboxing, sender reputation, link rewriting).

## Running in a VM (sandboxed testing)

If you want to test stego artifacts in isolation:

```bash
# In a fresh Ubuntu/Debian VM
sudo apt update && sudo apt install -y python3 python3-venv git
git clone https://github.com/kiishi-19/stego-web
cd stego-web
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the detector (no network needed)
python stegdetect.py some-image.png

# Or run the web app (only listens on localhost:5000)
python app.py
```

The web app binds to `127.0.0.1` by default — it's not reachable from outside the VM unless you change that.

## What this tool is NOT

This tool stores text inside an image. The recipient reads the text back. There is
no auto-execution of hidden payloads. If you need that, you don't want
steganography — you want malware, and I won't build that.
