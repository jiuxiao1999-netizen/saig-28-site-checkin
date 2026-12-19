import { api, base64, mediaURL, pointPath, qrPath, validateImage } from './api.js';

export const $ = (selector, root = document) => root.querySelector(selector);
export const app = $('#app');
export const esc = (value = '') => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c]);
export const stamp = value => esc(value?.replace('T', ' ').slice(0, 19) || '—');
export const labels = { passed: '已完成', pending: '缺项·未打卡', missing: '缺项', mismatch: '与效果图不符', rectifying: '待整改', retake: '请重拍' };
export const badge = (status, text) => `<span class="badge ${esc(status)}"><i></i>${esc(text || labels[status])}</span>`;
export const canRectify = p => ['missing','mismatch'].includes(p.status);
export const empty = text => `<div class="empty">${esc(text)}</div>`;
export const pct = num => Math.max(0, Math.min(100, Math.round(Number(num) || 0)));
export const bar = value => `<span class="bar"><i style="width:${pct(value)}%"></i></span>`;
export const tags = list => (list || []).map(item => `<span class="tag">${esc(item)}</span>`).join('') || '暂无检查项';
const paths = {
  shield: 'M12 2 3.5 5.5V11q0 7 8.5 11 8.5-4 8.5-11V5.5Z M8 12l2.7 2.7L16 9',
  lock: 'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  down: 'M6 9l6 6 6-6', right:'M9 6l6 6-6 6', back:'M20 12H4m7-7-7 7 7 7',
  close: 'M6 6l12 12M6 18 18 6', plus:'M12 4v16M4 12h16', check:'M4 13l5 5L20 6',
  scan:'M3 8V3h5m8 0h5v5m0 8v5h-5M8 21H3v-5M2 12h20',
  qr:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h3v3h-3zM21 14v4m-7 3h3m3 0h1',
  camera:'M3 7h4l2-3h6l2 3h4v13H3ZM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  photo:'M3 4h18v16H3zM3 17l5-5 4 4 4-6 5 7M10 9a1 1 0 1 1-2 0 1 1 0 0 1 2 0',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  refresh:'M20 4v6h-6M4 20v-6h6M20 10A8.3 8.3 0 0 0 4 9m0 5a8.3 8.3 0 0 0 16 1',
  expand:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  map:'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2ZM9 3v16M15 5v16',
  pin:'M19.5 10c0 5-7.5 12-7.5 12S4.5 15 4.5 10a7.5 7.5 0 1 1 15 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  chart:'M4 20v-8h3v8zm6 0V4h3v16zm6 0V8h3v12z',
  passed:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M7.5 12.5l3 3 6-7',
  missing:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M8 12h8',
  mismatch:'M12 3l10 18H2ZM12 10v4m0 3v.2',
  rectifying:'M20 12a8 8 0 1 1-2-5.3L21 9M21 4v5h-5M12 8v5l3 2',
  upload:'M4 15v5h16v-5M12 15V3m-5 5 5-5 5 5',
  download:'M4 16v4h16v-4M12 3v12m-5-5 5 5 5-5',
  xlsx:'M5 3h10l4 4v14H5ZM9 10l6 7m0-7-6 7',
  pdf:'M5 3h9l5 5v13H5ZM14 3v5h5M9 12h6m-6 4h4',
  chat:'M20 11c0-5-4-8-9-8S2 6 2 11a7 7 0 0 0 3 6l-1 4 5-2 2 .2c5 0 9-3.2 9-8.2ZM8 10h.1m6 0h.1',
  copy:'M8 8h12v13H8zM4 16V3h12', phone:'M6 2h12v20H6zM11 18h2',
  print:'M7 7V3h10v4M7 17H3V8h18v9h-4M7 13h10v8H7zM17 11h1',
  trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  list:'M5 6h1m4 0h10M5 12h1m4 0h10M5 18h1m4 0h10',
};
export const icon = (name, size = 17) => `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
const worker = document.body.classList.contains('mobile');
const nav = [['/', '进度大屏'], ['/admin','管理后台'], ['/privacy','内部保密中心']];
if (!worker) $('#mast').innerHTML = `<div class="wrap mast-row"><a href="/" class="brand">
  <svg width="34" height="34" viewBox="0 0 36 36" aria-hidden="true"><path fill="#5de4bf" d="M1 3 22 14 31 9 26 17 14 30 16 19Z"/><path fill="#fff" d="M6 2 22 6 23 12ZM24 13 29 7 36 8 31 9ZM15 21 12 32 4 35Z"/></svg>
  蜂鸟<span>施工验收</span></a>
  <nav>${nav.map(([path,title])=>`<a href="${path}" ${path===location.pathname?'aria-current="page"':''}>${title}</a>`).join('')}</nav>
  <a href="/privacy" id="safe">${icon('shield')}正在核验本机状态</a>
  <button type="button" id="theme-toggle">深色</button></div>`;
const themeToggle = document.getElementById('theme-toggle');
const themeKey = 'saig28_theme';
function applyTheme(theme) {
  const dark = theme === 'dark';
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  themeToggle.textContent = dark ? '浅色' : '深色';
  themeToggle.title = '切换到' + themeToggle.textContent + '主题';
}
let savedTheme;
try { savedTheme = localStorage.getItem(themeKey); } catch { /* Storage disabled */ }
applyTheme(savedTheme);
themeToggle.addEventListener('click', () => {
  applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  try { localStorage.setItem(themeKey, document.documentElement.dataset.theme); } catch { /* Session only */ }
});

async function health() {
  if (document.hidden) return;
  const h = await api.health().catch(() => null);
  const ok = h?.ok && h.outbound_requests === 0 && h.mm_hook_enabled === false;
  $('#safe').classList.toggle('warn', !ok);
  const status = worker ? (ok ? '离线保密' : h ? '保密待核验' : '服务离线')
    : (ok ? '本地离线比对 · 照片仅项目内部使用' : h ? '请核查本机保密状态' : '服务离线 · 状态待核验');
  $('#safe').innerHTML = icon('shield') + status;
}
health();
setInterval(health, 30000);
document.addEventListener('visibilitychange', health);

let notice;
export function toast(message) {
  notice?.remove();
  const node = notice = document.createElement('div');
  node.className = 'toast';
  node.setAttribute('role', 'status');
  node.textContent = message;
  ($('dialog[open]:last-of-type') || document.body).append(node);
  setTimeout(() => node.remove(), 4500);
}
export function run(fn) {
  return async (...args) => {
    try { return await fn(...args); }
    catch (err) { toast(err.message || '操作未完成，请重试。'); }
  };
}
export async function busy(button, task, title = '处理中…') {
  if (button.disabled) return;
  const html = button.innerHTML;
  button.disabled = true;
  button.textContent = title;
  try { await task(); }
  finally { button.disabled = false; button.innerHTML = html; }
}
export function failure(error, retry, root = app) {
  root.innerHTML = `<div class="empty fail"><b>暂时无法加载</b><p>${esc(error.message)}</p><button>${icon('refresh')}重新加载</button></div>`;
  $('button', root).onclick = run(retry);
}

export function modal(title, html, style = '') {
  const d = document.createElement('dialog');
  d.className = style;
  d.setAttribute('aria-label', title);
  d.innerHTML = `<div class="dialog-head"><h2>${esc(title)}</h2><button class="plain square" aria-label="关闭" data-close>${icon('close',21)}</button></div>
    <div class="dialog-body">${html}</div>`;
  document.body.append(d);
  d.onclick = e => { if (e.target === d || e.target.closest('[data-close]')) d.close(); };
  d.addEventListener('close', () => d.remove(), { once: true });
  d.showModal();
  return d;
}
export function local(key, value) {
  try {
    if (value !== undefined) localStorage.setItem('hummingbird.'+key, value);
    return localStorage.getItem('hummingbird.'+key) || '';
  } catch { return ''; }
}
export function selectedProject(projects, preferred) {
  const id = preferred || new URLSearchParams(location.search).get('project_id') || local('project');
  return projects.find(p => p.id === id) || projects[0];
}
export const projectSelect = (projects, id) => `<label class="select-wrap"><select id="project" aria-label="切换项目">
  ${projects.map(p => `<option value="${esc(p.id)}" ${id===p.id?'selected':''}>${esc(p.name)}</option>`).join('')}
  </select>${icon('down')}</label>`;
export async function copyText(value, input) {
  try { await navigator.clipboard.writeText(value); toast('已复制到剪贴板'); }
  catch {
    input.focus();
    input.select();
    input.setSelectionRange(0, value.length);
    let done;
    try { done = document.execCommand('copy'); } catch { /* manual copy */ }
    toast(done ? '已复制到剪贴板' : '文字已全选，请长按或按 Ctrl / ⌘ + C 复制。');
  }
}
export const qrButton = p => `<button class="square" title="查看本点位二维码" aria-label="查看本点位二维码 · ${esc(p.code)}" data-qr="${esc(p.id)}">${icon('qr',20)}</button>`;
export function qrModal(p) {
  const url = pointPath(p.id);
  const qr = esc(qrPath(p.id));
  const d = modal('点位二维码', `<div class="center"><h3>${esc(p.code)}　${esc(p.name)}</h3>
    <img class="qr-large" src="${qr}" alt="点位打卡二维码">
    <p>${qrNote()}</p><input readonly aria-label="两步打卡链接" value="${esc(location.origin + url)}">
    <div class="actions"><a class="btn" download="${esc(p.code)}.png" href="${qr}">${icon('download')}下载</a>
    <button>${icon('copy')}复制链接</button>${worker ? `<a class="btn primary" href="${url}">2 步打卡</a>` : ''}</div></div>`);
  $('.actions button', d).onclick = run(() => copyText(location.origin + url, $('input', d)));
}
export const qrNote = () => ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)
  ? '当前链接仅本机可用。手机扫码请先启用局域网服务，并用电脑的局域网地址打开本页。'
  : '手机接入同一局域网，扫码直接拍照打卡。';

export const picture = (src, alt, style = '') => mediaURL(src)
  ? `<button type="button" class="image ${style}" data-view="${esc(mediaURL(src))}"><img alt="${esc(alt)}" src="${esc(mediaURL(src))}"><span>${icon('expand',15)}</span></button>`
  : `<div class="no-image ${style}">${icon('photo')}暂无${esc(alt)}</div>`;

export function compare(c, target) {
  const a = mediaURL(c.target_url || target), b = mediaURL(c.photo_url);
  const diff = mediaURL(c.diff_url);
  if (!a || !b) return picture(diff || b || a, diff ? '红框差异标注图' : b ? '水印现场照' : '目标效果图');
  return `<div class="comparison">
    <div class="seg"><button data-show="diff" ${diff ? 'aria-pressed="true"' : 'disabled'}>红框差异标注图</button>
    <button data-show="slide" aria-pressed="${!diff}">滑块对比</button></div>
    <div data-pane="diff" ${diff ? '' : 'hidden'}>${picture(diff, '红框差异标注图')}</div>
    <div data-pane="slide" ${diff ? 'hidden' : ''}>
      <div class="slider" style="--split:50%"><img src="${esc(b)}" alt="水印现场照"><img src="${esc(a)}" alt="效果图">
      <b>效果图</b><b>水印现场照</b><i>↔</i>
      <input type="range" min="0" max="100" value="50" aria-label="拖动对比效果图与水印现场照"></div>
      <div class="row"><button class="link" data-view="${esc(a)}">放大效果图</button><button class="link" data-view="${esc(b)}">放大水印现场照</button></div>
    </div></div>`;
}
document.addEventListener('input', e => {
  if (e.target.matches('.slider input')) e.target.parentNode.style.setProperty('--split', e.target.value+'%');
});
document.addEventListener('click', e => {
  const b = e.target.closest('[data-show],[data-view]');
  if (!b) return;
  if (b.dataset.view) {
    const src = mediaURL(b.dataset.view);
    if (src) modal($('img', b)?.alt || b.textContent, `<img class="lightbox" src="${esc(src)}" alt="验收图片">`, 'wide');
  } else {
    const box = b.closest('.comparison');
    box.querySelectorAll('[data-pane]').forEach(el => el.hidden = el.dataset.pane !== b.dataset.show);
    box.querySelectorAll('[data-show]').forEach(el => el.setAttribute('aria-pressed', el === b));
  }
});
document.addEventListener('error', e => {
  if (e.target.tagName !== 'IMG' || !e.target.isConnected || e.target.id === 'preview') return;
  const hint = document.createElement('span');
  hint.className = 'no-image';
  hint.textContent = '图片无法加载，请刷新重试';
  (e.target.closest('button.image') || e.target).replaceWith(hint);
}, true);

export function targetModal(p, refresh) {
  const d = modal('更换目标效果图', `<h3>${esc(p.code)}　${esc(p.name)}</h3>
    <p>仅替换这个点位的验收参考图。请选择 15 MB 以内的 JPG 或 PNG 图片。</p>
    <form><input type="file" accept="image/jpeg,image/png" required>
    <div class="actions"><button type="button" data-close>取消</button><button class="primary">确认更换</button></div></form>`);
  $('form', d).onsubmit = run(async e => {
    e.preventDefault();
    const file = $('input', d).files[0];
    validateImage(file);
    await busy(e.submitter || $('.primary', d), async () => {
      await api.target(p.id, file);
      d.close();
      toast('目标效果图已更换');
      await refresh();
    });
  });
}

export function importModal(refresh) {
  const d = modal('一键导入 #26 方案', `<form class="stack">
    <div class="seg modes"><button type="button" data-mode="local" aria-pressed="true">直读本机 #26 方案</button>
    <button type="button" data-mode="plan">上传 plan.json</button><button type="button" data-mode="xlsx">上传 quote.xlsx</button></div>
    <p id="how">读取本机 #26 的场地方案及效果图，无需启动 #26 服务。</p>
    <input type="file" id="source" hidden>
    <label id="optional" hidden>配套效果图（选填）<input type="file" accept="image/jpeg,image/png"></label>
    <div class="caution">同一方案再次导入将覆盖该导入项目的点位和打卡记录。请先确认已留存需要的报告。</div>
    <div class="actions"><button type="button" data-close>取消</button><button class="primary">${icon('upload')}确认导入</button></div>
    </form><section hidden id="import-result"></section>`);
  let mode = 'local';
  const source = $('#source', d), image = $('#optional input', d);
  d.querySelectorAll('[data-mode]').forEach(btn => btn.onclick = () => {
    mode = btn.dataset.mode;
    d.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b === btn));
    source.value = image.value = '';
    source.hidden = $('#optional', d).hidden = mode === 'local';
    source.required = !source.hidden;
    source.accept = mode === 'plan' ? '.json' : '.xlsx';
    $('#how', d).textContent = {
      local: '读取本机 #26 的场地方案及效果图，无需启动 #26 服务。',
      plan: '选择 #26 导出的 plan.json，保留原有点位坐标。',
      xlsx: '选择 #26 报价表 quote.xlsx，按表格顺序自动排列点位。',
    }[mode];
  });
  $('form', d).onsubmit = run(async e => {
    e.preventDefault();
    await busy($('.primary', d), async () => {
      const body = { mode }, file = source.files[0], target = image.files[0];
      if (mode === 'plan') {
        if (file.size > 15 * 1024 * 1024) throw new Error('方案文件过大，请选择不超过 15 MB 的文件。');
        try { body.plan = JSON.parse(await file.text()); }
        catch { throw new Error('无法解析方案，请选择有效的 plan.json。'); }
      }
      if (mode === 'xlsx') body.xlsx_base64 = await base64(file);
      if (mode !== 'local' && target) {
        validateImage(target);
        body.target_image_base64 = await base64(target);
      }
      const data = await api.import26(body);
      $('form', d).hidden = true;
      const result = $('#import-result', d);
      result.hidden = false;
      result.innerHTML = `<h3>导入完成 · ${esc(data.name)}</h3>
        <p>已导入 ${esc(data.imported_points)} 个点位，${esc(data.target_images)} 张效果图。</p>
        ${(data.warnings || []).map(w => `<p class="caution">${esc(w)}</p>`).join('')}
        <div class="actions"><button data-close class="primary">查看项目</button></div>`;
      await refresh(data.project_id);
    }, '正在导入…');
  });
}

export function auditTable(logs) {
  if (!logs?.length) return empty('暂无审计记录');
  return `<div class="scroll"><table><thead><tr><th>时间</th><th>操作人</th><th>操作</th><th>对象</th><th>详情</th></tr></thead><tbody>
    ${logs.map(l => `<tr><td>${stamp(l.ts)}</td><td>${esc(l.actor)}</td><td>${esc(l.action)}</td><td>${esc(l.target_type)}　${esc(l.target_id)}</td>
    <td class="detail">${esc(typeof l.detail === 'object' ? JSON.stringify(l.detail) : l.detail || l.detail_json || '—')}</td></tr>`).join('')}
    </tbody></table></div>`;
}
