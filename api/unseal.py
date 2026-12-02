from http.server import BaseHTTPRequestHandler
import base64, hashlib, json
from cryptography.fernet import Fernet, InvalidToken

def derive_key(answer):
    digest = hashlib.sha256(answer.strip().lower().encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "endpoint": "unseal"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        token = data.get("encrypted_token", "").encode("utf-8")
        answer = data.get("answer", "")
        attempts = int(data.get("attempts", 0))
        try:
            decrypted = Fernet(derive_key(answer)).decrypt(token).decode("utf-8")
            payload = {"status": "ok", "unlocked": True, "payload": decrypted}
        except InvalidToken:
            attempts += 1
            tier = "The Grim Reaper" if attempts >= 3 else ("The Crypt Banshee" if attempts == 2 else "The Mischievous Ghost")
            payload = {
                "status": "ok",
                "unlocked": False,
                "attempts": attempts,
                "guardian_tier": tier,
                "message": f"Wrong answer! The guardian escalates to {tier}."
            }
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
