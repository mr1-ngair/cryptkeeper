import base64
import hashlib
import os
from flask import Flask, jsonify, request, send_from_directory
from cryptography.fernet import Fernet, InvalidToken

STATIC_DIR = "public" if os.path.isdir("public") else "ui"
app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="")

def derive_key(answer: str) -> bytes:
    digest = hashlib.sha256(answer.strip().lower().encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)

@app.get("/")
def index():
    index_path = os.path.join(STATIC_DIR, "index.html")
    with open(index_path, "r", encoding="utf-8") as f:
        html = f.read()
    if "demo-bridge.js" not in html:
        html = html.replace("</head>", "  <script src=\"/demo-bridge.js\"></script>\n</head>")
    return html

@app.post("/api/seal")
def api_seal():
    data = request.get_json(silent=True) or {}
    raw_text = data.get("text", "GrimVault Sealed Payload").encode("utf-8")
    answer = data.get("answer", "grimvault")
    token = Fernet(derive_key(answer)).encrypt(raw_text).decode("utf-8")
    return jsonify({
        "status": "ok",
        "encrypted_token": token,
        "guardian": data.get("guardian", "The Mischievous Ghost"),
        "question": data.get("question", "What word seals the GrimVault?")
    })

@app.post("/api/unseal")
def api_unseal():
    data = request.get_json(silent=True) or {}
    token = data.get("encrypted_token", "").encode("utf-8")
    answer = data.get("answer", "")
    attempts = int(data.get("attempts", 0))
    try:
        decrypted = Fernet(derive_key(answer)).decrypt(token).decode("utf-8")
        return jsonify({"status": "ok", "unlocked": True, "payload": decrypted})
    except InvalidToken:
        attempts += 1
        tier = "The Grim Reaper" if attempts >= 3 else ("The Crypt Banshee" if attempts == 2 else "The Mischievous Ghost")
        return jsonify({
            "status": "ok",
            "unlocked": False,
            "attempts": attempts,
            "guardian_tier": tier,
            "message": f"Wrong answer! The guardian escalates to {tier}."
        })

@app.get("/<path:filename>")
def static_files(filename):
    return send_from_directory(STATIC_DIR, filename)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
