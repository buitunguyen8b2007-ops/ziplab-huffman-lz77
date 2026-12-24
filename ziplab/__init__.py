"""ZipLab: Lossless file compression library implementing Huffman, Adaptive Huffman (Vitter), LZ77+Huffman, and Arithmetic Coding."""

from .crc32 import crc32
from .metrics import (
    CompressionStats,
    compute_frequencies,
    compute_entropy,
    compute_average_length,
    compute_kraft_sum,
    sha256_hex,
)
from .huffman_static import (
    HuffmanNode,
    build_huffman_tree,
    assign_code_lengths,
    build_canonical_codes,
    encode_static_huffman,
    decode_static_huffman,
)
from .huffman_adaptive import (
    AdaptiveHuffmanEncoder,
    AdaptiveHuffmanDecoder,
    encode_adaptive_huffman,
    decode_adaptive_huffman,
)
from .lz77 import LZ77Token, lz77_compress, lz77_decompress
from .lz77_huffman import encode_lz77_huffman, decode_lz77_huffman
from .arithmetic import encode_arithmetic, decode_arithmetic
from .gzip_codec import compress_gzip, decompress_gzip
from .format import (
    MAGIC,
    VERSION,
    MODE_STATIC_HUFFMAN,
    MODE_ADAPTIVE_HUFFMAN,
    MODE_LZ77_HUFFMAN,
    MODE_ARITHMETIC,
    MODE_NAMES,
    compress_bytes,
    decompress_bytes,
    inspect_zlab,
    compress_path,
    decompress_path,
)

__version__ = "1.0.0"

__all__ = [
    "crc32",
    "CompressionStats",
    "compute_frequencies",
    "compute_entropy",
    "compute_average_length",
    "compute_kraft_sum",
    "sha256_hex",
    "HuffmanNode",
    "build_huffman_tree",
    "assign_code_lengths",
    "build_canonical_codes",
    "encode_static_huffman",
    "decode_static_huffman",
    "AdaptiveHuffmanEncoder",
    "AdaptiveHuffmanDecoder",
    "encode_adaptive_huffman",
    "decode_adaptive_huffman",
    "LZ77Token",
    "lz77_compress",
    "lz77_decompress",
    "encode_lz77_huffman",
    "decode_lz77_huffman",
    "encode_arithmetic",
    "decode_arithmetic",
    "compress_gzip",
    "decompress_gzip",
    "MAGIC",
    "VERSION",
    "MODE_STATIC_HUFFMAN",
    "MODE_ADAPTIVE_HUFFMAN",
    "MODE_LZ77_HUFFMAN",
    "MODE_ARITHMETIC",
    "MODE_NAMES",
    "compress_bytes",
    "decompress_bytes",
    "inspect_zlab",
    "compress_path",
    "decompress_path",
]
