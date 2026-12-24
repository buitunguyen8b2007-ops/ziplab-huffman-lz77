/**
 * Interactive SVG Huffman Tree Visualizer (F3)
 * Supports pan/zoom, click-to-highlight root-to-leaf code path, and crisp Vietnamese/byte labels.
 */
(function (global) {
  "use strict";

  function formatSymbolLabel(byteVal) {
    if (byteVal === 32) return "␣";
    if (byteVal === 10) return "\\n";
    if (byteVal === 13) return "\\r";
    if (byteVal === 9) return "\\t";
    if (byteVal >= 33 && byteVal <= 126) return String.fromCharCode(byteVal);
    return "0x" + byteVal.toString(16).toUpperCase().padStart(2, "0");
  }

  function escapeXml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderHuffmanTreeSVG(container, root, codesMap, options = {}) {
    if (!root) {
      container.innerHTML = `<div class="empty-state">Nhập văn bản hoặc chọn tệp để dựng cây Huffman.</div>`;
      return { selectSymbol: () => {} };
    }

    const onSelect = options.onSelect || (() => {});
    const maxLeaves = options.maxLeaves || 48;

    // Count leaves
    let leafCount = 0;
    let maxDepth = 0;
    function measure(node, depth) {
      if (depth > maxDepth) maxDepth = depth;
      if (node.symbol !== null) {
        leafCount++;
        return 1;
      }
      const l = node.left ? measure(node.left, depth + 1) : 0;
      const r = node.right ? measure(node.right, depth + 1) : 0;
      return l + r;
    }
    measure(root, 0);

    // If too many unique bytes, trim to top-N most frequent symbols in visual tree note
    let noticeHtml = "";
    let drawRoot = root;
    if (leafCount > maxLeaves && options.freqMap) {
      const top = Array.from(options.freqMap.entries())
        .sort((a, b) => b[1] - a[1])
        .slice(0, maxLeaves);
      const topMap = new Map(top);
      drawRoot = global.ZipLab.buildHuffmanTree(topMap);
      noticeHtml = `<div class="viz-note">Đang hiển thị cây rút gọn cho <strong>${maxLeaves}/${leafCount}</strong> byte có tần suất cao nhất để đảm bảo độ rõ nét (bảng mã bên dưới vẫn đầy đủ ${leafCount} ký tự).</div>`;
      leafCount = 0;
      maxDepth = 0;
      measure(drawRoot, 0);
    }

    const leafGapX = 60;
    const levelGapY = 74;
    const padX = 48;
    const padY = 44;

    let nextX = 0;
    const nodes = [];
    const edges = [];

    function layout(node, depth, parentId, edgeBit, pathBits) {
      const id = nodes.length;
      const entry = {
        id,
        node,
        depth,
        parentId,
        edgeBit,
        pathBits,
        x: 0,
        y: padY + depth * levelGapY,
        isLeaf: node.symbol !== null,
      };
      nodes.push(entry);

      if (node.symbol !== null) {
        entry.x = padX + nextX * leafGapX;
        nextX++;
      } else {
        let leftEntry = null;
        let rightEntry = null;
        if (node.left) {
          leftEntry = layout(node.left, depth + 1, id, "0", pathBits + "0");
          edges.push({ from: entry, to: leftEntry, bit: "0" });
        }
        if (node.right) {
          rightEntry = layout(node.right, depth + 1, id, "1", pathBits + "1");
          edges.push({ from: entry, to: rightEntry, bit: "1" });
        }
        if (leftEntry && rightEntry) entry.x = (leftEntry.x + rightEntry.x) / 2;
        else if (leftEntry) entry.x = leftEntry.x;
        else if (rightEntry) entry.x = rightEntry.x;
      }
      return entry;
    }

    layout(drawRoot, 0, -1, "", "");

    const width = Math.max(420, padX * 2 + Math.max(1, leafCount - 1) * leafGapX);
    const height = Math.max(240, padY * 2 + maxDepth * levelGapY + 26);

    const edgesSvg = edges
      .map((e) => {
        const mx = (e.from.x + e.to.x) / 2;
        const my = (e.from.y + e.to.y) / 2 - 4;
        return `
          <g class="tree-edge" data-to="${e.to.id}" data-from="${e.from.id}">
            <line x1="${e.from.x}" y1="${e.from.y}" x2="${e.to.x}" y2="${e.to.y}" />
            <rect x="${mx - 8}" y="${my - 9}" width="16" height="16" rx="4" class="edge-label-bg" />
            <text x="${mx}" y="${my + 3}" text-anchor="middle" class="edge-label">${e.bit}</text>
          </g>`;
      })
      .join("");

    const nodesSvg = nodes
      .map((n) => {
        if (n.isLeaf) {
          const symLabel = formatSymbolLabel(n.node.symbol);
          const canon = codesMap && codesMap.get(n.node.symbol);
          const canonStr = canon ? canon.code.toString(2).padStart(canon.length, "0") : n.pathBits;
          return `
            <g class="tree-node leaf" data-id="${n.id}" data-sym="${n.node.symbol}" transform="translate(${n.x}, ${n.y})">
              <rect x="-24" y="-17" width="48" height="36" rx="8" />
              <text y="-1" text-anchor="middle" class="node-sym">${escapeXml(symLabel)}</text>
              <text y="13" text-anchor="middle" class="node-freq">f=${n.node.freq}</text>
              <title>Byte 0x${n.node.symbol.toString(16).toUpperCase().padStart(2, "0")} (${escapeXml(symLabel)}) | Tần suất: ${n.node.freq} | Đường đi cây: ${n.pathBits || "0"} | Mã chính tắc: ${canonStr}</title>
            </g>`;
        }
        return `
          <g class="tree-node internal" data-id="${n.id}" transform="translate(${n.x}, ${n.y})">
            <circle r="16" />
            <text y="4" text-anchor="middle" class="node-weight">${n.node.freq}</text>
            <title>Nút trong — Tổng tần suất: ${n.node.freq}</title>
          </g>`;
      })
      .join("");

    container.innerHTML = `
      ${noticeHtml}
      <div class="tree-viewport" id="treeViewport">
        <div class="tree-controls">
          <button type="button" class="btn-icon" data-zoom="in" title="Phóng to">+</button>
          <button type="button" class="btn-icon" data-zoom="out" title="Thu nhỏ">−</button>
          <button type="button" class="btn-icon" data-zoom="reset" title="Vừa khung">⟲</button>
        </div>
        <svg id="huffmanSvg" viewBox="0 0 ${width} ${height}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
          <g id="treeLayer">
            ${edgesSvg}
            ${nodesSvg}
          </g>
        </svg>
      </div>
    `;

    const svg = container.querySelector("#huffmanSvg");
    const layer = container.querySelector("#treeLayer");
    let scale = 1;
    let tx = 0;
    let ty = 0;
    let dragging = false;
    let lastX = 0;
    let lastY = 0;

    function applyTransform() {
      layer.setAttribute("transform", `translate(${tx}, ${ty}) scale(${scale})`);
    }

    container.querySelectorAll("[data-zoom]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const z = btn.getAttribute("data-zoom");
        if (z === "in") scale = Math.min(3.5, scale * 1.25);
        else if (z === "out") scale = Math.max(0.45, scale / 1.25);
        else {
          scale = 1;
          tx = 0;
          ty = 0;
        }
        applyTransform();
      });
    });

    svg.addEventListener("wheel", (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.12 : 0.89;
      scale = Math.max(0.45, Math.min(3.5, scale * factor));
      applyTransform();
    }, { passive: false });

    svg.addEventListener("mousedown", (e) => {
      if (e.target.closest(".tree-node.leaf")) return;
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      tx += (e.clientX - lastX);
      ty += (e.clientY - lastY);
      lastX = e.clientX;
      lastY = e.clientY;
      applyTransform();
    });
    window.addEventListener("mouseup", () => {
      dragging = false;
    });

    function clearHighlight() {
      container.querySelectorAll(".highlighted").forEach((el) => el.classList.remove("highlighted"));
    }

    function selectByNodeId(nodeId) {
      clearHighlight();
      const pathIds = new Set();
      let cur = nodes[nodeId];
      while (cur) {
        pathIds.add(cur.id);
        cur = cur.parentId >= 0 ? nodes[cur.parentId] : null;
      }
      container.querySelectorAll(".tree-node").forEach((el) => {
        const id = Number(el.getAttribute("data-id"));
        if (pathIds.has(id)) el.classList.add("highlighted");
      });
      container.querySelectorAll(".tree-edge").forEach((el) => {
        const toId = Number(el.getAttribute("data-to"));
        if (pathIds.has(toId)) el.classList.add("highlighted");
      });
    }

    container.querySelectorAll(".tree-node.leaf").forEach((el) => {
      el.addEventListener("click", () => {
        const id = Number(el.getAttribute("data-id"));
        const sym = Number(el.getAttribute("data-sym"));
        selectByNodeId(id);
        onSelect(sym, nodes[id].pathBits);
      });
    });

    return {
      selectSymbol(sym) {
        const found = nodes.find((n) => n.isLeaf && n.node.symbol === sym);
        if (found) selectByNodeId(found.id);
        else clearHighlight();
      },
      formatSymbolLabel,
    };
  }

  global.TreeViz = { renderHuffmanTreeSVG, formatSymbolLabel };
})(window);
