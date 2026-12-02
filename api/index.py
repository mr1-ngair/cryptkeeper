from http.server import BaseHTTPRequestHandler
import base64
import hashlib
import json
from cryptography.fernet import Fernet, InvalidToken

def derive_key(answer: str) -> bytes:
    digest = hashlib.sha256(answer.strip().lower().encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)

class handler(BaseHTTPRequestHandler):
    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")

        if self.path.endswith("/api/seal"):
            raw_text = data.get("text", "GrimVault Sealed Payload").encode("utf-8")
            answer = data.get("answer", "grimvault")
            token = Fernet(derive_key(answer)).encrypt(raw_text).decode("utf-8")
            self._send_json({
                "status": "ok",
                "encrypted_token": token,
                "guardian": data.get("guardian", "The Mischievous Ghost"),
                "question": data.get("question", "What word seals the GrimVault?")
            })
            return

        if self.path.endswith("/api/unseal"):
            token = data.get("encrypted_token", "").encode("utf-8")
            answer = data.get("answer", "")
            attempts = int(data.get("attempts", 0))
            try:
                decrypted = Fernet(derive_key(answer)).decrypt(token).decode("utf-8")
                self._send_json({"status": "ok", "unlocked": True, "payload": decrypted})
            except InvalidToken:
                attempts += 1
                tier = "The Grim Reaper" if attempts >= 3 else ("The Crypt Banshee" if attempts == 2 else "The Mischievous Ghost")
                self._send_json({
                    "status": "ok",
                    "unlocked": False,
                    "attempts": attempts,
                    "guardian_tier": tier,
                    "message": f"Wrong answer! The guardian escalates to {tier}."
                })
            return

        self._send_json({"status": "error", "message": "Unknown endpoint"}, 404)