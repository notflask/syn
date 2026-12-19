/* Airy Constellation Force-Directed Knowledge Graph. */
(function () {
  const EDGE_DASH = { semantic: [], temporal: [5,4], entity: [2,3], causal: [9,3,2,3] };

  let animId = null;
  let state = null;
  let resizeObs = null;
  const reducedMotion = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function isDark() {
    const attr = document.documentElement.getAttribute('data-theme');
    if (attr === 'dark') return true;
    if (attr === 'light') return false;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  }

  function lerp(a, b, t) {
    return Math.round(a + (b - a) * t);
  }

  function starRgb(t, minT, maxT, dark) {
    const ratio = maxT > minT ? Math.max(0, Math.min(1, (t - minT) / (maxT - minT))) : 0.65;
    const v = dark ? lerp(150,255,ratio) : lerp(110,0,ratio);
    return [v,v,v];
  }

  function shortDate(ts) {
    if (!ts) return '–';
    return new Date(ts * 1000).toISOString().slice(0, 10);
  }

  function stop() {
    if (animId !== null) {
      cancelAnimationFrame(animId);
      animId = null;
    }
    if (resizeObs) {
      resizeObs.disconnect();
      resizeObs = null;
    }
    state = null;
  }

  function mount(container, data, onSelectNode) {
    stop();
    const canvas = container.querySelector('#graph-canvas');
    const tooltip = container.querySelector('#graph-tooltip');
    const rangeEl = container.querySelector('#graph-recency-range');
    const countEl = container.querySelector('#graph-counts');
    if (!canvas) return;

    const allNodes = (data.nodes || []).map((n, i) => {
      const golden = i * 2.399963229728653;
      const dist = 70 + Math.sqrt(i + 1) * 58;
      const radius = Math.max(3.2, Math.min(8.4, 3.2 + Math.sqrt((n.degree || 0) * 0.45 + (n.chunk_count || 1) * 0.25) * 1.15));
      return {
        ...n,
        x: Math.cos(golden) * dist,
        y: Math.sin(golden) * dist,
        vx: 0,
        vy: 0,
        r: radius,
        phase: (i * 0.73) % (Math.PI * 2),
      };
    });

    const byId = new Map(allNodes.map(n => [n.id, n]));
    const allEdges = (data.edges || [])
      .map((e, idx) => ({
        ...e,
        a: byId.get(e.source),
        b: byId.get(e.target),
        pulseOffset: (idx * 0.17) % 1,
        pulseSpeed: 0.0018 + (idx % 5) * 0.0004,
      }))
      .filter(e => e.a && e.b);

    if (rangeEl) {
      rangeEl.textContent = allNodes.length ? `${shortDate(data.min_at)} — ${shortDate(data.max_at)}` : '–';
    }

    const ctx = canvas.getContext('2d');
    const filters = {
      types: { semantic: true, temporal: true, entity: true, causal: true },
      kind: '',
      entity: '',
      days: 0,
      onlyConnected: false,
      spread: 1.2,
      query: '',
    };

    state = {
      canvas,
      ctx,
      allNodes,
      allEdges,
      nodes: allNodes,
      edges: allEdges,
      filters,
      minAt: data.min_at || 0,
      maxAt: data.max_at || 0,
      paused: reducedMotion(),
      zoom: 1,
      panX: 0,
      panY: 0,
      hover: null,
      dragging: null,
      panning: false,
      dragMoved: false,
      lastX: 0,
      lastY: 0,
      frame: 0,
    };

    function applyFilters() {
      const nowSec = Math.floor(Date.now() / 1000);
      const cutoff = filters.days > 0 ? nowSec - filters.days * 86400 : 0;
      const visibleIds = new Set();

      let filteredNodes = allNodes.filter(n => {
        if (filters.kind && n.kind !== filters.kind) return false;
        if (cutoff && (n.updated_at || 0) < cutoff) return false;
        if (filters.entity) {
          const matchEnt = (n.entities || []).some(e => `${e[0]}:${e[1]}` === filters.entity);
          if (!matchEnt) return false;
        }
        return true;
      });

      for (const n of filteredNodes) visibleIds.add(n.id);

      let filteredEdges = allEdges.filter(e =>
        filters.types[e.type] && visibleIds.has(e.a.id) && visibleIds.has(e.b.id)
      );

      if (filters.onlyConnected) {
        const linked = new Set();
        for (const e of filteredEdges) {
          linked.add(e.a.id);
          linked.add(e.b.id);
        }
        filteredNodes = filteredNodes.filter(n => linked.has(n.id));
      }

      state.nodes = filteredNodes;
      state.edges = filteredEdges;
      if (countEl) {
        countEl.textContent = `${filteredNodes.length} Knoten · ${filteredEdges.length} Kanten`;
      }
    }

    function resize() {
      const rect = canvas.parentElement.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(280, Math.floor(rect.width));
      const h = Math.max(280, Math.floor(rect.height));
      if (state.w === w && state.h === h && canvas.width === w * dpr && canvas.height === h * dpr) return;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      state.w = w;
      state.h = h;
    }

    function fitView() {
      if (!state.nodes.length) return;
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
      for (const n of state.nodes) {
        if (n.x < minX) minX = n.x;
        if (n.x > maxX) maxX = n.x;
        if (n.y < minY) minY = n.y;
        if (n.y > maxY) maxY = n.y;
      }
      const spanX = Math.max(120, maxX - minX + 120);
      const spanY = Math.max(120, maxY - minY + 120);
      const z = Math.min(1.65, Math.max(0.10, Math.min((state.w * 0.87) / spanX, (state.h * 0.78) / spanY)));
      state.zoom = z;
      state.panX = -((minX + maxX) / 2) * z;
      state.panY = -((minY + maxY) / 2) * z;
    }

    resize();
    applyFilters();

    function toWorld(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const sx = clientX - rect.left;
      const sy = clientY - rect.top;
      return {
        x: (sx - state.w / 2 - state.panX) / state.zoom,
        y: (sy - state.h / 2 - state.panY) / state.zoom,
        sx,
        sy,
      };
    }

    function hitTest(wx, wy) {
      let best = null;
      let bestDist = Infinity;
      for (const n of state.nodes) {
        const dist = Math.hypot(wx - n.x, wy - n.y);
        if (dist <= n.r + 8 / state.zoom && dist < bestDist) {
          best = n;
          bestDist = dist;
        }
      }
      return best;
    }

    function stepPhysics() {
      const { nodes, edges } = state;
      if (state.paused || nodes.length <= 1) return;
      const spread = filters.spread;
      const kRepel = 14500 * spread * spread;
      const kGravity = 0.0085 / Math.max(0.7, spread);
      const damping = 0.84;

      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        a.vx += -a.x * kGravity;
        a.vy += -a.y * kGravity;
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const d2 = dx * dx + dy * dy + 60;
          const force = kRepel / d2;
          const dist = Math.sqrt(d2);
          const fx = (dx / dist) * force;
          const fy = (dy / dist) * force;
          a.vx += fx;
          a.vy += fy;
          b.vx -= fx;
          b.vy -= fy;
        }
      }

      for (const e of edges) {
        const dx = e.b.x - e.a.x;
        const dy = e.b.y - e.a.y;
        const dist = Math.hypot(dx, dy) || 1;
        const baseTarget = e.type === 'entity' ? 145 : e.type === 'semantic' ? 175 : 215;
        const target = baseTarget * spread;
        const strength = (e.type === 'entity' ? 0.014 : e.type === 'semantic' ? 0.011 : 0.0055) * (e.weight || 0.7);
        const f = (dist - target) * strength;
        const fx = (dx / dist) * f;
        const fy = (dy / dist) * f;
        e.a.vx += fx;
        e.a.vy += fy;
        e.b.vx -= fx;
        e.b.vy -= fy;
      }

      for (const n of nodes) {
        if (n === state.dragging) {
          n.vx = 0;
          n.vy = 0;
          continue;
        }
        n.vx *= damping;
        n.vy *= damping;
        const speed = Math.hypot(n.vx, n.vy);
        if (speed > 14) {
          n.vx = (n.vx / speed) * 14;
          n.vy = (n.vy / speed) * 14;
        }
        n.x += n.vx;
        n.y += n.vy;
      }
    }

    // Pre-warm layout so the constellation opens immediately spread out and crisp!
    const wasPaused = state.paused;
    state.paused = false;
    for (let k = 0; k < 95; k++) stepPhysics();
    state.paused = wasPaused;
    fitView();

    function draw() {
      const { w, h, zoom, panX, panY, hover, nodes, edges } = state;
      const dark = isDark();
      state.frame += 1;

      // Pure black or pure white background with subtle deep nebula gradient
      ctx.fillStyle = dark ? '#000000' : '#ffffff';
      ctx.fillRect(0, 0, w, h);

      const nebula = ctx.createRadialGradient(w * 0.5, h * 0.48, 8, w * 0.5, h * 0.48, Math.max(w, h) * 0.65);
      if (dark) {
        nebula.addColorStop(0, 'rgba(255,255,255, 0.055)');
        nebula.addColorStop(0.5, 'rgba(255,255,255, 0.02)');
        nebula.addColorStop(1, 'rgba(0, 0, 0, 0)');
      } else {
        nebula.addColorStop(0, 'rgba(0,0,0, 0.045)');
        nebula.addColorStop(0.5, 'rgba(0,0,0, 0.015)');
        nebula.addColorStop(1, 'rgba(255, 255, 255, 0)');
      }
      ctx.fillStyle = nebula;
      ctx.fillRect(0, 0, w, h);

      ctx.save();
      ctx.translate(w / 2 + panX, h / 2 + panY);
      ctx.scale(zoom, zoom);

      const q = filters.query.trim().toLowerCase();
      const neighborIds = new Set();
      if (hover) {
        neighborIds.add(hover.id);
        for (const e of edges) {
          if (e.a === hover) neighborIds.add(e.b.id);
          if (e.b === hover) neighborIds.add(e.a.id);
        }
      }

      // Gossamer gradient filaments
      for (const e of edges) {
        const active = hover ? e.a === hover || e.b === hover : !q ||
          e.a.title.toLowerCase().includes(q) || e.b.title.toLowerCase().includes(q);
        const ec = dark ? [238,238,238] : [22,22,22];
        ctx.setLineDash(EDGE_DASH[e.type] || []);
        const alpha = hover || q
          ? (active ? (dark ? 0.65 : 0.62) : 0.03)
          : (dark ? 0.18 : 0.21) * Math.min(1, Math.sqrt(850 / edges.length));

        const aRgb = starRgb(e.a.updated_at, state.minAt, state.maxAt, dark);
        const bRgb = starRgb(e.b.updated_at, state.minAt, state.maxAt, dark);
        const grad = ctx.createLinearGradient(e.a.x, e.a.y, e.b.x, e.b.y);
        grad.addColorStop(0, `rgba(${aRgb[0]},${aRgb[1]},${aRgb[2]},${alpha})`);
        grad.addColorStop(0.5, `rgba(${ec[0]},${ec[1]},${ec[2]},${Math.min(1, alpha * 1.15)})`);
        grad.addColorStop(1, `rgba(${bRgb[0]},${bRgb[1]},${bRgb[2]},${alpha})`);

        ctx.beginPath();
        ctx.moveTo(e.a.x, e.a.y);
        ctx.lineTo(e.b.x, e.b.y);
        ctx.strokeStyle = grad;
        ctx.lineWidth = (hover && active ? 1.25 : 0.65) / zoom;
        ctx.stroke();

        // Delicate traveling light spark on hovered or sparse edges
        if (!state.paused && active && (hover || edges.length <= 160)) {
          const t = (state.frame * e.pulseSpeed + e.pulseOffset) % 1;
          const px = e.a.x + (e.b.x - e.a.x) * t;
          const py = e.a.y + (e.b.y - e.a.y) * t;
          const pr = (hover ? 2.1 : 1.35) / zoom;
          ctx.fillStyle = dark
            ? `rgba(255,255,255,${hover ? 0.85 : 0.45})`
            : `rgba(${ec[0]},${ec[1]},${ec[2]},${hover ? 0.85 : 0.5})`;
          ctx.beginPath();
          ctx.arc(px, py, pr, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      const occupied = [];
      ctx.setLineDash([]);
      const anchors = new Set(nodes.slice().sort((a,b) => b.degree - a.degree).slice(0, w > 800 ? 7 : 3));
      // Refined star-like nodes (labels ONLY on hover, active search, or deep zoom)
      for (const n of nodes) {
        const rgb = starRgb(n.updated_at, state.minAt, state.maxAt, dark);
        const matchesQuery = !q || n.title.toLowerCase().includes(q) || (n.entities || []).some(e => e[1].includes(q));
        const highlighted = (!hover || neighborIds.has(n.id)) && matchesQuery;
        const r = n.r + (n === hover ? 2.2 : 0);

        // Subtle crisp starlight aura
        const auraR = r * (n === hover ? 4.2 : 2.3);
        const aura = ctx.createRadialGradient(n.x, n.y, r * 0.25, n.x, n.y, auraR);
        const aAlpha = highlighted ? (dark ? (n === hover ? 0.48 : 0.2) : (n === hover ? 0.28 : 0.12)) : 0.02;
        aura.addColorStop(0, `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${aAlpha})`);
        aura.addColorStop(1, `rgba(${rgb[0]},${rgb[1]},${rgb[2]},0)`);
        ctx.fillStyle = aura;
        ctx.beginPath();
        ctx.arc(n.x, n.y, auraR, 0, Math.PI * 2);
        ctx.fill();

        // Crisp star core
        ctx.beginPath();
        ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${highlighted ? 0.96 : 0.14})`;
        ctx.fill();

        if (n === hover || (q && matchesQuery)) {
          ctx.lineWidth = 1.4 / zoom;
          ctx.strokeStyle = dark ? 'rgba(255,255,255,0.9)' : 'rgba(0,0,0,0.85)';
          ctx.stroke();
        }

        // Keep a few stable landmarks visible in dense networks.
        const showLabel = (!q && !hover && anchors.has(n)) || n === hover || (hover && neighborIds.has(n.id) && neighborIds.size <= 10) || (q && matchesQuery) || (zoom >= 2.3 && highlighted);
        if (showLabel) {
          const fontSize = (n === hover ? 13 : 11.5) / zoom;
          ctx.font = `${n === hover ? 600 : 500} ${fontSize}px "SF Pro Display", "Segoe UI", system-ui, sans-serif`;
          const limit = w < 600 ? 18 : 32;
          const text = n.title.length > limit ? n.title.slice(0, limit - 1) + '…' : n.title;
          let tx = n.x + r + 6 / zoom;
          const ty = n.y + 3.5 / zoom;
          const tw = ctx.measureText(text).width;
          if (tx * zoom + panX + tw * zoom > w / 2 - 12) tx = n.x - r - 6 / zoom - tw;
          const pad = 8 / zoom;
          if (n !== hover && occupied.some(b => tx < b.right && tx + tw > b.left && Math.abs(ty - b.y) < 22 / zoom)) continue;
          occupied.push({ left: tx - pad, right: tx + tw + pad, y: ty });
          // Frosted pill backing for hover legibility
          ctx.fillStyle = dark ? 'rgba(0,0,0,0.72)' : 'rgba(255,255,255,0.86)';
          ctx.fillRect(tx - 4 / zoom, ty - fontSize, tw + 8 / zoom, fontSize + 4 / zoom);
          ctx.fillStyle = dark
            ? `rgba(255,255,255,${n === hover ? 0.98 : 0.78})`
            : `rgba(0,0,0,${n === hover ? 0.95 : 0.75})`;
          ctx.fillText(text, tx, ty);
        }
      }

      ctx.restore();
    }

    function tick() {
      if (!state) return;
      stepPhysics();
      draw();
      animId = requestAnimationFrame(tick);
    }

    function updateTooltip(node, sx, sy) {
      if (!tooltip) return;
      if (!node) {
        tooltip.hidden = true;
        return;
      }
      const ents = (node.entities || []).map(e => `${e[0] === 'project' ? 'Projekt' : 'Person'}: ${e[1]}`).join(' · ');
      tooltip.textContent = '';
      const b = document.createElement('b');
      b.textContent = node.title;
      const meta = document.createElement('div');
      meta.className = 'muted';
      meta.textContent = `${node.kind} · ${shortDate(node.updated_at)} · ${node.degree}`;
      tooltip.append(b, meta);
      if (ents) {
        const eLine = document.createElement('div');
        eLine.className = 'muted';
        eLine.textContent = ents;
        tooltip.append(eLine);
      }
      tooltip.hidden = false;
      tooltip.style.left = Math.min(state.w - 265, Math.max(12, sx + 16)) + 'px';
      tooltip.style.top = Math.min(state.h - 96, Math.max(12, sy + 16)) + 'px';
    }

    canvas.onpointerdown = e => {
      const p = toWorld(e.clientX, e.clientY);
      const hit = hitTest(p.x, p.y);
      state.lastX = e.clientX;
      state.lastY = e.clientY;
      state.dragMoved = false;
      if (hit) state.dragging = hit;
      else state.panning = true;
      canvas.setPointerCapture(e.pointerId);
    };

    canvas.onpointermove = e => {
      const p = toWorld(e.clientX, e.clientY);
      if (state.dragging) {
        state.dragging.x = p.x;
        state.dragging.y = p.y;
        state.dragMoved = true;
        updateTooltip(state.dragging, p.sx, p.sy);
        return;
      }
      if (state.panning) {
        state.panX += e.clientX - state.lastX;
        state.panY += e.clientY - state.lastY;
        state.lastX = e.clientX;
        state.lastY = e.clientY;
        state.dragMoved = true;
        return;
      }
      const hit = hitTest(p.x, p.y);
      state.hover = hit;
      canvas.style.cursor = hit ? 'pointer' : 'grab';
      updateTooltip(hit, p.sx, p.sy);
    };

    canvas.onpointerup = () => {
      const clicked = state.dragging && !state.dragMoved ? state.dragging : null;
      state.dragging = null;
      state.panning = false;
      if (clicked && onSelectNode) onSelectNode(clicked.id);
    };

    canvas.onwheel = e => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.12 : 0.89;
      state.zoom = Math.max(0.10, Math.min(4.5, state.zoom * factor));
    };

    const bind = (sel, evt, fn) => {
      const el = container.querySelector(sel);
      if (el) el[evt] = fn;
    };

    bind('#graph-pause', 'onclick', e => {
      state.paused = !state.paused;
      e.currentTarget.textContent = state.paused ? 'Weiter' : 'Pause';
    });
    const pauseBtn = container.querySelector('#graph-pause');
    if (pauseBtn) pauseBtn.textContent = state.paused ? 'Weiter' : 'Pause';

    bind('#graph-reset', 'onclick', () => fitView());
    bind('#graph-export', 'onclick', () => {
      const link = document.createElement('a');
      link.download = 'syn-wissenskarte.png';
      link.href = canvas.toDataURL('image/png');
      link.click();
    });
    bind('#graph-search', 'oninput', e => { filters.query = e.target.value; });
    bind('#graph-kind', 'onchange', e => { filters.kind = e.target.value; applyFilters(); fitView(); });
    bind('#graph-entity', 'onchange', e => { filters.entity = e.target.value; applyFilters(); fitView(); });
    bind('#graph-days', 'onchange', e => { filters.days = Number(e.target.value || 0); applyFilters(); fitView(); });
    bind('#graph-connected', 'onchange', e => { filters.onlyConnected = e.target.checked; applyFilters(); });
    bind('#graph-spread', 'oninput', e => {
      filters.spread = Number(e.target.value || 1.2);
      if (state.paused) {
        state.paused = false;
        for (let k = 0; k < 25; k++) stepPhysics();
        state.paused = true;
      }
    });

    const filterToggle = container.querySelector('#graph-filter-toggle');
    const filterDrawer = container.querySelector('#graph-filters');
    if (filterToggle && filterDrawer) {
      filterToggle.onclick = () => {
        filterDrawer.hidden = !filterDrawer.hidden;
        filterToggle.classList.toggle('on', !filterDrawer.hidden);
      };
    }

    container.querySelectorAll('[data-edge-toggle]').forEach(btn => {
      btn.onclick = () => {
        const t = btn.dataset.edgeToggle;
        filters.types[t] = !filters.types[t];
        btn.classList.toggle('off', !filters.types[t]);
        applyFilters();
      };
    });

    if (typeof ResizeObserver !== 'undefined') {
      resizeObs = new ResizeObserver(() => {
        if (state) resize();
      });
      resizeObs.observe(canvas.parentElement);
    }
    window.onresize = () => {
      if (state) resize();
    };

    tick();
  }

  window.SynGraph = { mount, stop };
})();
