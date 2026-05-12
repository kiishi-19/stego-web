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
├── app.py              # Flask routes
├── stego.py            # Core encode/decode (numpy + zlib + magic header)
├── requirements.txt
├── templates/index.html
└── static/
    ├── style.css
    └── app.js
```

## What this tool is NOT

This tool stores text inside an image. The recipient reads the text back. There is
no auto-execution of hidden payloads. If you need that, you don't want
steganography — you want malware, and I won't build that.
