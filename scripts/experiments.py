"""Extra experiments quoted in the project report. Prints JSON; takes about a minute.

Everything is seeded, so all values except the running times are reproducible.
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ziplab import compress_bytes, compute_entropy, compute_frequencies, decompress_bytes  # noqa: E402
from ziplab.format import HEADER_SIZE  # noqa: E402
from ziplab.huffman_adaptive import AdaptiveHuffmanEncoder  # noqa: E402
from ziplab.huffman_static import build_huffman_tree  # noqa: E402
from ziplab.lz77 import lz77_compress  # noqa: E402

CORPUS = ROOT / "sample_data" / "canterbury"
MODES = ["static", "adaptive", "lz77", "arithmetic"]


def huffman_scaling() -> list:
    """T1: building time against the alphabet size n; ms / (n log2 n) should stay flat."""
    rng = random.Random(1)
    rows = []
    for exp in range(8, 18):
        n = 1 << exp
        freqs = {i: rng.randint(1, 10**6) for i in range(n)}
        best = math.inf
        for _ in range(5):
            t0 = time.perf_counter()
            build_huffman_tree(freqs)
            best = min(best, time.perf_counter() - t0)
        rows.append({"n": n, "ms": best * 1e3, "ns_per_nlogn": best * 1e9 / (n * exp)})
    return rows


def skewed_sources() -> list:
    """Huffman against arithmetic coding on binary sources with P(0) = p."""
    rows = []
    for p in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99):
        rng = random.Random(int(p * 1000))
        data = bytes(0 if rng.random() < p else 1 for _ in range(50_000))
        row = {"p": p, "entropy": compute_entropy(compute_frequencies(data))}
        for mode in ("static", "arithmetic"):
            blob, _ = compress_bytes(data, mode=mode)
            assert decompress_bytes(blob)[0] == data
            row[mode] = len(blob) * 8 / len(data)
        rows.append(row)
    return rows


def chain_limits() -> list:
    """T4: effect of the chain limit C with W = 32768 on alice29.txt."""
    data = (CORPUS / "alice29.txt").read_bytes()
    rows = []
    for limit in (1, 4, 16, 64, 256, 1024, 32768):
        stats: dict = {}
        t0 = time.perf_counter()
        lz77_compress(data, max_chain=limit, stats=stats)
        ms = (time.perf_counter() - t0) * 1e3
        blob, _ = compress_bytes(data, mode="lz77", max_chain=limit)
        rows.append({"C": limit, "size": len(blob), "ratio": len(data) / len(blob),
                     "avg_probes": stats["probes"] / stats["searches"], "lz77_ms": ms})
    return rows


def bit_flips(trials: int = 150) -> dict:
    """Flip one random payload bit; count how often it is detected, harmless or silently wrong."""
    rng = random.Random(2024)
    out = {}
    for mode in MODES:
        counts = {"detected": 0, "harmless": 0, "silently_wrong": 0}
        for name in ("fields.c", "grammar.lsp", "xargs.1"):
            data = (CORPUS / name).read_bytes()
            blob, _ = compress_bytes(data, mode=mode)
            for _ in range(trials):
                bad = bytearray(blob)
                bit = rng.randrange(HEADER_SIZE * 8, len(blob) * 8)
                bad[bit // 8] ^= 1 << (bit % 8)
                try:
                    result = decompress_bytes(bytes(bad))[0]
                except ValueError:
                    counts["detected"] += 1
                else:
                    counts["harmless" if result == data else "silently_wrong"] += 1
        out[mode] = counts
    return out


def sibling_checks() -> list:
    """T4: verify the sibling property after every single byte."""
    rng = random.Random(5)
    inputs = {
        "vietnamese_text.txt (20.000 byte)": (ROOT / "sample_data" / "vietnamese_text.txt").read_bytes()[:20_000],
        "skewed_signal.bin": (ROOT / "sample_data" / "skewed_signal.bin").read_bytes(),
        "random (20.000 byte)": rng.randbytes(20_000),
    }
    rows = []
    for name, data in inputs.items():
        encoder = AdaptiveHuffmanEncoder(check_invariant=True)
        encoder.encode(data)  # raises AssertionError on the first violation
        rows.append({"input": name, "symbols": len(set(data)), "checks": encoder.invariant_checks, "violations": 0})
    return rows


if __name__ == "__main__":
    print(json.dumps({f.__name__: f() for f in (huffman_scaling, skewed_sources, chain_limits, bit_flips, sibling_checks)}, indent=2))
