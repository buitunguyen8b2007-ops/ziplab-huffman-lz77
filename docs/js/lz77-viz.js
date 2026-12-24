/**
 * Interactive LZ77 Sliding Window & Back-Reference Visualizer (T4)
 */
(function (global) {
  "use strict";

  const decoder = new TextDecoder("utf-8", { fatal: false });

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatSlice(bytes, start, end) {
    const sub = bytes.subarray(Math.max(0, start), Math.min(bytes.length, end));
    const text = decoder.decode(sub);
    return text.replace(/ /g, "␣").replace(/\n/g, "↵").replace(/\r/g, "").replace(/\t/g, "→");
  }

  function renderLZ77Inspector(container, bytes, options = {}) {
    const windowSize = options.windowSize || 256;
    const minMatch = options.minMatch || 3;
    const maxPreviewBytes = 1200;
    const viewBytes = bytes.length > maxPreviewBytes ? bytes.subarray(0, maxPreviewBytes) : bytes;

    if (viewBytes.length === 0) {
      container.innerHTML = `<div class="empty-state">Nhập văn bản ở tab Nén &amp; Giải nén để mô phỏng cửa sổ trượt LZ77.</div>`;
      return;
    }

    const tokens = global.ZipLab.lz77Compress(viewBytes, { windowSize, minMatch, maxMatch: 258, maxChain: 64 });
    let matchCount = 0;
    let literalCount = 0;
    let matchedBytes = 0;
    for (const t of tokens) {
      if (t.type === "match") {
        matchCount++;
        matchedBytes += t.length;
      } else {
        literalCount++;
      }
    }
    const savingPct = viewBytes.length ? ((matchedBytes - matchCount * 2) / viewBytes.length) * 100 : 0;

    // Build byte-level token spans
    const tokenHtml = tokens
      .map((t, idx) => {
        if (t.type === "match") {
          const text = formatSlice(viewBytes, t.pos, t.pos + t.length);
          return `<span class="lz-tok lz-match" data-idx="${idx}" title="Khớp: pos=${t.pos}, lùi d=${t.distance}, dài l=${t.length}">${escapeHtml(text)}<sub class="lz-tag">(${t.distance},${t.length})</sub></span>`;
        }
        const ch = t.byte === 32 ? "␣" : t.byte === 10 ? "↵" : t.byte === 9 ? "→" : (t.byte >= 33 && t.byte <= 126 ? String.fromCharCode(t.byte) : `·`);
        return `<span class="lz-tok lz-lit" data-idx="${idx}" data-pos="${t.pos}">${escapeHtml(ch)}</span>`;
      })
      .join("");

    const truncatedNotice = bytes.length > maxPreviewBytes
      ? `<div class="viz-note">Đang mô phỏng chi tiết <strong>${maxPreviewBytes.toLocaleString("vi-VN")}</strong> byte đầu tiên của tổng <strong>${bytes.length.toLocaleString("vi-VN")}</strong> byte để giữ tốc độ tương tác mượt mà.</div>`
      : "";

    container.innerHTML = `
      <div class="lz-summary-strip">
        <div class="lz-stat"><span>Tổng token</span><strong>${tokens.length.toLocaleString("vi-VN")}</strong></div>
        <div class="lz-stat"><span>Literal</span><strong>${literalCount.toLocaleString("vi-VN")}</strong></div>
        <div class="lz-stat"><span>Khớp (d, l)</span><strong class="accent-amber">${matchCount.toLocaleString("vi-VN")}</strong></div>
        <div class="lz-stat"><span>Byte thay bằng tham chiếu</span><strong class="accent-teal">${matchedBytes}/${viewBytes.length} (${((matchedBytes / viewBytes.length) * 100).toFixed(1)}%)</strong></div>
        <div class="lz-stat"><span>Ước tính giảm thô</span><strong>${savingPct.toFixed(1)}%</strong></div>
      </div>
      ${truncatedNotice}
      <div class="lz-detail-bar" id="lzDetailBar">
        Di chuột hoặc nhấp vào một thẻ màu hổ phách <code>(d, l)</code> để xem chính xác cửa sổ trượt <code>[pos − W, pos)</code> và chuỗi nguồn được tham chiếu.
      </div>
      <div class="lz-stream" id="lzStream">${tokenHtml}</div>
    `;

    const detailBar = container.querySelector("#lzDetailBar");
    const streamEl = container.querySelector("#lzStream");

    function showTokenDetail(idx) {
      const t = tokens[idx];
      streamEl.querySelectorAll(".lz-active, .lz-ref").forEach((el) => el.classList.remove("lz-active", "lz-ref"));
      const el = streamEl.querySelector(`[data-idx="${idx}"]`);
      if (el) el.classList.add("lz-active");

      if (t.type === "match") {
        const refStart = t.pos - t.distance;
        const refEnd = refStart + t.length;
        const winStart = Math.max(0, t.pos - windowSize);
        const beforeRef = formatSlice(viewBytes, winStart, refStart);
        const refText = formatSlice(viewBytes, refStart, refEnd);
        const afterRef = formatSlice(viewBytes, refEnd, t.pos);
        const matchText = formatSlice(viewBytes, t.pos, t.pos + t.length);

        const afterPreview = afterRef.length > 52 ? `${afterRef.slice(0, 24)} … ${afterRef.slice(-24)}` : afterRef;
        const beforePreview = beforeRef.length > 44 ? `… ${beforeRef.slice(-42)}` : beforeRef;

        detailBar.innerHTML = `
          <div class="lz-detail-meta">
            <span><strong>Token #${idx}</strong> — Tham chiếu ngược</span>
            <code>pos = ${t.pos}</code>
            <code>distance d = ${t.distance}</code>
            <code>length l = ${t.length}</code>
            <code>Cửa sổ [${winStart}, ${t.pos})</code>
          </div>
          <div class="lz-window-preview">
            <span class="win-ctx">${escapeHtml(beforePreview)}</span><mark class="win-ref">${escapeHtml(refText)}</mark><span class="win-ctx">${escapeHtml(afterPreview)}</span><span class="win-cursor">│</span><mark class="win-cur">${escapeHtml(matchText)}</mark>
          </div>
        `;
      } else {
        const hex = "0x" + t.byte.toString(16).toUpperCase().padStart(2, "0");
        detailBar.innerHTML = `
          <div class="lz-detail-meta">
            <span><strong>Token #${idx}</strong> — Ký tự đơn (Literal)</span>
            <code>pos = ${t.pos}</code>
            <code>byte = ${hex}</code>
            <span>Không tìm thấy chuỗi khớp độ dài ≥ ${minMatch} trong cửa sổ W = ${windowSize}</span>
          </div>
        `;
      }
    }

    streamEl.querySelectorAll(".lz-match").forEach((el) => {
      const idx = Number(el.getAttribute("data-idx"));
      el.addEventListener("mouseenter", () => showTokenDetail(idx));
      el.addEventListener("click", () => showTokenDetail(idx));
    });
  }

  global.LZ77Viz = { renderLZ77Inspector };
})(window);
