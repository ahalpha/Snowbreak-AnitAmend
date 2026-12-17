"""Minimal Snowbreak V12 PAK reader and UE4 name-table helpers.

Clean-room reader for the official 3.6.0.227 Windows PAK format:
- footer version 12, Snowbreak index offset XOR (0x1C1D1E1F)
- per-PAK key derived from the base PAK key and the PAK basename
- Zlib entry compression, AES-ECB entry encryption
- UTF-8 directory index

Used only by tools/build_36227.py; it never writes to the game directory.
"""
from __future__ import annotations

import hashlib
import mmap
import os
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

PAK_MAGIC = 0x5A6F12E1
INDEX_XOR = 0x1C1D1E1F
ENTRY_XOR = 0x1F1E1D1C
DEFAULT_PAK_KEY = "C14735FB5A872D2AFA76A5C38521AB8B8E21072C08525B913307608BD1182FA7"


def aes_ecb_encrypt(key: bytes, data: bytes) -> bytes:
    cipher = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return cipher.update(data) + cipher.finalize()


def aes_ecb_decrypt(key: bytes, data: bytes) -> bytes:
    cipher = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    return cipher.update(data) + cipher.finalize()


def derive_pak_key(pak_path: str | os.PathLike[str], base_key: bytes) -> bytes:
    """Snowbreak derives one AES-256 key per archive from its lowercase stem."""
    stem = Path(pak_path).stem.lower().encode("ascii")
    md5_hex = hashlib.md5(stem).hexdigest().encode("ascii")
    return aes_ecb_encrypt(base_key, md5_hex)


class BinaryReader:
    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.data = data
        self.pos = pos

    def _unpack(self, fmt: str):
        value = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += struct.calcsize(fmt)
        return value

    def u8(self) -> int:
        return self._unpack("<B")[0]

    def i32(self) -> int:
        return self._unpack("<i")[0]

    def u32(self) -> int:
        return self._unpack("<I")[0]

    def i64(self) -> int:
        return self._unpack("<q")[0]

    def u64(self) -> int:
        return self._unpack("<Q")[0]

    def raw(self, size: int) -> bytes:
        value = self.data[self.pos:self.pos + size]
        self.pos += size
        return value

    def fstring(self, utf8: bool = True) -> str:
        length = self.i32()
        if length == 0:
            return ""
        if length > 0:
            data = self.raw(length)
            if data.endswith(b"\x00"):
                data = data[:-1]
            return data.decode("utf-8" if utf8 else "latin1", "replace")
        data = self.raw(-length * 2)
        if data.endswith(b"\x00\x00"):
            data = data[:-2]
        return data.decode("utf-16-le", "replace")


@dataclass
class Entry:
    path: str
    offset: int
    compressed_size: int
    uncompressed_size: int
    method: int
    encrypted: bool
    block_size: int
    block_sizes: list[int]


class SnowbreakPak:
    """Read-only mmap-backed reader for official Snowbreak V12 PAK files."""

    def __init__(self, path: str | os.PathLike[str], base_key: bytes) -> None:
        self.path = Path(path)
        self._file = self.path.open("rb")
        self._map = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)
        self._key = derive_pak_key(self.path, base_key)
        self._entries: dict[str, Entry] | None = None
        self.version = 0
        self.mount_point = ""
        self._parse_footer()

    def close(self) -> None:
        self._map.close()
        self._file.close()

    def __enter__(self) -> "SnowbreakPak":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _parse_footer(self) -> None:
        magic = struct.pack("<I", PAK_MAGIC)
        idx = self._map.rfind(magic)
        if idx < 0:
            raise ValueError(f"No PAK footer in {self.path.name}")
        pre = bytes(self._map[idx - 17:idx])
        self.encrypted_index = pre[16] != 0
        self.version, stored_offset, self.index_size = struct.unpack_from("<IQQ", self._map, idx + 4)
        if self.version != 12:
            raise ValueError(f"Unsupported PAK version {self.version} in {self.path.name}")
        self.index_offset = stored_offset ^ INDEX_XOR
        names = bytes(self._map[idx + 44:idx + 44 + 160])
        self.compressions = ["None"] + [
            names[i:i + 32].split(b"\x00")[0].decode("latin1") for i in range(0, 160, 32)
        ]
        self.compressions = [name for i, name in enumerate(self.compressions) if i == 0 or name]
        # Footer fields: pre(16 guid + 1 encrypted) + magic/version/offset/size/hash(44) + names(160) = 221 bytes.
        # The 204 bytes from magic to EOF are version/offset/size/hash/names; 17 bytes precede magic.

    def _decrypt(self, data: bytes, encrypted: bool) -> bytes:
        if not encrypted:
            return data
        padded = data + b"\x00" * ((16 - len(data) % 16) % 16)
        return aes_ecb_decrypt(self._key, padded)

    def _load_index(self) -> None:
        if self._entries is not None:
            return
        raw = bytes(self._map[self.index_offset:self.index_offset + self.index_size])
        index = BinaryReader(self._decrypt(raw, self.encrypted_index))
        self.mount_point = index.fstring().lstrip("./")
        file_count = index.i32()
        index.i64()  # PathHashSeed
        has_path_hash = index.i32()
        if has_path_hash:
            index.i64(); index.i64(); index.raw(20)
        has_directory = index.i32()
        if not has_directory:
            raise ValueError(f"Directory index missing in {self.path.name}")
        directory_offset = index.i64()
        directory_size = index.i64()
        index.raw(20)
        encoded_size = index.i32()
        encoded = index.raw(encoded_size)
        nonencoded_count = index.i32()
        nonencoded: list[Entry] = []
        for _ in range(nonencoded_count):
            nonencoded.append(self._read_entry_legacy(index))
        dir_raw = bytes(self._map[directory_offset:directory_offset + directory_size])
        directory = BinaryReader(self._decrypt(dir_raw, self.encrypted_index))
        self._entries = {}
        folder_count = directory.i32()
        for _ in range(folder_count):
            folder = directory.fstring()
            files = directory.i32()
            for _ in range(files):
                name = directory.fstring()
                position = directory.i32()
                path = self.mount_point + (folder[1:] if folder.startswith("/") and self.mount_point.endswith("/") else folder) + name
                if position >= 0:
                    entry = self._read_encoded_entry(encoded, position, path)
                else:
                    entry = nonencoded[-position - 1]
                    entry.path = path
                self._entries[path] = entry
        if len(self._entries) != file_count:
            raise ValueError(f"Index count mismatch in {self.path.name}: {len(self._entries)} != {file_count}")

    def _read_entry_legacy(self, reader: BinaryReader) -> Entry:
        offset = reader.i64()
        compressed = reader.i64()
        uncompressed = reader.i64()
        method = reader.u32()
        reader.raw(20)
        flags = reader.u8()
        block_size = reader.u32()
        block_sizes: list[int] = []
        if method != 0:
            count = reader.u32()
            for _ in range(count):
                start = reader.i64(); end = reader.i64()
                block_sizes.append(end - start)
        return Entry("", offset ^ ENTRY_XOR, compressed, uncompressed, method,
                     bool(flags & 1), block_size, block_sizes)

    def _read_encoded_entry(self, encoded: bytes, position: int, path: str) -> Entry:
        reader = BinaryReader(encoded, position)
        bitfield = reader.u32()
        block_size = reader.u32() if (bitfield & 0x3F) == 0x3F else (bitfield & 0x3F) << 11
        method = (bitfield >> 23) & 0x3F
        offset = reader.u32() if bitfield & (1 << 31) else reader.u64()
        offset ^= ENTRY_XOR
        uncompressed = reader.u32() if bitfield & (1 << 30) else reader.u64()
        encrypted = bool(bitfield & (1 << 22))
        if method != 0:
            compressed = reader.u32() if bitfield & (1 << 29) else reader.u64()
        else:
            compressed = uncompressed
        count = (bitfield >> 6) & 0xFFFF
        block_sizes = [reader.u32() for _ in range(count)]
        return Entry(path, offset, compressed, uncompressed, method, encrypted,
                     block_size, block_sizes)

    @property
    def files(self) -> dict[str, Entry]:
        self._load_index()
        assert self._entries is not None
        return self._entries

    def read(self, path: str) -> bytes:
        entry = self.files[path]
        struct_size = 53 + (4 + len(entry.block_sizes) * 16 if entry.method else 0)
        start = entry.offset + struct_size
        if entry.method == 0:
            size = entry.uncompressed_size
            read_size = ((size + 15) // 16) * 16 if entry.encrypted else size
            data = bytes(self._map[start:start + read_size])
            return self._decrypt(data, entry.encrypted)[:size]
        cursor = start
        chunks: list[bytes] = []
        for block_size in entry.block_sizes:
            read_size = ((block_size + 15) // 16) * 16 if entry.encrypted else block_size
            data = bytes(self._map[cursor:cursor + read_size])
            cursor += read_size
            data = self._decrypt(data, entry.encrypted)[:block_size]
            chunks.append(zlib.decompress(data))
        result = b"".join(chunks)
        if len(result) != entry.uncompressed_size:
            raise ValueError(f"Size mismatch for {path}: {len(result)} != {entry.uncompressed_size}")
        return result


# --- UE4 package name-table redirect (for new December sprite frames) ---

def _crc_entry(index: int) -> int:
    crc = index << 24
    for _ in range(8):
        crc = ((crc << 1) ^ (0x04C11DB7 if crc & 0x80000000 else 0)) & 0xFFFFFFFF
    return crc


_CRC_TABLE = [_crc_entry(i) for i in range(256)]


def _fname_entry(name: str) -> bytes:
    legacy = 0
    for byte in name.upper().encode("ascii"):
        legacy = (legacy >> 8) ^ _CRC_TABLE[(legacy ^ byte) & 255]
    case = zlib.crc32(name.encode("utf-32le"))
    return (struct.pack("<i", len(name) + 1) + name.encode("ascii") + b"\x00"
            + struct.pack("<HH", legacy & 65535, case & 65535))


def redirect_texture_reference(header: bytes, old_ref: str) -> bytes:
    """Move one complete serialized FName record from /Textures/ to /AAExtras/."""
    new_ref = old_ref.replace("/Textures/", "/AAExtras/")
    old_entry = _fname_entry(old_ref)
    if old_ref == new_ref or header.count(old_entry) != 1 or header.count(old_ref.encode("ascii")) != 1:
        raise ValueError(f"Unexpected texture reference in package header: {old_ref}")
    return header.replace(old_entry, _fname_entry(new_ref))
