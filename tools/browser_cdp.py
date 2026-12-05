"""Use the installed Edge browser through CDP with standard-library transport."""
import base64
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import time
import urllib.request
from urllib.parse import urlsplit


class Browser:
    def __init__(self, profile, port=19222):
        self.port = port
        executable = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
        profile.mkdir(parents=True, exist_ok=True)
        # Never attach to a previous tool or a user's existing debugger.
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
        self.process = subprocess.Popen([str(executable), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
                                         "--no-default-browser-check", f"--remote-debugging-port={port}",
                                         "--remote-allow-origins=*", f"--user-data-dir={profile}", "about:blank"],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 20
        while True:
            try:
                with opener.open(f"http://127.0.0.1:{port}/json/list", timeout=1) as response:
                    pages = json.load(response)
                endpoint = next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page")
                break
            except (OSError, StopIteration):
                if time.monotonic() > deadline:
                    self.process.terminate()
                    raise RuntimeError("Edge CDP did not become ready")
                time.sleep(0.1)
        address = urlsplit(endpoint)
        self.socket = socket.create_connection((address.hostname, address.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        request = (f"GET {address.path} HTTP/1.1\r\nHost: {address.netloc}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.socket.sendall(request.encode())
        header = bytearray()
        while not header.endswith(b"\r\n\r\n"):
            piece = self.socket.recv(1)
            if not piece or len(header) >= 8192:
                self.socket.close()
                self.process.terminate()
                raise RuntimeError("Edge closed or sent an invalid WebSocket upgrade")
            header += piece
        if b" 101 " not in header:
            raise RuntimeError("Edge WebSocket upgrade failed")
        self.sequence = 0
        self.exceptions = []
        self.call("Runtime.enable")
        self.call("Page.enable")

    def read(self, count):
        result = bytearray()
        while len(result) < count:
            piece = self.socket.recv(count - len(result))
            if not piece:
                raise RuntimeError("Edge CDP disconnected")
            result += piece
        return bytes(result)

    def send_frame(self, payload, opcode=1):
        size, mask = len(payload), os.urandom(4)
        header = bytes([0x80 | opcode])
        header += bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack("!H", size) if size < 65536 else bytes([0x80 | 127]) + struct.pack("!Q", size)
        self.socket.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def receive(self):
        result = bytearray()
        while True:
            flags, length = self.read(2)
            masked, size = length & 0x80, length & 0x7f
            if size == 126:
                size = struct.unpack("!H", self.read(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self.read(8))[0]
            mask = self.read(4) if masked else None
            payload = self.read(size)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if flags & 15 == 8:
                raise RuntimeError("Edge CDP socket closed")
            if flags & 15 == 9:
                self.send_frame(payload, 10)
                continue
            result += payload
            if flags & 0x80:
                return json.loads(result)

    def call(self, method, parameters=None):
        self.sequence += 1
        self.send_frame(json.dumps({"id": self.sequence, "method": method, "params": parameters or {}}).encode())
        while True:
            message = self.receive()
            if message.get("method") == "Runtime.exceptionThrown":
                self.exceptions.append(message["params"])
            if message.get("id") == self.sequence:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    def evaluate(self, expression):
        result = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True})
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    def navigate(self, url):
        result = self.call("Page.navigate", {"url": url})
        if result.get("errorText"):
            raise RuntimeError("Browser navigation failed: " + result["errorText"])
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                if self.evaluate("document.readyState === 'complete' && location.href.startsWith('http') && location.href !== 'about:blank'"):
                    return
            except RuntimeError:
                pass
            time.sleep(0.1)
        raise RuntimeError("Browser navigation timed out")

    def close(self):
        try:
            self.call("Browser.close")
        except (OSError, RuntimeError):
            pass
        self.socket.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.terminate()
