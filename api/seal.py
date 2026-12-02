from http.server import BaseHTTPRequestHandler
import base64, hashlib, json
from cryptography.fernet import Fernet

def derive_key(answer):
    digest = hashlib.sha256(answer.strip().lower().encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "endpoint": "seal"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        raw_text = data.get("text", "GrimVault Sealed Payload").encode("utf-8")
        answer = data.get("answer", "grimvault")
        token = Fernet(derive_key(answer)).encrypt(raw_text).decode("utf-8")
        body = json.dumps({
            "status": "ok",
            "encrypted_token": token,
            "guardian": data.get("guardian", "The Mischievous Ghost"),
            "question": data.get("question", "What word seals the GrimVault?")
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
