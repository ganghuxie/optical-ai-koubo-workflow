// runtime.js — 确定性逐帧渲染：给定全片绝对秒 t，输出该帧完整画面
// 无 CSS transition / animation，全部按 (t-at) 计算，保证每一帧可复现
(function () {
  const stage = document.getElementById('stage');
  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  const ease = p => 1 - Math.pow(1 - p, 3);
  const DUR = 0.42, DY = 26;

  let scenes = [], cues = [], cur = -1, nodes = [], subEl = null, curCue = -2;
  let subLow = false;

  window.init = function (plan) {
    scenes = plan.scenes || [];
    cues = plan.cues || [];
    subLow = !!plan.subLow;
    window.__ready = true;
  };

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  // *词* → 金黄；长句按 \n 拆成多个胶囊
  function subsHTML(zh) {
    return String(zh).split('\n').filter(s => s.trim()).map(line => {
      const t = esc(line).replace(/\*([^*]+)\*/g, '<b>$1</b>');
      return `<div class="line">${t}</div>`;
    }).join('');
  }

  function fit() {
    stage.querySelectorAll('.head h1 span, .quote span, .item h3, .vs h4').forEach(el => {
      const box = el.parentElement;
      const limit = box ? box.clientWidth : 888;
      let fs = parseFloat(getComputedStyle(el).fontSize), guard = 0;
      while (el.scrollWidth > limit + 2 && fs > 44 && guard++ < 40) {
        fs -= 4;
        el.style.fontSize = fs + 'px';
      }
    });
  }

  function build(i) {
    const sc = scenes[i];
    sc._pg = String(i + 1).padStart(2, '0');
    const tpl = window.TPL[sc.template] || window.TPL.hero;
    const def = tpl(sc);
    stage.className = def.cls || '';
    stage.innerHTML = def.html + '<div id="subs"></div>';
    subEl = document.getElementById('subs');
    if (subLow) subEl.classList.add('low');
    nodes = Array.from(stage.querySelectorAll('[data-at]')).map(n => ({ n, at: parseFloat(n.dataset.at) }));
    nodes.forEach(o => { o.n.style.opacity = 0; });
    fit();
    curCue = -2;
  }

  function renderSubs(t) {
    let idx = -1;
    for (let i = 0; i < cues.length; i++) {
      if (t >= cues[i].t0 && t < cues[i].t1) { idx = i; break; }
    }
    if (idx === curCue) return;
    curCue = idx;
    subEl.innerHTML = idx >= 0 ? subsHTML(cues[idx].zh) : '';
  }

  window.renderAt = function (t) {
    if (!scenes.length) return;
    let i = scenes.findIndex(s => t >= s.t0 && t < s.t1);
    if (i < 0) i = (t < scenes[0].t0) ? 0 : scenes.length - 1;
    if (i !== cur) { cur = i; build(i); }
    for (let k = 0; k < nodes.length; k++) {
      const o = nodes[k];
      const p = clamp((t - o.at) / DUR, 0, 1);
      o.n.style.opacity = p.toFixed(3);
      o.n.style.transform = 'translateY(' + ((1 - ease(p)) * DY).toFixed(2) + 'px)';
    }
    renderSubs(t);
  };

  // 供静帧检查使用
  window.sceneInfo = () => scenes.map((s, i) => ({ i, type: s.type, template: s.template, t0: s.t0, t1: s.t1 }));

  window.__ready = true;
})();
