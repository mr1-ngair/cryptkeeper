from http.server import BaseHTTPRequestHandler
import base64, hashlib, json
from cryptography.fernet import Fernet

def derive_key(answer: str) -> bytes:
    digest = hashlib.sha256(answer.strip().lower().encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)

class handler(BaseHTTPRequestHandler):
    def _reply(self, payload: dict, status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._reply({"status": "ok", "endpoint": "seal"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        raw_text = data.get("text", "GrimVault Sealed Payload").encode("utf-8")
        answer = data.get("answer", "grimvault")
        token = Fernet(derive_key(answer)).encrypt(raw_text).decode("utf-8")
        self._reply({
            "status": "ok",
            "encrypted_token": token,
            "guardian": data.get("guardian", "The Mischievous Ghost"),
            "question": data.get("question", "What word seals the GrimVault?")
        })