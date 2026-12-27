"""Tests for reading codes back from `.zlab` files (F3) and live comparison (F4)."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from ziplab import compress_bytes, compute_average_length, compute_entropy, compute_frequencies
from ziplab import compare as compare_module
from ziplab.analysis import analyze_blob, analyze_raw
from ziplab.cli import main
from ziplab.compare import compare
from ziplab.huffman_adaptive import _AdaptiveHuffmanTree
from ziplab.lz77 import lz77_compress
from ziplab.lz77_huffman import _encode_distance, _encode_length, distance_range, length_range

TEXT = ("Mã tiền tố tối ưu, cây nhị phân đầy đủ. " * 30 + "abcabcabc" * 20).encode("utf-8")


def paths_of(root):
    """Collect {symbol: bit string} by walking the displayed tree."""
    found, stack = {}, [(root, "")]
    while stack:
        node, bits = stack.pop()
        if node.symbol is not None:
            found[node.symbol] = bits
        for bit, child in (("0", node.left), ("1", node.right)):
            if child is not None:
                stack.append((child, bits + bit))
    return found


@pytest.mark.parametrize("mode", ["static", "adaptive", "lz77"])
def test_zlab_analysis_describes_the_original_data(mode: str):
    info = analyze_blob(compress_bytes(TEXT, mode=mode)[0])
    freqs = compute_frequencies(TEXT)
    assert info.data == TEXT
    assert info.entropy_bits == pytest.approx(compute_entropy(freqs))
    for table in info.tables:
        assert table.shannon_bound_ok is True
        assert table.kraft_sum == pytest.approx(1.0)
        assert paths_of(table.root) == {r.symbol: r.code for r in table.rows}
        assert table.root.freq == sum(r.freq for r in table.rows)
    if mode == "lz77":
        assert len(info.tables) == 2
    else:
        assert {r.symbol: r.freq for r in info.tables[0].rows if r.freq} == freqs


def test_static_zlab_and_raw_analysis_agree():
    raw = analyze_raw(TEXT).tables[0]
    packed = analyze_blob(compress_bytes(TEXT, mode="static")[0]).tables[0]
    assert raw.rows == packed.rows
    assert raw.avg_code_length == compute_average_length(
        compute_frequencies(TEXT), {r.symbol: r.length for r in raw.rows}
    )


def test_analysis_of_degenerate_inputs():
    assert analyze_blob(b"").tables == []
    assert analyze_blob(compress_bytes(b"", mode="lz77")[0]).tables == []
    assert analyze_blob(compress_bytes(TEXT, mode="arithmetic")[0]).tables == []
    for blob in (b"AAAA", compress_bytes(b"AAAA", mode="static")[0]):
        assert analyze_blob(blob).tables[0].shannon_bound_ok is None
    with pytest.raises(ValueError):
        analyze_blob(compress_bytes(TEXT)[0][:-5])


def test_cli_tree_reads_the_codes_inside_a_zlab_file(tmp_path: Path, capsys):
    raw, packed = tmp_path / "a.txt", tmp_path / "a.zlab"
    raw.write_bytes(TEXT)
    main(["compress", str(raw), str(packed), "-m", "static"])
    capsys.readouterr()
    main(["tree", str(raw)])
    expected = capsys.readouterr().out.split("Huffman tĩnh (chính tắc) (")[1]
    main(["tree", str(packed)])
    assert capsys.readouterr().out.split("Huffman tĩnh (chính tắc) (")[1] == expected


def test_length_and_distance_ranges_match_the_encoder():
    for length in range(3, 259):
        lo, hi = length_range(_encode_length(length)[0])
        assert lo <= length <= hi
    for dist in range(1, 32769):
        lo, hi = distance_range(_encode_distance(dist)[0])
        assert lo <= dist <= hi


def test_block_leader_matches_exhaustive_search():
    rng = random.Random(11)
    for alphabet in (2, 12, 256):
        tree = _AdaptiveHuffmanTree()
        for _ in range(600):
            tree.update(int(alphabet * rng.random() ** 2))
            nodes = list(tree.nodes_by_order.values())
            for node in rng.sample(nodes, min(5, len(nodes))):
                expected = max((n for n in nodes if n.weight == node.weight), key=lambda n: n.order)
                assert tree._block_leader(node) is expected


def test_probe_count_is_bounded_by_window_and_chain_limit():
    data = b"\x00\x01\x02" * 50 + random.Random(3).randbytes(3000) + TEXT
    for window in (4, 64, 4096):
        for chain in (1, 8, 10_000):
            stats: dict = {}
            lz77_compress(data, window_size=window, max_chain=chain, stats=stats)
            assert 0 < stats["searches"] <= len(data)
            assert stats["probes"] <= stats["searches"] * min(window, chain)


def test_compare_measures_every_available_algorithm():
    seen = []
    results, missing = compare(TEXT, on_result=lambda r: seen.append(r["algo"]))
    assert seen == [r["algo"] for r in results]
    assert set(seen) | set(missing) == {"static", "adaptive", "lz77", "arithmetic", "gzip", "zstd", "xz"}
    assert all(r["sha256_match"] and r["speed_mb_s"] > 0 for r in results)


def test_compare_skips_tools_missing_from_the_machine(monkeypatch):
    monkeypatch.setattr(compare_module.shutil, "which", lambda _tool: None)
    monkeypatch.setattr(compare_module, "_library_codec", lambda _tool: None)
    results, missing = compare(TEXT, modes=["static"])
    assert [r["algo"] for r in results] == ["static"]
    assert missing == ["gzip", "zstd", "xz"]


def test_compare_falls_back_to_the_python_library(monkeypatch):
    monkeypatch.setattr(compare_module.shutil, "which", lambda _tool: None)
    results, _ = compare(TEXT, modes=[], tools=["gzip", "xz"])
    assert [r["display"] for r in results] == ["gzip (thư viện Python)", "xz (thư viện Python)"]


def test_compare_can_be_stopped():
    results, _ = compare(TEXT, should_stop=lambda: True)
    assert results == []


def test_cli_compare(tmp_path: Path, capsys):
    (tmp_path / "a.txt").write_bytes(TEXT)
    main(["compare", str(tmp_path)])
    assert "LZ77 + Huffman" in capsys.readouterr().out
