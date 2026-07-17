"""
Brute-force test: connect to Plasticity via RAW TCP + WebSocket handshake,
send put_some with a hardcoded triangle. No websockets library, no Maya.
"""
import socket
import struct
import array
import hashlib
import base64

HOST = "localhost"
PORT = 8980
WS_KEY = base64.b64encode(b"0123456789abcdef").decode()

# Hardcoded triangle
positions = [0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0, 0.0]
indices = [0, 1, 2]
sizes = [3]


def build_put_some():
    """Build the EXACT same put_some binary as the Blender addon."""
    msg = bytearray()
    msg += struct.pack("<I", 31)  # PUT_SOME_1
    msg += struct.pack("<I", 2)   # msg_id

    fnb = b"Untitled"
    pad = (4 - (len(fnb) % 4)) % 4
    msg += struct.pack("<I", len(fnb))
    msg += fnb
    msg += b'\x00' * pad

    msg += struct.pack("<I", 0)  # num_groups
    msg += struct.pack("<I", 1)  # num_items

    # Item strings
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

    msg += struct.pack("<I", len(sizes))
    msg += struct.pack("<I", len(indices))
    msg += array.array('I', indices).tobytes()
    msg += array.array('I', sizes).tobytes()

    return bytes(msg)


def ws_send(sock, data):
    """Send a binary WebSocket frame."""
    frame = bytearray()
    frame.append(0x82)  # FIN + BINARY opcode
    length = len(data)
    if length < 126:
        frame.append(length)
    elif length < 65536:
        frame.append(126)
        frame += struct.pack(">H", length)
    frame += data
    sock.sendall(bytes(frame))


def ws_recv(sock):
    """Receive and decode a WebSocket frame."""
    header = sock.recv(2)
    if len(header) < 2:
        return None
    opcode = header[0] & 0x0F
    masked = header[1] & 0x80
    length = header[1] & 0x7F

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

    # WebSocket handshake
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
    print("Handshake OK: {}".format(resp.split(b"\r\n")[0]))

    # Receive handshake response from Plasticity (HANDSHAKE_1 message)
    data, op = ws_recv(sock)
    print("Plasticity handshake: {} bytes".format(len(data) if data else 0))

    # Build and send put_some
    put_msg = build_put_some()
    print("Sending put_some: {} bytes".format(len(put_msg)))
    print("Hex: {}".format(put_msg.hex()))
    ws_send(sock, put_msg)

    # Wait for response
    data, op = ws_recv(sock)
    if data:
        view = memoryview(data)
        msg_type = int.from_bytes(view[0:4], 'little')
        print("Response: {} bytes, type={}".format(len(data), msg_type))
        if msg_type == 31:
            msg_id = int.from_bytes(view[4:8], 'little')
            code = int.from_bytes(view[8:12], 'little')
            ng = int.from_bytes(view[12:16], 'little')
            ni = int.from_bytes(view[16:20], 'little')
            print("  msg_id={} code={} groups={} items={}".format(msg_id, code, ng, ni))
            if ni > 0:
                off = 20
                il = int.from_bytes(view[off:off+4], 'little'); off += 4
                bid = view[off:off+il].tobytes().decode(); off += il
                off += (4 - (il % 4)) % 4
                sid = int.from_bytes(view[off:off+4], 'little')
                vid = int.from_bytes(view[off+4:off+8], 'little')
                print("  item: blender_id={} stable_id={} version={}".format(bid, sid, vid))
                if sid > 0:
                    print(">>> SUCCESS: stable_id > 0! Protocol works!")
                else:
                    print(">>> FAIL: stable_id = 0 (raw TCP also fails)")

    sock.close()
    print("Done.")


if __name__ == "__main__":
    main()
