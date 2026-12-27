"""Adaptive Huffman coding (FGK algorithm) preserving the Sibling Property (T4)."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .bitstream import BitReader, BitWriter

_MAX_NODES = 515  # 2 * 256 + 1 = 513 (plus slack for NYT)
NYT_SYMBOL = -1  # marks the "not yet transmitted" leaf


class _FGKNode:
    __slots__ = ("weight", "order", "symbol", "parent", "left", "right")

    def __init__(self, weight: int, order: int, symbol: Optional[int] = None, parent: Optional["_FGKNode"] = None) -> None:
        self.weight = weight
        self.order = order  # unique number from 512 down to 0
        self.symbol = symbol  # None for internal, -1 for NYT, 0..255 for byte
        self.parent = parent
        self.left: Optional["_FGKNode"] = None
        self.right: Optional["_FGKNode"] = None

    @property
    def is_leaf(self) -> bool:
        return self.left is None and self.right is None


class _AdaptiveHuffmanTree:
    """Dynamic Huffman tree maintained by the Faller–Gallager–Knuth (FGK) algorithm.

    Invariant (Sibling Property):
        Every node (except the root) has a sibling, and nodes can be listed in
        order of non-decreasing weight such that each node is adjacent to its sibling.
        Nodes are indexed by `order` descending from root (_MAX_NODES).
    """

    def __init__(self) -> None:
        self.root = _FGKNode(weight=0, order=_MAX_NODES, symbol=-1)
        self.nyt = self.root
        self.leaves: Dict[int, _FGKNode] = {}
        self.nodes_by_order: Dict[int, _FGKNode] = {_MAX_NODES: self.root}

    def get_code_bits(self, node: _FGKNode) -> List[int]:
        bits: List[int] = []
        cur = node
        while cur.parent is not None:
            bits.append(0 if cur.parent.left is cur else 1)
            cur = cur.parent
        bits.reverse()
        return bits

    def _block_leader(self, node: _FGKNode) -> _FGKNode:
        """Highest-order node with the same weight as `node`.

        Weights never decrease with `order` (sibling property), so equal weights are
        contiguous and it is enough to climb from `node` to the end of its block.
        """
        weight = node.weight
        order = node.order
        nodes = self.nodes_by_order
        while order < _MAX_NODES and nodes[order + 1].weight == weight:
            order += 1
        return nodes[order]

    def codes(self) -> Dict[int, Tuple[int, int]]:
        """Current code of every leaf as symbol -> (value, length), including NYT."""
        table: Dict[int, Tuple[int, int]] = {}
        stack = [(self.root, 0, 0)]
        while stack:
            node, value, depth = stack.pop()
            if node.is_leaf:
                assert node.symbol is not None
                table[node.symbol] = (value, depth)
            else:
                assert node.left is not None and node.right is not None
                stack.append((node.left, value << 1, depth + 1))
                stack.append((node.right, (value << 1) | 1, depth + 1))
        return table

    def _swap(self, a: _FGKNode, b: _FGKNode) -> None:
        if a is b or a.parent is None or b.parent is None:
            return
        # Never swap a node with its own ancestor (caller guards this too)
        pa, pb = a.parent, b.parent
        if pa is pb:
            # Direct siblings: swap left/right slots
            pa.left, pa.right = pa.right, pa.left
        else:
            if pa.left is a:
                pa.left = b
            else:
                pa.right = b
            if pb.left is b:
                pb.left = a
            else:
                pb.right = a
            a.parent, b.parent = pb, pa

        # Swap order numbers and update map
        a.order, b.order = b.order, a.order
        self.nodes_by_order[a.order] = a
        self.nodes_by_order[b.order] = b

    def update(self, symbol: int) -> None:
        node = self.leaves.get(symbol)
        if node is None:
            # Split NYT into new internal node (old NYT order) with:
            # left = new NYT (order - 2, weight 0)
            # right = new leaf for symbol (order - 1, weight 0 -> incremented to 1)
            old_nyt = self.nyt
            old_order = old_nyt.order

            new_nyt = _FGKNode(weight=0, order=old_order - 2, symbol=-1, parent=old_nyt)
            new_leaf = _FGKNode(weight=0, order=old_order - 1, symbol=symbol, parent=old_nyt)

            old_nyt.symbol = None
            old_nyt.left = new_nyt
            old_nyt.right = new_leaf

            self.nodes_by_order[new_nyt.order] = new_nyt
            self.nodes_by_order[new_leaf.order] = new_leaf
            self.leaves[symbol] = new_leaf
            self.nyt = new_nyt

            node = new_leaf

        # Increment weights from the leaf up to the root, moving each node to the end of
        # its block first. A block led by the node's own parent needs no swap (T4, case 2b).
        while node is not None:
            leader = self._block_leader(node)
            if leader is not node and leader is not node.parent and leader is not self.root:
                self._swap(node, leader)
            node.weight += 1
            node = node.parent

    def verify_sibling_property(self) -> Tuple[bool, str]:
        """Explicitly verify the FGK Sibling Property (T4).

        Checks:
        1. Full binary tree: every internal node has exactly 2 children.
        2. Weight consistency: parent.weight == left.weight + right.weight.
        3. Sibling ordering: sorting nodes by ascending `order` yields
           non-decreasing weights and every consecutive pair `(2i, 2i+1)`
           are true siblings sharing the same parent.
        """
        ordered = sorted(self.nodes_by_order.values(), key=lambda n: n.order)
        if not ordered:
            return False, "Empty tree"
        if ordered[-1] is not self.root:
            return False, "Root does not have the highest order"

        # 1 & 2: Full binary tree and weight sum
        for node in ordered:
            if node.is_leaf:
                continue
            if node.left is None or node.right is None:
                return False, f"Internal node order={node.order} missing a child"
            if node.weight != node.left.weight + node.right.weight:
                return (
                    False,
                    f"Weight mismatch at order={node.order}: {node.weight} != {node.left.weight}+{node.right.weight}",
                )

        # 3: Non-decreasing weights
        for i in range(len(ordered) - 1):
            if ordered[i].weight > ordered[i + 1].weight:
                return (
                    False,
                    f"Weight inversion: order={ordered[i].order} (w={ordered[i].weight}) > order={ordered[i+1].order} (w={ordered[i+1].weight})",
                )

        # 4: Sibling adjacency (exclude root at index len-1)
        non_root = ordered[:-1]
        if len(non_root) % 2 != 0:
            return False, "Odd number of non-root nodes"
        for i in range(0, len(non_root), 2):
            a, b = non_root[i], non_root[i + 1]
            if a.parent is None or a.parent is not b.parent:
                return (
                    False,
                    f"Adjacent nodes order={a.order} and order={b.order} are not siblings",
                )

        return True, "OK"

    def avg_bits_estimate(self) -> float:
        """Weighted average leaf depth (excluding NYT) of the final dynamic tree."""
        total_w = 0
        total_len = 0
        for leaf in self.leaves.values():
            depth = len(self.get_code_bits(leaf))
            total_w += leaf.weight
            total_len += leaf.weight * depth
        return (total_len / total_w) if total_w > 0 else 0.0


class AdaptiveHuffmanEncoder:
    """Single-pass FGK Adaptive Huffman encoder."""

    def __init__(self, check_invariant: bool = False) -> None:
        self.tree = _AdaptiveHuffmanTree()
        self.check_invariant = check_invariant
        self.invariant_checks = 0

    def encode(self, data: bytes) -> bytes:
        writer = BitWriter()
        tree = self.tree
        for b in data:
            node = tree.leaves.get(b)
            if node is None:
                # Transmit NYT code followed by raw 8-bit symbol
                for bit in tree.get_code_bits(tree.nyt):
                    writer.write_bit(bit)
                writer.write_bits(b, 8)
            else:
                for bit in tree.get_code_bits(node):
                    writer.write_bit(bit)
            tree.update(b)
            if self.check_invariant:
                ok, msg = tree.verify_sibling_property()
                self.invariant_checks += 1
                if not ok:
                    raise AssertionError(f"Sibling property violated after symbol {b}: {msg}")
        return writer.flush()


class AdaptiveHuffmanDecoder:
    """Single-pass FGK Adaptive Huffman decoder."""

    def __init__(self, check_invariant: bool = False) -> None:
        self.tree = _AdaptiveHuffmanTree()
        self.check_invariant = check_invariant

    def decode(self, payload: bytes, original_size: int) -> bytes:
        if original_size == 0:
            return b""
        # Every symbol costs at least 1 bit, so reject corrupt sizes before allocating
        if original_size > len(payload) * 8:
            raise ValueError(f"Declared size {original_size} is impossible for this payload")
        reader = BitReader(payload)
        tree = self.tree
        out = bytearray(original_size)
        for i in range(original_size):
            node = tree.root
            while not node.is_leaf:
                bit = reader.read_bit()
                next_node = node.left if bit == 0 else node.right
                if next_node is None:
                    raise ValueError("Corrupted adaptive Huffman bitstream")
                node = next_node
            if node.symbol == -1:
                sym = reader.read_bits(8)
            else:
                assert node.symbol is not None
                sym = node.symbol
            out[i] = sym
            tree.update(sym)
            if self.check_invariant:
                ok, msg = tree.verify_sibling_property()
                if not ok:
                    raise AssertionError(f"Sibling property violated during decode: {msg}")
        return bytes(out)


def build_adaptive_tree(data: bytes) -> _AdaptiveHuffmanTree:
    """Return the FGK tree as it stands after processing all of `data`."""
    tree = _AdaptiveHuffmanTree()
    for b in data:
        tree.update(b)
    return tree


def encode_adaptive_huffman(data: bytes, check_invariant: bool = False) -> Tuple[bytes, float]:
    """Encode bytes using single-pass FGK Adaptive Huffman. Returns (payload, avg_code_length)."""
    encoder = AdaptiveHuffmanEncoder(check_invariant=check_invariant)
    payload = encoder.encode(data)
    return payload, encoder.tree.avg_bits_estimate()


def decode_adaptive_huffman(payload: bytes, original_size: int, check_invariant: bool = False) -> bytes:
    """Decode bytes encoded by FGK Adaptive Huffman."""
    decoder = AdaptiveHuffmanDecoder(check_invariant=check_invariant)
    return decoder.decode(payload, original_size)
