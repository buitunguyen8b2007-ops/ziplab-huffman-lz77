/**
 * ZipLab Core Compression Engine (Pure JavaScript, Zero Dependencies)
 * Binary-compatible with the Python `ziplab` library (.zlab v1 format).
 *
 * Modes:
 *   0 = Static Canonical Huffman (T1 min-heap + T3 canonical codes)
 *   1 = Adaptive Huffman FGK (T4 sibling-property preserving)
 *   2 = LZ77 + Canonical Huffman (DEFLATE-style dual trees)
 *   3 = 32-bit Integer Arithmetic Coding (Extension)
 */
(function (global) {
  "use strict";

  const MAGIC = [0x5a, 0x4c, 0x41, 0x42]; // "ZLAB"
  const VERSION = 1;
  const HEADER_SIZE = 24;
  const MODE_STATIC = 0;
  const MODE_ADAPTIVE = 1;
  const MODE_LZ77 = 2;
  const MODE_ARITHMETIC = 3;
  const FLAG_DIRECTORY = 0x01;

  const MODE_NAMES = {
    0: "Huffman tĩnh (chính tắc)",
    1: "Huffman thích nghi (FGK)",
    2: "LZ77 + Huffman",
    3: "Mã số học (mở rộng)",
  };

  // --- IEEE 802.3 CRC-32 ---
  const CRC_TABLE = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let j = 0; j < 8; j++) {
      c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    }
    CRC_TABLE[i] = c >>> 0;
  }

  function crc32(bytes) {
    let c = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) {
      c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
    }
    return (c ^ 0xffffffff) >>> 0;
  }

  function toHex32(n) {
    return (n >>> 0).toString(16).padStart(8, "0");
  }

  async function sha256Hex(bytes) {
    if (typeof crypto !== "undefined" && crypto.subtle) {
      const hash = await crypto.subtle.digest("SHA-256", bytes);
      return Array.from(new Uint8Array(hash))
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
    }
    return "(sha256-unavailable)";
  }

  // --- MSB-first BitWriter / BitReader ---
  class BitWriter {
    constructor() {
      this.bytes = [];
      this.cur = 0;
      this.nbits = 0;
      this.totalBits = 0;
    }

    writeBit(bit) {
      this.cur = ((this.cur << 1) | (bit & 1)) >>> 0;
      this.nbits++;
      this.totalBits++;
      if (this.nbits === 8) {
        this.bytes.push(this.cur & 0xff);
        this.cur = 0;
        this.nbits = 0;
      }
    }

    writeBits(value, numBits) {
      if (numBits <= 0) return;
      for (let i = numBits - 1; i >= 0; i--) {
        this.writeBit((value >>> i) & 1);
      }
    }

    flush() {
      if (this.nbits > 0) {
        this.bytes.push((this.cur << (8 - this.nbits)) & 0xff);
        this.cur = 0;
        this.nbits = 0;
      }
      return new Uint8Array(this.bytes);
    }
  }

  class BitReader {
    constructor(data) {
      this.data = data;
      this.bytePos = 0;
      this.bitPos = 0;
      this.cur = 0;
    }

    get bitsRemaining() {
      return (this.data.length - this.bytePos) * 8 + this.bitPos;
    }

    readBit() {
      if (this.bitPos === 0) {
        if (this.bytePos >= this.data.length) {
          throw new Error("Unexpected end of bitstream");
        }
        this.cur = this.data[this.bytePos++];
        this.bitPos = 8;
      }
      this.bitPos--;
      return (this.cur >>> this.bitPos) & 1;
    }

    readBits(numBits) {
      let val = 0;
      for (let i = 0; i < numBits; i++) {
        val = ((val << 1) | this.readBit()) >>> 0;
      }
      return val >>> 0;
    }
  }

  // --- Information-theoretic Metrics ---
  function computeFrequencies(bytes) {
    const map = new Map();
    for (let i = 0; i < bytes.length; i++) {
      const b = bytes[i];
      map.set(b, (map.get(b) || 0) + 1);
    }
    return map;
  }

  function computeEntropy(freqMap) {
    let total = 0;
    for (const c of freqMap.values()) total += c;
    if (total === 0) return 0;
    let h = 0;
    for (const c of freqMap.values()) {
      if (c > 0) {
        const p = c / total;
        h -= p * Math.log2(p);
      }
    }
    return h;
  }

  function computeAverageLength(freqMap, lengthsMap) {
    let total = 0;
    let weighted = 0;
    for (const [sym, c] of freqMap.entries()) {
      if (c > 0) {
        total += c;
        weighted += c * (lengthsMap.get(sym) || 0);
      }
    }
    return total > 0 ? weighted / total : 0;
  }

  function computeKraftSum(lengthsMap) {
    let sum = 0;
    for (const l of lengthsMap.values()) {
      if (l > 0) sum += Math.pow(2, -l);
    }
    return sum;
  }

  // --- Min-Heap for T1 Huffman O(|Σ| log |Σ|) ---
  class MinHeap {
    constructor(compareFn) {
      this.a = [];
      this.cmp = compareFn;
    }
    get size() {
      return this.a.length;
    }
    push(val) {
      this.a.push(val);
      let i = this.a.length - 1;
      while (i > 0) {
        const p = (i - 1) >> 1;
        if (this.cmp(this.a[i], this.a[p]) >= 0) break;
        const tmp = this.a[i];
        this.a[i] = this.a[p];
        this.a[p] = tmp;
        i = p;
      }
    }
    pop() {
      const a = this.a;
      const top = a[0];
      const last = a.pop();
      if (a.length > 0) {
        a[0] = last;
        let i = 0;
        const n = a.length;
        while (true) {
          const l = (i << 1) + 1;
          const r = l + 1;
          let s = i;
          if (l < n && this.cmp(a[l], a[s]) < 0) s = l;
          if (r < n && this.cmp(a[r], a[s]) < 0) s = r;
          if (s === i) break;
          const tmp = a[i];
          a[i] = a[s];
          a[s] = tmp;
          i = s;
        }
      }
      return top;
    }
  }

  // --- Static & Canonical Huffman (T1, T3) ---
  function buildHuffmanTree(freqMap) {
    const items = [];
    for (const [sym, cnt] of freqMap.entries()) {
      if (cnt > 0) items.push([sym, cnt]);
    }
    items.sort((a, b) => a[0] - b[0]);
    if (items.length === 0) return null;
    if (items.length === 1) {
      return { freq: items[0][1], symbol: items[0][0], left: null, right: null, order: 0 };
    }
    const heap = new MinHeap((x, y) => (x.freq !== y.freq ? x.freq - y.freq : x.order - y.order));
    let counter = 0;
    for (const [sym, cnt] of items) {
      heap.push({ freq: cnt, symbol: sym, left: null, right: null, order: counter++ });
    }
    while (heap.size > 1) {
      const left = heap.pop();
      const right = heap.pop();
      heap.push({
        freq: left.freq + right.freq,
        symbol: null,
        left,
        right,
        order: counter++,
      });
    }
    return heap.pop();
  }

  function assignCodeLengths(root) {
    const lengths = new Map();
    if (!root) return lengths;
    if (root.symbol !== null) {
      lengths.set(root.symbol, 1);
      return lengths;
    }
    const stack = [[root, 0]];
    while (stack.length > 0) {
      const [node, depth] = stack.pop();
      if (node.symbol !== null) {
        lengths.set(node.symbol, depth);
      } else {
        if (node.right) stack.push([node.right, depth + 1]);
        if (node.left) stack.push([node.left, depth + 1]);
      }
    }
    return lengths;
  }

  function limitCodeLengths(lengthsMap, maxBits = 31) {
    if (lengthsMap.size === 0) return new Map();
    let maxFound = 0;
    for (const l of lengthsMap.values()) if (l > maxFound) maxFound = l;
    if (maxFound <= maxBits) return new Map(lengthsMap);

    const clamped = new Map();
    for (const [sym, l] of lengthsMap.entries()) clamped.set(sym, Math.min(l, maxBits));
    const maxKraft = Math.pow(2, maxBits);
    let total = 0;
    for (const l of clamped.values()) total += Math.pow(2, maxBits - l);

    while (total > maxKraft) {
      const syms = Array.from(clamped.entries()).sort((a, b) => (b[1] !== a[1] ? b[1] - a[1] : a[0] - b[0]));
      let changed = false;
      for (const [sym, l] of syms) {
        if (l < maxBits) {
          total -= Math.pow(2, maxBits - l - 1);
          clamped.set(sym, l + 1);
          changed = true;
          break;
        }
      }
      if (!changed) break;
    }
    return clamped;
  }

  function buildCanonicalCodes(lengthsMap) {
    const items = [];
    for (const [sym, l] of lengthsMap.entries()) {
      if (l > 0) items.push([l, sym]);
    }
    items.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[1] - b[1]));
    const codes = new Map();
    let code = 0;
    let prevLen = 0;
    for (const [len, sym] of items) {
      if (prevLen > 0) code = (code << (len - prevLen)) >>> 0;
      codes.set(sym, { code: code >>> 0, length: len });
      code = (code + 1) >>> 0;
      prevLen = len;
    }
    return codes;
  }

  class CanonicalDecoder {
    constructor(lengthsMap) {
      const codes = buildCanonicalCodes(lengthsMap);
      this.codes = codes;
      const items = [];
      for (const [sym, obj] of codes.entries()) items.push([obj.length, sym]);
      items.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[1] - b[1]));
      this.symbols = items.map((x) => x[1]);
      this.maxLen = items.length ? items[items.length - 1][0] : 0;
      this.counts = new Array(this.maxLen + 1).fill(0);
      for (const [len] of items) this.counts[len]++;
      this.firstCode = new Array(this.maxLen + 1).fill(0);
      this.firstIdx = new Array(this.maxLen + 1).fill(0);
      let code = 0;
      let idx = 0;
      for (let len = 1; len <= this.maxLen; len++) {
        this.firstCode[len] = code;
        this.firstIdx[len] = idx;
        code = ((code + this.counts[len]) << 1) >>> 0;
        idx += this.counts[len];
      }
    }

    decodeSymbol(reader) {
      let code = 0;
      for (let len = 1; len <= this.maxLen; len++) {
        code = ((code << 1) | reader.readBit()) >>> 0;
        const cnt = this.counts[len];
        if (cnt > 0) {
          const off = code - this.firstCode[len];
          if (off >= 0 && off < cnt) {
            return this.symbols[this.firstIdx[len] + off];
          }
        }
      }
      throw new Error("Invalid canonical Huffman code in bitstream");
    }
  }

  function serializeCodeLengths(lengthsMap) {
    const items = [];
    for (const [sym, l] of lengthsMap.entries()) {
      if (l > 0) items.push([sym, l]);
    }
    items.sort((a, b) => a[0] - b[0]);
    const out = new Uint8Array(2 + items.length * 3);
    out[0] = (items.length >>> 8) & 0xff;
    out[1] = items.length & 0xff;
    let p = 2;
    for (const [sym, l] of items) {
      out[p++] = (sym >>> 8) & 0xff;
      out[p++] = sym & 0xff;
      out[p++] = l & 0xff;
    }
    return out;
  }

  function deserializeCodeLengths(data, offset = 0) {
    if (offset + 2 > data.length) throw new Error("Truncated canonical Huffman table");
    const count = (data[offset] << 8) | data[offset + 1];
    offset += 2;
    if (offset + count * 3 > data.length) throw new Error("Truncated canonical Huffman entries");
    const map = new Map();
    for (let i = 0; i < count; i++) {
      const sym = (data[offset] << 8) | data[offset + 1];
      const len = data[offset + 2];
      offset += 3;
      if (len === 0) throw new Error("Zero code length in table");
      map.set(sym, len);
    }
    return { lengths: map, nextOffset: offset };
  }

  function concatBytes(...arrays) {
    let total = 0;
    for (const a of arrays) total += a.length;
    const out = new Uint8Array(total);
    let pos = 0;
    for (const a of arrays) {
      out.set(a, pos);
      pos += a.length;
    }
    return out;
  }

  function encodeStaticHuffman(bytes) {
    if (bytes.length === 0) {
      return {
        payload: serializeCodeLengths(new Map()),
        lengths: new Map(),
        codes: new Map(),
        root: null,
        avgLen: 0,
        kraft: 0,
      };
    }
    const freqs = computeFrequencies(bytes);
    const root = buildHuffmanTree(freqs);
    const lengths = limitCodeLengths(assignCodeLengths(root), 31);
    const codes = buildCanonicalCodes(lengths);
    const tableBytes = serializeCodeLengths(lengths);
    const bw = new BitWriter();
    for (let i = 0; i < bytes.length; i++) {
      const c = codes.get(bytes[i]);
      bw.writeBits(c.code, c.length);
    }
    return {
      payload: concatBytes(tableBytes, bw.flush()),
      lengths,
      codes,
      root,
      avgLen: computeAverageLength(freqs, lengths),
      kraft: computeKraftSum(lengths),
    };
  }

  function decodeStaticHuffman(payload, origSize) {
    if (origSize === 0) return new Uint8Array(0);
    const { lengths, nextOffset } = deserializeCodeLengths(payload, 0);
    // Every symbol costs at least 1 bit, so reject corrupt sizes before allocating
    if (origSize > (payload.length - nextOffset) * 8) throw new Error(`Declared size ${origSize} is impossible for this payload`);
    const dec = new CanonicalDecoder(lengths);
    const br = new BitReader(payload.subarray(nextOffset));
    const out = new Uint8Array(origSize);
    for (let i = 0; i < origSize; i++) out[i] = dec.decodeSymbol(br);
    return out;
  }

  // --- Adaptive Huffman FGK (T4) ---
  const MAX_FGK_ORDER = 515;

  class AdaptiveHuffmanTree {
    constructor() {
      this.root = { weight: 0, order: MAX_FGK_ORDER, symbol: -1, parent: null, left: null, right: null };
      this.nyt = this.root;
      this.leaves = new Map();
      this.byOrder = new Map([[MAX_FGK_ORDER, this.root]]);
    }

    isLeaf(n) {
      return n.left === null && n.right === null;
    }

    getCodeBits(node) {
      const bits = [];
      let cur = node;
      while (cur.parent !== null) {
        bits.push(cur.parent.left === cur ? 0 : 1);
        cur = cur.parent;
      }
      bits.reverse();
      return bits;
    }

    // Weights never decrease with `order`, so equal weights are contiguous: climb to the
    // end of the block that contains `node`.
    blockLeader(node) {
      let order = node.order;
      while (order < MAX_FGK_ORDER && this.byOrder.get(order + 1).weight === node.weight) order++;
      return this.byOrder.get(order);
    }

    swap(a, b) {
      if (a === b || !a.parent || !b.parent) return;
      const pa = a.parent;
      const pb = b.parent;
      if (pa === pb) {
        const tmp = pa.left;
        pa.left = pa.right;
        pa.right = tmp;
      } else {
        if (pa.left === a) pa.left = b;
        else pa.right = b;
        if (pb.left === b) pb.left = a;
        else pb.right = a;
        a.parent = pb;
        b.parent = pa;
      }
      const oa = a.order;
      a.order = b.order;
      b.order = oa;
      this.byOrder.set(a.order, a);
      this.byOrder.set(b.order, b);
    }

    update(symbol) {
      let node = this.leaves.get(symbol);
      if (!node) {
        const oldNyt = this.nyt;
        const oldOrder = oldNyt.order;
        const newNyt = { weight: 0, order: oldOrder - 2, symbol: -1, parent: oldNyt, left: null, right: null };
        const newLeaf = { weight: 0, order: oldOrder - 1, symbol, parent: oldNyt, left: null, right: null };
        oldNyt.symbol = null;
        oldNyt.left = newNyt;
        oldNyt.right = newLeaf;
        this.byOrder.set(newNyt.order, newNyt);
        this.byOrder.set(newLeaf.order, newLeaf);
        this.leaves.set(symbol, newLeaf);
        this.nyt = newNyt;
        node = newLeaf;
      }
      while (node !== null) {
        const highest = this.blockLeader(node);
        if (highest !== node && highest !== node.parent && highest !== this.root) {
          this.swap(node, highest);
        }
        node.weight++;
        node = node.parent;
      }
    }

    verifySiblingProperty() {
      const ordered = Array.from(this.byOrder.values()).sort((a, b) => a.order - b.order);
      if (ordered.length === 0 || ordered[ordered.length - 1] !== this.root) return false;
      for (let i = 0; i < ordered.length; i++) {
        const n = ordered[i];
        if (!this.isLeaf(n)) {
          if (!n.left || !n.right || n.weight !== n.left.weight + n.right.weight) return false;
        }
        if (i < ordered.length - 1 && n.weight > ordered[i + 1].weight) return false;
      }
      for (let i = 0; i < ordered.length - 1; i += 2) {
        if (!ordered[i].parent || ordered[i].parent !== ordered[i + 1].parent) return false;
      }
      return true;
    }

    avgBitsEstimate() {
      let tw = 0;
      let tl = 0;
      for (const leaf of this.leaves.values()) {
        tw += leaf.weight;
        tl += leaf.weight * this.getCodeBits(leaf).length;
      }
      return tw > 0 ? tl / tw : 0;
    }
  }

  function encodeAdaptiveHuffman(bytes, verifyInvariant = false) {
    const tree = new AdaptiveHuffmanTree();
    const bw = new BitWriter();
    let checksPassed = 0;
    for (let i = 0; i < bytes.length; i++) {
      const b = bytes[i];
      const leaf = tree.leaves.get(b);
      if (!leaf) {
        for (const bit of tree.getCodeBits(tree.nyt)) bw.writeBit(bit);
        bw.writeBits(b, 8);
      } else {
        for (const bit of tree.getCodeBits(leaf)) bw.writeBit(bit);
      }
      tree.update(b);
      if (verifyInvariant) {
        if (!tree.verifySiblingProperty()) {
          throw new Error("FGK sibling property violated at byte " + i);
        }
        checksPassed++;
      }
    }
    return {
      payload: bw.flush(),
      avgLen: tree.avgBitsEstimate(),
      checksPassed,
    };
  }

  function decodeAdaptiveHuffman(payload, origSize) {
    if (origSize === 0) return new Uint8Array(0);
    // Every symbol costs at least 1 bit, so reject corrupt sizes before allocating
    if (origSize > payload.length * 8) throw new Error(`Declared size ${origSize} is impossible for this payload`);
    const tree = new AdaptiveHuffmanTree();
    const br = new BitReader(payload);
    const out = new Uint8Array(origSize);
    for (let i = 0; i < origSize; i++) {
      let node = tree.root;
      while (!tree.isLeaf(node)) {
        node = br.readBit() === 0 ? node.left : node.right;
        if (!node) throw new Error("Corrupted adaptive Huffman bitstream");
      }
      const sym = node.symbol === -1 ? br.readBits(8) : node.symbol;
      out[i] = sym;
      tree.update(sym);
    }
    return out;
  }

  // --- LZ77 Sliding Window with 3-byte Hash Table (T4) ---
  function hash3(data, pos) {
    const v = (data[pos] << 16) | (data[pos + 1] << 8) | data[pos + 2];
    return (((v * 2654435761) >>> 17) & 0x7fff);
  }

  function lz77Compress(data, options = {}) {
    const windowSize = options.windowSize || 32768;
    const minMatch = options.minMatch || 3;
    const maxMatch = options.maxMatch || 258;
    const maxChain = options.maxChain || 64;

    const n = data.length;
    if (n === 0) return [];
    const tokens = [];
    const head = new Int32Array(32768);
    head.fill(-1);
    const prev = new Int32Array(n);
    prev.fill(-1);

    let pos = 0;
    while (pos < n) {
      let bestLen = 0;
      let bestDist = 0;

      if (pos + minMatch <= n) {
        const h = hash3(data, pos);
        let cand = head[h];
        let chain = 0;
        const limit = Math.min(maxMatch, n - pos);
        while (cand !== -1 && pos - cand <= windowSize && chain < maxChain) {
          if (bestLen === 0 || data[cand + bestLen] === data[pos + bestLen]) {
            let matchOk = true;
            for (let k = 0; k < minMatch; k++) {
              if (data[cand + k] !== data[pos + k]) {
                matchOk = false;
                break;
              }
            }
            if (matchOk) {
              let mlen = minMatch;
              while (mlen < limit && data[cand + mlen] === data[pos + mlen]) mlen++;
              if (mlen > bestLen) {
                bestLen = mlen;
                bestDist = pos - cand;
                if (bestLen === limit) break;
              }
            }
          }
          cand = prev[cand];
          chain++;
        }
        prev[pos] = head[h];
        head[h] = pos;
      }

      if (bestLen >= minMatch) {
        tokens.push({ type: "match", pos, distance: bestDist, length: bestLen });
        const end = Math.min(pos + bestLen, n - minMatch + 1);
        for (let k = pos + 1; k < end; k++) {
          const hk = hash3(data, k);
          prev[k] = head[hk];
          head[hk] = k;
        }
        pos += bestLen;
      } else {
        tokens.push({ type: "literal", pos, byte: data[pos] });
        pos++;
      }
    }
    return tokens;
  }

  // --- Mode 2: LZ77 + Dual Canonical Huffman ---
  const LEN_BASE = [
    3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
    35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258,
  ];
  const LEN_EXTRA = [
    0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
    3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
  ];
  const DIST_BASE = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
    257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577,
  ];
  const DIST_EXTRA = [
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6,
    7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13,
  ];
  const EOB_SYM = 256;
  // The distance alphabet (symbols 0..29) cannot express anything beyond 32 KiB
  const MAX_WINDOW_SIZE = 32768;

  function encodeLength(len) {
    if (len === 258) return [285, 0, 0];
    for (let i = 0; i < LEN_BASE.length - 1; i++) {
      const base = LEN_BASE[i];
      const extra = LEN_EXTRA[i];
      if (len >= base && len <= base + (1 << extra) - 1) return [257 + i, len - base, extra];
    }
    throw new Error("Length out of range: " + len);
  }

  function encodeDistance(dist) {
    for (let i = 0; i < DIST_BASE.length; i++) {
      const base = DIST_BASE[i];
      const extra = DIST_EXTRA[i];
      if (dist >= base && dist <= base + (1 << extra) - 1) return [i, dist - base, extra];
    }
    throw new Error("Distance out of range: " + dist);
  }

  function encodeLZ77Huffman(bytes, options = {}) {
    const w = options.windowSize === undefined ? MAX_WINDOW_SIZE : options.windowSize;
    if (!(w >= 1 && w <= MAX_WINDOW_SIZE)) throw new Error(`windowSize must be in 1..${MAX_WINDOW_SIZE}, got ${w}`);
    if (bytes.length === 0) {
      const e = serializeCodeLengths(new Map());
      return { payload: concatBytes(e, e), tokens: [], llLengths: new Map(), avgLen: 0, kraft: 0 };
    }
    const tokens = lz77Compress(bytes, options);
    const llFreq = new Map([[EOB_SYM, 1]]);
    const dFreq = new Map();
    const items = [];

    for (const tok of tokens) {
      if (tok.type === "match") {
        const [ls, le, lb] = encodeLength(tok.length);
        const [ds, de, db] = encodeDistance(tok.distance);
        llFreq.set(ls, (llFreq.get(ls) || 0) + 1);
        dFreq.set(ds, (dFreq.get(ds) || 0) + 1);
        items.push([ls, le, lb, ds, de, db]);
      } else {
        llFreq.set(tok.byte, (llFreq.get(tok.byte) || 0) + 1);
        items.push([tok.byte]);
      }
    }

    const llLengths = limitCodeLengths(assignCodeLengths(buildHuffmanTree(llFreq)), 31);
    const llCodes = buildCanonicalCodes(llLengths);
    const dLengths = dFreq.size > 0 ? limitCodeLengths(assignCodeLengths(buildHuffmanTree(dFreq)), 31) : new Map();
    const dCodes = dFreq.size > 0 ? buildCanonicalCodes(dLengths) : new Map();

    const bw = new BitWriter();
    for (const item of items) {
      if (item.length === 1) {
        const c = llCodes.get(item[0]);
        bw.writeBits(c.code, c.length);
      } else {
        const [ls, le, lb, ds, de, db] = item;
        const lc = llCodes.get(ls);
        bw.writeBits(lc.code, lc.length);
        if (lb > 0) bw.writeBits(le, lb);
        const dc = dCodes.get(ds);
        bw.writeBits(dc.code, dc.length);
        if (db > 0) bw.writeBits(de, db);
      }
    }
    const eobC = llCodes.get(EOB_SYM);
    bw.writeBits(eobC.code, eobC.length);

    const payload = concatBytes(
      serializeCodeLengths(llLengths),
      serializeCodeLengths(dLengths),
      bw.flush()
    );
    return {
      payload,
      tokens,
      llLengths,
      avgLen: computeAverageLength(llFreq, llLengths),
      kraft: computeKraftSum(llLengths),
    };
  }

  function decodeLZ77Huffman(payload, origSize) {
    if (origSize === 0) return new Uint8Array(0);
    const r1 = deserializeCodeLengths(payload, 0);
    const r2 = deserializeCodeLengths(payload, r1.nextOffset);
    const llDec = new CanonicalDecoder(r1.lengths);
    const dDec = r2.lengths.size > 0 ? new CanonicalDecoder(r2.lengths) : null;
    const br = new BitReader(payload.subarray(r2.nextOffset));

    const out = [];
    while (true) {
      const sym = llDec.decodeSymbol(br);
      if (sym === EOB_SYM) break;
      if (sym < 256) {
        out.push(sym);
      } else {
        if (!dDec) throw new Error("Match token without distance table");
        const idx = sym - 257;
        let len = LEN_BASE[idx];
        const lextra = LEN_EXTRA[idx];
        if (lextra > 0) len += br.readBits(lextra);
        const dsym = dDec.decodeSymbol(br);
        let dist = DIST_BASE[dsym];
        const dextra = DIST_EXTRA[dsym];
        if (dextra > 0) dist += br.readBits(dextra);
        const start = out.length - dist;
        if (start < 0 || dist <= 0) throw new Error("Invalid back-reference distance");
        for (let i = 0; i < len; i++) out.push(out[start + i]);
      }
      if (out.length > origSize) throw new Error(`Decoded data exceeds declared size ${origSize}`);
    }
    if (out.length !== origSize) {
      throw new Error(`Decoded size mismatch: got ${out.length}, expected ${origSize}`);
    }
    return new Uint8Array(out);
  }

  // --- Mode 3: 32-bit Integer Arithmetic Coding (using BigInt to match Python precision) ---
  const FULL = 1n << 32n;
  const HALF = 1n << 31n;
  const QUARTER = 1n << 30n;
  const THREE_QUARTER = QUARTER * 3n;
  const MASK32 = FULL - 1n;
  const MAX_ARITH_FREQ = 16384;

  function scaleFrequencies(freqMap) {
    const items = Array.from(freqMap.entries())
      .filter((x) => x[1] > 0)
      .sort((a, b) => a[0] - b[0]);
    if (items.length === 0) return [];
    let total = 0;
    for (const [, c] of items) total += c;
    if (total <= MAX_ARITH_FREQ) return items;

    const scaled = items.map(([s, c]) => [s, Math.max(1, Math.floor((c * (MAX_ARITH_FREQ - items.length)) / total))]);
    let curTotal = scaled.reduce((acc, x) => acc + x[1], 0);
    while (curTotal > MAX_ARITH_FREQ) {
      let bestIdx = 0;
      for (let i = 1; i < scaled.length; i++) {
        if (scaled[i][1] > scaled[bestIdx][1]) bestIdx = i;
      }
      if (scaled[bestIdx][1] <= 1) break;
      scaled[bestIdx][1]--;
      curTotal--;
    }
    return scaled;
  }

  function encodeArithmetic(bytes) {
    if (bytes.length === 0) return { payload: new Uint8Array([0, 0]), avgLen: 0 };
    const freqs = computeFrequencies(bytes);
    const scaled = scaleFrequencies(freqs);
    const header = new Uint8Array(2 + scaled.length * 3);
    header[0] = (scaled.length >>> 8) & 0xff;
    header[1] = scaled.length & 0xff;
    const cumLow = new Map();
    const cumHigh = new Map();
    let running = 0;
    let p = 2;
    for (const [sym, cnt] of scaled) {
      header[p++] = sym & 0xff;
      header[p++] = (cnt >>> 8) & 0xff;
      header[p++] = cnt & 0xff;
      cumLow.set(sym, BigInt(running));
      running += cnt;
      cumHigh.set(sym, BigInt(running));
    }
    const total = BigInt(running);

    let low = 0n;
    let high = MASK32;
    let pending = 0;
    const bw = new BitWriter();
    const writeBitPending = (bit) => {
      bw.writeBit(bit);
      const inv = bit ^ 1;
      while (pending > 0) {
        bw.writeBit(inv);
        pending--;
      }
    };

    for (let i = 0; i < bytes.length; i++) {
      const b = bytes[i];
      const rng = high - low + 1n;
      high = low + (rng * cumHigh.get(b)) / total - 1n;
      low = low + (rng * cumLow.get(b)) / total;
      while (true) {
        if (high < HALF) {
          writeBitPending(0);
        } else if (low >= HALF) {
          writeBitPending(1);
          low -= HALF;
          high -= HALF;
        } else if (low >= QUARTER && high < THREE_QUARTER) {
          pending++;
          low -= QUARTER;
          high -= QUARTER;
        } else {
          break;
        }
        low = (low << 1n) & MASK32;
        high = ((high << 1n) | 1n) & MASK32;
      }
    }
    pending++;
    writeBitPending(low < QUARTER ? 0 : 1);

    const bits = bw.flush();
    return {
      payload: concatBytes(header, bits),
      avgLen: bw.totalBits / bytes.length,
    };
  }

  function decodeArithmetic(payload, origSize) {
    if (origSize === 0) return new Uint8Array(0);
    if (payload.length < 2) throw new Error("Truncated arithmetic header");
    const count = (payload[0] << 8) | payload[1];
    let offset = 2;
    if (offset + count * 3 > payload.length) throw new Error("Truncated arithmetic table");

    const symbols = [];
    const cumLow = [];
    const cumHigh = [];
    let running = 0;
    for (let i = 0; i < count; i++) {
      const sym = payload[offset];
      const cnt = (payload[offset + 1] << 8) | payload[offset + 2];
      offset += 3;
      symbols.push(sym);
      cumLow.push(BigInt(running));
      running += cnt;
      cumHigh.push(BigInt(running));
    }
    if (running === 0) throw new Error("Empty frequency table in arithmetic payload");
    // A lone symbol carries 0 bits of information; the size alone defines the data
    if (count === 1) return new Uint8Array(origSize).fill(symbols[0]);
    // Each symbol costs at least log2(total / maxCount) bits. Reject sizes that the
    // payload cannot hold (1% + 34 bits of slack covers integer rounding and the flush).
    const maxCount = Math.max(...cumHigh.map((hi, i) => Number(hi - cumLow[i])));
    if (maxCount < running) {
      const capacity = (((payload.length - offset) * 8 + 34) / Math.log2(running / maxCount)) * 1.01;
      if (origSize > capacity) throw new Error(`Declared size ${origSize} is impossible for this payload`);
    }
    const total = BigInt(running);
    const br = new BitReader(payload.subarray(offset));
    const readSafe = () => (br.bitsRemaining > 0 ? BigInt(br.readBit()) : 0n);

    let low = 0n;
    let high = MASK32;
    let value = 0n;
    for (let i = 0; i < 32; i++) value = (value << 1n) | readSafe();

    const out = new Uint8Array(origSize);
    for (let i = 0; i < origSize; i++) {
      const rng = high - low + 1n;
      const sv = ((value - low + 1n) * total - 1n) / rng;
      let lo = 0;
      let hi = count - 1;
      let idx = 0;
      while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        if (cumHigh[mid] <= sv) lo = mid + 1;
        else if (cumLow[mid] > sv) hi = mid - 1;
        else {
          idx = mid;
          break;
        }
      }
      out[i] = symbols[idx];
      high = low + (rng * cumHigh[idx]) / total - 1n;
      low = low + (rng * cumLow[idx]) / total;

      while (true) {
        if (high < HALF) {
          // do nothing
        } else if (low >= HALF) {
          value -= HALF;
          low -= HALF;
          high -= HALF;
        } else if (low >= QUARTER && high < THREE_QUARTER) {
          value -= QUARTER;
          low -= QUARTER;
          high -= QUARTER;
        } else {
          break;
        }
        low = (low << 1n) & MASK32;
        high = ((high << 1n) | 1n) & MASK32;
        value = ((value << 1n) | readSafe()) & MASK32;
      }
    }
    return out;
  }

  // --- .zlab Binary Container (24-byte big-endian header) ---
  function writeHeader(modeId, flags, origSize, crcVal, payloadSize) {
    const buf = new ArrayBuffer(HEADER_SIZE);
    const view = new DataView(buf);
    for (let i = 0; i < 4; i++) view.setUint8(i, MAGIC[i]);
    view.setUint8(4, VERSION);
    view.setUint8(5, modeId);
    view.setUint8(6, flags);
    view.setUint8(7, 0);
    // uint64 big-endian
    const bigOrig = BigInt(origSize);
    view.setUint32(8, Number((bigOrig >> 32n) & 0xffffffffn), false);
    view.setUint32(12, Number(bigOrig & 0xffffffffn), false);
    view.setUint32(16, crcVal >>> 0, false);
    view.setUint32(20, payloadSize >>> 0, false);
    return new Uint8Array(buf);
  }

  function inspectZlab(blob) {
    if (blob.length < HEADER_SIZE) {
      throw new Error(`Tệp .zlab quá ngắn (${blob.length} < ${HEADER_SIZE} byte)`);
    }
    for (let i = 0; i < 4; i++) {
      if (blob[i] !== MAGIC[i]) throw new Error("Sai chữ ký magic bytes (cần 'ZLAB')");
    }
    const view = new DataView(blob.buffer, blob.byteOffset, blob.byteLength);
    const version = view.getUint8(4);
    const modeId = view.getUint8(5);
    const flags = view.getUint8(6);
    const hiOrig = view.getUint32(8, false);
    const loOrig = view.getUint32(12, false);
    const origSize = Number((BigInt(hiOrig) << 32n) | BigInt(loOrig));
    const expectedCrc = view.getUint32(16, false);
    const payloadSize = view.getUint32(20, false);
    if (version !== VERSION) throw new Error(`Phiên bản không hỗ trợ: ${version}`);
    if (!(modeId in MODE_NAMES)) throw new Error(`Chế độ nén không hợp lệ: ${modeId}`);
    if (HEADER_SIZE + payloadSize !== blob.length) {
      throw new Error(`Kích thước payload không khớp: header khai ${payloadSize} B, thực tế ${blob.length - HEADER_SIZE} B`);
    }
    return {
      magic: "ZLAB",
      version,
      modeId,
      modeName: MODE_NAMES[modeId],
      isDirectory: (flags & FLAG_DIRECTORY) !== 0,
      flags,
      origSize,
      payloadSize,
      totalSize: blob.length,
      crc32: toHex32(expectedCrc),
      ratio: blob.length ? origSize / blob.length : 0,
      spaceSavingPct: origSize ? (1 - blob.length / origSize) * 100 : 0,
    };
  }

  function compressBytes(bytes, modeId = MODE_LZ77, options = {}) {
    const flags = options.isDirectory ? FLAG_DIRECTORY : 0;
    const freqs = computeFrequencies(bytes);
    const entropy = computeEntropy(freqs);
    const checksum = crc32(bytes);

    const t0 = performance.now();
    let res;
    if (modeId === MODE_STATIC) {
      res = encodeStaticHuffman(bytes);
    } else if (modeId === MODE_ADAPTIVE) {
      res = encodeAdaptiveHuffman(bytes, Boolean(options.verifyInvariant));
      res.kraft = freqs.size > 1 ? 1.0 : freqs.size === 1 ? 0.5 : 0.0;
    } else if (modeId === MODE_LZ77) {
      res = encodeLZ77Huffman(bytes, options);
    } else if (modeId === MODE_ARITHMETIC) {
      res = encodeArithmetic(bytes);
      res.kraft = bytes.length > 0 ? 1.0 : 0.0;
    } else {
      throw new Error("Unsupported mode: " + modeId);
    }
    const compMs = performance.now() - t0;

    const header = writeHeader(modeId, flags, bytes.length, checksum, res.payload.length);
    const container = concatBytes(header, res.payload);

    return {
      container,
      stats: {
        modeId,
        modeName: MODE_NAMES[modeId],
        origSize: bytes.length,
        compressedSize: container.length,
        payloadSize: res.payload.length,
        ratio: container.length ? bytes.length / container.length : 0,
        spaceSavingPct: bytes.length ? (1 - container.length / bytes.length) * 100 : 0,
        bitsPerByte: bytes.length ? (container.length * 8) / bytes.length : 0,
        entropyBits: entropy,
        avgCodeLength: res.avgLen,
        kraftSum: res.kraft,
        symbolCount: freqs.size,
        crc32: toHex32(checksum),
        compressMs: compMs,
        shannonBoundOk:
          modeId === MODE_STATIC && freqs.size > 1
            ? entropy - 1e-9 <= res.avgLen && res.avgLen < entropy + 1 + 1e-9
            : null,
        siblingChecksPassed: res.checksPassed || 0,
      },
      extra: res,
    };
  }

  function decompressBytes(blob, verifyCrc = true) {
    const meta = inspectZlab(blob);
    const payload = blob.subarray(HEADER_SIZE);
    const t0 = performance.now();
    let raw;
    if (meta.modeId === MODE_STATIC) raw = decodeStaticHuffman(payload, meta.origSize);
    else if (meta.modeId === MODE_ADAPTIVE) raw = decodeAdaptiveHuffman(payload, meta.origSize);
    else if (meta.modeId === MODE_LZ77) raw = decodeLZ77Huffman(payload, meta.origSize);
    else if (meta.modeId === MODE_ARITHMETIC) raw = decodeArithmetic(payload, meta.origSize);
    else throw new Error("Unsupported mode: " + meta.modeId);
    const decompMs = performance.now() - t0;

    const actualCrc = toHex32(crc32(raw));
    const crcOk = actualCrc === meta.crc32;
    if (verifyCrc && !crcOk) {
      throw new Error(`Phát hiện lỗi toàn vẹn CRC-32! (Header: ${meta.crc32}, Thực tế: ${actualCrc})`);
    }
    return {
      data: raw,
      meta: {
        ...meta,
        actualCrc32: actualCrc,
        crcOk,
        decompressMs: decompMs,
      },
    };
  }

  // --- Directory Bundle Pack/Unpack (matches Python format.py byte-for-byte) ---
  function packDirectory(entries) {
    // entries: Array<{ path: string, data: Uint8Array }>
    const enc = new TextEncoder();
    const sorted = entries.slice().sort((a, b) => a.path.localeCompare(b.path));
    const parts = [];
    const cntBuf = new ArrayBuffer(4);
    new DataView(cntBuf).setUint32(0, sorted.length, false);
    parts.push(new Uint8Array(cntBuf));

    for (const item of sorted) {
      const pathBytes = enc.encode(item.path);
      const h = new ArrayBuffer(2);
      new DataView(h).setUint16(0, pathBytes.length, false);
      const s = new ArrayBuffer(8);
      const big = BigInt(item.data.length);
      new DataView(s).setUint32(0, Number((big >> 32n) & 0xffffffffn), false);
      new DataView(s).setUint32(4, Number(big & 0xffffffffn), false);
      parts.push(new Uint8Array(h), pathBytes, new Uint8Array(s), item.data);
    }
    return concatBytes(...parts);
  }

  function unpackDirectory(bundle) {
    const dec = new TextDecoder("utf-8");
    const view = new DataView(bundle.buffer, bundle.byteOffset, bundle.byteLength);
    const count = view.getUint32(0, false);
    let pos = 4;
    const files = [];
    for (let i = 0; i < count; i++) {
      const plen = view.getUint16(pos, false);
      pos += 2;
      const rel = dec.decode(bundle.subarray(pos, pos + plen));
      pos += plen;
      const hi = view.getUint32(pos, false);
      const lo = view.getUint32(pos + 4, false);
      pos += 8;
      const size = Number((BigInt(hi) << 32n) | BigInt(lo));
      files.push({ path: rel, data: bundle.slice(pos, pos + size) });
      pos += size;
    }
    return files;
  }

  const api = {
    MAGIC,
    VERSION,
    HEADER_SIZE,
    MODE_STATIC,
    MODE_ADAPTIVE,
    MODE_LZ77,
    MODE_ARITHMETIC,
    MODE_NAMES,
    crc32,
    toHex32,
    sha256Hex,
    computeFrequencies,
    computeEntropy,
    computeAverageLength,
    computeKraftSum,
    buildHuffmanTree,
    assignCodeLengths,
    buildCanonicalCodes,
    AdaptiveHuffmanTree,
    lz77Compress,
    compressBytes,
    decompressBytes,
    inspectZlab,
    packDirectory,
    unpackDirectory,
  };

  global.ZipLab = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
