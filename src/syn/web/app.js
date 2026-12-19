const $ = s => document.querySelector(s);
const root = $('#root');
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const fmtDate = t => t ? new Date(t * 1000).toLocaleString('de-DE') : 'Noch nie';
const fmtBytes = b => {
  const n = Number(b || 0);
  if (n >= 1073741824) return (n / 1073741824).toFixed(2) + ' GiB';
  if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MiB';
  if (n >= 1024) return (n / 1024).toFixed(1) + ' KiB';
  return n + ' B';
};
const fmtEur = v => Number(v || 0).toLocaleString('de-DE', { style: 'currency', currency: 'EUR' });

/* Consistent 1.75px stroke monochrome SVG icon set */
const svgWrap = (paths, size = 18) =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;

const ICON = {
  home: svgWrap('<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/>'),
  graph: svgWrap('<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="7" r="2.5"/><circle cx="12" cy="18" r="2.5"/><circle cx="18" cy="17" r="2"/><path d="M8.2 7.2 15.6 7M7.4 8.2 10.8 15.8M16.5 9.2 13.4 15.8M14.4 17.6 16 17.2"/>'),
  memory: svgWrap('<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.66 3.58 3 8 3s8-1.34 8-3V5"/><path d="M4 11v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6"/>'),
  drive: svgWrap('<path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z"/>'),
  clients: svgWrap('<path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.78 7.78 5.5 5.5 0 0 1 7.78-7.78zm0 0L15.5 7.5m0 0 3 3L22 7l-3-3m-3.5 3.5L19 4"/>'),
  system: svgWrap('<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>'),
  log: svgWrap('<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>'),
  refresh: svgWrap('<path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/>', 15),
  copy: svgWrap('<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>', 15),
  folder: svgWrap('<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>', 15),
  shield: svgWrap('<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>', 17),
  search: svgWrap('<circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>', 15),
  eye: svgWrap('<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>', 15),
  trash: svgWrap('<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/>', 15),
  download: svgWrap('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>', 15),
  upload: svgWrap('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>', 15),
  logout: svgWrap('<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>', 15),
  sun: svgWrap('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>', 13),
  moon: svgWrap('<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>', 13),
  monitor: svgWrap('<rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/>', 13),
  ext: svgWrap('<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>', 14),
  plus: svgWrap('<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>', 15),
  coins: svgWrap('<circle cx="12" cy="12" r="9"/><path d="M14.5 9.5a3 3 0 0 0-5 2.5 3 3 0 0 0 5 2.5M8 10.5h4.5M8 13.5h4.5"/>', 17),
  update: svgWrap('<path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83"/>', 17),
  filter: svgWrap('<polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/>', 14),
  sidebar: svgWrap('<rect x="3" y="3" width="18" height="18" rx="3"/><line x1="9" y1="3" x2="9" y2="21"/>', 17),
  chevron: svgWrap('<polyline points="6 9 12 15 18 9"/>', 14),
  check: svgWrap('<polyline points="20 6 9 17 4 12"/>', 14),
};

const PAGES = {
  home: 'Übersicht',
  graph: 'Wissenskarte',
  memory: 'Gedächtnis & Suche',
  drive: 'Google Drive',
  clients: 'KI-Clients & Rollen',
  system: 'System & Backups',
  log: 'Aktivität',
};

const ACTIONS = {
  remember: 'Gespeichert',
  recall: 'Suchtreffer',
  read: 'Gelesen',
  update: 'Geändert',
  forget: 'Gelöscht',
  oauth_grant: 'OAuth freigegeben',
};

const ROLES_DE = {
  reader: 'Lesen',
  writer: 'Lesen & Schreiben',
  owner: 'Eigentümer',
};

const SNIPPET_LABELS = {
  'claude-code': 'Claude Code (+ Auto-Hooks)',
  'claude-desktop': 'Claude Desktop',
  gemini: 'Gemini CLI',
  codex: 'Codex CLI',
  antigravity: 'Antigravity',
  chatgpt: 'ChatGPT (OAuth 2.1)',
};

let state = null;
let noticeTimer = null;
let itemsData = { total: 0, items: [] };
let itemFilter = { space: '', kind: '', q: '' };
let graphData = { nodes: [], edges: [], min_at: 0, max_at: 0 };
let graphSpace = '';
let snippetsCache = null;
let activeSnippet = 'claude-code';
let folderPicker = { targetInput: null, targetSpace: null, current: { id: 'root', name: 'Meine Ablage', parents: [] }, folders: [] };
let currentModalItem = null;
let itemViewMode = 'md';
let activeSelect = null;

function closeSelectMenu(returnFocus = false) {
  if (!activeSelect) return;
  const { trigger, menu } = activeSelect;
  trigger.classList.remove('open');
  trigger.setAttribute('aria-expanded', 'false');
  menu.remove();
  activeSelect = null;
  if (returnFocus) trigger.focus();
}

function openSelectMenu(sel, trigger, labelEl) {
  if (activeSelect && activeSelect.sel === sel) {
    closeSelectMenu(true);
    return;
  }
  closeSelectMenu(false);
  const portal = $('#select-portal') || document.body;
  const menu = document.createElement('div');
  menu.className = 'gselect-menu';
  menu.setAttribute('role', 'listbox');

  const options = [...sel.options];
  const buttons = options.map((opt, idx) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'gselect-opt' + (opt.selected ? ' on' : '');
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', String(opt.selected));
    btn.disabled = opt.disabled;
    btn.dataset.idx = String(idx);
    const txt = document.createElement('span');
    txt.textContent = opt.textContent;
    btn.append(txt);
    if (opt.selected) {
      const ico = document.createElement('span');
      ico.className = 'gselect-check';
      ico.innerHTML = ICON.check;
      btn.append(ico);
    }
    btn.onclick = ev => {
      ev.preventDefault();
      ev.stopPropagation();
      const changed = sel.value !== opt.value;
      sel.value = opt.value;
      labelEl.textContent = opt.textContent;
      closeSelectMenu(true);
      if (changed) sel.dispatchEvent(new Event('change', { bubbles: true }));
    };
    menu.append(btn);
    return btn;
  });

  portal.append(menu);
  const rect = trigger.getBoundingClientRect();
  const minW = Math.max(rect.width, 168);
  const maxW = Math.min(window.innerWidth - 20, Math.max(minW, 320));
  menu.style.minWidth = minW + 'px';
  menu.style.maxWidth = maxW + 'px';

  const mh = Math.min(menu.scrollHeight || 260, 290);
  const spaceBelow = window.innerHeight - rect.bottom - 12;
  const spaceAbove = rect.top - 12;
  const openUp = spaceBelow < Math.min(mh, 180) && spaceAbove > spaceBelow;
  const top = openUp
    ? Math.max(10, rect.top - Math.min(mh, spaceAbove) - 6)
    : Math.min(window.innerHeight - mh - 10, rect.bottom + 6);
  const mw = Math.min(maxW, Math.max(minW, menu.offsetWidth));
  const left = Math.max(10, Math.min(window.innerWidth - mw - 10, rect.left));
  menu.style.top = top + 'px';
  menu.style.left = left + 'px';
  menu.classList.toggle('open-up', openUp);

  trigger.classList.add('open');
  trigger.setAttribute('aria-expanded', 'true');
  activeSelect = { sel, trigger, menu, buttons };

  const selectedBtn = buttons.find(b => b.classList.contains('on')) || buttons[0];
  if (selectedBtn) {
    selectedBtn.scrollIntoView({ block: 'nearest' });
    selectedBtn.focus();
  }
}

function enhanceSelects(container) {
  closeSelectMenu(false);
  const selects = container.querySelectorAll('select:not(.gselect-native)');
  selects.forEach(sel => {
    const wrap = document.createElement('div');
    wrap.className = 'gselect';
    if (sel.closest('.graph-controls-tr')) wrap.classList.add('gselect-compact');
    sel.parentNode.insertBefore(wrap, sel);
    wrap.append(sel);
    sel.classList.add('gselect-native');
    sel.tabIndex = -1;
    sel.setAttribute('aria-hidden', 'true');

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'gselect-trigger light';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    if (sel.getAttribute('aria-label')) trigger.setAttribute('aria-label', sel.getAttribute('aria-label'));

    const labelEl = document.createElement('span');
    labelEl.className = 'gselect-label';
    labelEl.textContent = sel.selectedOptions[0]?.textContent || sel.options[0]?.textContent || '';

    const chev = document.createElement('span');
    chev.className = 'gselect-chevron';
    chev.innerHTML = ICON.chevron;

    trigger.append(labelEl, chev);
    wrap.append(trigger);

    trigger.onclick = ev => {
      ev.preventDefault();
      ev.stopPropagation();
      openSelectMenu(sel, trigger, labelEl);
    };
    trigger.onkeydown = ev => {
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp' || ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        openSelectMenu(sel, trigger, labelEl);
      }
    };
  });
}

/* Seamless overlap-stitching for chars:start-end chunks */
function stitchChunks(chunks) {
  const list = chunks || [];
  if (!list.length) return { sections: [], fullText: '' };
  const charRe = /^chars:(\d+)-(\d+)$/;
  const allChars = list.every(c => charRe.test(c.locator || ''));
  if (allChars) {
    const parsed = list
      .map(c => {
        const m = charRe.exec(c.locator);
        return { start: Number(m[1]), end: Number(m[2]), body: String(c.body || '') };
      })
      .sort((a, b) => a.start - b.start || a.end - b.end);
    let merged = parsed[0].body;
    let end = parsed[0].end;
    for (let i = 1; i < parsed.length; i++) {
      const cur = parsed[i];
      const overlap = Math.max(0, end - cur.start);
      if (overlap < cur.body.length) {
        merged += cur.body.slice(overlap);
      }
      if (cur.end > end) end = cur.end;
    }
    return { sections: [{ label: '', text: merged }], fullText: merged };
  }
  const sections = list.map(c => ({
    label: formatLocator(c.locator || ''),
    text: String(c.body || ''),
  }));
  return {
    sections,
    fullText: sections.map(s => (s.label ? `### ${s.label}\n\n${s.text}` : s.text)).join('\n\n'),
  };
}

function formatLocator(loc) {
  if (!loc) return '';
  if (loc.startsWith('page:')) return 'Seite ' + loc.slice(5);
  if (loc.startsWith('slide:')) return 'Folie ' + loc.slice(6);
  if (loc.startsWith('sheet:')) return 'Blatt: ' + loc.slice(6);
  return loc;
}

function stripMarkdown(md) {
  return String(md || '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^\s*[-*+•]\s+/gm, '')
    .replace(/[*_~]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/* XSS-safe zero-dependency Markdown renderer (strict CSP compliant) */
function renderInlineMd(raw) {
  const codeSlots = [];
  let s = String(raw || '').replace(/`([^`\n]+)`/g, (_, code) => {
    const idx = codeSlots.length;
    codeSlots.push(`<code>${esc(code)}</code>`);
    return `\u0000CODE${idx}\u0000`;
  });
  const linkSlots = [];
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, url) => {
    const clean = url.trim();
    if (/^(https?:\/\/|mailto:)/i.test(clean)) {
      const idx = linkSlots.length;
      linkSlots.push(`<a href="${esc(clean)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`);
      return `\u0000LINK${idx}\u0000`;
    }
    return label;
  });
  s = esc(s);
  s = s.replace(/\b(https?:\/\/[^\s<>"')]+)/gi, url => {
    const clean = url.replace(/[.,;:!?]+$/, '');
    const trail = url.slice(clean.length);
    return `<a href="${clean}" target="_blank" rel="noopener noreferrer">${clean}</a>${trail}`;
  });
  s = s.replace(/\*\*\*([^*\n]+)\*\*\*/g, '<strong><em>$1</em></strong>');
  s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/~~([^~\n]+)~~/g, '<del>$1</del>');
  s = s.replace(/(^|[^*\w])\*([^*\n]+)\*(?=[^*\w]|$)/g, '$1<em>$2</em>');
  s = s.replace(/\u0000LINK(\d+)\u0000/g, (_, i) => linkSlots[Number(i)]);
  s = s.replace(/\u0000CODE(\d+)\u0000/g, (_, i) => codeSlots[Number(i)]);
  return s;
}

function renderMarkdown(md) {
  const src = String(md || '').replace(/\r\n?/g, '\n');
  const codeBlocks = [];
  const prepared = src.replace(/```([a-zA-Z0-9_+-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = codeBlocks.length;
    const badge = lang ? `<div class="md-code-lang">${esc(lang)}</div>` : '';
    codeBlocks.push(`<div class="md-code-wrap">${badge}<pre class="md-pre"><code>${esc(code.replace(/\n$/, ''))}</code></pre></div>`);
    return `\n\u0000BLOCK${idx}\u0000\n`;
  });

  const lines = prepared.split('\n');
  const out = [];
  let i = 0;

  const isTableSep = line => /^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/.test(line);
  const splitRow = line => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    const blockMatch = /^\u0000BLOCK(\d+)\u0000$/.exec(trimmed);
    if (blockMatch) {
      out.push(codeBlocks[Number(blockMatch[1])]);
      i++;
      continue;
    }

    if (/^([-*_])\1{2,}$/.test(trimmed)) {
      out.push('<hr>');
      i++;
      continue;
    }

    const hMatch = /^(#{1,6})\s+(.+)$/.exec(trimmed);
    if (hMatch) {
      const lvl = Math.min(4, hMatch[1].length);
      out.push(`<h${lvl}>${renderInlineMd(hMatch[2].replace(/\s+#+$/, ''))}</h${lvl}>`);
      i++;
      continue;
    }

    if (trimmed.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const headers = splitRow(line);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
        bodyRows.push(splitRow(lines[i]));
        i++;
      }
      out.push(`<div class="md-table-wrap"><table class="md-table"><thead><tr>${headers.map(h => `<th>${renderInlineMd(h)}</th>`).join('')}</tr></thead><tbody>${bodyRows.map(r => `<tr>${headers.map((_, ci) => `<td>${renderInlineMd(r[ci] || '')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
      continue;
    }

    if (/^>\s?/.test(trimmed)) {
      const qLines = [];
      while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
        qLines.push(lines[i].trim().replace(/^>\s?/, ''));
        i++;
      }
      out.push(`<blockquote>${qLines.map(renderInlineMd).join('<br>')}</blockquote>`);
      continue;
    }

    if (/^\s*[-*+•]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*+•]\s+/.test(lines[i])) {
        const rawItem = lines[i];
        const indent = rawItem.match(/^(\s*)/)[1].length;
        const content = rawItem.replace(/^\s*[-*+•]\s+/, '');
        const task = /^\[( |x|X)\]\s+(.*)$/.exec(content);
        const cls = indent >= 2 ? ' class="md-sub"' : '';
        if (task) {
          const checked = task[1].toLowerCase() === 'x';
          items.push(`<li class="md-task${indent >= 2 ? ' md-sub' : ''}"><span class="md-check${checked ? ' done' : ''}" aria-hidden="true">${checked ? '✓' : ''}</span><span>${renderInlineMd(task[2])}</span></li>`);
        } else {
          items.push(`<li${cls}>${renderInlineMd(content)}</li>`);
        }
        i++;
      }
      out.push(`<ul>${items.join('')}</ul>`);
      continue;
    }

    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
        const content = lines[i].replace(/^\s*\d+[.)]\s+/, '');
        items.push(`<li>${renderInlineMd(content)}</li>`);
        i++;
      }
      out.push(`<ol>${items.join('')}</ol>`);
      continue;
    }

    const pLines = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\u0000BLOCK\d+\u0000$/.test(lines[i].trim()) &&
      !/^#{1,6}\s+/.test(lines[i].trim()) &&
      !/^([-*_])\1{2,}$/.test(lines[i].trim()) &&
      !/^>\s?/.test(lines[i].trim()) &&
      !/^\s*[-*+•]\s+/.test(lines[i]) &&
      !/^\s*\d+[.)]\s+/.test(lines[i]) &&
      !(lines[i].includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1]))
    ) {
      pLines.push(lines[i].trim());
      i++;
    }
    if (pLines.length) {
      out.push(`<p>${pLines.map(renderInlineMd).join('<br>')}</p>`);
    }
  }

  return out.join('\n') || '<p class="muted">Kein Inhalt vorhanden.</p>';
}

function isSidebarCollapsed() {
  try {
    return localStorage.getItem('syn-sidebar') === 'collapsed';
  } catch {
    return false;
  }
}

function setSidebarCollapsed(collapsed) {
  root.classList.toggle('nav-collapsed', collapsed);
  try {
    localStorage.setItem('syn-sidebar', collapsed ? 'collapsed' : 'open');
  } catch {}
  const btn = document.querySelector('[data-toggle-sidebar]');
  if (btn) btn.setAttribute('aria-expanded', String(!collapsed));
  setTimeout(() => window.dispatchEvent(new Event('resize')), 340);
}

setSidebarCollapsed(isSidebarCollapsed());

function note(text) {
  clearTimeout(noticeTimer);
  const el = $('#notice');
  el.textContent = text;
  el.hidden = false;
  noticeTimer = setTimeout(() => { el.hidden = true; }, 5200);
}

async function copyText(text, label = 'Kopiert') {
  try {
    await navigator.clipboard.writeText(text);
    note(label);
  } catch {
    note('Bitte manuell aus dem Feld kopieren.');
  }
}

async function api(action, data, method = null) {
  const opts = data !== undefined
    ? { method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
    : {};
  const res = await fetch('/api/' + action, opts);
  const result = await res.json().catch(() => ({}));
  if (res.status === 401) login();
  if (!res.ok) throw Error(result.error || 'Anfrage fehlgeschlagen');
  return result;
}

const field = (label, name, type = 'text', val = '', extra = '') =>
  `<label>${label}<input name="${name}" type="${type}" value="${esc(val)}" ${extra}></label>`;

function login() {
  closeSelectMenu(false);
  if (window.SynGraph) window.SynGraph.stop();
  state = null;
  root.innerHTML = `<article class="login">
    <div class="brand-mark"><strong>SYN</strong></div>
    <h1>Anmelden</h1>
    <p>Dein gemeinsames KI-Gedächtnis</p>
    <form id="login" class="mt-12">
      ${field('Benutzername', 'login', 'text', '', 'required autocomplete="username"')}
      ${field('Passwort', 'password', 'password', '', 'required autocomplete="current-password"')}
      <button type="submit">Anmelden</button>
    </form>
  </article>`;
}

function renderEvents(list) {
  if (!list.length) return '<p>Keine passenden Ereignisse vorhanden.</p>';
  return list.map(e => `<div class="row">
    <div>
      <b>${esc(e.title || 'System / Entfernter Eintrag')}</b>
      <small>${esc(e.actor)} · Revision ${esc(e.rev)}</small>
    </div>
    <span class="badge ${e.action === 'forget' ? 'danger' : e.action === 'remember' || e.action === 'update' ? '' : 'neutral'}">${esc(ACTIONS[e.action] || e.action)}</span>
    <small>${fmtDate(e.at)}</small>
  </div>`).join('');
}

function meter(label, used, max, rightText) {
  const safeMax = Math.max(1, Number(max || 1));
  const safeVal = Math.min(safeMax, Math.max(0, Number(used || 0)));
  return `<div class="meter">
    <div class="meter-head"><span>${label}</span><span>${rightText}</span></div>
    <progress max="${safeMax}" value="${safeVal}"></progress>
  </div>`;
}

function activityChart() {
  const hour = Math.floor(Date.now()/3600000);
  const counts = new Map((state.usage || []).map(x => [x.hour,x.total]));
  const series = Array.from({length:24},(_,i)=>counts.get(hour-23+i) || 0);
  const peak = Math.max(...series,1);
  const pts = series.map((v,i)=>[i*24+12,125-114*v/peak]);
  const curve = pts.reduce((d,[x,y],i)=>i ? d+` C${x-12} ${pts[i-1][1]},${x-12} ${y},${x} ${y}` : `M${x} ${y}`, '');
  const label = i => new Date((hour-23+i)*3600000).toLocaleTimeString('de-DE',{hour:'2-digit',minute:'2-digit'});
  return `<article class="usage-chart">
    <header><h2>Zugriffe im Tagesverlauf</h2><small>Letzte 24 Stunden</small></header>
    <div class="usage-total"><b>${series.reduce((a,b)=>a+b,0).toLocaleString('de-DE')}</b> Suchtreffer und Lesezugriffe</div>
    <svg viewBox="0 0 576 132" class="usage-bars" role="img" aria-label="Zugriffe pro Stunde, Höchstwert ${peak}">
      ${[2,44,86,128].map(y=>`<path d="M0 ${y}H576" stroke="var(--row-line)" stroke-dasharray="3 4"/>`).join('')}
      <defs><linearGradient id="wash" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".22"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
      <path d="${curve} V130 H12 Z" fill="url(#wash)"/>
      <path class="trace" d="${curve}" pathLength="1" stroke="currentColor" stroke-width="2.4" fill="none"/>
      ${pts.map(([x,y],i)=>`<g><circle cx="${x}" cy="${y}" r="${i===23?4:2.5}" fill="currentColor"/><rect x="${x-12}" width="24" height="132" fill="transparent"><title>${label(i)} · ${series[i]}</title></rect></g>`).join('')}
    </svg>
    <div class="axis">${[0,6,12,18,23].map(i=>`<span>${i===23?'Jetzt':label(i)}</span>`).join('')}</div>
  </article>`;
}

function spaceList() {
  const spaces=[...state.spaces].sort((a,b)=>b.total-a.total);
  const sum=spaces.reduce((n,s)=>n+(s.total || 0),0);
  return `<article class="distribution">
    <header><h2>Wissensbereiche</h2><button class="light small" data-go="graph">${ICON.graph} Karte</button></header>
    <div class="space-rows">${spaces.map((s,i)=>`<button class="space-jump" data-browse="${esc(s.id)}">
      <span>${esc(s.name)}</span><svg viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">
      <rect width="100" height="6" rx="3" fill="var(--row-line)"/>
      <rect width="${sum?100*(s.total||0)/sum:0}" height="6" rx="3" fill="var(--series-${i%5})"/></svg>
      <b>${s.total||0}</b></button>`).join('') || '<p>Keine aktiven Bereiche</p>'}</div>
  </article>`;
}

function viewHome() {
  const { drive, connected, stats, clients, resources, memory, backups_meta, sync_status, costs } = state;
  const dbTotal = (resources.db_bytes || 0) + (resources.wal_bytes || 0);
  const cacheLimitBytes = (state.cache.limit || 1024) * 1048576;
  const ramUsed = resources.ram_total_bytes ? Math.max(0, resources.ram_total_bytes - resources.ram_available_bytes) : 0;
  return `
    <article class="memory-hero">
      <svg class="tide" viewBox="0 0 760 220" preserveAspectRatio="none" aria-hidden="true">
        ${Array.from({length:44},(_,i)=>`<path d="M-5 ${143+i} C155 ${145-i*3} 210 ${-98+i*8} 390 ${106+i*1.6} S610 ${80-i*4} 770 ${52+i*3.3}" opacity="${.22+.58*Math.pow(Math.sin(i*.14),2)}"/>`).join('')}
      </svg>
      <div class="hero-copy">
        <button data-go="memory" class="hero-total"><b>${stats.total.toLocaleString('de-DE')}</b> Einträge</button>
        <span>in ${state.spaces.length} Wissensbereichen</span>
        <button class="small" data-go="graph">${ICON.graph} Wissenskarte öffnen</button>
      </div>
      <div class="hero-status"><span class="live-dot"></span>${!connected?'Drive nicht verbunden':sync_status.status==='error'?'Sync prüfen':'Drive verbunden'}</div>
      <div class="metrics">
        ${[['drive','Drive-Dateien',drive.count],['log','Lesezugriffe',stats.reads],['clients','KI-Zugänge',clients.length]].map(([key,title,value])=>`<button data-go="${key}"><span>${ICON[key]} ${title}</span><b>${value?.toLocaleString('de-DE')??'–'}</b><i aria-hidden="true">↗</i></button>`).join('')}
      </div>
    </article>
    <div class="grid-2 highlights">${activityChart()}${spaceList()}</div>
    <article class="recent">
      <header><h2>Letzte Aktivität</h2><button class="light small" data-go="log">Zum Verlauf</button></header>
      ${renderEvents(state.events.slice(0,5))}
    </article>
    <div class="grid-2">
      <article>
        <header><h2>${ICON.system}Ressourcen &amp; Speicher</h2><button class="light small" data-go="system">Details</button></header>
        <small>${memory.enabled?"Hybride Suche":"Volltextsuche"} · ${backups_meta.length} Sicherungen · ${fmtEur(costs.total_monthly_eur)} / Monat</small>
        ${meter('Datenbank + WAL (Limit 2 GiB)', dbTotal, 2 * 1073741824, `${fmtBytes(dbTotal)} / 2,00 GiB`)}
        ${meter('Dateicache', state.cache.bytes, Math.max(1, cacheLimitBytes), `${fmtBytes(state.cache.bytes)} / ${state.cache.limit} MiB`)}
        ${meter('Festplatte belegt', resources.disk_used_bytes, resources.disk_total_bytes, `${fmtBytes(resources.disk_free_bytes)} frei`)}
        ${resources.ram_total_bytes ? meter('Server-RAM', ramUsed, resources.ram_total_bytes, `${fmtBytes(ramUsed)} / ${fmtBytes(resources.ram_total_bytes)}`) : `<p><small>Prozess-RAM: ${fmtBytes(resources.process_rss_bytes)} · CPU-Kerne: ${resources.cpu_count}</small></p>`}
      </article>

      <article>
        <header><h2>${ICON.drive}Synchronisation &amp; Sicherung</h2><button class="light small" data-go="drive">Verwalten</button></header>
        <div class="row">
          <div><b>Google Drive</b><small>${connected ? `Status: ${esc(sync_status.status || 'Bereit')} · ${fmtDate(sync_status.at)}` : 'Noch nicht verbunden'}</small></div>
          <button class="small" data-go="drive">${connected ? 'Konfigurieren' : 'Verbinden'}</button>
        </div>
        <div class="row">
          <div><b>Lokales Backup</b><small>${backups_meta.length ? `${esc(backups_meta.at(-1).name)} (${fmtBytes(backups_meta.at(-1).bytes)})` : 'Noch kein Snapshot'}</small></div>
          <button class="light small" data-api="backup">${ICON.shield} Jetzt sichern</button>
        </div>
        <div class="row">
          <div><b>Vektorindex (E5)</b><small>${memory.done} von ${memory.total} Abschnitten · ${memory.loaded ? 'im RAM geladen' : 'entladen'}</small></div>
          <button class="light small" data-go="memory">Einstellungen</button>
        </div>
      </article>
    </div>

    `;
}

function viewGraph(collapsed) {
  const nCount = graphData.nodes.length;
  const eCount = graphData.edges.length;
  const entityMap = new Map();
  for (const n of graphData.nodes) {
    for (const [k, name] of (n.entities || [])) {
      entityMap.set(`${k}:${name}`, `${k === 'project' ? 'Projekt' : 'Person'}: ${name}`);
    }
  }
  const entityOpts = [...entityMap.entries()].sort((a, b) => a[1].localeCompare(b[1], 'de'));
  return `
    <div class="graph-stage" id="graph-stage">
      <canvas id="graph-canvas"></canvas>
      <div class="graph-hud-tl">
        <div class="graph-brand-bar">
          
          <span class="graph-title">Wissenskarte</span>
        </div>
        <div class="graph-legend-tl">
          <div class="graph-legend-title">AKTUALITÄT</div>
          <div class="recency-bar"></div>
          <div id="graph-recency-range">–</div>
          <div class="graph-counts" id="graph-counts">${nCount} · ${eCount}</div>
        </div>
      </div>
      <div class="graph-controls-tr">
        <select id="graph-space" aria-label="Bereich">
          <option value="">Alle Bereiche</option>
          ${state.all_spaces.map(s => `<option value="${esc(s.id)}" ${graphSpace === s.id ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}
        </select>
        <input id="graph-search" aria-label="Wissenskarte durchsuchen" type="search" placeholder="Suchen …">
        <button id="graph-filter-toggle" type="button" class="light small">${ICON.filter} Filter</button>
        <button id="graph-pause" type="button" class="light small">Pause</button>
        <button id="graph-reset" type="button" class="light small">Zentrieren</button>
        <button id="graph-export" type="button" class="light small">${ICON.download} PNG</button>
        <button class="light small icon-only" data-go="reload" type="button" aria-label="Aktualisieren" title="Aktualisieren">${ICON.refresh}</button>
      </div>
      <div id="graph-filters" class="graph-filter-panel" hidden>
        <label>Typ
          <select id="graph-kind">
            <option value="">Alle Typen</option>
            <option value="memory">memory</option>
            <option value="conversation">conversation</option>
            <option value="document">document</option>
            <option value="decision">decision</option>
            <option value="note">note</option>
          </select>
        </label>
        <label>Projekt / Person
          <select id="graph-entity">
            <option value="">Alle</option>
            ${entityOpts.map(([val, lbl]) => `<option value="${esc(val)}">${esc(lbl)}</option>`).join('')}
          </select>
        </label>
        <label>Zeitraum
          <select id="graph-days">
            <option value="0">Gesamter Zeitraum</option>
            <option value="1">Letzte 24 Stunden</option>
            <option value="7">Letzte 7 Tage</option>
            <option value="30">Letzte 30 Tage</option>
          </select>
        </label>
        <label>Abstand
          <input id="graph-spread" type="range" min="0.7" max="2.2" step="0.1" value="1.2">
        </label>
        <label class="check-label">
          <input id="graph-connected" type="checkbox">
          Nur verbundene Knoten
        </label>
      </div>
      <div class="graph-legend-br">
        <button type="button" class="edge-pill" data-edge-toggle="semantic"><span class="edge-dot semantic"></span> semantisch</button>
        <button type="button" class="edge-pill" data-edge-toggle="temporal"><span class="edge-dot temporal"></span> zeitlich</button>
        <button type="button" class="edge-pill" data-edge-toggle="entity"><span class="edge-dot entity"></span> Entität</button>
        <button type="button" class="edge-pill" data-edge-toggle="causal"><span class="edge-dot causal"></span> Begriffe</button>
      </div>
      <div id="graph-tooltip" class="graph-tooltip" hidden></div>
      ${nCount === 0 ? '<div class="graph-empty"><div class="graph-empty-box"><h2>Keine Einträge</h2></div></div>' : ''}
    </div>`;
}

function viewMemory() {
  const m = state.memory;
  const cfg = m.config || {};
  return `
    <article>
      <header><h2>${ICON.memory}Wissensbrowser</h2><span class="badge neutral">${itemsData.total} Einträge</span></header>
      <div class="inline-form">
        <label>Suche<input id="item-q" type="search" value="${esc(itemFilter.q)}" placeholder="Titel oder Text …"></label>
        <label>Bereich<select id="item-space"><option value="">Alle Bereiche</option>${state.all_spaces.map(s => `<option value="${esc(s.id)}" ${itemFilter.space === s.id ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}</select></label>
        <label>Typ<select id="item-kind"><option value="">Alle Typen</option>${['memory', 'decision', 'conversation', 'document', 'note'].map(k => `<option value="${k}" ${itemFilter.kind === k ? 'selected' : ''}>${k}</option>`).join('')}</select></label>
        <button id="item-search-btn" type="button">${ICON.search} Filtern</button>
      </div>
      <div id="items-list" class="mt-12">
        ${itemsData.items.map(it => `<div class="row">
          <div>
            <b>${esc(it.title)}</b>
            <small>${esc(state.spaces.find(s => s.id === it.space)?.name || it.space)} · ${esc(it.kind)} · Rev ${it.rev} · ${esc(it.origin)} · ${fmtDate(it.updated_at)}</small>
            <small class="item-preview">${esc(stripMarkdown(it.preview || ''))}</small>
            ${it.entities.length ? `<div class="chips">${it.entities.map(([k, n]) => `<span class="chip">${esc(k)}: ${esc(n)}</span>`).join('')}</div>` : ''}
          </div>
          <div class="btn-row">
            <button class="light small" data-read-item="${esc(it.id)}">${ICON.eye} Ansehen</button>
            <button class="danger small" data-del-item="${esc(it.id)}" data-rev="${it.rev}" data-origin="${it.origin}">${ICON.trash} Löschen</button>
          </div>
        </div>`).join('') || '<p>Keine Einträge für diesen Filter gefunden.</p>'}
      </div>
    </article>

    <article>
      <h2>${ICON.shield}Offene Löschanfragen (${state.approvals.length})</h2>
      ${state.approvals.map((a, i) => `<div class="row">
        <div><b>${esc(a.title)}</b><small>${esc(a.space)} · Revision ${a.rev} · angefragt von ${esc(a.principal)} am ${fmtDate(a.created)}</small></div>
        <div class="btn-row">
          <button data-vote="${i}" class="danger small">Löschen bestätigen</button>
          <button data-no="${i}" class="light small">Ablehnen</button>
        </div>
      </div>`).join('') || '<p>Keine offenen Löschanfragen.</p>'}
    </article>

    <div class="grid-2">
      <article>
        <h2>${ICON.search}Suchverfahren &amp; Schwellenwerte</h2>
        <form id="memory">
          <label>Suchmodus
            <select name="mode">
              <option value="text" ${!m.enabled ? 'selected' : ''}>Nur Volltext (FTS5, minimaler RAM)</option>
              <option value="local" ${m.enabled ? 'selected' : ''}>Volltext + lokale Ähnlichkeitssuche (E5, 135 MB)</option>
            </select>
          </label>
          <div class="form-grid">
            ${field('Min. Kosinus-Ähnlichkeit (0.50–0.98)', 'min_similarity', 'number', cfg.min_similarity ?? 0.78, 'step="0.01" min="0.50" max="0.98" required')}
            ${field('Unsicherheitsschwelle (0.50–0.99)', 'uncertain_threshold', 'number', cfg.uncertain_threshold ?? 0.81, 'step="0.01" min="0.50" max="0.99" required')}
            ${field('Auto-RAM-Entladung nach Sek. (0 = aus)', 'idle_unload_sec', 'number', cfg.idle_unload_sec ?? 900, 'min="0" max="86400" required')}
            ${field('Index-Stapelgröße (1–64)', 'batch_limit', 'number', cfg.batch_limit ?? 16, 'min="1" max="64" required')}
          </div>
          <button type="submit">Such-Einstellungen speichern</button>
        </form>
      </article>

      <article>
        <h2>${ICON.system}Vektorindex &amp; Cache-Telemetrie</h2>
        ${meter('Indexierungsfortschritt', m.done, Math.max(1, m.total), `${m.done} / ${m.total} Abschnitte`)}
        <p>Status: <b>${m.enabled ? (m.error ? esc(m.error) : m.loaded ? 'E5-Modell geladen' : 'Bereit (im Leerlauf entladen)') : 'Deaktiviert'}</b></p>
        <p><small>Query-Cache: ${m.query_cache_size || 0} Einträge (${m.cache_hits || 0} Treffer / ${m.cache_misses || 0} Misses) · Vektor-Cache: ${m.vector_cache_spaces || 0} Bereich(e)</small></p>
        <div class="btn-row">
          <button data-api="memory-index" ${!m.enabled ? 'disabled' : ''}>Jetzt indizieren</button>
          <button class="light" data-api="memory-unload" ${!m.loaded ? 'disabled' : ''}>Modell aus RAM entladen</button>
        </div>
      </article>
    </div>`;
}

function viewDrive() {
  const { drive, connected, spaces, sync, sync_status, cache, backup_export } = state;
  if (!connected) {
    return `<article>
      <h2>${ICON.drive}Mit Google Drive verbinden</h2>
      <p>Aktiviere einmalig die <b>Google Drive API</b> in Google Cloud, richte den OAuth-Zustimmungsbildschirm ein und erstelle einen Webclient mit exakt dieser Weiterleitungsadresse:</p>
      <div class="code-box">${esc(state.callback)}</div>
      <div class="btn-row">
        <button class="light small" type="button" data-copy="${esc(state.callback)}">${ICON.copy} Callback-URL kopieren</button>
        <a class="link-btn" href="https://console.cloud.google.com/auth/clients" target="_blank" rel="noopener">Google Cloud öffnen ${ICON.ext}</a>
      </div>
      <p><small>Berechtigungen: <code>drive.readonly</code> für Quellordner und <code>drive.file</code> für das verschlüsselte SYN-Archiv. Deine 5 TB Google Drive bleiben im Original unangetastet.</small></p>
      <form id="google">
        ${field('OAuth Client-ID', 'client_id', 'text', '', 'required')}
        ${field('OAuth Client-Secret', 'client_secret', 'password', '', 'required')}
        <button type="submit">Mit Google anmelden</button>
      </form>
    </article>`;
  }

  return `
    <article>
      <header>
        <h2>${ICON.drive}Archiv, Quellordner &amp; Synchronisation</h2>
        <span class="badge ${sync_status.status === 'error' ? 'danger' : ''}"><span class="live-dot"></span>${esc(sync_status.status || 'Bereit')}</span>
      </header>
      <form id="drive-config">
        <label>Quellordner-ID (optional)
          <div class="input-action">
            <input id="drive-source-input" name="source" value="${esc(sync.source || '')}" placeholder="Ordner-ID oder rechts auswählen">
            <button type="button" class="light small" data-pick-folder="drive-source-input">${ICON.folder} Ordner wählen</button>
          </div>
        </label>
        <label>Archivordner-ID (leer = automatisch „SYN Archive“ erstellen)
          <div class="input-action">
            <input id="drive-archive-input" name="archive" value="${esc(sync.archive || '')}" placeholder="Leer lassen für automatische Erstellung">
            <button type="button" class="light small" data-pick-folder="drive-archive-input">${ICON.folder} Ordner wählen</button>
          </div>
        </label>
        <div class="form-grid">
          <label>Ziel-Wissensbereich
            <select name="space">${spaces.map(s => `<option value="${esc(s.id)}" ${sync.space === s.id ? 'selected' : ''}>${esc(s.name)} (${esc(s.id)})</option>`).join('')}</select>
          </label>
          ${field('Sync-Intervall (Sekunden, 30–3600)', 'interval_sec', 'number', sync.interval_sec || 60, 'min="30" max="3600" required')}
        </div>
        <label class="check-label">
          <input type="checkbox" name="backup_to_drive" value="1" ${sync.backup_to_drive ? 'checked' : ''}>
          Verschlüsselte Backups automatisch im Drive-Archiv speichern
        </label>
        <label class="check-label">
          <input type="checkbox" name="keep_other_folders" value="1" checked>
          Quellordner anderer Wissensbereiche beibehalten
        </label>
        <div class="btn-row">
          <button type="submit">Einstellungen speichern</button>
          <button type="button" class="light" data-api="sync">${ICON.refresh} Jetzt synchronisieren</button>
          <button type="button" class="light" data-api="retry">Fehler wiederholen (${state.failed})</button>
          <button type="button" class="light" data-api="restore">Aus Archiv importieren</button>
        </div>
      </form>
      <p><small>Letzter Lauf: ${fmtDate(sync_status.at)} · ${sync_status.skipped || 0} übersprungen · ${state.failed} fehlgeschlagen${backup_export.last_uploaded ? ` · Letzter Backup-Export: ${esc(backup_export.last_uploaded)} (${fmtDate(backup_export.at)})` : ''}</small></p>
    </article>

    <div class="grid-2">
      <article>
        <h2>${ICON.memory}Dateicache (verschlüsselt)</h2>
        ${meter('Cache-Belegung', cache.bytes, Math.max(1, cache.limit * 1048576), `${fmtBytes(cache.bytes)} / ${cache.limit} MiB`)}
        <p><small>${cache.files} Dateien im Cache · ${fmtBytes(cache.free)} auf SSD frei (4 GiB Sicherheitsreserve aktiv)</small></p>
        <form id="cache">
          ${field('Cache-Limit in MiB (0–15360)', 'mib', 'number', cache.limit, 'min="0" max="15360" required')}
          <div class="btn-row">
            <button type="submit">Limit speichern</button>
            <button type="button" class="light" data-api="cache-clear">Cache leeren</button>
          </div>
        </form>
      </article>

      <article>
        <h2>${ICON.shield}Google-Konto</h2><p>Letzter Abruf · ${fmtDate(drive.at)}</p>
        <div class="btn-row">
          <button type="button" data-api="refresh">${ICON.refresh} Dateibestand aktualisieren</button>
          <button type="button" class="light" data-api="backup-export">${ICON.upload} Backup jetzt nach Drive senden</button>
          <button type="button" class="danger" data-api="disconnect">Konto trennen</button>
        </div>
      </article>
    </div>

    <article class="inventory">
      <details id="inventory">
        <summary>${ICON.folder}<b>Dateibestand</b><span class="badge neutral">${drive.count?.toLocaleString('de-DE') ?? '–'} Dateien</span></summary>
        <p><small>Suche in den ${(drive.files || []).length} zuletzt geänderten Dateien · Stand ${fmtDate(drive.at)}</small></p>
        <input id="file-query" type="search" aria-label="Dateinamen suchen" placeholder="Dateinamen suchen …">
        <div id="file-list"></div>
        <div class="file-pages">
          <button type="button" class="light small" data-file-step="-1">Zurück</button>
          <small id="file-range" aria-live="polite"></small>
          <button type="button" class="light small" data-file-step="1">Weiter</button>
        </div>
      </details>
    </article>`;
}

function bindInventory() {
  const panel = $('#inventory');
  if (!panel) return;
  const query = $('#file-query');
  const buttons = panel.querySelectorAll('[data-file-step]');
  let offset = 0;
  const size = 20;
  function show() {
    const term = query.value.trim().toLocaleLowerCase('de');
    const files = (state.drive.files || []).filter(f => f.name.toLocaleLowerCase('de').includes(term));
    const end = Math.min(offset + size, files.length);
    $('#file-list').innerHTML = files.slice(offset, end).map(f => `<div class="row">
      <div><b>${esc(f.name)}</b><small>${esc(f.mimeType || '')}${f.size ? ' · ' + fmtBytes(f.size) : ''}</small></div>
      <small>${fmtDate(Date.parse(f.modifiedTime) / 1000)}</small>
    </div>`).join('') || '<p>Keine Dateien gefunden.</p>';
    $('#file-range').textContent = files.length ? `${offset + 1}–${end} von ${files.length}` : '0 Treffer';
    buttons[0].disabled = offset === 0;
    buttons[1].disabled = end === files.length;
  }
  panel.ontoggle = () => { if (panel.open) show(); };
  query.oninput = () => { offset = 0; show(); };
  buttons.forEach(b => b.onclick = () => { offset += size * Number(b.dataset.fileStep); show(); });
}

function viewClients() {
  const { clients, spaces, all_spaces, oauth_clients } = state;
  const mcpUrl = `${state.origin}/mcp`;
  const wellKnown = `${state.origin}/.well-known/oauth-protected-resource`;
  const snippetText = snippetsCache ? (snippetsCache[activeSnippet] || '') : 'Wird geladen …';

  return `
    <article>
      <details><summary><b>Verbindung einrichten</b> · MCP und OAuth 2.1</summary>
      <div class="grid-2">
        <div>
          <small>Streamable HTTP MCP-Endpunkt</small>
          <div class="code-box">${esc(mcpUrl)}</div>
          <button class="light small" type="button" data-copy="${esc(mcpUrl)}">${ICON.copy} MCP-URL kopieren</button>
        </div>
        <div>
          <small>OAuth 2.1 Discovery (ChatGPT / Claude Connectors)</small>
          <div class="code-box">${esc(wellKnown)}</div>
          <button class="light small" type="button" data-copy="${esc(wellKnown)}">${ICON.copy} OAuth-URL kopieren</button>
        </div>
      </div>
      </details>
    </article>



    <article>
      <h2>${ICON.shield}Aktive Zugänge (${clients.length})</h2>
      ${clients.map(c => `<div class="row client-entry">
        <div>
          <b>${esc(c.label)}</b>
          <span class="badge ${c.auth_type === 'oauth' ? 'warn' : 'neutral'}">${c.auth_type === 'oauth' ? 'OAuth 2.1' : 'Bearer-Schlüssel'}</span>
          <small>Zuletzt genutzt: ${fmtDate(c.last_used)}</small>
          <div class="chips">
            ${(c.grants || []).map(g => `<span class="chip">${esc(g.space)} · ${esc(ROLES_DE[g.role] || g.role)}<button type="button" title="Bereichsrecht entfernen" data-ungrant="${esc(c.principal)}" data-space="${esc(g.space)}">×</button></span>`).join('') || '<span class="badge danger">Keine Bereichsrechte</span>'}
          </div>
          <details class="permissions">
            <summary>Rechte bearbeiten</summary>
            <small>ID · ${esc(c.principal)}</small>
          <form class="inline-form grant-form" data-principal="${esc(c.principal)}">
            <label>Wissensbereich<select name="space">${spaces.map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('')}</select></label>
            <label>Rolle<select name="role"><option value="reader">Lesen</option><option value="writer" selected>Lesen &amp; Schreiben</option><option value="owner">Eigentümer</option></select></label>
            <button class="light small" type="submit">Recht speichern</button>
          </form>
          ${spaces.some(s => !c.grants?.some(g => g.space === s.id)) ? `<button type="button" class="light small" data-fill-grants="${esc(c.principal)}">Fehlende aktive Bereiche freigeben</button>` : ''}
          </details>
        </div>
        <div class="btn-row">
          ${c.has_api_key ? `<button class="light small" data-id="${esc(c.principal)}" data-act="rotate">Schlüssel rotieren</button>` : ''}
          <button class="danger small" data-act="revoke" data-id="${esc(c.principal)}">Sperren</button>
        </div>
      </div>`).join('') || '<p>Noch keine KI-Clients angelegt.</p>'}
    </article>

    <div class="grid-2">
      <article>
        <h2>${ICON.plus}Neuen Bearer-Zugang erstellen</h2>
        <form id="client">
          ${field('Name des Clients (z. B. Claude Code, Gemini, Codex)', 'label', 'text', '', 'required')}
          <label>Start-Wissensbereich<select name="space">${spaces.map(s => `<option value="${esc(s.id)}">${esc(s.name)} (${esc(s.id)})</option>`).join('')}</select></label>
          <label>Berechtigung<select name="role"><option value="reader">Lesen (reader)</option><option value="writer" selected>Lesen &amp; Schreiben (writer)</option><option value="owner">Eigentümer mit Löschanfragen (owner)</option></select></label>
          <button type="submit">Schlüssel einmalig erzeugen</button>
        </form>
      </article>

      <article>
        <h2>${ICON.folder}Wissensbereiche verwalten (${all_spaces.length})</h2>
        <form id="space" class="inline-form">
          ${field('Neuer Bereichsname', 'name', 'text', '', 'required')}
          <button type="submit">Bereich anlegen</button>
        </form>
        <div class="mt-12">
          ${all_spaces.map(s => `<div class="row">
            <div>
              <b>${esc(s.name)}</b> <span class="badge ${s.enabled ? '' : 'neutral'}">${s.enabled ? 'Aktiv' : 'Pausiert'}</span>
              <small>ID: ${esc(s.id)}${s.drive_folder ? ` · Drive-Ordner: ${esc(s.drive_folder)}` : ''}</small>
            </div>
            <div class="btn-row">
              ${state.connected ? `<button class="light small" type="button" data-space-folder="${esc(s.id)}">${ICON.folder} Drive-Ordner</button>` : ''}
              <button class="light small" type="button" data-space-rename="${esc(s.id)}" data-current-name="${esc(s.name)}">Umbenennen</button>
              <button class="light small" type="button" data-space-toggle="${esc(s.id)}" data-next-enabled="${s.enabled ? '0' : '1'}">${s.enabled ? 'Pausieren' : 'Aktivieren'}</button>
            </div>
          </div>`).join('')}
        </div>
      </article>
    </div>

    ${oauth_clients.length ? `<article>
      <h2>${ICON.shield}Registrierte OAuth-2.1-Anwendungen (${oauth_clients.length})</h2>
      ${oauth_clients.map(oc => `<div class="row">
        <div><b>${esc(oc.client_name)}</b><small>${esc(oc.client_id)} · registriert ${fmtDate(oc.created_at)}</small></div>
        <button class="danger small" data-oauth-revoke="${esc(oc.client_id)}">OAuth-Client entfernen</button>
      </div>`).join('')}
    </article>` : ''}

    <article>
      <header><h2>${ICON.clients}Client-Einrichtung</h2><button class="light small" type="button" data-copy-snippet="1">${ICON.copy} Kopieren</button></header>
      <div class="tabs">
        ${Object.entries(SNIPPET_LABELS).map(([k, lbl]) => `<button type="button" class="tab ${activeSnippet === k ? 'on' : ''}" data-snippet="${k}">${esc(lbl)}</button>`).join('')}
      </div>
      <pre id="snippet-box">${esc(snippetText)}</pre>
    </article>`;
}

function viewSystem() {
  const { resources, costs, backups_meta, backup_info, update, sessions, activity_retention } = state;
  const loadStr = resources.load_avg && resources.load_avg.length ? resources.load_avg.join(' / ') : 'n/v';
  return `
    <div class="grid-2">
      <article>
        <h2>${ICON.system}Server-Ressourcen &amp; Speicher</h2>
        <div class="row"><div><b>SYN Version &amp; Laufzeit</b><small>v${esc(resources.version)} · Python ${esc(resources.python)} · ${esc(resources.platform)}${resources.in_docker ? ' (Docker)' : ''}</small></div><span class="badge neutral">${resources.cpu_count} vCPU · Load ${esc(loadStr)}</span></div>
        <div class="row"><div><b>Prozess-RAM (RSS)</b><small>${resources.ram_total_bytes ? `Server frei: ${fmtBytes(resources.ram_available_bytes)} von ${fmtBytes(resources.ram_total_bytes)}` : 'Systemspeicher nur unter Linux sichtbar'}</small></div><b>${fmtBytes(resources.process_rss_bytes)}</b></div>
        <div class="row"><div><b>SQLite DB + WAL</b><small>${fmtBytes(resources.db_bytes)} DB · ${fmtBytes(resources.wal_bytes)} WAL</small></div><b>${fmtBytes(resources.db_bytes + resources.wal_bytes)}</b></div>
        <div class="row"><div><b>Dateicache / Backups / E5-Modell</b><small>Cache ${fmtBytes(resources.cache_bytes)} · Backups ${fmtBytes(resources.backup_bytes)} · E5 ${fmtBytes(resources.model_bytes)}</small></div><b>${fmtBytes(resources.cache_bytes + resources.backup_bytes + resources.model_bytes)}</b></div>
        <div class="row"><div><b>SSD Speicher</b><small>Gesamt ${fmtBytes(resources.disk_total_bytes)}</small></div><b>${fmtBytes(resources.disk_free_bytes)} frei</b></div>
      </article>

      <article>
        <h2>${ICON.coins}Monatliche Kosten</h2>
        <form id="costs">
          <div class="form-grid">
            ${field('Hetzner-Server (EUR/Monat)', 'server_monthly_eur', 'number', costs.server_monthly_eur, 'step="0.01" min="0" required')}
            ${field('Google Drive 5 TB (EUR/Monat)', 'drive_monthly_eur', 'number', costs.drive_monthly_eur, 'step="0.01" min="0" required')}
            ${field('Sonstiges (EUR/Monat)', 'other_monthly_eur', 'number', costs.other_monthly_eur, 'step="0.01" min="0" required')}
          </div>
          ${field('Notiz', 'note', 'text', costs.note || '', 'maxlength="300"')}
          <div class="row"><div><b>Summe pro Monat</b><small>Embeddings &amp; Volltext lokal: 0,00 €</small></div><b>${fmtEur(costs.total_monthly_eur)}</b></div>
          <button type="submit">Kosten speichern</button>
        </form>
      </article>
    </div>

    <article>
      <header>
        <h2>${ICON.shield}Datensicherung</h2>
        <div class="btn-row mt-0">
          <button class="small" data-api="backup">Jetzt sichern</button>
          ${state.connected ? `<button class="light small" data-api="backup-export">${ICON.upload} Nach Drive exportieren</button>` : ''}
        </div>
      </header>
      ${backup_info.error ? `<p class="err">Fehler: ${esc(backup_info.error)}</p>` : ''}
      ${backups_meta.slice().reverse().map(b => `<div class="row">
        <div><b>${esc(b.name)}</b><small>${fmtDate(b.mtime)} · ${fmtBytes(b.bytes)}</small></div>
        <div class="btn-row">
          <button class="light small" data-verify-backup="${esc(b.name)}">Integrität prüfen</button>
          <a class="link-btn" href="/api/backup-file?name=${encodeURIComponent(b.name)}" download>${ICON.download} Herunterladen</a>
        </div>
      </div>`).join('') || '<p>Noch keine lokalen Sicherungen vorhanden.</p>'}
      <h3>Wiederherstellung per CLI (bei gestopptem Dienst)</h3>
      <div class="code-box">python -m syn.backup data/archive.key data/backups/${esc(backups_meta.at(-1)?.name || 'sicherung.bak')} data/wiederhergestellt.db</div>
    </article>

    <div class="grid-2">
      <article>
        <h2>${ICON.update}Updates &amp; Rollback-Schutz</h2>
        <p>Aktuelle Version: <b>v${esc(update.current_version)}</b> · Status: <b>${esc(update.status)}</b></p>
        <p><small>Letzte Prüfung: ${fmtDate(update.last_check)}</small></p>
        <form id="update-config">
          <label>Update-Modus
            <select name="mode">
              <option value="manual" ${update.mode === 'manual' ? 'selected' : ''}>Manuell (empfohlen vor Freigabe)</option>
              <option value="auto" ${update.mode === 'auto' ? 'selected' : ''}>Automatisch via scripts/update.sh mit Vorab-Backup</option>
            </select>
          </label>
          ${field('Optionale HTTPS Release-JSON-URL', 'release_url', 'url', update.release_url || '', 'placeholder="https://api.github.com/repos/.../releases/latest"')}
          <label class="check-label">
            <input type="checkbox" name="auto_backup" value="1" ${update.auto_backup ? 'checked' : ''}>
            Vor jedem Update automatisch verschlüsseltes Rollback-Backup erstellen und prüfen
          </label>
          <div class="btn-row">
            <button type="submit">Update-Einstellungen speichern</button>
            <button type="button" class="light" data-api="update-check">Jetzt prüfen</button>
            <button type="button" class="light" data-api="update-prepare">Vorab-Backup prüfen</button>
          </div>
        </form>
      </article>

      <article>
        <h2>${ICON.shield}Sicherheit &amp; Sitzungen</h2>
        <p>Archiv, Cache und Sicherungen sind verschlüsselt. Die aktive SQLite-Datenbank liegt im Klartext auf dem Server.</p>
        <h3>Aktive Admin-Sitzungen (${sessions.length})</h3>
        ${sessions.map(s => `<div class="row"><div><b>Sitzung ${esc(s.id)}…</b><small>${esc(s.label || 'Browser')} · zuletzt ${fmtDate(s.last_seen)}</small></div><small>bis ${fmtDate(s.expires_at)}</small></div>`).join('')}
        <div class="btn-row">
          <button class="light small" type="button" data-api="sessions-revoke">Andere Sitzungen abmelden</button>
        </div>
        <h3>Verlauf-Aufbewahrung</h3>
        <form id="activity-prune" class="inline-form">
          ${field('Max. Ereignisse', 'max_rows', 'number', activity_retention.max_rows || 5000, 'min="200" max="100000" required')}
          ${field('Max. Alter (Tage)', 'max_age_days', 'number', activity_retention.max_age_days || 90, 'min="1" max="3650" required')}
          <button class="light small" type="submit">Speichern &amp; bereinigen</button>
        </form>
        <h3>Admin-Passwort ändern</h3>
        <form id="password">
          ${field('Aktuelles Passwort', 'old', 'password', '', 'required autocomplete="current-password"')}
          ${field('Neues Passwort (mindestens 16 Zeichen)', 'new', 'password', '', 'required minlength="16" autocomplete="new-password"')}
          <button type="submit">Passwort ändern</button>
        </form>
      </article>
    </div>`;
}

function viewLog() {
  return `<article>
    <h2>${ICON.log}Aktivität (${state.events.length})</h2>
    <div class="inline-form">
      <label>Nach Titel oder Zugang filtern<input id="filter" type="search" placeholder="Suchbegriff …"></label>
      <label>Aktion<select id="filter-action"><option value="">Alle Aktionen</option>${Object.entries(ACTIONS).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select></label>
    </div>
    <div id="events" class="mt-12">${renderEvents(state.events)}</div>
  </article>`;
}

function currentView(page) {
  if (page === 'graph') return viewGraph();
  if (page === 'memory') return viewMemory();
  if (page === 'drive') return viewDrive();
  if (page === 'clients') return viewClients();
  if (page === 'system') return viewSystem();
  if (page === 'log') return viewLog();
  return viewHome();
}

async function loadItems() {
  const qs = new URLSearchParams();
  if (itemFilter.space) qs.set('space', itemFilter.space);
  if (itemFilter.kind) qs.set('kind', itemFilter.kind);
  if (itemFilter.q) qs.set('q', itemFilter.q);
  itemsData = await api('items?' + qs.toString());
}

async function loadGraph() {
  const qs = new URLSearchParams({ limit: '250' });
  if (graphSpace) qs.set('space', graphSpace);
  graphData = await api('graph?' + qs.toString());
}

async function loadSnippets() {
  const space = state.spaces.find(s => s.id === 'project')?.id || state.spaces[0]?.id || 'project';
  snippetsCache = await api('snippets?space=' + encodeURIComponent(space));
}

function renderModalBody() {
  if (!currentModalItem) return;
  const bodyEl = $('#item-body');
  const btnMd = $('#item-mode-md');
  const btnRaw = $('#item-mode-raw');
  if (btnMd) btnMd.classList.toggle('on', itemViewMode === 'md');
  if (btnRaw) btnRaw.classList.toggle('on', itemViewMode === 'raw');

  if (itemViewMode === 'raw') {
    bodyEl.innerHTML = (currentModalItem.chunks || []).map(c =>
      `<div class="chunk-box"><div class="chunk-loc">${esc(c.locator)}</div><pre class="chunk-raw">${esc(c.body)}</pre></div>`
    ).join('') || '<p class="muted">Keine Abschnitte vorhanden.</p>';
    return;
  }

  const stitched = stitchChunks(currentModalItem.chunks);
  bodyEl.innerHTML = stitched.sections.map(sec =>
    `<div class="md-section">${sec.label ? `<div class="md-section-label">${esc(sec.label)}</div>` : ''}<div class="md-view">${renderMarkdown(sec.text)}</div></div>`
  ).join('') || '<p class="muted">Kein Inhalt vorhanden.</p>';
}

async function openItemModal(itemId) {
  try {
    const item = await api('item-read', { id: itemId });
    currentModalItem = item;
    itemViewMode = 'md';
    $('#item-title').textContent = item.title;
    $('#item-meta').innerHTML = [
      `<span class="meta-pill">${esc(item.space)}</span>`,
      `<span class="meta-pill">${esc(item.kind)}</span>`,
      `<span class="meta-pill">Rev ${esc(item.rev)}</span>`,
      `<span class="meta-pill">${esc(item.source)}</span>`,
      `<span class="meta-pill">${esc(fmtDate(item.updated_at))}</span>`,
    ].join('');
    $('#move-entry')?.remove();
    const targets = state.spaces.filter(s => s.id !== item.space);
    if (item.origin === 'syn' && targets.length) {
      const form = document.createElement('form');
      form.id = 'move-entry';
      form.className = 'btn-row';
      form.innerHTML = `<label>Zielbereich<select name="target">${targets.map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('')}</select></label>
        <button type="submit" class="light">Verschieben</button>`;
      $('#item-meta').after(form);
      form.onsubmit = e => {
        e.preventDefault();
        const select = form.elements.namedItem('target');
        if (!confirm(`„${item.title}“ nach „${select.selectedOptions[0].textContent}“ verschieben? Danach gelten die Rechte des Zielbereichs.`)) return;
        $('#item-dialog').close();
        run(null, 'item-move', {id:item.id, rev:item.rev, target:select.value});
      };
    }
    const entEl = $('#item-entities');
    const ents = item.entities || [];
    entEl.hidden = ents.length === 0;
    entEl.innerHTML = ents.map(([k, n]) => `<span class="chip">${esc(k === 'project' ? 'Projekt' : 'Person')}: ${esc(n)}</span>`).join('');
    renderModalBody();
    const dlg = $('#item-dialog');
    dlg.showModal();
    const scroller = dlg.querySelector('.dialog-scroll');
    if (scroller) scroller.scrollTop = 0;
  } catch (err) {
    note(err.message);
  }
}

async function render() {
  try {
    if (window.SynGraph) window.SynGraph.stop();
    state = await api('state');
    let page = location.hash.slice(1);
    if (page === 'google-error') note('Google-Anmeldung fehlgeschlagen. OAuth-Einstellungen und Callback-URL prüfen.');
    if (page === 'account') page = 'system';
    if (!Object.hasOwn(PAGES, page)) page = 'home';

    if (page === 'graph') await loadGraph();
    if (page === 'memory') await loadItems();
    if (page === 'clients' && !snippetsCache) await loadSnippets();


    const collapsed = isSidebarCollapsed();
    root.classList.toggle('nav-collapsed', collapsed);
    root.innerHTML = `<aside>
      <div class="brand">
        <button class="light small sidebar-toggle" type="button" data-toggle-sidebar="1" aria-label="Menü umschalten" aria-expanded="${String(!collapsed)}" title="Menü ein-/ausblenden (Strg+B)">${ICON.sidebar}</button>
      </div>
      <nav aria-label="Hauptnavigation">
        ${Object.entries(PAGES).map(([id, label]) => `${id==='drive'?'<hr class="nav-break">':''}<a ${id===page?'aria-current="page"':''} class="${id === page ? 'on' : ''}" href="#${id}" title="${esc(label)}" aria-label="${esc(label)}">${ICON[id] || ''}<span>${label}</span></a>`).join('')}
      </nav>
      <footer>
        <div class="user-bar">
          <span><b>${esc(state.login)}</b></span>
          <button data-api="logout" class="light small" type="button" title="Abmelden">${ICON.logout}</button>
        </div>
      </footer>
    </aside>
    <section data-page="${page}" class="${page === 'graph' ? 'page-graph' : ''}">
      ${page === 'graph' ? '' : `<header class="page-head">
        <div class="page-title-group">
          
          <h1>${PAGES[page]}</h1>
        </div>
        <button class="light small" data-go="reload" type="button">${ICON.refresh} Aktualisieren</button>
      </header>`}
      <div class="view-shell">${page === 'graph' ? viewGraph(collapsed) : currentView(page)}</div>
    </section>`;

    bindInventory();
    if ($('#graph-stage') && window.SynGraph) {
      window.SynGraph.mount($('#graph-stage'), graphData, openItemModal);
      $('#graph-space').onchange = async e => {
        graphSpace = e.target.value;
        await render();
      };
    }
    if ($('#filter')) {
      const applyFilter = () => {
        const q = ($('#filter').value || '').toLowerCase();
        const act = $('#filter-action').value;
        $('#events').innerHTML = renderEvents(state.events.filter(x =>
          (!act || x.action === act) &&
          [x.title, x.actor, ACTIONS[x.action] || x.action].join(' ').toLowerCase().includes(q)
        ));
      };
      $('#filter').oninput = applyFilter;
      $('#filter-action').onchange = applyFilter;
    }
    if ($('#item-search-btn')) {
      $('#item-search-btn').onclick = async () => {
        itemFilter.q = $('#item-q').value.trim();
        itemFilter.space = $('#item-space').value;
        itemFilter.kind = $('#item-kind').value;
        await render();
      };
    }
    enhanceSelects(root);
  } catch (e) {
    if (state) note(e.message);
  }
}

async function openFolderPicker(parentId = 'root') {
  const dlg = $('#folder-dialog');
  if (!dlg.open) dlg.showModal();
  $('#folder-path').textContent = 'Ordner werden aus Google Drive geladen …';
  $('#folder-list').innerHTML = '';
  try {
    const res = await api('drive-folders?parent=' + encodeURIComponent(parentId));
    folderPicker.current = res.current;
    folderPicker.folders = res.folders || [];
    $('#folder-path').textContent = `Aktueller Ordner: ${res.current.name} (${res.current.id})`;
    $('#folder-up').disabled = res.current.id === 'root';
    $('#folder-list').innerHTML = folderPicker.folders.map(f => `<div class="row">
      <div><b>${esc(f.name)}</b><small>${esc(f.id)}</small></div>
      <div class="btn-row">
        <button type="button" class="light small" data-folder-open="${esc(f.id)}">Öffnen</button>
        <button type="button" class="small" data-folder-choose="${esc(f.id)}">Wählen</button>
      </div>
    </div>`).join('') || '<p>Keine Unterordner in diesem Verzeichnis.</p>';
  } catch (e) {
    $('#folder-path').textContent = 'Fehler: ' + e.message;
  }
}

async function applyPickedFolder(folderId) {
  $('#folder-dialog').close();
  if (folderPicker.targetInput) {
    const inp = document.getElementById(folderPicker.targetInput);
    if (inp) inp.value = folderId === 'root' ? '' : folderId;
    note('Ordner-ID übernommen. Jetzt speichern.');
  } else if (folderPicker.targetSpace) {
    try {
      await api('space', { action: 'folder', id: folderPicker.targetSpace, folder: folderId === 'root' ? '' : folderId });
      note('Drive-Ordner dem Bereich zugeordnet.');
      await render();
    } catch (e) {
      note(e.message);
    }
  }
}

async function run(button, action, data) {
  if (button) button.disabled = true;
  try {
    const result = await api(action, data);
    if (result.url) {
      location.assign(result.url);
      return;
    }
    if (action === 'logout' || action === 'password') {
      login();
      return;
    }
    if (action === 'backup-verify') {
      note(`Backup ${result.name} intakt (Schema v${result.user_version}, ${result.live_items} aktive Einträge).`);
      return;
    }
    if (action === 'backup-export') {
      note(`Backup ${result.uploaded} verschlüsselt nach Google Drive exportiert.`);
    }
    if (action === 'update-prepare') {
      note(`Rollback-Backup ${result.backup} erstellt und verifiziert.`);
    }
    if (action === 'update-check') {
      note(result.status || 'Update-Prüfung abgeschlossen.');
    }
    if (action === 'restore') {
      note(`${result.restored} Erinnerung(en) aus dem Drive-Archiv importiert.`);
    }
    if (action === 'memory-index') {
      note(`${result.indexed} Abschnitt(e) neu indiziert.`);
    }
    await render();
    if (result.token) {
      $('#token').textContent = result.token;
      $('#token-dialog').showModal();
    }
  } catch (e) {
    note(e.message);
  } finally {
    if (button) button.disabled = false;
  }
}

root.onsubmit = e => {
  e.preventDefault();
  const form = e.target;
  const btn = form.querySelector('button[type="submit"], button');
  if (form.classList.contains('grant-form')) {
    const fd = Object.fromEntries(new FormData(form));
    run(btn, 'client', { action: 'grant', principal: form.dataset.principal, space: fd.space, role: fd.role });
    return;
  }
  const fd = Object.fromEntries(new FormData(form));
  if (form.id === 'drive-config') {
    fd.backup_to_drive = form.querySelector('[name="backup_to_drive"]').checked;
    fd.keep_other_folders = form.querySelector('[name="keep_other_folders"]').checked;
    fd.interval_sec = Number(fd.interval_sec || 60);
  } else if (form.id === 'update-config') {
    fd.auto_backup = form.querySelector('[name="auto_backup"]').checked;
  } else if (form.id === 'client' || form.id === 'space') {
    fd.action = 'create';
  }
  run(btn, form.id, fd);
};

root.onclick = async e => {
  const b = e.target.closest('button');
  if (!b) return;
  const d = b.dataset;
  if (d.toggleSidebar) {
    setSidebarCollapsed(!root.classList.contains('nav-collapsed'));
    return;
  }
  if (d.copy) {
    copyText(d.copy);
    return;
  }
  if (d.copySnippet) {
    copyText($('#snippet-box')?.textContent || '', 'Client-Konfiguration kopiert');
    return;
  }
  if (d.snippet) {
    activeSnippet = d.snippet;
    await render();
    return;
  }
  if (d.pickFolder) {
    folderPicker.targetInput = d.pickFolder;
    folderPicker.targetSpace = null;
    await openFolderPicker('root');
    return;
  }
  if (d.spaceFolder) {
    folderPicker.targetInput = null;
    folderPicker.targetSpace = d.spaceFolder;
    await openFolderPicker('root');
    return;
  }
  if (d.spaceRename) {
    const next = prompt('Neuer Name für den Wissensbereich:', d.currentName || '');
    if (next && next.trim()) run(b, 'space', { action: 'rename', id: d.spaceRename, name: next.trim() });
    return;
  }
  if (d.fillGrants) {
    const client = state.clients.find(c => c.principal === d.fillGrants);
    const missing = state.spaces.filter(s => !client.grants.some(g => g.space === s.id));
    if (confirm(`Lesen & Schreiben für ${client.label} ergänzen?\n${missing.map(s => s.name).join(', ')}`)) {
      run(b, 'client', { action: 'grant_missing', principal: d.fillGrants });
    }
    return;
  }
  if (d.spaceToggle) {
    run(b, 'space', { action: 'toggle', id: d.spaceToggle, enabled: d.nextEnabled === '1' });
    return;
  }
  if (d.ungrant) {
    if (confirm(`Bereichsrecht für „${d.space}“ wirklich entfernen?`)) {
      run(b, 'client', { action: 'ungrant', principal: d.ungrant, space: d.space });
    }
    return;
  }
  if (d.oauthRevoke) {
    if (confirm('OAuth-Client und alle zugehörigen Zugänge sofort entfernen?')) {
      run(b, 'oauth-revoke', { client_id: d.oauthRevoke });
    }
    return;
  }
  if (d.verifyBackup) {
    run(b, 'backup-verify', { name: d.verifyBackup });
    return;
  }
  if (d.readItem) {
    await openItemModal(d.readItem);
    return;
  }
  if (d.delItem) {
    if (confirm(d.origin==='syn' ? 'Eintrag dauerhaft löschen und Archivbereinigung vormerken?' : 'Drive-Quelle aus dem Index entfernen?')) {
      run(b, 'item-delete', { id: d.delItem, rev:Number(d.rev) });
    }
    return;
  }
  if (d.vote !== undefined || d.no !== undefined) {
    const approve = d.vote !== undefined;
    const { principal, request_id } = state.approvals[Number(d.vote ?? d.no)];
    if (!approve || confirm('Eintrag in SYN löschen und Archivbereinigung vormerken?')) {
      run(b, 'approval', { approve, principal, request_id });
    }
    return;
  }
  if (d.browse) {
    itemFilter = {space:d.browse,kind:'',q:''};
    location.hash='memory';
    return;
  }
  if (d.go === 'reload') {
    b.classList.add('spin');
    await render();
    return;
  }
  if (d.go) {
    location.hash = d.go;
    return;
  }
  if (d.api) {
    if (d.api === 'disconnect' && !confirm('Google-Zugriff widerrufen und lokalen Bestand entfernen? (Ein lokales Backup wird vorher erstellt.)')) return;
    run(b, d.api, {});
    return;
  }
  if (d.act && confirm('Der bisherige Schlüssel wird sofort ungültig. Fortfahren?')) {
    run(b, 'client', { action: d.act, principal: d.id });
  }
};

$('#folder-list').onclick = e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.folderOpen) openFolderPicker(b.dataset.folderOpen);
  if (b.dataset.folderChoose) applyPickedFolder(b.dataset.folderChoose);
};
$('#folder-select-current').onclick = () => applyPickedFolder(folderPicker.current.id);
$('#folder-up').onclick = () => {
  const p = folderPicker.current.parents?.[0] || 'root';
  openFolderPicker(p);
};
$('#folder-close').onclick = () => $('#folder-dialog').close();
$('#item-close').onclick = () => $('#item-dialog').close();
$('#item-mode-md').onclick = () => {
  itemViewMode = 'md';
  renderModalBody();
};
$('#item-mode-raw').onclick = () => {
  itemViewMode = 'raw';
  renderModalBody();
};
$('#item-copy').onclick = () => {
  if (!currentModalItem) return;
  const stitched = stitchChunks(currentModalItem.chunks);
  copyText(stitched.fullText, 'Markdown-Inhalt kopiert');
};

/* Close any modal when clicking on its blurred backdrop */
document.querySelectorAll('dialog').forEach(dlg => {
  dlg.addEventListener('click', e => {
    if (e.target === dlg) dlg.close();
  });
});

$('#copy').onclick = () => copyText($('#token').textContent, 'Schlüssel in die Zwischenablage kopiert');
$('#close').onclick = () => $('#token-dialog').close();
$('#token-dialog').onclose = () => { $('#token').textContent = ''; };

document.addEventListener('pointerdown', e => {
  if (!activeSelect) return;
  if (activeSelect.menu.contains(e.target) || activeSelect.trigger.contains(e.target)) return;
  closeSelectMenu(false);
});

window.addEventListener('resize', () => closeSelectMenu(false));
window.addEventListener('scroll', e => {
  if (activeSelect && !activeSelect.menu.contains(e.target)) closeSelectMenu(false);
}, true);

window.addEventListener('keydown', e => {
  if (activeSelect) {
    const { buttons } = activeSelect;
    const idx = buttons.indexOf(document.activeElement);
    if (e.key === 'Escape') {
      e.preventDefault();
      closeSelectMenu(true);
      return;
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      const next = buttons[(idx + 1) % buttons.length];
      if (next) next.focus();
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      const prev = buttons[(idx - 1 + buttons.length) % buttons.length];
      if (prev) prev.focus();
      return;
    }
    if (e.key === 'Tab') {
      closeSelectMenu(false);
    }
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b' && state) {
    e.preventDefault();
    setSidebarCollapsed(!root.classList.contains('nav-collapsed'));
  }
});

window.onhashchange = () => { window.scrollTo(0, 0); render(); };
render();
