import { api, validateImage, enc } from './api.js';
import { $, app, icon, esc, run, busy, toast, empty, failure, local, modal, projectSelect, selectedProject,
  tags, badge, labels, picture, compare, bar, pct, qrButton, qrModal } from './ui.js';

let selectedArea = '', previewURL, file, loading = 0;
const match = location.pathname.match(/^\/m\/point\/([^/]+)\/?$/);
const scanned = !!match;
app.innerHTML = '<section class="phone" id="phone"></section>';
const phone = $('#phone');
function frame(step, content) {
  if (previewURL) URL.revokeObjectURL(previewURL);
  previewURL = file = null;
  phone.innerHTML = `<div class="phone-head">
    <div class="row"><h1>${scanned ? '已扫码锁定点位 · 2 步极速打卡' : '现场验收打卡'}</h1>
    ${step === 1 ? `<button class="plain scan" id="scan">${icon('scan',19)}扫一扫</button>`
    : `<a class="link" href="/m">换点位</a>`}</div>
    <ol class="steps">${['选/扫点位', '拍/传现场照', '秒出验收结论'].map((title,i) =>
      `<li class="${step > i+1?'done':step === i+1?'now':''}" ${step === i+1 ? 'aria-current="step"' : ''}>
      <b>${step > i+1 ? icon('check',14) : i+1}</b>${title}</li>`).join('')}</ol></div>
    <div class="phone-main">${content}</div>`;
  phone.scrollTop = 0;
  window.scrollTo(0, 0);
}

async function scan() {
  const d = modal('扫描点位二维码', `<div id="reader" class="center"></div>
    <p>也可使用手机系统相机扫描本项目的二维码，打开链接后即可拍照。无法扫码时，请在点位列表里输入编号。</p>
    <div class="actions"><button data-close>返回选点位</button></div>`);
  const reader = $('#reader', d);
  if (!window.BarcodeDetector || !navigator.mediaDevices?.getUserMedia) {
    reader.innerHTML = `${icon('qr',58)}<h3>当前浏览器不支持直接扫码</h3>`;
    return;
  }
  let stream;
  const stop = () => stream?.getTracks().forEach(track => track.stop());
  d.addEventListener('close', stop);
  try {
    const detector = new BarcodeDetector({ formats: ['qr_code'] });
    reader.innerHTML = '<video playsinline muted autoplay></video>';
    const video = $('video', reader);
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
    if (!d.open) return stop();
    video.srcObject = stream;
    await video.play();
    while (d.open) {
      const [code] = await detector.detect(video);
      if (!d.open) break;
      if (code) {
        const url = new URL(code.rawValue, location.origin);
        if (url.origin !== location.origin || !/^\/m\/point\/[^/]+$/.test(url.pathname)) {
          reader.textContent = '无法识别该点位，请使用当前服务生成的二维码。';
          break;
        }
        d.close();
        location.assign(url.pathname);
        break;
      }
      await new Promise(resolve => setTimeout(resolve, 240));
    }
  } catch { reader.textContent = '无法启动扫码，请检查相机权限。'; }
  finally { stop(); }
}

async function choose(projectId) {
  const version = ++loading;
  try {
    if ($('#point-list')) phone.innerHTML = empty('正在切换项目…');
    const projects = await api.projects();
    const project = selectedProject(projects, projectId);
    if (!project) {
      frame(1, `<p>尚无施工项目。</p><a class="btn" href="/admin">前往管理后台新建项目</a>`);
      $('#scan').onclick = run(scan);
      return;
    }
    const { points, areas } = await api.project(project.id);
    if (loading !== version) return;
    local('project', project.id);
    selectedArea = '';
    frame(1, `${projectSelect(projects, project.id)}
      <div class="chips">${[{id:'',name:'全部区域'}, ...areas].map(a =>
        `<button data-area="${esc(a.id)}" aria-pressed="${!a.id}">${esc(a.name)}</button>`).join('')}</div>
      <label class="search">${icon('search',19)}<input type="search" id="search" placeholder="搜索点位名称或编号" aria-label="搜索点位名称或编号"></label>
      <div class="row point-heading"><h2>选择施工点位</h2><small id="count"></small></div>
      <div id="point-list"></div>`);
    $('#scan').onclick = run(scan);
    $('#project').onchange = e => choose(e.target.value);
    function filter() {
      const q = $('#search').value.trim().toLowerCase();
      const results = points.filter(p => (!selectedArea || p.area_id === selectedArea) && (p.code+' '+p.name).toLowerCase().includes(q));
      $('#count').textContent = results.length + ' 个点位';
      $('#point-list').innerHTML = results.map(p => `<article class="point-tile">
        <button class="point-card" data-point="${esc(p.id)}" data-point-id="${esc(p.id)}" data-code="${esc(p.code)}">
        <span class="tile-code">${esc(p.code)}</span><span><strong>${esc(p.name)}</strong><small>${esc(p.area_name)}　${badge(p.status, p.status === 'pending' ? '未打卡' : null)}</small></span>
        ${icon('right')}</button>${qrButton(p)}</article>`).join('') || empty('没有匹配点位，请调整搜索或区域。');
    }
    $('#search').oninput = filter;
    $('.chips').onclick = e => {
      const btn = e.target.closest('[data-area]');
      if (!btn) return;
      selectedArea = btn.dataset.area;
      $('.chips').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b === btn));
      filter();
    };
    $('#point-list').onclick = e => {
      const b = e.target.closest('button');
      if (!b) return;
      const p = points.find(v => v.id === (b.dataset.qr || b.dataset.point));
      if (b.dataset.qr) qrModal(p);
      else capture(p);
    };
    filter();
  } catch (err) {
    if (loading === version) failure(err, () => choose(projectId), phone);
  }
}

function capture(p) {
  local('project', p.project_id);
  frame(2, `<div class="row"><h2 class="point-title"><em>${esc(p.code)}</em>${esc(p.name)}</h2>${qrButton(p)}</div>
    <div class="target-row">${picture(p.target_url, '目标效果图')}
      <div><strong>对照效果图检查</strong><div class="tags">${tags(p.checklist)}</div></div></div>
    <form id="checkin" class="stack">
      <div class="capture">
        <label class="camera-label"><input class="visually-hidden" id="photo" name="photo" type="file" accept="image/*" capture="environment">
          <img id="preview" alt="本地现场照预览" hidden>
          <span>${icon('camera',32)}<strong>拍照 / 从相册选现场照</strong><small>请尽量与效果图保持相同角度</small></span>
        </label>
        <label class="album">${icon('photo')}从相册选择<input class="visually-hidden" id="album" type="file" accept="image/jpeg,image/png"></label>
      </div>
      <label>施工人<input id="worker" name="worker" value="${esc(local('worker'))}" autocomplete="name" maxlength="40" placeholder="自动记住姓名"></label>
      <label>现场备注 <small>选填</small><input id="note" name="note" maxlength="200" placeholder="例如，已补装"></label>
      <label class="check"><input id="demo" type="checkbox">演示测试照 <small>可在保密中心单独销毁</small></label>
      <div class="submit-bar"><button type="submit" class="primary big" id="submit" disabled>${icon('check',21)}一键提交对照验收</button>
        <small id="progress" role="status">支持 JPG / PNG，最大 15 MB · 仅限项目内部使用</small></div>
    </form>`);
  $('[data-qr]').onclick = () => qrModal(p);
  const submit = $('#submit'), preview = $('#preview'), progress = $('#progress');
  for (const input of phone.querySelectorAll('input[type=file]')) {
    input.onchange = run(async () => {
      const selected = input.files[0];
      if (!selected) return;
      input.value = '';
      submit.disabled = true;
      if (previewURL) URL.revokeObjectURL(previewURL);
      preview.removeAttribute('src');
      preview.hidden = true;
      file = null;
      progress.textContent = '支持 JPG / PNG，最大 15 MB · 仅限项目内部使用';
      validateImage(selected);
      previewURL = URL.createObjectURL(selected);
      preview.src = previewURL;
      const url = previewURL;
      try { await preview.decode(); }
      catch { if (url === previewURL) toast('照片无法读取，请选择其他 JPG 或 PNG 图片。'); return; }
      if (url !== previewURL) return;
      file = selected;
      preview.hidden = false;
      submit.disabled = false;
      progress.textContent = '已在本机预览 · 提交后自动去除定位信息并添加水印';
    });
  }
  $('#checkin').onsubmit = run(async e => {
    e.preventDefault();
    if (!file) return;
    const worker = $('#worker').value.trim();
    local('worker', worker);
    const params = { point_id: p.id, worker, note: $('#note').value.trim(), is_demo: $('#demo').checked ? '1' : '0' };
    await busy(submit, async () => {
      const start = performance.now();
      const tick = () => progress.textContent = '正在上传并对照效果图 · ' + ((performance.now()-start)/1000).toFixed(1) + ' 秒';
      tick();
      const timer = setInterval(tick, 100);
      const fields = phone.querySelectorAll('input');
      fields.forEach(el => el.disabled = true);
      try {
        const data = await api.checkin(params, file);
        result(data);
      } catch (error) {
        progress.textContent = error.message;
        throw error;
      } finally {
        clearInterval(timer);
        fields.forEach(el => el.disabled = false);
      }
    }, '正在验收…');
  });
}
function result({ checkin: c, point: p, elapsed_ms }) {
  const dims = c.dimensions;
  const metrics = [['主色一致', 1-dims.color_shift], ['结构一致', 1-dims.structure_diff], ['场内完整度', 1-dims.emptiness], ['关键元素覆盖率', dims.coverage]];
  frame(3, `<section id="result" class="result ${esc(c.verdict)}">
      <div class="row"><b>${esc(p.code)}　${esc(p.name)}</b><small>第 ${esc(c.round_no)} 轮 · ${esc(elapsed_ms)} ms</small></div>
      <div class="row verdict"><h2>${icon(c.verdict === 'retake' ? 'camera' : c.verdict,28)}${labels[c.verdict]}</h2>
        <span>匹配度 <strong>${pct(c.score)}</strong> / 100</span></div>
      ${metrics.map(([label,v]) => `<div class="metric">${label}${bar(v*100)}<b>${pct(v*100)}%</b></div>`).join('')}
    </section>
    <ul class="reasons">${c.reasons.map(reason => `<li>${esc(reason)}</li>`).join('')}</ul>
    ${p.status === 'rectifying' ? '<p class="caution">整改尚未通过，点位仍处于待整改状态。</p>' : ''}
    ${compare(c,p.target_url)}
    <div class="stack result-actions"><button class="primary big" id="next">继续拍下一个点位 ${icon('right')}</button>
      <button id="again">${icon('camera')}重新补拍本点位</button>
      <a class="link" href="/?project_id=${enc(p.project_id)}">去进度大屏查看</a></div>`);
  $('#again').onclick = () => capture(p);
  $('#next').onclick = () => {
    if (scanned) location.assign('/m?project_id=' + enc(p.project_id));
    else choose(p.project_id);
  };
}

async function init() {
  if (!scanned) return choose();
  try {
    const { point } = await api.point(decodeURIComponent(match[1]));
    capture(point);
  } catch (err) {
    failure(err, init, phone);
    phone.insertAdjacentHTML('beforeend','<a class="btn" href="/m">返回点位列表</a>');
  }
}
init();
