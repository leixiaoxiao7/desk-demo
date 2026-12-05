"""Binary frame headers for WebSocket audio transmission.

Frame format (12 bytes, little-endian):
- version: B  = 1
- kind:    B  = 1 (client mic PCM16 16kHz) | 2 (server TTS audio)
- flags:   H  bit0 = last chunk of this sentence (kind=2)
- turn_no: I
- seq:     I  kind=1: frame sequence number; kind=2: sentence index
"""
import struct

HEADER = struct.Struct("<BBHII")
HEADER_SIZE = 12
VERSION = 1

# Frame kinds
KIND_CLIENT_AUDIO = 1
KIND_SERVER_AUDIO = 2

# Flags
FLAG_LAST_CHUNK = 0x0001


def pack_frame(kind: int, turn_no: int, seq: int, flags: int = 0, payload: bytes = b"") -> bytes:
    """Pack a frame with header and payload."""
    header = HEADER.pack(VERSION, kind, flags, turn_no, seq)
    return header + payload


def unpack_frame(data: bytes) -> tuple[int, int, int, int, bytes]:
    """Unpack a frame, returning (kind, flags, turn_no, seq, payload).

    Raises ValueError if the frame is malformed or has wrong version.
    """
    if len(data) < HEADER_SIZE:
        raise ValueError(f"Frame too short: {len(data)} < {HEADER_SIZE}")

    version, kind, flags, turn_no, seq = HEADER.unpack(data[:HEADER_SIZE])

    if version != VERSION:
        raise ValueError(f"Unknown frame version: {version}")

    payload = data[HEADER_SIZE:]
    return kind, flags, turn_no, seq, payload
