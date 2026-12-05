"""Unit tests for binary frame encoding/decoding."""
import pytest

from app.protocol import frames


def test_pack_unpack_client_audio_frame():
    """Test packing and unpacking client audio frame."""
    kind = frames.KIND_CLIENT_AUDIO
    turn_no = 1
    seq = 42
    payload = b"audio data here"

    packed = frames.pack_frame(kind, turn_no, seq, 0, payload)

    # Check total size
    assert len(packed) == frames.HEADER_SIZE + len(payload)

    # Unpack
    unpacked_kind, unpacked_flags, unpacked_turn_no, unpacked_seq, unpacked_payload = frames.unpack_frame(packed)

    assert unpacked_kind == kind
    assert unpacked_flags == 0
    assert unpacked_turn_no == turn_no
    assert unpacked_seq == seq
    assert unpacked_payload == payload


def test_pack_unpack_server_audio_frame_with_flag():
    """Test server audio frame with last-chunk flag."""
    kind = frames.KIND_SERVER_AUDIO
    turn_no = 2
    seq = 5  # sentence index
    flags = frames.FLAG_LAST_CHUNK
    payload = b"final audio chunk"

    packed = frames.pack_frame(kind, turn_no, seq, flags, payload)
    unpacked_kind, unpacked_flags, unpacked_turn_no, unpacked_seq, unpacked_payload = frames.unpack_frame(packed)

    assert unpacked_kind == kind
    assert unpacked_flags & frames.FLAG_LAST_CHUNK
    assert unpacked_turn_no == turn_no
    assert unpacked_seq == seq
    assert unpacked_payload == payload


def test_unpack_frame_too_short():
    """Test unpacking frame that's too short."""
    with pytest.raises(ValueError, match="too short"):
        frames.unpack_frame(b"short")


def test_unpack_frame_wrong_version():
    """Test unpacking frame with wrong version."""
    # Create frame with wrong version
    import struct

    wrong_version = 99
    header = struct.pack("<BBHII", wrong_version, 1, 0, 0, 0)

    with pytest.raises(ValueError, match="Unknown frame version"):
        frames.unpack_frame(header)


def test_frame_header_size():
    """Test that header size constant is correct."""
    assert frames.HEADER_SIZE == 12
    assert frames.HEADER.size == 12


def test_empty_payload():
    """Test frame with empty payload."""
    packed = frames.pack_frame(frames.KIND_CLIENT_AUDIO, 0, 0, 0, b"")
    assert len(packed) == frames.HEADER_SIZE

    kind, flags, turn_no, seq, payload = frames.unpack_frame(packed)
    assert payload == b""
