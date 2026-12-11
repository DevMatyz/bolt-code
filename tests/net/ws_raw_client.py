"""Hand-made WebSocket frames against ws_echo_server.bt: fragmentation, pings, a 1 MB message, close."""
import base64, os, socket, struct, sys

def frame(op, data, fin=True):
    mask = os.urandom(4)
    n = len(data)
    h = bytes([(0x80 if fin else 0) | op])
    if n < 126: h += bytes([0x80 | n])
    elif n < 65536: h += bytes([0x80 | 126]) + struct.pack(">H", n)
    else: h += bytes([0x80 | 127]) + struct.pack(">Q", n)
    return h + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(data))

def read_frame(s):
    def exact(n):
        b = b""
        while len(b) < n:
            c = s.recv(n - len(b))
            if not c: raise EOFError
            b += c
        return b
    h = exact(2); op = h[0] & 15; n = h[1] & 127
    if n == 126: n = struct.unpack(">H", exact(2))[0]
    elif n == 127: n = struct.unpack(">Q", exact(8))[0]
    return op, exact(n)

s = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
key = base64.b64encode(os.urandom(16)).decode()
s.sendall(f"GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
resp = b""
while b"\r\n\r\n" not in resp: resp += s.recv(1)
import hashlib
want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
print("handshake", resp.startswith(b"HTTP/1.1 101") and want.encode() in resp)
s.sendall(frame(1, b"frag", fin=False) + frame(9, b"are you there") + frame(0, b"mented", fin=False) + frame(0, b" message"))
print(read_frame(s))   # the ping's pong comes first
print(read_frame(s))
big = os.urandom(1 << 20).hex()[: 1 << 20].encode()
s.sendall(frame(1, big))
op, data = read_frame(s)
print("1MB", op, data == big.upper())
s.sendall(frame(8, struct.pack(">H", 1000)))
print("close", read_frame(s)[0])
