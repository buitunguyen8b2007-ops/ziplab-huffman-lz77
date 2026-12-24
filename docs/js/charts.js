/**
 * Clean Interactive Pure-SVG Charts for Real ZipLab Benchmark Data (F4, N1, N2, T4)
 */
(function (global) {
  "use strict";

  const ALGO_COLORS = {
    static: "#0B315E",
    adaptive: "#3B6FA0",
    lz77: "#0E7C6B",
    arithmetic: "#B45309",
    gzip: "#64748B",
    zstd: "#0284C7",
    xz: "#334155",
  };

  function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function renderFileBarChart(container, fileEntry, metric = "bits_per_byte") {
    const results = fileEntry.results;
    const W = 720;
    const H = 290;
    const pad = { top: 26, right: 24, bottom: 44, left: 165 };
    const innerW = W - pad.left - pad.right;
    const innerH = H - pad.top - pad.bottom;

    const getValue = (r) => (metric === "ratio" ? r.ratio : metric === "compress_ms" ? r.compress_ms : r.bits_per_byte);
    const maxVal = Math.max(
      metric === "bits_per_byte" ? Math.max(fileEntry.entropy_bits, 8) : 0.1,
      ...results.map(getValue)
    ) * 1.12;

    const rowH = innerH / results.length;
    const barH = Math.min(24, rowH * 0.64);

    const ticks = 5;
    const gridSvg = Array.from({ length: ticks + 1 }, (_, i) => {
      const val = (maxVal * i) / ticks;
      const x = pad.left + (val / maxVal) * innerW;
      return `
        <line x1="${x}" y1="${pad.top}" x2="${x}" y2="${pad.top + innerH}" class="chart-grid" />
        <text x="${x}" y="${pad.top + innerH + 18}" text-anchor="middle" class="chart-axis">${val < 10 ? val.toFixed(1) : Math.round(val)}</text>`;
    }).join("");

    let entropyLine = "";
    if (metric === "bits_per_byte") {
      const ex = pad.left + (fileEntry.entropy_bits / maxVal) * innerW;
      entropyLine = `
        <line x1="${ex}" y1="${pad.top - 6}" x2="${ex}" y2="${pad.top + innerH}" class="chart-entropy-line" />
        <text x="${ex}" y="${pad.top - 10}" text-anchor="middle" class="chart-entropy-label">H = ${fileEntry.entropy_bits.toFixed(2)} b/B</text>`;
    }

    const barsSvg = results
      .map((r, i) => {
        const val = getValue(r);
        const bw = Math.max(2, (val / maxVal) * innerW);
        const y = pad.top + i * rowH + (rowH - barH) / 2;
        const color = ALGO_COLORS[r.algo] || "#475569";
        const label =
          metric === "ratio"
            ? `${r.ratio.toFixed(2)}x`
            : metric === "compress_ms"
            ? `${r.compress_ms.toFixed(2)} ms`
            : `${r.bits_per_byte.toFixed(2)} b/B`;
        return `
          <g class="chart-bar-group">
            <text x="${pad.left - 10}" y="${y + barH / 2 + 4}" text-anchor="end" class="chart-label">${esc(r.display)}</text>
            <rect x="${pad.left}" y="${y}" width="${bw}" height="${barH}" rx="4" fill="${color}" />
            <text x="${pad.left + bw + 6}" y="${y + barH / 2 + 4}" class="chart-val">${label}</text>
            <title>${esc(r.display)}: ${r.compressed_size.toLocaleString("vi-VN")} B | Tỷ lệ ${r.ratio.toFixed(3)}x | ${r.compress_ms.toFixed(2)} ms</title>
          </g>`;
      })
      .join("");

    const xTitle =
      metric === "ratio"
        ? "Tỷ lệ nén (gốc / nén — càng cao càng tốt)"
        : metric === "compress_ms"
        ? "Thời gian nén (ms — càng thấp càng nhanh)"
        : "Số bit trung bình trên mỗi byte gốc (gồm header — càng thấp càng tốt)";

    container.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="Biểu đồ so sánh thuật toán">
        ${gridSvg}
        ${barsSvg}
        ${entropyLine}
        <text x="${pad.left + innerW / 2}" y="${H - 6}" text-anchor="middle" class="chart-axis-title">${xTitle}</text>
      </svg>
    `;
  }

  function renderParetoScatter(container, fileEntry) {
    const results = fileEntry.results;
    const W = 720;
    const H = 300;
    const pad = { top: 28, right: 32, bottom: 46, left: 62 };
    const innerW = W - pad.left - pad.right;
    const innerH = H - pad.top - pad.bottom;

    const times = results.map((r) => Math.max(0.1, r.compress_ms));
    const minLogT = Math.floor(Math.log10(Math.min(...times)) * 2) / 2 - 0.1;
    const maxLogT = Math.ceil(Math.log10(Math.max(...times)) * 2) / 2 + 0.1;
    const ratios = results.map((r) => r.ratio);
    const maxRatio = Math.max(...ratios, 1.5) * 1.16;

    const mapX = (t) => pad.left + ((Math.log10(Math.max(0.1, t)) - minLogT) / Math.max(0.1, maxLogT - minLogT)) * innerW;
    const mapY = (r) => pad.top + innerH - (r / maxRatio) * innerH;

    // X ticks
    // Use 1-2-5 ticks on short ranges, powers of ten once the range spans > 2 decades
    const mantissas = maxLogT - minLogT > 2 ? [1] : [1, 2, 5];
    const xTicks = [-1, 0, 1, 2, 3, 4, 5]
      .flatMap((e) => mantissas.map((m) => m * 10 ** e))
      .filter((v) => Math.log10(v) >= minLogT && Math.log10(v) <= maxLogT);
    const gridX = xTicks
      .map((v) => {
        const x = mapX(v);
        return `<line x1="${x}" y1="${pad.top}" x2="${x}" y2="${pad.top + innerH}" class="chart-grid" />
                <text x="${x}" y="${pad.top + innerH + 18}" text-anchor="middle" class="chart-axis">${v >= 1000 ? v / 1000 + "s" : +v.toFixed(1) + "ms"}</text>`;
      })
      .join("");

    const ySteps = 5;
    const gridY = Array.from({ length: ySteps + 1 }, (_, i) => {
      const val = (maxRatio * i) / ySteps;
      const y = mapY(val);
      return `<line x1="${pad.left}" y1="${y}" x2="${pad.left + innerW}" y2="${y}" class="chart-grid" />
              <text x="${pad.left - 8}" y="${y + 4}" text-anchor="end" class="chart-axis">${val < 10 ? val.toFixed(1) : Math.round(val)}x</text>`;
    }).join("");

    const placed = [];
    const pointsData = results
      .map((r) => {
        const x = mapX(r.compress_ms);
        const y = mapY(r.ratio);
        const color = ALGO_COLORS[r.algo] || "#475569";
        const isExt = r.family === "external";
        const anchor = x > W - 155 ? "end" : "start";
        const dx = anchor === "end" ? -11 : 11;
        return { r, x, y, color, isExt, anchor, dx, labelX: x + dx, labelY: y + 4 };
      })
      .sort((a, b) => a.x - b.x);

    // Simple vertical collision stagger so nearby labels never overlap
    for (const p of pointsData) {
      const estW = Math.max(46, p.r.algo.length * 7.2);
      const x1 = p.anchor === "end" ? p.labelX - estW : p.labelX;
      const x2 = x1 + estW;
      for (let attempt = 0; attempt < 6; attempt++) {
        const hit = placed.some(
          (q) => !(x2 < q.x1 - 4 || x1 > q.x2 + 4 || Math.abs(p.labelY - q.y) > 13)
        );
        if (!hit) break;
        const delta = (attempt % 2 === 0 ? -1 : 1) * (15 + Math.floor(attempt / 2) * 14);
        p.labelY = Math.max(pad.top + 12, Math.min(pad.top + innerH - 4, p.y + 4 + delta));
      }
      placed.push({ x1, x2, y: p.labelY });
    }

    const pointsSvg = pointsData
      .map((p) => {
        const r = p.r;
        const leader =
          Math.abs(p.labelY - (p.y + 4)) > 6
            ? `<line x1="${p.x}" y1="${p.y}" x2="${p.x + (p.dx > 0 ? 7 : -7)}" y2="${p.labelY - 3}" stroke="${p.color}" stroke-width="1" opacity="0.55" />`
            : "";
        return `
          <g class="scatter-pt">
            ${leader}
            <circle cx="${p.x}" cy="${p.y}" r="${p.isExt ? 6.5 : 7.5}" fill="${p.isExt ? "#fff" : p.color}" stroke="${p.color}" stroke-width="2.5" />
            <text x="${p.labelX}" y="${p.labelY}" text-anchor="${p.anchor}" class="scatter-label">${esc(r.algo)}</text>
            <title>${esc(r.display)}: Tỷ lệ ${r.ratio.toFixed(3)}x | Thời gian nén ${r.compress_ms.toFixed(2)} ms | Kích thước ${r.compressed_size.toLocaleString("vi-VN")} B</title>
          </g>`;
      })
      .join("");

    container.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="Biểu đồ đánh đổi tỷ lệ nén và thời gian">
        <rect x="${pad.left}" y="${pad.top}" width="${innerW * 0.25}" height="${innerH * 0.28}" fill="rgba(14,124,107,0.06)" rx="6" />
        <text x="${pad.left + 8}" y="${pad.top + 14}" class="chart-zone-label">Vùng tối ưu (Nhanh &amp; Nén tốt)</text>
        ${gridX}
        ${gridY}
        ${pointsSvg}
        <text x="${pad.left + innerW / 2}" y="${H - 8}" text-anchor="middle" class="chart-axis-title">Thời gian nén — thang log (ms, càng trái càng nhanh)</text>
        <text x="16" y="${pad.top + innerH / 2}" text-anchor="middle" transform="rotate(-90 16 ${pad.top + innerH / 2})" class="chart-axis-title">Tỷ lệ nén (×)</text>
      </svg>
    `;
  }

  function renderWindowScalingChart(container, scaling) {
    const pts = scaling.points;
    const W = 720;
    const H = 250;
    const pad = { top: 26, right: 60, bottom: 44, left: 60 };
    const innerW = W - pad.left - pad.right;
    const innerH = H - pad.top - pad.bottom;

    const minR = Math.min(...pts.map((p) => p.ratio)) * 0.94;
    const maxR = Math.max(...pts.map((p) => p.ratio)) * 1.04;
    const maxT = Math.max(...pts.map((p) => p.compress_ms)) * 1.15;

    const xOf = (i) => pad.left + (pts.length > 1 ? (i / (pts.length - 1)) * innerW : innerW / 2);
    const yRatio = (r) => pad.top + innerH - ((r - minR) / Math.max(0.01, maxR - minR)) * innerH;
    const yTime = (t) => pad.top + innerH - (t / Math.max(1, maxT)) * innerH;

    const ratioPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i)},${yRatio(p.ratio)}`).join(" ");
    const timePath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i)},${yTime(p.compress_ms)}`).join(" ");

    const xLabels = pts
      .map((p, i) => `<text x="${xOf(i)}" y="${pad.top + innerH + 18}" text-anchor="middle" class="chart-axis">${p.window_size >= 1024 ? p.window_size / 1024 + "K" : p.window_size}</text>`)
      .join("");

    const dots = pts
      .map(
        (p, i) => `
        <circle cx="${xOf(i)}" cy="${yRatio(p.ratio)}" r="4.5" fill="#0E7C6B"><title>W=${p.window_size}: ${p.ratio.toFixed(3)}x (${p.compressed_size.toLocaleString("vi-VN")} B)</title></circle>
        <circle cx="${xOf(i)}" cy="${yTime(p.compress_ms)}" r="4.5" fill="#B45309"><title>W=${p.window_size}: ${p.compress_ms.toFixed(2)} ms</title></circle>
      `
      )
      .join("");

    container.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" class="chart-svg">
        <line x1="${pad.left}" y1="${pad.top + innerH}" x2="${pad.left + innerW}" y2="${pad.top + innerH}" class="chart-grid" />
        <line x1="${pad.left}" y1="${pad.top}" x2="${pad.left + innerW}" y2="${pad.top}" class="chart-grid" />
        <path d="${ratioPath}" fill="none" stroke="#0E7C6B" stroke-width="2.5" />
        <path d="${timePath}" fill="none" stroke="#B45309" stroke-width="2.5" stroke-dasharray="5 4" />
        ${dots}
        ${xLabels}
        <text x="${pad.left - 8}" y="${pad.top + 8}" text-anchor="end" class="chart-axis" fill="#0E7C6B">${maxR.toFixed(2)}x</text>
        <text x="${pad.left - 8}" y="${pad.top + innerH}" text-anchor="end" class="chart-axis" fill="#0E7C6B">${minR.toFixed(2)}x</text>
        <text x="${pad.left + innerW + 8}" y="${pad.top + 8}" text-anchor="start" class="chart-axis" fill="#B45309">${maxT.toFixed(0)}ms</text>
        <text x="${pad.left + innerW + 8}" y="${pad.top + innerH}" text-anchor="start" class="chart-axis" fill="#B45309">0ms</text>
        <text x="${pad.left + innerW / 2}" y="${H - 8}" text-anchor="middle" class="chart-axis-title">Kích thước cửa sổ trượt W (byte) — ${esc(scaling.filename)} (${scaling.original_size.toLocaleString("vi-VN")} B)</text>
      </svg>
    `;
  }

  global.BenchCharts = { renderFileBarChart, renderParetoScatter, renderWindowScalingChart };
})(window);
