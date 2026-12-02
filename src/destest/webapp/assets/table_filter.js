/*
 * Filters and sorting for the tables with the class "filterable" (e.g. the Contributions
 * table). Loaded automatically by Dash (assets folder); works on tables added later too.
 *
 * - A funnel button in each header marked data-filter="on" opens a filter box: a
 *   "Contains..." search and the list of values of the column (tick the ones to keep).
 *   Multi-line cells (e.g. errors) count each line as a value.
 * - Tables with the class "sortable": a click on a header sorts the rows (ascending,
 *   descending, back to the original order).
 * - Rows with the class "tf-pin" are always shown (e.g. the grade row); rows with the
 *   class "tf-group" are headings, hidden when none of the rows below them is shown.
 * - Headers marked data-colfilter="on" (e.g. one column per submission) can be hidden: a
 *   columns button in the first header opens the same box with the column names.
 * - In tables marked data-rowfilter="on", each row also has a small funnel (first cell): keep only the
 *   columns whose value in that row is within a range (optionally absolute value), or
 *   highlighted (yellow / red). Several row conditions combine.
 * - The rows and columns shown are counted under the table when a filter is active.
 */
(function () {
  'use strict';

  const COLUMNS = '<svg viewBox="0 0 16 16" width="13" height="12" aria-hidden="true">' +
    '<path d="M2 3h3v10H2zM6.5 3h3v10h-3zM11 3h3v10h-3z" fill="currentColor"/></svg>';
  const FUNNEL = '<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">' +
    '<path d="M2 3h12l-4.6 5.4V13l-2.8 1.3V8.4z" fill="currentColor"/></svg>';
  const EMPTY = '(empty)';
  let openBox = null;

  const linesOf = td => {
    const lines = td.innerText.split('\n').map(s => s.trim()).filter(Boolean);
    return lines.length ? lines : [EMPTY];
  };
  const allRows = table => Array.from(table.tBodies[0] ? table.tBodies[0].rows : []);
  const isGroup = r => r.classList.contains('tf-group') || !!r.querySelector('td.group');
  // the rows that are filtered and sorted (not the headings nor the pinned rows)
  const bodyRows = table => allRows(table).filter(r => !isGroup(r) && !r.classList.contains('tf-pin'));

  // Idempotent: Dash may re-use a table and change its rows or headers (e.g. another CME):
  // missing buttons are added again, and new rows reset the filters and the sort.
  function setup(table) {
    if (!table.tHead || !table.tHead.rows.length) return;
    const rows = bodyRows(table);
    // same rows in any order (sorting moves them): same table
    const sig = rows.map(r => (r.cells[0] ? r.cells[0].innerText : '')).sort().join('|');
    if (table._sig !== sig) {
      table._sig = sig;
      table._filters = {};                     // column -> {text, values: Set | null}
      table._rowFilters = {};                  // row label -> {min, max, abs, hl}
      allRows(table).forEach(r => { r.style.display = ''; });
      rows.forEach((r, i) => { r.dataset.order = i; });  // the original order
      Array.from(table.tHead.rows[0].cells).forEach(h => { delete h.dataset.sort; });
    }
    const sortable = table.classList.contains('sortable');
    Array.from(table.tHead.rows[0].cells).forEach((th, col) => {
      if (sortable && !th.classList.contains('tf-sortable')) {
        th.classList.add('tf-sortable');
        th.addEventListener('click', e => { if (!e.target.closest('.tf-btn')) sortBy(table, col, th); });
      }
      if (th.dataset.filter !== 'on' || th.querySelector('.tf-btn')) return;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tf-btn';
      btn.title = 'Filter this column';
      btn.innerHTML = FUNNEL;
      btn.addEventListener('click', e => { e.stopPropagation(); toggleBox(table, col, btn); });
      th.appendChild(btn);
    });
    const first = table.tHead.rows[0].cells[0];
    if (colHeads(table).length && first && !first.querySelector('.tf-colbtn')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tf-btn tf-colbtn';
      btn.title = 'Choose the columns shown';
      btn.innerHTML = COLUMNS;
      btn.addEventListener('click', e => { e.stopPropagation(); toggleBox(table, 'cols', btn); });
      first.appendChild(btn);
    }
    if (table.dataset.rowfilter === 'on' && colHeads(table).length) {
      allRows(table).filter(r => !isGroup(r)).forEach(r => {
        const td = r.cells[0];
        if (!td || td.querySelector('.tf-rowbtn')) return;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'tf-btn tf-rowbtn';
        btn.title = 'Filter the columns by the values of this row';
        btn.innerHTML = FUNNEL;
        btn.addEventListener('click', e => { e.stopPropagation(); toggleRowBox(table, r, btn); });
        td.appendChild(btn);
      });
    }
    if (!table._note || !table._note.isConnected) {
      const note = document.createElement('p');
      note.className = 'tf-count';
      table.parentElement.after(note);
      table._note = note;
    }
    apply(table);
  }

  // ---- sorting ------------------------------------------------------------------------
  function sortKey(td) {
    const text = td.innerText.trim();
    const num = parseFloat(text.replace('−', '-'));
    return isNaN(num) || !/^[−+-]?\d/.test(text) ? text.toLowerCase() : num;
  }
  function sortBy(table, col, th) {
    const state = th.dataset.sort === 'asc' ? 'desc' : th.dataset.sort === 'desc' ? '' : 'asc';
    Array.from(table.tHead.rows[0].cells).forEach(h => { delete h.dataset.sort; });
    if (state) th.dataset.sort = state;
    const rows = bodyRows(table);
    rows.sort((a, b) => {
      if (!state) return a.dataset.order - b.dataset.order;
      const x = sortKey(a.cells[col]), y = sortKey(b.cells[col]);
      const c = typeof x === typeof y ? (x < y ? -1 : x > y ? 1 : 0) : (typeof x === 'number' ? -1 : 1);
      return state === 'asc' ? c : -c;
    });
    rows.forEach(r => r.parentElement.appendChild(r));
  }

  // ---- filtering ----------------------------------------------------------------------
  const headText = th => th.innerText.trim();
  const colHeads = table => Array.from(table.tHead.rows[0].cells).filter(th => th.dataset.colfilter === 'on');
  const colKept = (f, name) => (!f.text || name.toLowerCase().includes(f.text.toLowerCase())) && (!f.values || f.values.has(name));

  const rowKey = r => (r.cells[0] ? r.cells[0].innerText.trim() : '');
  // first number of a cell: '8865 (+0.2 %)' -> 8865, '\u22122.94' -> -2.94, '-' -> null
  function numberOf(td) {
    const m = td.innerText.replace(/\u2212/g, '-').match(/[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?/);
    return m ? parseFloat(m[0]) : null;
  }
  const rowActive = f => !!f && (f.min !== '' || f.max !== '' || f.hl);  // always a boolean
  function cellKept(td, f) {
    if (f.hl && !(td.classList.contains('warn') || td.classList.contains('bad'))) return false;
    if (f.min === '' && f.max === '') return true;
    let v = numberOf(td);
    if (v === null) return false;
    if (f.abs) v = Math.abs(v);
    return (f.min === '' || v >= parseFloat(f.min)) && (f.max === '' || v <= parseFloat(f.max));
  }

  function applyColumns(table) {
    const f = table._filters.cols;
    const heads = Array.from(table.tHead.rows[0].cells);
    const hidden = new Set();
    heads.forEach((th, i) => { if (f && th.dataset.colfilter === 'on' && !colKept(f, headText(th))) hidden.add(i); });
    const rowConds = allRows(table).map(r => [r, (table._rowFilters || {})[rowKey(r)]]).filter(([, rf]) => rowActive(rf));
    heads.forEach((th, i) => {
      if (th.dataset.colfilter !== 'on') return;
      if (rowConds.some(([r, rf]) => r.cells[i] && !cellKept(r.cells[i], rf))) hidden.add(i);
    });
    allRows(table).forEach(r => {
      const b = r.querySelector('.tf-rowbtn');
      if (b) b.classList.toggle('active', rowActive((table._rowFilters || {})[rowKey(r)]));
    });
    [table.tHead.rows[0], ...allRows(table)].forEach(r => Array.from(r.cells).forEach((c, i) => {
      c.style.display = hidden.has(i) ? 'none' : '';
    }));
    return [colHeads(table).length - hidden.size, colHeads(table).length];
  }

  function apply(table) {
    const rows = bodyRows(table);
    let shown = 0;
    rows.forEach(r => {
      const ok = Object.entries(table._filters).filter(([col]) => col !== 'cols').every(([col, f]) => {
        const td = r.cells[col];
        if (!td) return true;
        const lines = linesOf(td);
        if (f.text && !td.innerText.toLowerCase().includes(f.text.toLowerCase())) return false;
        return !f.values || lines.some(l => f.values.has(l));
      });
      r.style.display = ok ? '' : 'none';
      if (ok) shown += 1;
    });
    // a heading row is shown when at least one row below it (until the next heading) is
    let heading = null, any = false;
    const close = () => { if (heading) heading.style.display = any ? '' : 'none'; };
    allRows(table).forEach(r => {
      if (isGroup(r)) { close(); heading = r; any = false; }
      else if (!r.classList.contains('tf-pin') && r.style.display !== 'none') any = true;
    });
    close();
    const [nCols, allCols] = applyColumns(table);
    const active = Object.keys(table._filters).filter(c => table._filters[c].text || table._filters[c].values);
    Array.from(table.tHead.rows[0].cells).forEach((th, col) => {
      const b = th.querySelector('.tf-btn:not(.tf-colbtn)');
      if (b) b.classList.toggle('active', active.includes(String(col)));
    });
    const colBtn = table.tHead.querySelector('.tf-colbtn');
    if (colBtn) colBtn.classList.toggle('active', active.includes('cols'));
    const rowConds = Object.values(table._rowFilters || {}).filter(rowActive).length;
    const parts = [];
    if (active.some(c => c !== 'cols')) parts.push(`${shown} of ${rows.length} rows`);
    if (active.includes('cols') || rowConds) parts.push(`${nCols} of ${allCols} columns`);
    table._note.textContent = parts.length ? parts.join(', ') + ' shown' : '';
    if (active.length || rowConds) {
      const reset = document.createElement('button');
      reset.type = 'button'; reset.className = 'tf-reset'; reset.textContent = 'Clear all filters';
      reset.onclick = () => { table._filters = {}; table._rowFilters = {}; closeBox(); apply(table); };
      table._note.append(' · ', reset);
    }
  }

  function closeBox() { if (openBox) { openBox.remove(); openBox = null; } }

  function toggleBox(table, col, btn) {
    const same = openBox && openBox._col === col && openBox._table === table;
    closeBox();
    if (same) return;
    const f = table._filters[col] || (table._filters[col] = { text: '', values: null });
    const counts = new Map();
    let values;
    if (col === 'cols') {   // the column names, in table order
      values = colHeads(table).map(headText);
    } else {
      bodyRows(table).forEach(r => { if (r.cells[col]) linesOf(r.cells[col]).forEach(l => counts.set(l, (counts.get(l) || 0) + 1)); });
      values = Array.from(counts.keys()).sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    }

    const box = document.createElement('div');
    box.className = 'tf-box';
    box._col = col; box._table = table;
    box.innerHTML =
      '<input type="search" class="tf-search" placeholder="Contains…" aria-label="Contains">' +
      '<div class="tf-actions"><button type="button" data-act="all">Select all</button>' +
      '<button type="button" data-act="none">Clear</button>' +
      '<button type="button" data-act="reset">Reset</button></div>' +
      '<div class="tf-list"></div>';
    const search = box.querySelector('.tf-search');
    const list = box.querySelector('.tf-list');
    search.value = f.text;
    const render = () => {
      const q = search.value.trim().toLowerCase();
      list.innerHTML = '';
      values.filter(v => !q || v.toLowerCase().includes(q)).forEach(v => {
        const label = document.createElement('label');
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.checked = !f.values || f.values.has(v);
        cb.addEventListener('change', () => {
          if (!f.values) f.values = new Set(values);
          cb.checked ? f.values.add(v) : f.values.delete(v);
          if (f.values.size === values.length) f.values = null;
          apply(table);
        });
        const text = document.createElement('span');
        text.textContent = v;
        const n = document.createElement('em');
        n.textContent = counts.has(v) ? counts.get(v) : '';
        label.append(cb, text, n);
        list.appendChild(label);
      });
      if (!list.children.length) list.innerHTML = '<p class="tf-none">No value contains this text.</p>';
    };
    search.addEventListener('input', () => { f.text = search.value.trim(); render(); apply(table); });
    box.querySelector('.tf-actions').addEventListener('click', e => {
      const act = e.target.dataset && e.target.dataset.act;
      if (act === 'all') f.values = null;
      if (act === 'none') f.values = new Set();
      if (act === 'reset') { f.values = null; f.text = ''; search.value = ''; }
      render(); apply(table);
    });
    box.addEventListener('click', e => e.stopPropagation());
    render();
    document.body.appendChild(box);
    const r = btn.getBoundingClientRect();
    const left = Math.min(r.left, window.innerWidth - box.offsetWidth - 8);
    box.style.left = Math.max(8, left) + window.scrollX + 'px';
    box.style.top = r.bottom + 6 + window.scrollY + 'px';
    openBox = box;
    search.focus();
  }

  // ---- filter the columns by the values of one row -----------------------------------------
  function toggleRowBox(table, row, btn) {
    const key = rowKey(row);
    const same = openBox && openBox._row === key && openBox._table === table;
    closeBox();
    if (same) return;
    table._rowFilters = table._rowFilters || {};
    const f = table._rowFilters[key] || (table._rowFilters[key] = { min: '', max: '', abs: false, hl: false });
    const heads = Array.from(table.tHead.rows[0].cells);
    const nums = heads.map((th, i) => (th.dataset.colfilter === 'on' && row.cells[i] ? numberOf(row.cells[i]) : null))
      .filter(v => v !== null);
    const fmt = v => String(Math.round(v * 1e4) / 1e4);
    const box = document.createElement('div');
    box.className = 'tf-box';
    box._row = key; box._table = table;
    box.innerHTML =
      '<p class="tf-title">Keep the columns where this row is</p>' +
      '<div class="tf-range"><input type="number" step="any" class="tf-min" placeholder="min" aria-label="Minimum">' +
      '<span>to</span><input type="number" step="any" class="tf-max" placeholder="max" aria-label="Maximum"></div>' +
      '<label class="tf-opt"><input type="checkbox" class="tf-abs"> compare the absolute value</label>' +
      '<label class="tf-opt"><input type="checkbox" class="tf-hl"> highlighted only (yellow or red)</label>' +
      `<p class="tf-hint">${nums.length ? `Values in this row: ${fmt(Math.min(...nums))} to ${fmt(Math.max(...nums))}` : 'No numeric value in this row.'}</p>` +
      '<div class="tf-actions"><button type="button" data-act="reset">Reset</button></div>';
    const q = sel => box.querySelector(sel);
    q('.tf-title').textContent = `Keep the columns where "${key}" is`;
    q('.tf-min').value = f.min; q('.tf-max').value = f.max; q('.tf-abs').checked = f.abs; q('.tf-hl').checked = f.hl;
    const read = () => { f.min = q('.tf-min').value.trim(); f.max = q('.tf-max').value.trim(); f.abs = q('.tf-abs').checked; f.hl = q('.tf-hl').checked; apply(table); };
    box.addEventListener('input', read);
    box.addEventListener('change', read);
    q('.tf-actions').addEventListener('click', e => {
      if (e.target.dataset && e.target.dataset.act === 'reset') {
        q('.tf-min').value = ''; q('.tf-max').value = ''; q('.tf-abs').checked = false; q('.tf-hl').checked = false; read();
      }
    });
    box.addEventListener('click', e => e.stopPropagation());
    document.body.appendChild(box);
    const r = btn.getBoundingClientRect();
    box.style.left = Math.max(8, Math.min(r.left, window.innerWidth - box.offsetWidth - 8)) + window.scrollX + 'px';
    box.style.top = r.bottom + 6 + window.scrollY + 'px';
    openBox = box;
    q('.tf-min').focus();
  }

  document.addEventListener('click', closeBox);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeBox(); });
  window.addEventListener('resize', closeBox);

  // tables are added (or re-used) by Dash after load and on every page change
  let pending = false;
  const scan = () => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; document.querySelectorAll('table.filterable').forEach(setup); });
  };
  new MutationObserver(muts => {
    // ignore the changes made here (filter box, counts, buttons)
    if (muts.every(m => m.target.closest && m.target.closest('.tf-box, .tf-count, .tf-btn'))) return;
    scan();
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  document.addEventListener('DOMContentLoaded', scan);
})();
