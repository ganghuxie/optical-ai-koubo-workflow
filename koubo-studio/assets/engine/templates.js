// templates.js — 六幕动效模板（返回 HTML 字符串 + 舞台类名）
// 所有 data-at 为「全片绝对秒」，runtime 按 p=(t-at)/dur 逐帧计算入场进度
(function () {
  const esc = s => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

  // *关键词* → 青色高亮；^关键词^ → 琥珀下划高亮
  const rich = s => esc(s)
    .replace(/\*([^*]+)\*/g, '<em style="font-style:normal;color:var(--teal)">$1</em>')
    .replace(/\^([^^]+)\^/g, '<span class="ul">$1</span>');

  const topbar = (sc) => `<div class="topbar">
    ${sc.pill ? `<div class="pill" data-at="${sc.t0 + 0.15}">${esc(sc.pill)}</div>` : '<div></div>'}
    ${sc._pg ? `<div class="pg" data-at="${sc.t0 + 0.15}">${esc(sc._pg)}</div>` : ''}
  </div>`;

  const title2 = (sc) => {
    const lines = Array.isArray(sc.title) ? sc.title : [sc.title || ''];
    const html = lines.map((l, i) =>
      `<span class="${i === lines.length - 1 && lines.length > 1 ? 'hl' : ''}" data-at="${sc.t0 + 0.35 + i * 0.15}">${rich(l)}</span>`
    ).join('');
    return `<h1>${html}</h1>`;
  };

  const head = (sc, withSub = true) => `<div class="head">
    ${title2(sc)}
    ${withSub && sc.sub ? `<p class="sub" data-at="${sc.t0 + 0.55 + (Array.isArray(sc.title) ? sc.title.length : 1) * 0.15}">${esc(sc.sub)}</p>` : ''}
  </div>`;

  window.TPL = {
    // 01 钩子开场：标题 + 副标 + 金色短线，垂直居中
    hero(sc) {
      return {
        cls: 'hero',
        html: `${topbar(sc)}<div class="head">
          ${title2(sc)}
          ${sc.sub ? `<p class="sub" data-at="${sc.t0 + 0.8}">${rich(sc.sub)}</p>` : ''}
          <div class="rule" data-at="${sc.t0 + 1.05}"></div>
        </div>`
      };
    },

    // 02 三点清单
    list(sc) {
      const f = sc.fields || {};
      const items = (f.items || []).slice(0, 4);
      const body = items.map((it, i) => `
        <div class="item" data-at="${sc.t0 + 1.0 + i * 0.16}">
          <div class="num">${String(i + 1).padStart(2, '0')}</div>
          <div class="tx"><h3>${rich(it.t)}</h3>${it.d ? `<p>${esc(it.d)}</p>` : ''}</div>
        </div>`).join('');
      return { cls: '', html: `${topbar(sc)}${head(sc, false)}<div class="content"><div class="items${items.length >= 4 ? ' dense' : ''}">${body}</div></div>` };
    },

    // 03 对比反转
    compare(sc) {
      const f = sc.fields || {};
      const L = f.left || {}, R = f.right || {};
      const card = (o, hi, at) => `<div class="card ${hi ? 'hi' : ''}" data-at="${at}">
        <div class="tag">${esc(o.tag || '')}</div>
        <h4>${rich(o.h || '')}</h4>
        ${o.d ? `<p>${esc(o.d)}</p>` : ''}
      </div>`;
      return {
        cls: '', html: `${topbar(sc)}${head(sc, false)}<div class="content"><div class="vs">
          ${card(L, false, sc.t0 + 1.0)}<div class="mid">→</div>${card(R, true, sc.t0 + 1.25)}
        </div></div>`
      };
    },

    // 04 数据证据（验光单式表格）
    data(sc) {
      const f = sc.fields || {};
      const rows = (f.rows || []).slice(0, 5).map((r, i) => {
        const val = (r.new != null)
          ? `${r.old != null ? `<s>${esc(r.old)}</s>` : ''}<b>${esc(r.new)}</b>`
          : esc(r.v != null ? r.v : '');
        return `<div class="row" data-at="${sc.t0 + 1.0 + i * 0.12}">
          <span class="k">${esc(r.k)}</span><span class="v">${val}</span></div>`;
      }).join('');
      return {
        cls: '', html: `${topbar(sc)}${head(sc, false)}<div class="content"><div class="rx">${rows}
          ${f.note ? `<div class="note">${esc(f.note)}</div>` : ''}</div></div>`
      };
    },

    // 05 金句大字
    quote(sc) {
      const f = sc.fields || {};
      const lines = (f.lines || [sc.title || '']).map((l, i) => {
        const st = (l.style === 'hl') ? 'hl' : (l.style === 'under') ? 'u' : '';
        const txt = typeof l === 'string' ? l : l.text;
        return `<span class="${st}" data-at="${sc.t0 + 0.45 + i * 0.22}">${rich(txt)}</span>`;
      }).join('');
      return { cls: 'quotescene', html: `${topbar(sc)}<div class="quote">${lines}</div>` };
    },

    // 06 流程三步
    flow(sc) {
      const f = sc.fields || {};
      const steps = (f.steps || []).slice(0, 3);
      const body = steps.map((s, i) => `
        <div class="step" data-at="${sc.t0 + 1.0 + i * 0.18}">
          <div class="n">STEP ${i + 1}</div>
          <h4>${esc(s.name)}</h4>
          ${s.d ? `<p>${esc(s.d)}</p>` : ''}
        </div>${i < steps.length - 1 ? '<div class="arw">→</div>' : ''}`).join('');
      return { cls: '', html: `${topbar(sc)}${head(sc, false)}<div class="content"><div class="flow">${body}</div></div>` };
    }
  };
})();
