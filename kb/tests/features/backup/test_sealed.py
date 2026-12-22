"""The encrypted file format refuses a wrong key and every kind of changed file."""

import io
import struct

import pytest

from app.features.backup import sealed
from app.features.backup.sealed import Sealer, SealError, new_key, read_key, unseal

KEY = read_key(new_key())


def seal(data: bytes, key: bytes = KEY) -> bytes:
    out = io.BytesIO()
    sealer = Sealer(key, out)
    for i in range(0, len(data), 7):  # many small writes, like the real backup
        sealer.write(data[i:i + 7])
    sealer.close()
    return out.getvalue()


def frames(blob: bytes) -> tuple[bytes, list[bytes]]:
    head, rest, out = blob[:20], blob[20:], []
    while rest:
        (size,) = struct.unpack(">I", rest[:4])
        out.append(rest[:4 + 12 + size])
        rest = rest[4 + 12 + size:]
    return head, out


@pytest.fixture(autouse=True)
def small_frames(monkeypatch):
    monkeypatch.setattr(sealed, "FRAME", 64)  # many frames from little data


def test_what_goes_in_comes_out_across_many_frames() -> None:
    data = bytes(range(256)) * 3
    blob = seal(data)
    assert len(frames(blob)[1]) > 5
    assert b"".join(unseal(KEY, io.BytesIO(blob))) == data
    assert data[:64] not in blob  # encrypted, not plain


def test_an_empty_backup_still_has_a_last_frame() -> None:
    assert b"".join(unseal(KEY, io.BytesIO(seal(b"")))) == b""


def test_a_wrong_key_is_refused() -> None:
    with pytest.raises(SealError, match="Wrong KB_BACKUP_KEY"):
        list(unseal(read_key(new_key()), io.BytesIO(seal(b"x" * 200))))


def test_a_changed_byte_is_refused() -> None:
    blob = bytearray(seal(b"x" * 200))
    blob[40] ^= 1
    with pytest.raises(SealError):
        list(unseal(KEY, io.BytesIO(bytes(blob))))


def test_a_file_cut_short_is_refused_even_at_a_frame_edge() -> None:
    head, parts = frames(seal(b"x" * 300))
    with pytest.raises(SealError, match="cut short"):
        list(unseal(KEY, io.BytesIO(head + b"".join(parts[:-1]))))


def test_frames_moved_or_taken_from_another_backup_are_refused() -> None:
    head, parts = frames(seal(b"a" * 300))
    swapped = head + parts[1] + parts[0] + b"".join(parts[2:])
    with pytest.raises(SealError):
        list(unseal(KEY, io.BytesIO(swapped)))
    other_head, other = frames(seal(b"a" * 300))
    with pytest.raises(SealError):
        list(unseal(KEY, io.BytesIO(head + other[0] + b"".join(parts[1:]))))


def test_extra_bytes_after_the_end_are_refused() -> None:
    with pytest.raises(SealError, match="extra bytes"):
        list(unseal(KEY, io.BytesIO(seal(b"x" * 100) + b"!")))


def test_other_files_and_bad_keys_are_refused() -> None:
    with pytest.raises(SealError, match="not a KB backup"):
        list(unseal(KEY, io.BytesIO(b"PK\x03\x04 a zip file")))
    with pytest.raises(SealError, match="32 bytes"):
        read_key("c2hvcnQ=")
    with pytest.raises(SealError, match="base64"):
        read_key("not base64 !!")
