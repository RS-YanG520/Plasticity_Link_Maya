"""
Plasticity WebSocket Client — Maya Edition.

Connects to the Plasticity CAD application via WebSocket (binary protocol)
and dispatches messages to the SceneHandler for Maya scene management.

This is a near-direct port of the Blender addon client.py, adapted for Maya:
- Uses maya.utils.executeDeferred instead of bpy.app.timers
- Uses print/cmds.warning instead of operator self.report()
- Identical binary wire protocol (struct.pack/unpack)
"""

import asyncio
import struct
import threading
import weakref
from asyncio import run_coroutine_threadsafe
from enum import Enum

import maya.cmds as cmds
import maya.utils

from .libs.websockets import client
from .libs.websockets.exceptions import (ConnectionClosed, InvalidURI,
                                         WebSocketException)

max_size = 2 ** 32 - 1


# ------------------------------------------------------------------
# Pure-Python binary buffer readers (replaces numpy.frombuffer)
# ------------------------------------------------------------------
def _read_int32_list(view, offset, count):
    """Read count of int32 from a memoryview at offset, return list."""
    fmt = "<{}i".format(count)
    return list(struct.unpack_from(fmt, view, offset))


def _read_float32_list(view, offset, count):
    """Read count of float32 from a memoryview at offset, return list."""
    fmt = "<{}f".format(count)
    return list(struct.unpack_from(fmt, view, offset))


class MessageType(Enum):
    """Binary message types for the Plasticity WebSocket protocol."""
    TRANSACTION_1 = 0
    ADD_1 = 1
    UPDATE_1 = 2
    DELETE_1 = 3
    MOVE_1 = 4
    ATTRIBUTE_1 = 5

    NEW_VERSION_1 = 10
    NEW_FILE_1 = 11

    LIST_ALL_1 = 20
    LIST_SOME_1 = 21
    LIST_VISIBLE_1 = 22
    SUBSCRIBE_ALL_1 = 23
    SUBSCRIBE_SOME_1 = 24
    UNSUBSCRIBE_ALL_1 = 25
    REFACET_SOME_1 = 26

    PUT_SOME_1 = 31

    HANDSHAKE_1 = 100


class ObjectType(Enum):
    """Plasticity object types."""
    SOLID = 0
    SHEET = 1
    WIRE = 2
    GROUP = 5
    EMPTY = 6


class FacetShapeType(Enum):
    """Remeshing facet shape types."""
    ANY = 20500
    CUT = 20501
    CONVEX = 20502


class PlasticityClient:
    """Asynchronous WebSocket client for Plasticity CAD bridge.

    Runs its own asyncio event loop in a daemon thread. All callbacks
    are dispatched to the Maya main thread via executeDeferred.
    """

    def __init__(self, handler):
        self.server = None
        self.connected = False
        self.subscribed = False
        self.filename = None
        self.websocket = None
        self.message_id = 0
        self.handler = handler
        self.loop = asyncio.new_event_loop()
        self.handler.client = self
        self.supported_messages = set()
        self.on_list_complete = None

    # ------------------------------------------------------------------
    # Handshake
    # ------------------------------------------------------------------
    def handshake(self):
        if self.connected:
            self._report("Performing handshake...")
            future = run_coroutine_threadsafe(
                self.handshake_async(), self.loop)
            future.result()

    async def handshake_async(self):
        self.message_id += 1
        message = struct.pack("<I", MessageType.HANDSHAKE_1.value)
        message += struct.pack("<I", self.message_id)
        await self.websocket.send(message)

    def supports(self, message_type):
        try:
            return message_type.value in self.supported_messages
        except Exception:
            return False

    # ------------------------------------------------------------------
    # List
    # ------------------------------------------------------------------
    def list_all(self, on_complete=None):
        if self.connected:
            self._report("Refreshing available meshes...")
            self.on_list_complete = on_complete
            future = run_coroutine_threadsafe(
                self.list_all_async(), self.loop)
            future.result()

    async def list_all_async(self):
        self.message_id += 1
        message = struct.pack("<I", MessageType.LIST_ALL_1.value)
        message += struct.pack("<I", self.message_id)
        await self.websocket.send(message)

    def list_visible(self, on_complete=None):
        if self.connected:
            self._report("Refreshing visible meshes...")
            self.on_list_complete = on_complete
            future = run_coroutine_threadsafe(
                self.list_visible_async(), self.loop)
            future.result()

    async def list_visible_async(self):
        self.message_id += 1
        message = struct.pack("<I", MessageType.LIST_VISIBLE_1.value)
        message += struct.pack("<I", self.message_id)
        await self.websocket.send(message)

    # ------------------------------------------------------------------
    # Subscribe / Unsubscribe
    # ------------------------------------------------------------------
    def subscribe_all(self):
        if self.connected:
            self._report("Subscribing to all meshes...")
            future = run_coroutine_threadsafe(
                self.subscribe_all_async(), self.loop)
            future.result()
            self.subscribed = True

    async def subscribe_all_async(self):
        self.message_id += 1
        message = struct.pack("<I", MessageType.SUBSCRIBE_ALL_1.value)
        message += struct.pack("<I", self.message_id)
        await self.websocket.send(message)

    def unsubscribe_all(self):
        if self.connected:
            self._report("Unsubscribing from all meshes...")
            future = run_coroutine_threadsafe(
                self.unsubscribe_all_async(), self.loop)
            future.result()
            self.subscribed = False

    async def unsubscribe_all_async(self):
        self.message_id += 1
        message = struct.pack("<I", MessageType.UNSUBSCRIBE_ALL_1.value)
        message += struct.pack("<I", self.message_id)
        await self.websocket.send(message)

    def subscribe_some(self, filename, plasticity_ids):
        if self.connected:
            self._report("Subscribing to meshes...")
            future = run_coroutine_threadsafe(
                self.subscribe_some_async(filename, plasticity_ids), self.loop)
            future.result()

    async def subscribe_some_async(self, filename, plasticity_ids):
        if len(plasticity_ids) == 0:
            return
        self.message_id += 1
        message = struct.pack("<I", MessageType.SUBSCRIBE_SOME_1.value)
        message += struct.pack("<I", self.message_id)
        message += struct.pack("<I", len(filename))
        message += struct.pack("<{}s".format(len(filename)), filename.encode('utf-8'))
        padding = (4 - (len(filename) % 4)) % 4
        message += struct.pack("<{}x".format(padding))
        message += struct.pack("<I", len(plasticity_ids))
        for plasticity_id in plasticity_ids:
            message += struct.pack("<I", plasticity_id)
        await self.websocket.send(message)

    # ------------------------------------------------------------------
    # Refacet
    # ------------------------------------------------------------------
    def refacet_some(self, filename, plasticity_ids, relative_to_bbox=True,
                     curve_chord_tolerance=0.01, curve_chord_angle=0.35,
                     surface_plane_tolerance=0.01, surface_plane_angle=0.35,
                     match_topology=True, max_sides=3, plane_angle=0,
                     min_width=0, max_width=0, curve_chord_max=0,
                     shape=FacetShapeType.CUT):
        if self.connected:
            self._report("Refaceting meshes...")
            future = run_coroutine_threadsafe(
                self.refacet_some_async(
                    filename, plasticity_ids, relative_to_bbox,
                    curve_chord_tolerance, curve_chord_angle,
                    surface_plane_tolerance, surface_plane_angle,
                    match_topology, max_sides, plane_angle,
                    min_width, max_width, curve_chord_max, shape),
                self.loop)
            future.result()

    async def refacet_some_async(self, filename, plasticity_ids,
                                 relative_to_bbox=True, curve_chord_tolerance=0.01,
                                 curve_chord_angle=0.35, surface_plane_tolerance=0.01,
                                 surface_plane_angle=0.35, match_topology=True,
                                 max_sides=3, plane_angle=0, min_width=0,
                                 max_width=0, curve_chord_max=0,
                                 shape=FacetShapeType.CUT):
        if len(plasticity_ids) == 0:
            return
        self.message_id += 1
        message = struct.pack("<I", MessageType.REFACET_SOME_1.value)
        message += struct.pack("<I", self.message_id)
        message += struct.pack("<I", len(filename))
        message += struct.pack("<{}s".format(len(filename)), filename.encode('utf-8'))
        padding = (4 - (len(filename) % 4)) % 4
        message += struct.pack("<{}x".format(padding))
        message += struct.pack("<I", len(plasticity_ids))
        for plasticity_id in plasticity_ids:
            message += struct.pack("<I", plasticity_id)
        message += struct.pack("<I", relative_to_bbox)
        message += struct.pack("<f", curve_chord_tolerance)
        message += struct.pack("<f", curve_chord_angle)
        message += struct.pack("<f", surface_plane_tolerance)
        message += struct.pack("<f", surface_plane_angle)
        message += struct.pack("<I", 1 if match_topology else 0)
        message += struct.pack("<I", max_sides)
        message += struct.pack("<f", plane_angle)
        message += struct.pack("<f", min_width)
        message += struct.pack("<f", max_width)
        message += struct.pack("<f", curve_chord_max)
        message += struct.pack("<I", shape.value)
        await self.websocket.send(message)

    # ------------------------------------------------------------------
    # Put (Send to Plasticity)
    # ------------------------------------------------------------------
    def put_some(self, filename, groups, items):
        if self.connected:
            self._report("Uploading {} groups and {} items to Plasticity...".format(
                len(groups), len(items)))
            future = run_coroutine_threadsafe(
                self.put_some_async(filename, groups, items), self.loop)
            future.result()

    async def put_some_async(self, filename, groups, items):
        self.message_id += 1
        message = struct.pack("<I", MessageType.PUT_SOME_1.value)
        message += struct.pack("<I", self.message_id)

        filename_bytes = filename.encode('utf-8')
        filename_padding = (4 - (len(filename_bytes) % 4)) % 4
        message += struct.pack("<I", len(filename_bytes))
        message += filename_bytes
        message += b'\x00' * filename_padding

        message += struct.pack("<I", len(groups))
        for group in groups:
            for key in ("blender_collection_id", "name", "parent_blender_collection_id"):
                data = group[key].encode('utf-8')
                pad = (4 - (len(data) % 4)) % 4
                message += struct.pack("<I", len(data))
                message += data
                message += b'\x00' * pad
            message += struct.pack("<I", group.get("existing_group_id", 0))

        message += struct.pack("<I", len(items))
        for item in items:
            for key in ("blender_id", "name", "parent_blender_collection_id"):
                data = item[key].encode('utf-8')
                pad = (4 - (len(data) % 4)) % 4
                message += struct.pack("<I", len(data))
                message += data
                message += b'\x00' * pad

            message += struct.pack("<I", item.get("existing_stable_id", 0))
            message += struct.pack("<Q", item["options"])

            positions = item["positions"]
            vertex_count = len(positions) // 3
            message += struct.pack("<I", vertex_count)
            # Use array('f') for 32-bit float packing (matches Blender's numpy.float32)
            import array
            pos_arr = array.array('f', positions)
            message += pos_arr.tobytes()

            indices = item["indices"]
            sizes = item["sizes"]
            face_count = len(sizes)
            index_count = len(indices)
            message += struct.pack("<I", face_count)
            message += struct.pack("<I", index_count)
            import array
            message += array.array('I', indices).tobytes()
            message += array.array('I', sizes).tobytes()

        # DEBUG: full hex dump + data check (note: last item's data)
        self._report("put_some: {}B, hex={}".format(len(message), message.hex()))
        await self.websocket.send(message)

    # ------------------------------------------------------------------
    # Connect / Disconnect
    # ------------------------------------------------------------------
    def connect(self, server):
        loop = self.loop
        websocket_thread = threading.Thread(
            target=loop.run_until_complete,
            args=(loop.create_task(self.connect_async(server)),))
        websocket_thread.daemon = True
        websocket_thread.start()

    async def connect_async(self, server):
        self._report("Connecting to server: " + server)
        try:
            async with client.connect("ws://" + server, max_size=max_size) as ws:
                self._report("Connected to server")
                self.websocket = weakref.proxy(ws)
                self.connected = True
                self.message_id = 0
                self.server = server
                self.supported_messages = set()
                self.on_list_complete = None
                maya.utils.executeDeferred(self.handler.on_connect)
                await self.handshake_async()

                while True:
                    try:
                        self._report("Awaiting message")
                        message = await ws.recv()
                        self._report("Received message ({} bytes)".format(len(message)))
                        await self.on_message(ws, message)
                    except ConnectionClosed as e:
                        self._report("Disconnected from server: {}".format(e))
                        self.connected = False
                        self.websocket = None
                        self.filename = None
                        self.subscribed = False
                        self.supported_messages = set()
                        self.on_list_complete = None
                        maya.utils.executeDeferred(self.handler.on_disconnect)
                        break
                    except Exception as e:
                        self._report("Exception: {}".format(e))
        except ConnectionClosed:
            self._report("Disconnected from server")
            self.connected = False
            self.websocket = None
            self.filename = None
            self.subscribed = False
            self.supported_messages = set()
            self.on_list_complete = None
            maya.utils.executeDeferred(self.handler.on_disconnect)
        except InvalidURI:
            self._report("Invalid URI for the WebSocket server")
        except WebSocketException as e:
            self._report("Failed to connect to the server: {}".format(e))
        except OSError as e:
            self._report("Unable to connect to the server: {}".format(e))
        except Exception as e:
            self._report("Unknown error: {}".format(e))

    # ------------------------------------------------------------------
    # Message Dispatch
    # ------------------------------------------------------------------
    async def on_message(self, ws, message):
        view = memoryview(message)
        offset = 0
        msg_val = int.from_bytes(view[offset:offset + 4], 'little')
        message_type = MessageType(msg_val)
        offset += 4

        if message_type == MessageType.TRANSACTION_1:
            self._on_transaction(view, offset, update_only=True)

        elif message_type in (MessageType.LIST_ALL_1, MessageType.LIST_SOME_1,
                               MessageType.LIST_VISIBLE_1):
            message_id = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            code = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            if code != 200:
                self._report("List all failed with code: {}".format(code))
                self.on_list_complete = None
                maya.utils.executeDeferred(
                    lambda c=code: self.handler.on_list_error(c))
                return
            self._on_transaction(view, offset, update_only=False)

        elif message_type == MessageType.NEW_VERSION_1:
            filename_length = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            filename = view[offset:offset + filename_length].tobytes().decode('utf-8')
            offset += filename_length
            padding = (4 - (filename_length % 4)) % 4
            offset += padding
            version = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            self.filename = filename
            maya.utils.executeDeferred(
                lambda f=filename, v=version: self.handler.on_new_version(f, v))

        elif message_type == MessageType.NEW_FILE_1:
            filename_length = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            filename = view[offset:offset + filename_length].tobytes().decode('utf-8')
            self.filename = filename
            maya.utils.executeDeferred(
                lambda f=filename: self.handler.on_new_file(f))

        elif message_type == MessageType.REFACET_SOME_1:
            self._on_refacet(view, offset)

        elif message_type == MessageType.PUT_SOME_1:
            self._on_put_some(view, offset)

        elif message_type == MessageType.HANDSHAKE_1:
            self._on_handshake(view, offset)

    # ------------------------------------------------------------------
    # Message Handlers (binary protocol — identical to Blender version)
    # ------------------------------------------------------------------
    def _on_transaction(self, view, offset, update_only):
        filename_length = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        filename = view[offset:offset + filename_length].tobytes().decode('utf-8')
        offset += filename_length
        self.filename = filename
        padding = (4 - (filename_length % 4)) % 4
        offset += padding
        version = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        num_messages = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4

        self._report("Filename: {}, Version: {}, Num messages: {}".format(
            filename, version, num_messages))

        transaction = {"filename": filename, "version": version,
                       "delete": [], "add": [], "update": []}
        for _ in range(num_messages):
            item_length = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            self._on_message_item(view[offset:offset + item_length], transaction)
            offset += item_length

        if update_only:
            maya.utils.executeDeferred(
                lambda t=transaction: self.handler.on_transaction(t))
        else:
            maya.utils.executeDeferred(
                lambda t=transaction: self.handler.on_list(t))

    def _on_refacet(self, view, offset):
        message_id = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        code = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        if code != 200:
            self._report("Refacet failed with code: {}".format(code))
            maya.utils.executeDeferred(self.handler.on_disconnect)
            return

        filename_length = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        filename = view[offset:offset + filename_length].tobytes().decode('utf-8')
        offset += filename_length
        self.filename = filename
        padding = (4 - (filename_length % 4)) % 4
        offset += padding
        file_version = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        num_items = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4

        plasticity_ids = []
        versions = []
        faces = []
        positions = []
        indices = []
        normals = []
        groups = []
        face_ids = []

        for _ in range(num_items):
            plasticity_id = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            version = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            num_face_facets = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            face = _read_int32_list(view, offset, num_face_facets)
            offset += num_face_facets * 4
            num_positions = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            position = _read_float32_list(view, offset, num_positions)
            offset += num_positions * 4
            num_index = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            index = _read_int32_list(view, offset, num_index)
            offset += num_index * 4
            num_normals = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            normal = _read_float32_list(view, offset, num_normals)
            offset += num_normals * 4
            num_groups = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            group = _read_int32_list(view, offset, num_groups)
            offset += num_groups * 4
            num_face_ids_data = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            face_id = _read_int32_list(view, offset, num_face_ids_data)
            offset += num_face_ids_data * 4

            plasticity_ids.append(plasticity_id)
            versions.append(version)
            faces.append(face)
            positions.append(position)
            indices.append(index)
            normals.append(normal)
            groups.append(group)
            face_ids.append(face_id)

        maya.utils.executeDeferred(
            lambda: self.handler.on_refacet(
                filename, file_version, plasticity_ids, versions,
                faces, positions, indices, normals, groups, face_ids))

    def _on_put_some(self, view, offset):
        message_id = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        code = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        num_groups = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4

        group_results = []
        for _ in range(num_groups):
            cid_len = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            blender_collection_id = view[offset:offset + cid_len].tobytes().decode('utf-8')
            offset += cid_len
            padding = (4 - (cid_len % 4)) % 4
            offset += padding
            group_id = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            group_results.append({"blender_collection_id": blender_collection_id, "group_id": group_id})

        num_items = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        item_results = []
        for _ in range(num_items):
            bid_len = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            blender_id = view[offset:offset + bid_len].tobytes().decode('utf-8')
            offset += bid_len
            padding = (4 - (bid_len % 4)) % 4
            offset += padding
            stable_id = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            version_id = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            item_results.append({"blender_id": blender_id, "stable_id": stable_id, "version_id": version_id})

        if code != 200:
            self._report("PutSome failed with code: {}".format(code))
        else:
            self._report("PutSome succeeded: {} groups, {} items".format(
                len(group_results), len(item_results)))

        maya.utils.executeDeferred(
            lambda: self.handler.on_put_some(code, group_results, item_results))

    def _on_handshake(self, view, offset):
        message_id = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        num_messages = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        self.supported_messages = set()
        for _ in range(num_messages):
            msg_type = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            self.supported_messages.add(msg_type)
        self._report("Handshake complete: {} supported messages".format(num_messages))
        maya.utils.executeDeferred(
            lambda: self.handler.on_handshake(self.supported_messages))

    def _on_message_item(self, view, transaction):
        offset = 0
        msg_val = int.from_bytes(view[offset:offset + 4], 'little')
        message_type = MessageType(msg_val)
        offset += 4
        if message_type == MessageType.DELETE_1:
            num_objects = int.from_bytes(view[offset:offset + 4], 'little')
            offset += 4
            transaction["delete"].extend(
                _read_int32_list(view, offset, num_objects))
        elif message_type == MessageType.ADD_1:
            try:
                transaction["add"].extend(decode_objects(view[4:]))
            except Exception as e:
                self._report("ADD_1 decode error: {}".format(e))
        elif message_type == MessageType.UPDATE_1:
            try:
                transaction["update"].extend(decode_objects(view[4:]))
            except Exception as e:
                self._report("UPDATE_1 decode error: {}".format(e))
        # MOVE_1, ATTRIBUTE_1: silently ignore (SubD-related metadata)

    # ------------------------------------------------------------------
    # Disconnect
    # ------------------------------------------------------------------
    def disconnect(self):
        if self.connected:
            self._report("Closing WebSocket connection...")
            future = run_coroutine_threadsafe(
                self.disconnect_async(), self.loop)
            future.result()
        else:
            self._report("Not connected, nothing to disconnect")

    async def disconnect_async(self):
        websocket = self.websocket
        if websocket:
            await websocket.close()
            del self.websocket
        self.connected = False
        self.filename = None
        self.subscribed = False
        self.supported_messages = set()
        self.on_list_complete = None
        self.websocket = None
        self.handler.on_disconnect()
        self._report("Disconnected from Plasticity server")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _report(self, message):
        """Log a message — called from either async or main thread."""
        print("[Plasticity Link] {}".format(message))


# ------------------------------------------------------------------
# Object Decoding (identical to Blender version)
# ------------------------------------------------------------------
def decode_objects(buffer):
    view = memoryview(buffer)
    num_objects = int.from_bytes(view[:4], 'little')
    offset = 4
    objects = []
    for _ in range(num_objects):
        object_type, object_id, version_id, parent_id, material_id, \
            flags, name, vertices, faces, normals, offset, groups, face_ids = \
            decode_object_data(view, offset)
        objects.append({
            "type": object_type, "id": object_id, "version": version_id,
            "parent_id": parent_id, "material_id": material_id, "flags": flags,
            "name": name, "vertices": vertices, "faces": faces,
            "normals": normals, "groups": groups, "face_ids": face_ids,
        })
    return objects


def decode_object_data(view, offset):
    object_type = int.from_bytes(view[offset:offset + 4], 'little')
    offset += 4
    object_id = int.from_bytes(view[offset:offset + 4], 'little')
    offset += 4
    version_id = int.from_bytes(view[offset:offset + 4], 'little')
    offset += 4
    parent_id = int.from_bytes(view[offset:offset + 4], 'little', signed=True)
    offset += 4
    material_id = int.from_bytes(view[offset:offset + 4], 'little', signed=True)
    offset += 4
    flags = int.from_bytes(view[offset:offset + 4], 'little')
    offset += 4
    name_length = int.from_bytes(view[offset:offset + 4], 'little')
    offset += 4
    name = view[offset:offset + name_length].tobytes().decode('utf-8')
    offset += name_length
    padding = (4 - (name_length % 4)) % 4
    offset += padding

    vertices = None
    faces = None
    normals = None
    groups = None
    face_ids = None

    if object_type in (ObjectType.SOLID.value, ObjectType.SHEET.value):
        num_vertices = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        vertices = _read_float32_list(view, offset, num_vertices * 3)
        offset += num_vertices * 12

        num_faces = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        faces = _read_int32_list(view, offset, num_faces * 3)
        offset += num_faces * 12

        num_normals = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        normals = _read_float32_list(view, offset, num_normals * 3)
        offset += num_normals * 12

        num_groups = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        groups = _read_int32_list(view, offset, num_groups)
        offset += num_groups * 4

        num_face_ids_data = int.from_bytes(view[offset:offset + 4], 'little')
        offset += 4
        face_ids = _read_int32_list(view, offset, num_face_ids_data)
        offset += num_face_ids_data * 4

    return object_type, object_id, version_id, parent_id, material_id, \
        flags, name, vertices, faces, normals, offset, groups, face_ids
