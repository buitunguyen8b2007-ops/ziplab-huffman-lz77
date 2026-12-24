"""Comprehensive pytest test suite for ZipLab (F1–F4, T1–T4, N1–N2, Extensions)."""

from __future__ import annotations

import gzip
import hashlib
import os
import random
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

from ziplab.cli import main
from ziplab import (
    MODE_ADAPTIVE_HUFFMAN,
    MODE_ARITHMETIC,
    MODE_LZ77_HUFFMAN,
    MODE_STATIC_HUFFMAN,
    assign_code_lengths,
    build_canonical_codes,
    build_huffman_tree,
    compress_bytes,
    compress_gzip,
    compress_path,
    compute_average_length,
    compute_entropy,
    compute_frequencies,
    compute_kraft_sum,
    crc32,
    decode_arithmetic,
    decompress_bytes,
    decompress_gzip,
    decompress_path,
    encode_arithmetic,
    inspect_zlab,
    lz77_compress,
    lz77_decompress,
    sha256_hex,
)

ALL_MODES = [
    MODE_STATIC_HUFFMAN,
    MODE_ADAPTIVE_HUFFMAN,
    MODE_LZ77_HUFFMAN,
    MODE_ARITHMETIC,
]

TEST_PAYLOADS = [
    ("empty", b""),
    ("single_byte", b"A"),
    ("single_repeated", b"Z" * 500),
    ("two_symbols_skewed", b"A" * 950 + b"B" * 50),
    ("ascii_text", b"to be or not to be, that is the question. " * 25),
    (
        "vietnamese_utf8",
        "Trường Đại học Việt Nhật – ĐHQGHN: Nén dữ liệu không mất thông tin với mã Huffman và LZ77! ".encode(
            "utf-8"
        )
        * 12,
    ),
    ("all_256_bytes", bytes(range(256)) * 4),
    ("random_bytes", random.Random(42).randbytes(2048)),
    ("overlapping_lz77", b"ABCDEF" + b"X" * 300 + b"ABCDEF" * 50),
]


def test_crc32_matches_zlib():
    for _, data in TEST_PAYLOADS:
        assert crc32(data) == (zlib.crc32(data) & 0xFFFFFFFF)


@pytest.mark.parametrize("mode", ALL_MODES)
@pytest.mark.parametrize("name,data", TEST_PAYLOADS)
def test_roundtrip_all_modes(mode: int, name: str, data: bytes):
    blob, stats = compress_bytes(data, mode=mode, check_invariant=(mode == MODE_ADAPTIVE_HUFFMAN))
    restored, meta = decompress_bytes(blob, verify_crc=True, check_invariant=(mode == MODE_ADAPTIVE_HUFFMAN))
    assert restored == data, f"Mismatch for mode={mode}, payload={name}"
    assert sha256_hex(restored) == stats.sha256 == meta["sha256"]
    assert meta["crc_ok"] is True


def test_static_huffman_shannon_bound_and_kraft():
    for name, data in TEST_PAYLOADS:
        if not data:
            continue
        freqs = compute_frequencies(data)
        root = build_huffman_tree(freqs)
        lengths = assign_code_lengths(root)
        h = compute_entropy(freqs)
        avg_l = compute_average_length(freqs, lengths)
        kraft = compute_kraft_sum(lengths)

        assert kraft <= 1.0 + 1e-12, f"Kraft violated for {name}: {kraft}"
        if len(freqs) > 1:
            assert h - 1e-9 <= avg_l < h + 1.0 + 1e-9, (
                f"Shannon bound violated for {name}: H={h}, L={avg_l}"
            )
            # Full binary tree guarantees exact Kraft equality
            assert abs(kraft - 1.0) < 1e-9


def test_canonical_huffman_uniqueness_and_prefix_free():
    data = b"abracadabra! huffman canonical prefix-free coding theorem." * 8
    freqs = compute_frequencies(data)
    root = build_huffman_tree(freqs)
    lengths = assign_code_lengths(root)
    codes_a = build_canonical_codes(lengths)
    # Rebuilding from lengths alone in shuffled dict order must yield identical codes
    shuffled = dict(reversed(list(lengths.items())))
    codes_b = build_canonical_codes(shuffled)
    assert codes_a == codes_b

    # Verify strict prefix-free property
    bitstrings = [format(val, f"0{length}b") for val, length in codes_a.values()]
    for i, s1 in enumerate(bitstrings):
        for j, s2 in enumerate(bitstrings):
            if i != j:
                assert not s2.startswith(s1), f"{s1} is a prefix of {s2}"


def test_lz77_overlap_and_roundtrip():
    data = b"a" * 1000 + b"abcde" * 200 + random.Random(7).randbytes(500)
    tokens = lz77_compress(data, window_size=1024)
    assert any(t.is_match for t in tokens)
    assert lz77_decompress(tokens) == data


def test_crc32_tamper_detection():
    data = b"Integrity check test payload for ZipLab container format." * 10
    blob, _ = compress_bytes(data, mode=MODE_STATIC_HUFFMAN)
    # Flip 1 bit in the CRC field
    corrupted = bytearray(blob)
    corrupted[18] ^= 0x01
    with pytest.raises(ValueError, match="CRC-32 mismatch"):
        decompress_bytes(bytes(corrupted), verify_crc=True)


def test_inspect_zlab_header():
    data = b"Hello ZipLab!" * 20
    blob, stats = compress_bytes(data, mode=MODE_LZ77_HUFFMAN)
    info = inspect_zlab(blob)
    assert info["magic"] == "ZLAB"
    assert info["version"] == 1
    assert info["mode_id"] == MODE_LZ77_HUFFMAN
    assert info["original_size"] == len(data)
    assert info["crc32"] == stats.crc32_hex
    assert info["is_directory"] is False


def test_directory_archive_roundtrip(tmp_path: Path):
    src = tmp_path / "src_dir"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("Xin chào thế giới!\n" * 50, encoding="utf-8")
    (src / "sub" / "b.bin").write_bytes(random.Random(123).randbytes(512))
    (src / "sub" / "c.csv").write_text("id,name,score\n" + "\n".join(f"{i},sv{i},{i%10}" for i in range(100)), encoding="utf-8")

    archive = tmp_path / "bundle.zlab"
    out = tmp_path / "restored_dir"

    compress_path(src, archive, mode=MODE_LZ77_HUFFMAN)
    meta = decompress_path(archive, out)
    assert meta["is_directory"] is True
    assert meta["crc_ok"] is True
    assert len(meta["extracted_files"]) == 3

    for rel in ["a.txt", "sub/b.bin", "sub/c.csv"]:
        assert (out / rel).read_bytes() == (src / rel).read_bytes()


def test_arithmetic_beats_huffman_on_skewed_data():
    # 97% zeros, 3% ones -> H ≈ 0.194 bits/sym, Huffman >= 1.0 bit/sym
    rng = random.Random(99)
    data = bytes(0 if rng.random() < 0.97 else 1 for _ in range(8000))
    freqs = compute_frequencies(data)
    h = compute_entropy(freqs)
    assert h < 0.25

    huff_blob, _ = compress_bytes(data, mode=MODE_STATIC_HUFFMAN)
    arith_blob, _ = compress_bytes(data, mode=MODE_ARITHMETIC)
    assert len(arith_blob) < len(huff_blob) * 0.45

    payload, _ = encode_arithmetic(data)
    assert decode_arithmetic(payload, len(data)) == data


def test_gzip_rfc1952_interop_with_system_gzip(tmp_path: Path):
    data = "Kiểm tra tương thích gzip chuẩn RFC 1952 với ZipLab!\n".encode("utf-8") * 40
    gz_bytes = compress_gzip(data, filename="sample_vn.txt", level=6)
    restored, meta = decompress_gzip(gz_bytes)
    assert restored == data
    assert meta["filename"] == "sample_vn.txt"

    gz_path = tmp_path / "sample.gz"
    gz_path.write_bytes(gz_bytes)
    proc = subprocess.run(["gzip", "-dc", str(gz_path)], capture_output=True, check=True)
    assert proc.stdout == data

    # Also verify ZipLab reads GNU gzip output
    sys_gz = subprocess.run(["gzip", "-c"], input=data, capture_output=True, check=True).stdout
    restored2, _ = decompress_gzip(sys_gz)
    assert restored2 == data


def test_gzip_multi_member():
    a, b = b"first member " * 20, b"second member " * 20
    joined = gzip.compress(a) + gzip.compress(b)
    restored, meta = decompress_gzip(joined)
    assert restored == a + b
    assert meta["members"] == 2
    assert meta["isize"] == len(a + b)
    # Zero padding is allowed, other trailing bytes are not
    assert decompress_gzip(joined + b"\x00" * 512)[0] == a + b
    with pytest.raises(ValueError):
        decompress_gzip(joined + b"garbage after the last member")
    with pytest.raises(ValueError):
        decompress_gzip(joined[:-3])


@pytest.mark.parametrize("window", [0, -1, 32769, 65536])
def test_lz77_rejects_unsupported_window(window: int):
    with pytest.raises(ValueError, match="window_size"):
        compress_bytes(b"data" * 10, mode=MODE_LZ77_HUFFMAN, window_size=window)


def test_lz77_match_at_maximum_distance():
    rng = random.Random(5)
    block = rng.randbytes(64)
    data = block + rng.randbytes(32768 - 64) + block
    tokens = lz77_compress(data)
    assert max(t.distance for t in tokens) == 32768
    blob, _ = compress_bytes(data, mode=MODE_LZ77_HUFFMAN)
    assert decompress_bytes(blob)[0] == data


@pytest.mark.parametrize("mode", ALL_MODES)
@pytest.mark.parametrize("declared", [1 << 30, 1 << 50, (1 << 64) - 1])
def test_corrupt_declared_size_is_rejected(mode: int, declared: int):
    blob = bytearray(compress_bytes(b"hello world " * 50, mode=mode)[0])
    blob[8:16] = struct.pack(">Q", declared)
    with pytest.raises(ValueError):
        decompress_bytes(bytes(blob))


@pytest.mark.parametrize("mode", ALL_MODES)
def test_highly_skewed_data_is_not_mistaken_for_corruption(mode: int):
    # Arithmetic coding legitimately stores far fewer than 1 bit per byte here
    for data in (b"\x00" * 40000, b"\x00" * 40000 + b"\x01"):
        assert decompress_bytes(compress_bytes(data, mode=mode)[0])[0] == data


@pytest.mark.parametrize("mode", ALL_MODES)
def test_truncated_payload_raises_value_error(mode: int):
    blob = compress_bytes(b"hello world " * 50, mode=mode)[0]
    cut = bytearray(blob[:-10])
    cut[20:24] = struct.pack(">I", len(cut) - 24)
    with pytest.raises(ValueError):
        decompress_bytes(bytes(cut))


def test_directory_archive_keeps_empty_directories(tmp_path: Path):
    src = tmp_path / "src"
    (src / "empty" / "nested").mkdir(parents=True)
    (src / "a.txt").write_text("hi")
    compress_path(src, tmp_path / "x.zlab")
    meta = decompress_path(tmp_path / "x.zlab", tmp_path / "out")
    assert (tmp_path / "out" / "empty" / "nested").is_dir()
    assert meta["extracted_files"] == ["a.txt"]


def test_cli_tree_single_symbol_and_error_exit(tmp_path: Path, capsys):
    one = tmp_path / "one.txt"
    one.write_bytes(b"AAAA")
    main(["tree", str(one)])
    assert "H <= L < H+1: n/a" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        main(["compress", str(one), str(tmp_path / "o.zlab"), "-w", "65536"])
    assert exc.value.code == 1
    assert "window_size" in capsys.readouterr().err


def test_canterbury_corpus_is_authentic():
    corpus = Path(__file__).resolve().parent.parent / "sample_data" / "canterbury"
    entries = [line.split() for line in (corpus / "SHA1SUM").read_text().splitlines()]
    assert len(entries) == 11
    for digest, name in entries:
        assert hashlib.sha1((corpus / name).read_bytes()).hexdigest() == digest, name
