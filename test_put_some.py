"""
Standalone test: send put_some to Plasticity using the same binary protocol.
Run from the command line: python test_put_some.py
"""
import asyncio
import struct
import array

try:
    from Plasticity_Link_Maya.libs.websockets import client
    from Plasticity_Link_Maya.libs.websockets.exceptions import ConnectionClosed
except ImportError:
    from libs.websockets import client
    from libs.websockets.exceptions import ConnectionClosed

SERVER = "localhost:8980"
FILENAME = "Untitled"

# Hardcoded simple triangle (matching Blender format exactly)
positions = [
    0.0, 0.0, 0.0,
    10.0, 0.0, 0.0,
    0.0, 10.0, 0.0,
]
indices = [0, 1, 2]
sizes = [3]

blender_id = "test_triangle_001"
name = "TestTriangle"
parent_id = ""  # root level
existing_stable_id = 0
options = 0  # KIND_MESH
groups = []  # no groups


async def send_test():
    print("Connecting to {}...".format(SERVER))
    async with client.connect("ws://" + SERVER, max_size=2**32-1) as ws:
        print("Connected!")

        # Handshake
        message = struct.pack("<I", 100)  # HANDSHAKE_1
        message += struct.pack("<I", 1)   # msg_id=1
        await ws.send(message)
        resp = await ws.recv()
        print("Handshake response: {} bytes".format(len(resp)))

        # Now send put_some
        msg = bytearray()
        msg += struct.pack("<I", 31)  # PUT_SOME_1
        msg += struct.pack("<I", 2)   # msg_id=2

        # Filename
        fnb = FILENAME.encode('utf-8')
        pad = (4 - (len(fnb) % 4)) % 4
        msg += struct.pack("<I", len(fnb))
        msg += fnb
        msg += b'\x00' * pad

        # Groups
        msg += struct.pack("<I", len(groups))

        # Items
        msg += struct.pack("<I", 1)

        for key in ("blender_id", "name", "parent_blender_collection_id"):
            val = {"blender_id": blender_id, "name": name, "parent_blender_collection_id": parent_id}[key]
            data = val.encode('utf-8')
            pad = (4 - (len(data) % 4)) % 4
            msg += struct.pack("<I", len(data))
            msg += data
            msg += b'\x00' * pad

        msg += struct.pack("<I", existing_stable_id)
        msg += struct.pack("<Q", options)

        # Positions using array.array (identical to our Maya code)
        msg += struct.pack("<I", len(positions) // 3)
        msg += array.array('f', positions).tobytes()

        # Face data
        msg += struct.pack("<I", len(sizes))
        msg += struct.pack("<I", len(indices))
        msg += array.array('I', indices).tobytes()
        msg += array.array('I', sizes).tobytes()

        print("Sending put_some: {} bytes".format(len(msg)))
        print("Hex: {}".format(msg.hex()))

        await ws.send(bytes(msg))

        # Wait for response
        resp = await ws.recv()
        print("Response: {} bytes".format(len(resp)))
        view = memoryview(resp)
        msg_type = int.from_bytes(view[0:4], 'little')
        msg_id = int.from_bytes(view[4:8], 'little')
        print("  type={}, msg_id={}".format(msg_type, msg_id))

        # If type is TRANSACTION (0), it means the put_some created objects!
        if msg_type == 0:
            print("SUCCESS: Plasticity sent transaction update!")
        elif msg_type == 31:  # PUT_SOME_1
            code = int.from_bytes(view[8:12], 'little')
            ng = int.from_bytes(view[12:16], 'little')
            ni = int.from_bytes(view[16:20], 'little')
            print("  code={}, groups={}, items={}".format(code, ng, ni))
            if ni > 0:
                # Parse first item
                offset = 20
                id_len = int.from_bytes(view[offset:offset+4], 'little')
                offset += 4
                bid = view[offset:offset+id_len].tobytes().decode('utf-8')
                offset += id_len
                offset += (4 - (id_len % 4)) % 4
                sid = int.from_bytes(view[offset:offset+4], 'little')
                vid = int.from_bytes(view[offset+4:offset+8], 'little')
                print("  item: blender_id={}, stable_id={}, version={}".format(bid, sid, vid))
                if sid > 0:
                    print("SUCCESS: stable_id > 0!")
                else:
                    print("FAIL: stable_id = 0")

        # Try to receive more messages
        try:
            resp2 = await asyncio.wait_for(ws.recv(), timeout=2.0)
            print("Additional message: {} bytes".format(len(resp2)))
        except asyncio.TimeoutError:
            print("No additional messages.")


if __name__ == "__main__":
    asyncio.run(send_test())
