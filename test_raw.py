"""
Brute-force test: connect to Plasticity via RAW TCP + WebSocket handshake,
subscribe, send put_some. No websockets library, no Maya, no asyncio.
"""
import socket
import struct
import array
import base64

HOST = "localhost"
PORT = 8980
WS_KEY = base64.b64encode(b"0123456789abcdef").decode()

# Hardcoded triangle
positions = [0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0, 0.0]
indices = [0, 1, 2]
sizes = [3]


def build_message(msg_type, msg_id, body=b""):
    """Pack a Plasticity binary message."""
    return struct.pack("<II", msg_type, msg_id) + body


def build_put_some():
    """Build the EXACT same put_some binary as the Blender addon."""
    msg = bytearray()
    msg += struct.pack("<I", 31)  # PUT_SOME_1
    msg += struct.pack("<I", 3)   # msg_id

    fnb = b"Untitled"
    pad = (4 - (len(fnb) % 4)) % 4
    msg += struct.pack("<I", len(fnb))
    msg += fnb
    msg += b'\x00' * pad

    msg += struct.pack("<I", 0)  # num_groups
    msg += struct.pack("<I", 1)  # num_items

    for val in ("test_raw_001", "TestRaw", ""):
        data = val.encode('utf-8')
        pad = (4 - (len(data) % 4)) % 4
        msg += struct.pack("<I", len(data))
        msg += data
        msg += b'\x00' * pad

    msg += struct.pack("<I", 0)  # existing_stable_id
    msg += struct.pack("<Q", 0)  # options

    msg += struct.pack("<I", len(positions) // 3)
    msg += array.array('f', positions).tobytes()

    msg += struct.pack("<I", len(sizes))     # face_count
    msg += struct.pack("<I", len(indices))   # index_count
    msg += array.array('I', indices).tobytes()
    msg += array.array('I', sizes).tobytes()

    return bytes(msg)


def ws_send(sock, data):
    """Send a binary WebSocket frame."""
    frame = bytearray()
    frame.append(0x82)  # FIN + BINARY
    length = len(data)
    if length < 126:
        frame.append(length)
    elif length < 65536:
        frame.append(126)
        frame += struct.pack(">H", length)
    frame += data
    sock.sendall(bytes(frame))


def ws_recv(sock):
    """Receive and decode a WebSocket frame. Returns (payload, opcode) or (None, None)."""
    header = sock.recv(2)
    if len(header) < 2:
        return None, None
    opcode = header[0] & 0x0F
    masked = header[1] & 0x80
    length = header[1] & 0x7F
    print("    ws_recv: opcode={}, masked={}, len={}".format(opcode, bool(masked), length))

    if length == 126:
        length = struct.unpack(">H", sock.recv(2))[0]
    elif length == 127:
        length = struct.unpack(">Q", sock.recv(8))[0]

    if masked:
        mask = sock.recv(4)

    payload = bytearray()
    while len(payload) < length:
        chunk = sock.recv(length - len(payload))
        if not chunk:
            break
        payload += chunk

    if masked:
        for i in range(len(payload)):
            payload[i] ^= mask[i % 4]

    return bytes(payload), opcode


def main():
    print("Connecting raw TCP to {}:{}...".format(HOST, PORT))
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)
    sock.connect((HOST, PORT))
    print("TCP connected!")

    # WebSocket upgrade handshake
    req = (
        "GET / HTTP/1.1\r\n"
        "Host: {}:{}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        "Sec-WebSocket-Key: {}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    ).format(HOST, PORT, WS_KEY)
    sock.sendall(req.encode())

    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    # Extract any leftover bytes after \r\n\r\n (these are WebSocket frames)
    header_end = resp.index(b"\r\n\r\n") + 4
    leftover = resp[header_end:]
    print("Handshake OK: {}".format(resp[:header_end].split(b"\r\n")[0].decode()))
    if leftover:
        print("  ({} leftover bytes for WebSocket)".format(len(leftover)))

    # 1. Send handshake (client initiates: HANDSHAKE_1)
    hs_msg = build_message(100, 1)  # HANDSHAKE_1
    print("[1] Sending handshake...")
    ws_send(sock, hs_msg)
    data, _ = ws_recv(sock)
    if data:
        print("[1] Handshake response: {} bytes, hex={}".format(len(data), data[:16].hex()))

    # 2. Subscribe (Blender always does this before put_some)
    sub_msg = build_message(23, 2)  # SUBSCRIBE_ALL_1
    print("[2] Sending subscribe_all...")
    ws_send(sock, sub_msg)

    # 3. Send put_some
    put_msg = build_put_some()
    print("[3] Sending put_some: {} bytes".format(len(put_msg)))
    ws_send(sock, put_msg)

    # 4. Receive all responses with timeout
    print("[4] Waiting for responses...")
    import time
    sock.settimeout(2.0)
    for attempt in range(8):
        try:
            data, op = ws_recv(sock)
            if not data:
                break
            view = memoryview(data)
            mt = int.from_bytes(view[0:4], 'little')
            tag = "?"
            if mt == 0: tag = "TRANSACTION"
            elif mt == 31: tag = "PUT_SOME"
            elif mt == 10: tag = "NEW_VERSION"
            else: tag = "TYPE_{}".format(mt)
            print("  [{}] {}: {} bytes".format(attempt + 1, tag, len(data)))

            if mt == 0:
                print("    >>> TRANSACTION! Plasticity created the object!")
            elif mt == 31:
                code = int.from_bytes(view[8:12], 'little')
                ni = int.from_bytes(view[16:20], 'little')
                if ni > 0:
                    off = 20
                    il = int.from_bytes(view[off:off+4], 'little'); off += 4
                    bid = view[off:off+il].tobytes().decode(); off += il
                    off += (4 - (il % 4)) % 4
                    sid = int.from_bytes(view[off:off+4], 'little')
                    print("    code={} stable_id={}".format(code, sid))
                    print("    >>> SUCCESS!" if sid > 0 else "    >>> FAIL (stable_id=0)")
        except socket.timeout:
            print("  Timeout — no more messages")
            break

    sock.close()
    print("Done.")


if __name__ == "__main__":
    main()
