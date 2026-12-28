"""Solution-quality and optimisation experiments quoted in the report. Prints JSON (about a minute).

M4: Huffman against exhaustive search; greedy LZ77 against the parse with the fewest tokens.
R8: each optimisation against a straightforward version that must give the same output.
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ziplab import huffman_adaptive  # noqa: E402
from ziplab.huffman_static import assign_code_lengths, build_huffman_tree  # noqa: E402
from ziplab.lz77 import LZ77Token, lz77_compress, lz77_decompress  # noqa: E402

SAMPLES = ROOT / "sample_data"
CORPUS = SAMPLES / "canterbury"


def full_tree_depths(n: int) -> set:
    """Every multiset of leaf depths that a full binary tree with n leaves can have."""
    level = {(0,)}
    for _ in range(n - 1):
        level = {tuple(sorted(d[:i] + d[i + 1 :] + (d[i] + 1,) * 2)) for d in level for i in range(len(d))}
    return level


def huffman_against_exhaustive(trials: int = 300) -> list:
    """Compare the Huffman cost with the minimum over all full binary trees."""
    rng = random.Random(7)
    rows = []
    for n in range(2, 13):
        shapes = full_tree_depths(n)
        equal = 0
        for _ in range(trials):
            freqs = [rng.randint(1, 100) for _ in range(n)]
            lengths = assign_code_lengths(build_huffman_tree(dict(enumerate(freqs))))
            cost = sum(freqs[s] * l for s, l in lengths.items())
            # For a fixed shape the best labelling gives short codes to frequent symbols
            ordered = sorted(freqs, reverse=True)
            equal += cost == min(sum(f * d for f, d in zip(ordered, shape)) for shape in shapes)
        rows.append({"n": n, "shapes": len(shapes), "trials": trials, "optimal": equal})
    return rows


def longest_matches(data: bytes, window: int = 32768, max_match: int = 258) -> list:
    """(distance, length) of the longest match at every position, with no chain limit."""
    n = len(data)
    last: dict = {}
    prev = [-1] * n
    found = [(0, 0)] * n
    for i in range(n - 2):
        key = data[i : i + 3]
        cand = last.get(key, -1)
        prev[i] = cand
        last[key] = i
        best, dist, limit = 0, 0, min(max_match, n - i)
        while cand != -1 and i - cand <= window:
            if best == 0 or data[cand + best] == data[i + best]:
                l = 3
                while l < limit and data[cand + l] == data[i + l]:
                    l += 1
                if l > best:
                    best, dist = l, i - cand
                    if best == limit:
                        break
            cand = prev[cand]
        found[i] = (dist, best)
    return found


def fewest_tokens(data: bytes) -> list:
    """Dynamic programming: a parse of `data` with the smallest possible number of tokens."""
    n = len(data)
    found = longest_matches(data)
    cost = [0] * (n + 1)
    step = [1] * n
    for i in range(n - 1, -1, -1):
        best, take = cost[i + 1], 1
        for l in range(3, found[i][1] + 1):  # any prefix of a match is a match
            if cost[i + l] < best:
                best, take = cost[i + l], l
        cost[i], step[i] = best + 1, take
    tokens, i = [], 0
    while i < n:
        tokens.append(LZ77Token(literal=data[i]) if step[i] == 1 else LZ77Token(distance=found[i][0], length=step[i]))
        i += step[i]
    return tokens


def greedy_against_optimal() -> list:
    files = [CORPUS / "xargs.1", CORPUS / "fields.c", CORPUS / "alice29.txt", SAMPLES / "source_code.py",
             SAMPLES / "vietnamese_text.txt"]
    rows = []
    for path in files:
        data = path.read_bytes()
        best = fewest_tokens(data)
        assert lz77_decompress(best) == data
        rows.append({"file": path.name, "optimal": len(best),
                     "greedy_64": len(lz77_compress(data)),
                     "greedy_unlimited": len(lz77_compress(data, max_chain=len(data)))})
    return rows


def best_time(run, repeats: int = 3) -> float:
    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        run()
        times.append(time.perf_counter() - t0)
    return min(times) * 1e3


def scan_leader(tree, node):
    """Block leader by scanning every node, as in the textbook description of FGK."""
    return max((v for v in tree.nodes_by_order.values() if v.weight == node.weight), key=lambda v: v.order)


def longest_match_by_scan(data: bytes, window: int) -> list:
    """LZ77 that compares with every earlier position of the window, without a hash table."""
    n, i, tokens = len(data), 0, []
    while i < n:
        best, dist, limit = 0, 0, min(258, n - i)
        for cand in range(i - 1, max(-1, i - window - 1), -1):
            l = 0
            while l < limit and data[cand + l] == data[i + l]:
                l += 1
            if l > best:
                best, dist = l, i - cand
                if best == limit:
                    break
        if best >= 3:
            tokens.append(LZ77Token(distance=dist, length=best))
            i += best
        else:
            tokens.append(LZ77Token(literal=data[i]))
            i += 1
    return tokens


def huffman_cost_by_scan(freqs: list) -> int:
    """Huffman with an unsorted list instead of a heap: O(n) for each minimum."""
    pool, total = list(freqs), 0
    while len(pool) > 1:
        a = min(pool)
        pool.remove(a)
        b = min(pool)
        pool.remove(b)
        pool.append(a + b)
        total += a + b
    return total


def optimisations() -> list:
    rows = []
    text = (CORPUS / "alice29.txt").read_bytes()

    freqs = [random.Random(3).randint(1, 10**6) for _ in range(4096)]
    table = dict(enumerate(freqs))
    lengths = assign_code_lengths(build_huffman_tree(table))
    assert sum(freqs[s] * l for s, l in lengths.items()) == huffman_cost_by_scan(freqs)
    rows.append({"what": "heap", "before_ms": best_time(lambda: huffman_cost_by_scan(freqs)),
                 "after_ms": best_time(lambda: build_huffman_tree(table))})

    part = text[:20_000]
    assert longest_match_by_scan(part, 4096) == lz77_compress(part, window_size=4096, max_chain=1 << 20)
    rows.append({"what": "hash_table", "before_ms": best_time(lambda: longest_match_by_scan(part, 4096), 1),
                 "after_ms": best_time(lambda: lz77_compress(part, window_size=4096, max_chain=1 << 20))})

    rows.append({"what": "chain_limit", "before_ms": best_time(lambda: lz77_compress(text, max_chain=1 << 20)),
                 "after_ms": best_time(lambda: lz77_compress(text))})

    encode = huffman_adaptive.encode_adaptive_huffman
    fast = encode(part)
    after = best_time(lambda: encode(part))
    with mock.patch.object(huffman_adaptive._AdaptiveHuffmanTree, "_block_leader", scan_leader):
        assert encode(part) == fast
        before = best_time(lambda: encode(part), 1)
    rows.append({"what": "fgk_block", "before_ms": before, "after_ms": after})
    for row in rows:
        row["speedup"] = row["before_ms"] / row["after_ms"]
    return rows


if __name__ == "__main__":
    print(json.dumps({f.__name__: f() for f in (huffman_against_exhaustive, greedy_against_optimal, optimisations)}, indent=2))
