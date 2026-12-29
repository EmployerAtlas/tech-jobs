// Jobs per city, drawn from the Employer Atlas map: dot area = jobs. Shapes and dots share one 960 x 500 plane.
(async () => {
  const box = document.querySelector(".map");
  if (!box) return;
  const BW = 960, BH = 500, MAX = 60, get = async (u) => { const r = await fetch(u); if (!r.ok) throw new Error(u); return r.json(); };
  let world, pins;
  try { [world, pins] = await Promise.all([get("/static/world.json"), get(box.dataset.src)]); } catch { box.remove(); return; }
  const el = (tag, cls, text) => { const n = document.createElement(tag); n.className = cls; if (text) n.textContent = text; return n; };
  const cv = el("canvas", ""), tip = el("div", "map-tip"), ctrl = el("div", "map-ctrl"), ctx = cv.getContext("2d");
  const jobs = (n) => n.toLocaleString("en-GB") + (n === 1 ? " job" : " jobs");
  cv.setAttribute("role", "img");
  cv.setAttribute("aria-label", `World map of ${pins.length} cities with jobs. The search field finds the same places.`);
  box.append(cv, tip, ctrl);
  const lands = world.map(([name, d]) => ({ name, path: new Path2D(d) })), all = new Path2D();
  for (const l of lands) all.addPath(l.path);
  const place = box.dataset.place, country = box.dataset.country, chosen = Boolean(place || country);
  const max = Math.max(1, ...pins.map((p) => p[2])), perLand = {};
  const dots = pins.map(([x, y, n, label, land, on]) => {
    perLand[land] = (perLand[land] || 0) + n;
    return { x, y, n, label, land, on: !chosen || on, r: 1 + 16 * Math.sqrt(n / max), dark: Math.log(1 + n) / Math.log(1 + max) };
  });
  const v = { k: 1, x: 0, y: 0 };                 // screen = scale * (plane * k + [x, y])
  let W = 0, H = 0, S = 1, VH = BH, hover = null, frame = 0, fly = null;

  const clamp = () => {
    v.k = Math.max(1, Math.min(MAX, v.k));
    const axis = (size, view, p) => (size <= view ? (view - size) / 2 : Math.min(0, Math.max(view - size, p)));
    v.x = axis(BW * v.k, BW, v.x); v.y = axis(BH * v.k, VH, v.y);
  };
  const sx = (x) => S * (x * v.k + v.x), sy = (y) => S * (y * v.k + v.y);
  const radius = (d) => Math.max(1, d.r * v.k ** 0.42 * Math.min(1, W / 1000) ** 0.8);
  const draw = () => {
    frame = 0;
    if (fly) {
      const u = Math.min(1, (performance.now() - fly.t) / 450), e = 1 - (1 - u) ** 3;
      v.k = fly.k0 * (fly.k / fly.k0) ** e;
      const cx = fly.x0 + (fly.x - fly.x0) * e, cy = fly.y0 + (fly.y - fly.y0) * e;
      v.x = BW / 2 - v.k * cx; v.y = VH / 2 - v.k * cy;
      if (u >= 1) fly = null;
    }
    clamp();
    const dpr = Math.min(2, devicePixelRatio || 1), k = S * v.k;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#eef2ff"; ctx.fillRect(0, 0, W, H);
    ctx.setTransform(dpr * k, 0, 0, dpr * k, dpr * S * v.x, dpr * S * v.y);
    ctx.lineWidth = 0.7 / k; ctx.strokeStyle = "#cbd5e1"; ctx.fillStyle = "#fff";
    ctx.fill(all); ctx.stroke(all);
    const mine = lands.find((l) => l.name === country);
    if (mine) { ctx.fillStyle = "#fef3c7"; ctx.fill(mine.path); ctx.strokeStyle = "#4f46e5"; ctx.lineWidth = 1.2 / k; ctx.stroke(mine.path); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    for (const d of dots) {
      const x = sx(d.x), y = sy(d.y), r = radius(d);
      if (x < -r || y < -r || x > W + r || y > H + r) continue;
      ctx.globalAlpha = d.on ? 0.6 : 0.15;
      ctx.fillStyle = d.dark > 0.75 ? "#3730a3" : d.dark > 0.4 ? "#4f46e5" : "#818cf8";
      ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
      if (d === hover) { ctx.globalAlpha = 1; ctx.lineWidth = 2; ctx.strokeStyle = "#1e293b"; ctx.stroke(); }
    }
    ctx.globalAlpha = 1;
    cv.style.touchAction = v.k > 1.01 ? "none" : "pan-y";     // whole world: a swipe scrolls the page
    if (v.k > 1.9 && !fly) names();
    if (fly) wake();
  };
  const names = () => {
    const taken = [];
    ctx.font = '500 12px "DM Sans", sans-serif'; ctx.textBaseline = "middle"; ctx.lineJoin = "round";
    for (const d of dots) {
      if (!d.on || taken.length >= 25) continue;
      const text = d.label.split(",")[0], x = sx(d.x) + radius(d) + 3, y = sy(d.y), w = ctx.measureText(text).width;
      if (x < 4 || y < 8 || x + w > W - 4 || y > H - 8) continue;
      if (taken.some((t) => x < t[2] && x + w > t[0] && y - 8 < t[3] && y + 8 > t[1])) continue;
      taken.push([x, y - 8, x + w, y + 8]);
      ctx.lineWidth = 3; ctx.strokeStyle = "#fff"; ctx.strokeText(text, x, y); ctx.fillStyle = "#1e293b"; ctx.fillText(text, x, y);
    }
  };
  const wake = () => { frame ||= requestAnimationFrame(draw); };
  const go = (k, x, y) => {
    fly = { t: performance.now(), k0: v.k, k: Math.max(1, Math.min(MAX, k)), x0: (BW / 2 - v.x) / v.k, y0: (VH / 2 - v.y) / v.k, x, y };
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) fly.t = -1e6;
    wake();
  };
  const zoom = (f, px = W / 2, py = H / 2) => {
    fly = null;
    const k = Math.max(1, Math.min(MAX, v.k * f)), r = k / v.k;
    v.x = px / S - (px / S - v.x) * r; v.y = py / S - (py / S - v.y) * r; v.k = k;
    wake();
  };
  // Show the cities of the chosen place, or the whole world.
  const home = () => {
    const on = chosen ? dots.filter((d) => d.on) : [];
    if (!on.length) return go(1, BW / 2, BH / 2);
    const xs = on.map((d) => d.x), ys = on.map((d) => d.y), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    go(Math.min(14, 0.8 * Math.min(BW / Math.max(1, x1 - x0), VH / Math.max(1, y1 - y0))), (x0 + x1) / 2, (y0 + y1) / 2);
  };
  const size = () => {
    W = box.clientWidth; H = box.clientHeight; S = W / BW; VH = H / S;
    const dpr = Math.min(2, devicePixelRatio || 1);
    cv.width = W * dpr; cv.height = H * dpr;
    wake();
  };
  const at = (e) => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const dotAt = (px, py, pad) => {
    let best = null, near = 1;
    for (const d of dots) {
      const r = radius(d) + pad, q = ((sx(d.x) - px) ** 2 + (sy(d.y) - py) ** 2) / r ** 2;
      if (q <= near) { near = q; best = d; }
    }
    return best;
  };
  const landAt = (px, py) => {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    const x = (px / S - v.x) / v.k, y = (py / S - v.y) / v.k;
    return lands.find((l) => perLand[l.name] && ctx.isPointInPath(l.path, x, y));
  };
  // A click is the same as filling in the search form, so the address stays shareable.
  const choose = (where, land) => {
    const form = document.querySelector("#search");
    form.elements.where.value = where;
    const select = form.elements.country;
    if (land && ![...select.options].some((o) => o.value === land)) select.add(new Option(land, land));
    select.value = land;
    form.requestSubmit();
  };

  const fingers = new Map();
  let drag = null, pinch = null, moved = false;
  cv.addEventListener("pointerdown", (e) => {
    fingers.set(e.pointerId, at(e)); cv.setPointerCapture(e.pointerId); fly = null; tip.hidden = true;
    if (fingers.size === 1) { drag = { p: at(e), x: v.x, y: v.y }; moved = false; }
    if (fingers.size === 2) { const [a, b] = [...fingers.values()]; pinch = Math.hypot(a[0] - b[0], a[1] - b[1]); drag = null; moved = true; }
  });
  cv.addEventListener("pointermove", (e) => {
    const p = at(e);
    if (fingers.has(e.pointerId)) fingers.set(e.pointerId, p);
    if (pinch && fingers.size === 2) {
      const [a, b] = [...fingers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      zoom(d / pinch, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2); pinch = d;
    } else if (drag) {
      if (Math.hypot(p[0] - drag.p[0], p[1] - drag.p[1]) > 5) moved = true;
      if (moved) { v.x = drag.x + (p[0] - drag.p[0]) / S; v.y = drag.y + (p[1] - drag.p[1]) / S; wake(); }
    } else if (e.pointerType === "mouse") {
      const d = dotAt(...p, 4), land = d ? null : landAt(...p);
      if (d !== hover) { hover = d; wake(); }
      cv.classList.toggle("over", Boolean(d || land));
      tip.hidden = !d && !land;
      if (d || land) {
        tip.textContent = d ? `${d.label}: ${jobs(d.n)}` : land.name;
        tip.style.left = Math.min(p[0] + 12, Math.max(0, W - tip.offsetWidth - 6)) + "px";
        tip.style.top = (p[1] > H - 50 ? p[1] - 36 : p[1] + 14) + "px";
      }
    }
  });
  const up = (e) => {
    const was = fingers.delete(e.pointerId);
    if (fingers.size < 2) pinch = null;
    if (was && drag && !moved && e.type === "pointerup") {
      const p = at(e), d = dotAt(...p, e.pointerType === "mouse" ? 4 : 10), land = d ? null : landAt(...p);
      if (d) choose(d.label === place ? "" : d.label, "");
      else if (land) choose("", land.name === country ? "" : land.name);
    }
    if (!fingers.size) drag = null;
  };
  cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
  cv.addEventListener("pointerleave", () => { tip.hidden = true; if (hover) { hover = null; wake(); } });
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    const dy = Math.max(-240, Math.min(240, e.deltaY * (e.deltaMode === 1 ? 16 : 1)));
    zoom(Math.exp(-dy * (e.ctrlKey ? 0.014 : 0.005)), ...at(e));
  }, { passive: false });
  for (const [text, label, act] of [["+", "Zoom in", () => zoom(1.7)], ["−", "Zoom out", () => zoom(1 / 1.7)], ["⌂", "Reset the map", home]]) {
    const b = el("button", "", text); b.type = "button"; b.setAttribute("aria-label", label); b.title = label; b.onclick = act; ctrl.append(b);
  }
  tip.hidden = true;
  box.append(el("p", "map-note", "Dot size = jobs in that city. Click a dot or a country."));
  new ResizeObserver(size).observe(box);
  size(); home();
  document.fonts?.ready.then(wake);
})();
