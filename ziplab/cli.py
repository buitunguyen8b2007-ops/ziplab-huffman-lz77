"""Command-line interface for ZipLab (F1–F4)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .analysis import analyze_blob
from .compare import compare
from .format import compress_path, decompress_path, inspect_zlab, pack_directory
from .gzip_codec import compress_gzip, decompress_gzip
from .lz77_huffman import MAX_WINDOW_SIZE


def _cmd_compress(args: argparse.Namespace) -> None:
    stats = compress_path(args.input, args.output, mode=args.mode, window_size=args.window)
    print(f"Compressed: {args.input} -> {args.output}")
    print(f"  Mode         : {stats.mode}")
    print(f"  Original     : {stats.original_size:,} bytes")
    print(f"  Compressed   : {stats.compressed_size:,} bytes")
    print(f"  Ratio        : {stats.ratio:.3f}x  ({stats.space_saving_pct:+.2f}%)")
    print(f"  Entropy H    : {stats.entropy_bits:.4f} bits/symbol")
    print(f"  Avg length L : {stats.avg_code_length:.4f} bits/symbol")
    print(f"  Kraft sum    : {stats.kraft_sum:.6f} (<= 1.0)")
    print(f"  CRC-32       : {stats.crc32_hex}")
    print(f"  SHA-256      : {stats.sha256[:16]}...")
    print(f"  Time         : {stats.compression_time_ms:.2f} ms")


def _cmd_decompress(args: argparse.Namespace) -> None:
    meta = decompress_path(args.input, args.output)
    print(f"Decompressed: {args.input} -> {args.output}")
    print(f"  Mode         : {meta['mode_name']}")
    print(f"  Size         : {meta['original_size']:,} bytes")
    print(f"  CRC-32 OK    : {meta['crc_ok']} ({meta['actual_crc32']})")
    print(f"  SHA-256      : {meta['sha256'][:16]}...")
    print(f"  Time         : {meta['decompression_time_ms']:.2f} ms")
    if "extracted_files" in meta:
        print(f"  Files        : {len(meta['extracted_files'])}")


def _cmd_inspect(args: argparse.Namespace) -> None:
    meta = inspect_zlab(Path(args.input).read_bytes())
    print(json.dumps(meta, indent=2, ensure_ascii=False))


def _cmd_tree(args: argparse.Namespace) -> None:
    info = analyze_blob(Path(args.input).read_bytes())
    print(f"Huffman Analysis for {args.input}")
    if info.header is not None:
        print(f"  Compressed file: {info.header['mode_name']}, {info.header['total_size']:,} bytes, CRC-32 OK")
    print(f"  Original data  : {len(info.data):,} bytes, |Σ|={info.symbol_count}, H = {info.entropy_bits:.6f} bits/byte")
    if not info.tables:
        print("  No prefix code to display (empty data or arithmetic coding)")
    for table in info.tables:
        # The upper bound L < H+1 only holds for |Σ| >= 2 (a lone symbol has H = 0 but L = 1)
        bound = "n/a (|Σ| < 2)" if table.shannon_bound_ok is None else str(table.shannon_bound_ok)
        print(f"\n{table.title} ({len(table.rows)} symbols)")
        print(
            f"  H = {table.entropy_bits:.6f} bits/symbol | L = {table.avg_code_length:.6f} bits/symbol"
            f" | H <= L < H+1: {bound}"
        )
        print(f"  Kraft sum = {table.kraft_sum:.6f} <= 1.0")
        print(f"{'Symbol':>14} {'Freq':>8} {'Prob':>9} {'Len':>4}  Code")
        for row in table.rows[: args.limit]:
            print(f"{row.label:>14} {row.freq:8d} {row.prob:9.5f} {row.length:4d}  {row.code}")
        if len(table.rows) > args.limit:
            print(f"  ... {len(table.rows) - args.limit} more (use --limit)")


def _cmd_compare(args: argparse.Namespace) -> None:
    src = Path(args.input)
    data = pack_directory(src)[0] if src.is_dir() else src.read_bytes()
    print(f"{args.input}: {len(data):,} bytes")
    print(f"{'Algorithm':<28} {'Size':>12} {'Ratio':>8} {'Comp MB/s':>10} {'Decomp MB/s':>12}")

    def show(r: dict) -> None:
        print(
            f"{r['display']:<28} {r['compressed_size']:>12,} {r['ratio']:>7.3f}x"
            f" {r['speed_mb_s']:>10.3f} {r['decompress_speed_mb_s']:>12.3f}",
            flush=True,
        )

    _, missing = compare(data, on_result=show)
    if missing:
        print(f"Not installed on this machine, skipped: {', '.join(missing)}")


def _cmd_gzip(args: argparse.Namespace) -> None:
    src = Path(args.input)
    if args.decompress:
        out, meta = decompress_gzip(src.read_bytes())
        Path(args.output).write_bytes(out)
        print(f"Gunzipped {args.input} -> {args.output} ({len(out):,} bytes, CRC-32={meta['crc32']})")
    else:
        gz = compress_gzip(src.read_bytes(), filename=src.name, level=args.level)
        Path(args.output).write_bytes(gz)
        print(f"Gzipped (RFC 1952) {args.input} -> {args.output} ({len(gz):,} bytes)")


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="ziplab", description="ZipLab: Huffman, Adaptive FGK, LZ77+Huffman & Arithmetic Coding CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_c = sub.add_parser("compress", help="Compress a file or directory to .zlab")
    p_c.add_argument("input")
    p_c.add_argument("output")
    p_c.add_argument("-m", "--mode", default="lz77", choices=["static", "adaptive", "lz77", "arithmetic"])
    p_c.add_argument("-w", "--window", type=int, default=MAX_WINDOW_SIZE, help=f"LZ77 window size in bytes (1..{MAX_WINDOW_SIZE})")
    p_c.set_defaults(func=_cmd_compress)

    p_d = sub.add_parser("decompress", help="Decompress a .zlab file or directory archive")
    p_d.add_argument("input")
    p_d.add_argument("output")
    p_d.set_defaults(func=_cmd_decompress)

    p_i = sub.add_parser("inspect", help="Inspect .zlab binary header metadata")
    p_i.add_argument("input")
    p_i.set_defaults(func=_cmd_inspect)

    p_t = sub.add_parser("tree", help="Show the codes, entropy H, average length L and Kraft sum of a raw or .zlab file")
    p_t.add_argument("input")
    p_t.add_argument("--limit", type=int, default=32)
    p_t.set_defaults(func=_cmd_tree)

    p_b = sub.add_parser("compare", help="Compare all modes with gzip, zstd and xz on a file or directory")
    p_b.add_argument("input")
    p_b.set_defaults(func=_cmd_compare)

    p_g = sub.add_parser("gzip", help="Read/write RFC 1952 standard .gz files")
    p_g.add_argument("input")
    p_g.add_argument("output")
    p_g.add_argument("-d", "--decompress", action="store_true")
    p_g.add_argument("-l", "--level", type=int, default=6)
    p_g.set_defaults(func=_cmd_gzip)

    # Windows consoles may default to a legacy code page that cannot print Σ or Vietnamese
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, OSError) as exc:
        print(f"ziplab: error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
