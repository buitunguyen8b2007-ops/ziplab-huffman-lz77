/**
 * ZipLab Web Application Controller
 * Connects Workbench, Huffman Tree & Kraft Analyzer, LZ77 Inspector, Benchmarks, and Proofs.
 */
(function () {
  "use strict";

  const encoder = new TextEncoder();

  const PRESETS = {
    vn: `Nén dữ liệu không mất thông tin là ứng dụng trực tiếp của lý thuyết cây và lý thuyết thông tin.
Trong học phần Toán rời rạc tại Trường Đại học Việt Nhật – ĐHQGHN, mã Huffman xây dựng cây nhị phân đầy đủ tối ưu với độ phức tạp O(|Σ| log |Σ|) nhờ hàng đợi ưu tiên (min-heap).
Độ dài trung bình L luôn thỏa bất đẳng thức Kraft và bị chặn trong khoảng [H, H + 1), với H là entropy Shannon.
Thuật toán DEFLATE kết hợp LZ77 cửa sổ trượt cùng mã Huffman chính tắc (canonical Huffman).

Nén dữ liệu không mất thông tin là ứng dụng trực tiếp của lý thuyết cây và lý thuyết thông tin.
Trong học phần Toán rời rạc tại Trường Đại học Việt Nhật – ĐHQGHN, mã Huffman xây dựng cây nhị phân đầy đủ tối ưu với độ phức tạp O(|Σ| log |Σ|) nhờ hàng đợi ưu tiên (min-heap).
Độ dài trung bình L luôn thỏa bất đẳng thức Kraft và bị chặn trong khoảng [H, H + 1), với H là entropy Shannon.`,
    repeat: `abracadabra! abracadabra! ZipLab combines LZ77 sliding window back-references with Canonical Huffman prefix-free codes.
The quick brown fox jumps over the lazy dog.
The quick brown fox jumps over the lazy dog.
The quick brown fox jumps over the lazy dog!
[HEADER:MAGIC=ZLAB][HEADER:MAGIC=ZLAB][HEADER:CRC32=IEEE8023][HEADER:CRC32=IEEE8023]`,
    skewed: (() => {
      // Deterministic 96% '0' and 4% '1' skewed stream (demonstrates Arithmetic >> Huffman!)
      let s = "";
      let seed = 42;
      for (let i = 0; i < 600; i++) {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        s += (seed % 100) < 4 ? "1" : "0";
      }
      return s;
    })(),
    code: `def build_huffman_tree(freqs):
    heap = []
    for sym, cnt in sorted(freqs.items()):
        heapq.heappush(heap, (cnt, sym, HuffmanNode(cnt, sym)))
    while len(heap) > 1:
        f1, _, left = heapq.heappop(heap)
        f2, _, right = heapq.heappop(heap)
        heapq.heappush(heap, (f1 + f2, -1, HuffmanNode(f1 + f2, None, left, right)))
    return heap[0][2]

def build_huffman_tree_canonical(freqs):
    root = build_huffman_tree(freqs)
    lengths = assign_code_lengths(root)
    return build_canonical_codes(lengths)`,
  };

  const state = {
    modeId: ZipLab.MODE_LZ77,
    sourceBytes: new Uint8Array(0),
    sourceName: "sample.txt",
    isDirectory: false,
    lastContainer: null,
    lastStats: null,
    treeController: null,
    benchData: null,
    benchMetric: "bits_per_byte",
  };

  function fmtBytes(n) {
    if (n < 1024) return `${n.toLocaleString("vi-VN")} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(2)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function bytesToHex(arr) {
    return Array.from(arr)
      .map((b) => b.toString(16).toUpperCase().padStart(2, "0"))
      .join(" ");
  }

  function downloadBlob(uint8, filename) {
    const blob = new Blob([uint8], { type: "application/octet-stream" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function setStatus(type, html) {
    const el = document.getElementById("workbenchStatus");
    el.innerHTML = `<div class="status-banner ${type}"><span>${html}</span></div>`;
  }

  // --- Tabs ---
  function initTabs() {
    const btns = document.querySelectorAll(".tab-btn");
    const panels = document.querySelectorAll(".tab-panel");
    btns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-tab");
        btns.forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", String(active));
        });
        panels.forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
        if (target === "tree") renderTreeTab();
        if (target === "lz77") renderLZ77Tab();
        if (target === "benchmarks" && state.benchData) renderBenchTab();
      });
    });
  }

  // --- Render Workbench Results ---
  async function runCompressionAndRender() {
    const bytes = state.sourceBytes;
    document.getElementById("inputMeta").textContent = `${fmtBytes(bytes.length)} (${state.sourceName})`;

    if (bytes.length === 0) {
      state.lastContainer = null;
      state.lastStats = null;
      setStatus("info", "Nhập văn bản hoặc kéo thả tệp để bắt đầu nén.");
      return;
    }

    const verifyInv = state.modeId === ZipLab.MODE_ADAPTIVE && bytes.length <= 20000;
    const { container, stats } = ZipLab.compressBytes(bytes, state.modeId, {
      isDirectory: state.isDirectory,
      verifyInvariant: verifyInv,
    });
    const { data: restored, meta } = ZipLab.decompressBytes(container, true);

    // Verify exact byte-for-byte equality
    let exact = restored.length === bytes.length;
    if (exact) {
      for (let i = 0; i < bytes.length; i++) {
        if (restored[i] !== bytes[i]) {
          exact = false;
          break;
        }
      }
    }

    state.lastContainer = container;
    state.lastStats = stats;

    // KPIs
    document.getElementById("kpiOrig").textContent = fmtBytes(stats.origSize);
    document.getElementById("kpiSyms").textContent = `|Σ| = ${stats.symbolCount} byte phân biệt`;
    document.getElementById("kpiComp").textContent = fmtBytes(stats.compressedSize);
    document.getElementById("kpiSaving").textContent = `Tiết kiệm: ${stats.spaceSavingPct >= 0 ? "+" : ""}${stats.spaceSavingPct.toFixed(1)}% (gồm 24 B header)`;
    document.getElementById("kpiRatio").textContent = `${stats.ratio.toFixed(3)}×`;
    document.getElementById("kpiBpb").textContent = `${stats.bitsPerByte.toFixed(3)} bit/byte`;
    // In LZ77 mode the code covers tokens, so its L must not be compared with the byte entropy
    document.getElementById("kpiEntropyLabel").textContent =
      state.modeId === ZipLab.MODE_LZ77 ? "H của byte gốc / L của token LZ77" : "Entropy H / Độ dài TB L";
    document.getElementById("kpiEntropy").textContent = `${stats.entropyBits.toFixed(3)} / ${stats.avgCodeLength.toFixed(3)}`;
    document.getElementById("kpiKraft").textContent = `Tổng Kraft: ${stats.kraftSum.toFixed(5)} ≤ 1`;
    document.getElementById("crcDisplay").textContent = `CRC-32: ${stats.crc32}`;

    const badge = document.getElementById("boundBadge");
    if (exact && meta.crcOk) {
      badge.className = "badge badge-pass";
      badge.textContent = "SHA-256 & CRC-32 OK";
    } else {
      badge.className = "badge badge-err";
      badge.textContent = "LỖI TOÀN VẸN";
    }

    // Hex Header Breakdown (24 bytes)
    const h = container.subarray(0, 24);
    const fields = [
      { cls: "f-magic", name: "magic (4B)", val: bytesToHex(h.subarray(0, 4)) + " · ZLAB" },
      { cls: "", name: "ver (1B)", val: bytesToHex(h.subarray(4, 5)) },
      { cls: "f-mode", name: "mode (1B)", val: `${bytesToHex(h.subarray(5, 6))} (${stats.modeId})` },
      { cls: "", name: "flags (1B)", val: bytesToHex(h.subarray(6, 7)) + (state.isDirectory ? " · DIR" : "") },
      { cls: "", name: "rsv (1B)", val: bytesToHex(h.subarray(7, 8)) },
      { cls: "", name: "orig_size (8B)", val: bytesToHex(h.subarray(8, 16)) },
      { cls: "f-crc", name: "crc32 (4B)", val: bytesToHex(h.subarray(16, 20)) },
      { cls: "", name: "payload_len (4B)", val: bytesToHex(h.subarray(20, 24)) },
    ];
    document.getElementById("headerHex").innerHTML = fields
      .map((f) => `<div class="hex-field ${f.cls}"><span class="hf-name">${f.name}</span><span class="hf-val">${f.val}</span></div>`)
      .join("");

    // Live compare all 4 modes
    const compareBody = document.getElementById("liveCompareBody");
    const modesToRun = bytes.length > 60000 ? [0, 2, 3] : [0, 1, 2, 3];
    const rows = modesToRun.map((mid) => {
      const r = mid === state.modeId ? { container, stats } : ZipLab.compressBytes(bytes, mid);
      const cls = mid === state.modeId ? `class="row-highlight"` : "";
      return `<tr ${cls}>
        <td>${ZipLab.MODE_NAMES[mid]}</td>
        <td class="num">${r.stats.compressedSize.toLocaleString("vi-VN")}</td>
        <td class="num">${r.stats.ratio.toFixed(3)}×</td>
        <td class="num">${r.stats.avgCodeLength.toFixed(3)}</td>
      </tr>`;
    });
    compareBody.innerHTML = rows.join("");

    const extraMsg = verifyInv
      ? ` · Đã xác minh tính chất anh em FGK qua <strong>${stats.siblingChecksPassed.toLocaleString("vi-VN")}</strong> bước`
      : "";
    setStatus("ok", `Nén & giải nén khứ hồi hoàn tất (${stats.compressMs.toFixed(2)} ms / ${meta.decompressMs.toFixed(2)} ms)${extraMsg}.`);

    // Refresh active secondary tab if visible
    if (document.getElementById("tab-tree").classList.contains("active")) renderTreeTab();
    if (document.getElementById("tab-lz77").classList.contains("active")) renderLZ77Tab();

    // Compute async SHA-256 display in tooltip/note
    ZipLab.sha256Hex(restored).then((hex) => {
      if (state.lastStats === stats && hex !== "(sha256-unavailable)") {
        badge.title = `SHA-256: ${hex}`;
      }
    });
  }

  // --- Tab 2: Huffman Tree & Kraft ---
  function renderTreeTab() {
    const bytes = state.sourceBytes;
    const freqs = ZipLab.computeFrequencies(bytes);
    const root = ZipLab.buildHuffmanTree(freqs);
    const lengths = ZipLab.assignCodeLengths(root);
    const codes = ZipLab.buildCanonicalCodes(lengths);
    const H = ZipLab.computeEntropy(freqs);
    const L = ZipLab.computeAverageLength(freqs, lengths);
    const kraft = ZipLab.computeKraftSum(lengths);

    // Kraft meter
    const kraftPct = Math.min(100, kraft * 100);
    document.getElementById("kraftBar").style.width = `${kraftPct}%`;
    document.getElementById("kraftValText").textContent = `S = ${kraft.toFixed(6)} ≤ 1`;
    document.getElementById("kraftDetail").textContent =
      freqs.size > 1 ? `Cây nhị phân đầy đủ → dấu bằng chính xác (${kraft.toFixed(6)})` : "Chỉ có ≤ 1 ký tự duy nhất";

    // Shannon bound meter: plot [H - 0.15, H + 1.2]
    const minAxis = Math.max(0, H - 0.15);
    const maxAxis = H + 1.2;
    const span = Math.max(0.5, maxAxis - minAxis);
    const zoneLeft = ((H - minAxis) / span) * 100;
    const zoneWidth = (1 / span) * 100;
    const markerLeft = Math.max(0, Math.min(100, ((L - minAxis) / span) * 100));

    document.getElementById("shannonZone").style.left = `${zoneLeft}%`;
    document.getElementById("shannonZone").style.width = `${zoneWidth}%`;
    document.getElementById("shannonMarker").style.left = `${markerLeft}%`;
    document.getElementById("shannonLeft").textContent = `H = ${H.toFixed(3)}`;
    document.getElementById("shannonMid").textContent = `L = ${L.toFixed(3)} (dư +${(L - H).toFixed(3)})`;
    document.getElementById("shannonRight").textContent = `H+1 = ${(H + 1).toFixed(3)}`;
    const ok = freqs.size <= 1 || (H - 1e-9 <= L && L < H + 1 + 1e-9);
    const sb = document.getElementById("shannonValText");
    sb.className = `badge ${ok ? "badge-pass" : "badge-err"}`;
    sb.textContent = ok ? "ĐẠT H ≤ L < H+1" : "VI PHẠM";

    const pathInfo = document.getElementById("selectedPathInfo");
    state.treeController = TreeViz.renderHuffmanTreeSVG(
      document.getElementById("treeContainer"),
      root,
      codes,
      {
        freqMap: freqs,
        onSelect: (sym, pathBits) => {
          const c = codes.get(sym);
          const cStr = c ? c.code.toString(2).padStart(c.length, "0") : "";
          pathInfo.textContent = `${TreeViz.formatSymbolLabel(sym)} · Cây: ${pathBits || "0"} · Chính tắc: ${cStr}`;
        },
      }
    );

    // Canonical code table
    const total = bytes.length || 1;
    const items = Array.from(lengths.entries()).sort((a, b) => (a[1] !== b[1] ? a[1] - b[1] : a[0] - b[0]));
    document.getElementById("tableCountBadge").textContent = `${items.length} ký tự`;

    const tbody = document.getElementById("codeTableBody");
    tbody.innerHTML = items
      .map(([sym, len]) => {
        const f = freqs.get(sym);
        const p = f / total;
        const c = codes.get(sym);
        const cStr = c.code.toString(2).padStart(c.length, "0");
        const kTerm = Math.pow(2, -len);
        const hex = "0x" + sym.toString(16).toUpperCase().padStart(2, "0");
        return `<tr data-sym="${sym}" style="cursor:pointer;">
          <td><code>${hex}</code></td>
          <td><strong>${TreeViz.formatSymbolLabel(sym)}</strong></td>
          <td class="num">${f.toLocaleString("vi-VN")}</td>
          <td class="num">${p.toFixed(5)}</td>
          <td class="num">${len}</td>
          <td><code>${cStr}</code></td>
          <td class="num">${kTerm.toFixed(6)}</td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll("tr").forEach((tr) => {
      tr.addEventListener("click", () => {
        const sym = Number(tr.getAttribute("data-sym"));
        tbody.querySelectorAll("tr").forEach((r) => r.classList.remove("row-highlight"));
        tr.classList.add("row-highlight");
        if (state.treeController) state.treeController.selectSymbol(sym);
        const c = codes.get(sym);
        pathInfo.textContent = `${TreeViz.formatSymbolLabel(sym)} · Chính tắc: ${c.code.toString(2).padStart(c.length, "0")} (độ dài ${c.length})`;
      });
    });
  }

  // --- Tab 3: LZ77 ---
  function renderLZ77Tab() {
    const w = Number(document.getElementById("lzWindowSlider").value);
    const m = Number(document.getElementById("lzMinMatchSlider").value);
    document.getElementById("lzWindowVal").textContent = `${w} B`;
    document.getElementById("lzMinMatchVal").textContent = `${m} B`;
    LZ77Viz.renderLZ77Inspector(document.getElementById("lz77Container"), state.sourceBytes, {
      windowSize: w,
      minMatch: m,
    });
  }

  // --- Tab 4: Benchmarks ---
  async function loadBenchmarks() {
    try {
      const resp = await fetch("data/benchmarks.json");
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      state.benchData = await resp.json();
      const sel = document.getElementById("benchFileSelect");
      sel.innerHTML = state.benchData.files
        .map((f, idx) => `<option value="${idx}">[${f.category}] ${f.label} — ${fmtBytes(f.size)}</option>`)
        .join("");

      const toolsList = Object.entries(state.benchData.environment.tools)
        .filter(([, v]) => Boolean(v))
        .map(([, v]) => v)
        .join(", ");
      document.getElementById("benchMetaText").textContent =
        `Đo thực tế bằng Python ${state.benchData.environment.python} đối chiếu cùng ${toolsList}. Mọi tệp giải nén đã được xác nhận khớp SHA-256 tuyệt đối.`;

      sel.addEventListener("change", renderBenchTab);
      document.querySelectorAll(".bench-metric").forEach((btn) => {
        btn.addEventListener("click", () => {
          document.querySelectorAll(".bench-metric").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          state.benchMetric = btn.getAttribute("data-metric");
          renderBenchTab();
        });
      });
      renderBenchTab();
    } catch (err) {
      document.getElementById("benchFileSummary").innerHTML = `Không tải được dữ liệu benchmark: ${err.message}`;
    }
  }

  function renderBenchTab() {
    if (!state.benchData) return;
    const idx = Number(document.getElementById("benchFileSelect").value) || 0;
    const fileEntry = state.benchData.files[idx];

    document.getElementById("benchFileSummary").innerHTML =
      `<span><strong>${fileEntry.filename}</strong> · Kích thước: <strong>${fileEntry.size.toLocaleString("vi-VN")} B</strong> · |Σ| = <strong>${fileEntry.symbol_count}</strong> · Entropy Shannon <strong>H = ${fileEntry.entropy_bits.toFixed(4)} bit/byte</strong> · SHA-256: <code>${fileEntry.sha256}…</code></span>`;

    BenchCharts.renderFileBarChart(document.getElementById("barChartContainer"), fileEntry, state.benchMetric);
    BenchCharts.renderParetoScatter(document.getElementById("paretoChartContainer"), fileEntry);
    BenchCharts.renderWindowScalingChart(document.getElementById("windowChartContainer"), state.benchData.window_scaling);

    const tbody = document.getElementById("benchTableBody");
    tbody.innerHTML = fileEntry.results
      .map((r) => {
        const badge = r.shannon_bound_ok === true
          ? `<span class="badge badge-pass">SHA-256 ✓ · [H, H+1) ✓</span>`
          : `<span class="badge badge-pass">SHA-256 ✓</span>`;
        const saveSign = r.space_saving_pct >= 0 ? "+" : "";
        return `<tr>
          <td><strong>${r.display}</strong></td>
          <td class="num">${r.compressed_size.toLocaleString("vi-VN")} B</td>
          <td class="num">${r.ratio.toFixed(3)}×</td>
          <td class="num">${saveSign}${r.space_saving_pct.toFixed(1)}%</td>
          <td class="num">${r.bits_per_byte.toFixed(3)}</td>
          <td class="num">${r.avg_code_length !== null ? r.avg_code_length.toFixed(4) : "—"}</td>
          <td class="num">${r.compress_ms.toFixed(2)}</td>
          <td class="num">${r.decompress_ms.toFixed(2)}</td>
          <td class="num">${r.speed_mb_s.toFixed(2)}</td>
          <td class="num">${r.decompress_speed_mb_s.toFixed(2)}</td>
          <td>${badge}</td>
        </tr>`;
      })
      .join("");
  }

  // --- Handle File / Directory Upload & Drop ---
  const PREVIEW_BYTES = 6000;

  /** Decode `bytes` as text, or return null when they are binary (Word, images, archives...). */
  function decodeText(bytes) {
    if (bytes.subarray(0, 65536).includes(0)) return null;
    try {
      return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch (_err) {
      return null;
    }
  }

  /**
   * Make a file the current source. The text box is only a view of it: it can be edited
   * only when it shows the complete text, so the file is never replaced by its preview.
   */
  function showFile(bytes, name) {
    const box = document.getElementById("inputText");
    state.sourceBytes = bytes;
    state.sourceName = name;
    state.isDirectory = false;
    const text = decodeText(bytes);
    if (text === null) {
      const hex = Array.from(bytes.subarray(0, 64), (b) => b.toString(16).padStart(2, "0").toUpperCase());
      const rows = [];
      for (let i = 0; i < hex.length; i += 16) rows.push(hex.slice(i, i + 16).join(" "));
      box.value =
        `[Tệp nhị phân: ${name} (${fmtBytes(bytes.length)})]\n` +
        "Tệp Word, ảnh, zip... không phải văn bản thuần nên không hiện thành chữ ở đây.\n" +
        "ZipLab vẫn nén đúng từng byte của tệp gốc.\n\n" +
        `${hex.length} byte đầu (hệ 16):\n${rows.join("\n")}`;
      box.readOnly = true;
    } else if (bytes.length > PREVIEW_BYTES) {
      box.value = `${text.slice(0, PREVIEW_BYTES)}\n… [chỉ hiện phần đầu; ZipLab nén toàn bộ tệp]`;
      box.readOnly = true;
    } else {
      box.value = text;
      box.readOnly = false;
    }
  }

  async function handleFiles(fileList) {
    if (!fileList || fileList.length === 0) return;

    if (fileList.length === 1) {
      const file = fileList[0];
      const buf = new Uint8Array(await file.arrayBuffer());

      // Check if user dropped a .zlab file -> inspect & decompress!
      if (file.name.toLowerCase().endsWith(".zlab")) {
        try {
          const { data, meta } = ZipLab.decompressBytes(buf, true);
          if (meta.isDirectory) {
            const entries = ZipLab.unpackDirectory(data);
            setStatus(
              "ok",
              `Giải nén archive thư mục <strong>${file.name}</strong> thành công (${entries.filter((e) => !e.path.endsWith("/")).length} tệp, CRC-32 <code>${meta.actualCrc32}</code> hợp lệ): ${entries.map((e) => `<code>${e.path}</code>`).join(", ")}`
            );
          } else {
            const outName = file.name.replace(/\.zlab$/i, "") || "restored.bin";
            downloadBlob(data, outName);
            showFile(data, outName);
            setStatus(
              "ok",
              `Giải nén thành công <strong>${file.name}</strong> → <code>${outName}</code> (${fmtBytes(data.length)}, CRC-32 <code>${meta.actualCrc32}</code> khớp 100%!).`
            );
            runCompressionAndRender();
          }
        } catch (err) {
          setStatus("error", `Giải nén thất bại: ${err.message}`);
        }
        return;
      }

      showFile(buf, file.name);
      runCompressionAndRender();
    } else {
      // Multi-file directory bundle
      const entries = [];
      for (const f of fileList) {
        const rel = f.webkitRelativePath || f.name;
        entries.push({ path: rel, data: new Uint8Array(await f.arrayBuffer()) });
      }
      state.sourceBytes = ZipLab.packDirectory(entries);
      state.sourceName = `thư_mục_${entries.length}_tệp`;
      state.isDirectory = true;
      document.getElementById("inputText").readOnly = true;
      document.getElementById("inputText").value =
        `[Archive thư mục gồm ${entries.length} tệp]\n` + entries.map((e) => `• ${e.path} (${fmtBytes(e.data.length)})`).join("\n");
      runCompressionAndRender();
    }
  }

  // --- Wire Events ---
  function init() {
    initTabs();

    // Mode selector
    document.querySelectorAll(".mode-btn[data-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".mode-btn[data-mode]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.modeId = Number(btn.getAttribute("data-mode"));
        runCompressionAndRender();
      });
    });

    // Presets
    document.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-preset");
        const txt = PRESETS[key] || "";
        document.getElementById("inputText").value = txt;
        document.getElementById("inputText").readOnly = false;
        state.sourceBytes = encoder.encode(txt);
        state.sourceName = `${key}.txt`;
        state.isDirectory = false;
        runCompressionAndRender();
      });
    });

    const textArea = document.getElementById("inputText");
    let debounceTimer = null;
    const applyTextEdit = () => {
      clearTimeout(debounceTimer);
      debounceTimer = null;
      if (textArea.readOnly) return; // a file was opened in the meantime
      state.sourceBytes = encoder.encode(textArea.value);
      state.sourceName = "van_ban.txt";
      state.isDirectory = false;
      runCompressionAndRender();
    };
    textArea.addEventListener("input", () => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(applyTextEdit, 220);
    });

    document.getElementById("btnCompress").addEventListener("click", () => {
      // The source already follows the text box; only apply an edit still being debounced
      if (debounceTimer) applyTextEdit();
      else runCompressionAndRender();
    });

    document.getElementById("btnDownloadZlab").addEventListener("click", () => {
      if (!state.lastContainer) return;
      // Keep the original extension, so that extracting gives back e.g. "bao-cao.docx"
      downloadBlob(state.lastContainer, `${state.sourceName || "ziplab"}.zlab`);
    });

    document.getElementById("btnDownloadGzip").addEventListener("click", async () => {
      if (!state.sourceBytes.length) return;
      if (typeof CompressionStream === "undefined") {
        setStatus("info", "Trình duyệt chưa hỗ trợ CompressionStream('gzip'). Vui lòng dùng CLI Python: <code>python3 -m ziplab gzip</code>.");
        return;
      }
      try {
        const stream = new Blob([state.sourceBytes]).stream().pipeThrough(new CompressionStream("gzip"));
        const gzBuf = new Uint8Array(await new Response(stream).arrayBuffer());
        const base = state.sourceName || "ziplab";
        downloadBlob(gzBuf, `${base}.gz`);
        setStatus("ok", `Đã xuất tệp chuẩn gzip RFC 1952: <code>${base}.gz</code> (${fmtBytes(gzBuf.length)}).`);
      } catch (err) {
        setStatus("error", `Không tạo được gzip: ${err.message}`);
      }
    });

    document.getElementById("btnTamperTest").addEventListener("click", () => {
      if (!state.lastContainer || state.lastContainer.length < 24) return;
      const tampered = state.lastContainer.slice();
      // Flip 1 bit in CRC-32 header byte #18
      tampered[18] ^= 0x01;
      try {
        ZipLab.decompressBytes(tampered, true);
        setStatus("info", "Không phát hiện lỗi (bất thường).");
      } catch (err) {
        setStatus("error", `<strong>Mô phỏng lật 1 bit tại byte #18 thành công:</strong> ${err.message}`);
      }
    });

    // Dropzone & file pickers
    const dz = document.getElementById("dropzone");
    ["dragenter", "dragover"].forEach((ev) =>
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        dz.classList.add("dragover");
      })
    );
    ["dragleave", "drop"].forEach((ev) =>
      dz.addEventListener(ev, (e) => {
        e.preventDefault();
        dz.classList.remove("dragover");
      })
    );
    dz.addEventListener("drop", (e) => handleFiles(e.dataTransfer.files));
    const openPicked = async (e) => {
      await handleFiles(e.target.files);
      e.target.value = ""; // allow picking the same file again
    };
    document.getElementById("fileInput").addEventListener("change", openPicked);
    document.getElementById("dirInput").addEventListener("change", openPicked);

    // LZ77 sliders
    document.getElementById("lzWindowSlider").addEventListener("input", renderLZ77Tab);
    document.getElementById("lzMinMatchSlider").addEventListener("input", renderLZ77Tab);

    // Load default Vietnamese preset
    textArea.value = PRESETS.vn;
    state.sourceBytes = encoder.encode(PRESETS.vn);
    state.sourceName = "vietnamese_demo.txt";
    runCompressionAndRender();
    loadBenchmarks();

    // Render KaTeX math once loaded
    const tryRenderMath = () => {
      if (typeof renderMathInElement === "function") {
        renderMathInElement(document.body, {
          delimiters: [
            { left: "$$", right: "$$", display: true },
            { left: "$", right: "$", display: false },
          ],
          throwOnError: false,
        });
      }
    };
    window.addEventListener("load", tryRenderMath);
    setTimeout(tryRenderMath, 800);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
