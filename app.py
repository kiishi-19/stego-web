"""
Flask web app for LSB steganography.

Routes:
  GET  /          -> single-page UI
  POST /info      -> multipart: image. Returns capacity + format warning.
  POST /encode    -> multipart: image + message. Returns PNG with hidden text.
                     Response headers expose size metadata.
  POST /decode    -> multipart: image. Returns JSON {message, info}.
"""

import io

from flask import Flask, jsonify, render_template, request, send_file
from PIL import Image

import stego


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB cap


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/info", methods=["POST"])
def info_route():
    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400
    try:
        f = request.files["image"]
        image = Image.open(f.stream)
        warning = stego.detect_format_warning(image.format)
        return jsonify({
            "width": image.width,
            "height": image.height,
            "format": image.format,
            "capacity_bytes": stego.capacity_bytes_for_message(image),
            "warning": warning,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/encode", methods=["POST"])
def encode_route():
    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400

    message = request.form.get("message", "")
    if not message:
        return jsonify({"error": "Message is empty"}), 400

    compress = request.form.get("compress", "1") != "0"

    try:
        upload = request.files["image"]
        image = Image.open(upload.stream)
        encoded, info = stego.encode(image, message, compress=compress)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": f"Failed to process image: {e}"}), 400

    buf = io.BytesIO()
    # PNG is mandatory (lossless). optimize=True + compress_level=9 give the
    # smallest output. This is what fixes the 2MB -> 14MB blowup when the
    # original was a JPG.
    encoded.save(buf, format="PNG", optimize=True, compress_level=9)
    buf.seek(0)
    out_size = buf.getbuffer().nbytes

    response = send_file(
        buf,
        mimetype="image/png",
        as_attachment=True,
        download_name="hidden.png",
    )
    # Expose stats so the UI can show "raw 1200B -> stored 480B (60% saved)"
    response.headers["X-Raw-Bytes"] = str(info["raw_bytes"])
    response.headers["X-Stored-Bytes"] = str(info["stored_bytes"])
    response.headers["X-Compressed"] = "1" if info["compressed"] else "0"
    response.headers["X-Output-Size"] = str(out_size)
    response.headers["Access-Control-Expose-Headers"] = (
        "X-Raw-Bytes, X-Stored-Bytes, X-Compressed, X-Output-Size"
    )
    return response


@app.route("/decode", methods=["POST"])
def decode_route():
    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400

    try:
        image = Image.open(request.files["image"].stream)
        message, info = stego.decode(image)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": f"Failed to process image: {e}"}), 400

    return jsonify({"message": message, "info": info})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
