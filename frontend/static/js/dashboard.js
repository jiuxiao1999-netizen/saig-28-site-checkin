import { api, qrPath } from './api.js';
import { $, app, icon, esc, stamp, run, busy, toast, empty, failure, local, modal, projectSelect, selectedProject,
  tags, badge, labels, picture, compare, bar, pct, canRectify, copyText, importModal, targetModal, qrButton, qrModal } from './ui.js';
import { planmap } from './planmap.js';

let data, group = 'area', filter = 'issues', summary, version = 0, groupVersion = 0;
let loading = false;
const compact = matchMedia('(max-width: 650px)');
const filters = [
  ['all','总点位','grid','total'], ['passed','已完成','passed','passed'], ['missing','缺项合计','missing','missing_total'],
  ['mismatch','与效果图不符','mismatch','mismatch'], ['rectifying','待整改','rectifying','rectifying']
];

function kpis(s) {
  const rate = pct(s.rate);
  return `<section id="kpis" aria-label="项目进度">
    <div class="rate"><svg viewBox="0 0 80 80" role="img" aria-label="总完工率 ${rate}%">
      <circle cx="40" cy="40" r="33"/><circle cx="40" cy="40" r="33" pathLength="100" stroke-dasharray="${rate} 100" transform="rotate(-90 40 40)"/>
      <text x="40" y="46" text-anchor="middle">${rate}%</text></svg>
      <div><b>总完工率</b><small>${s.passed} / ${s.total} 点位完成</small></div></div>
    ${filters.map(([key,title,glyph,prop]) => `<button class="kpi ${key}" data-filter="${key}" aria-pressed="${filter===key}">
      <span>${title}</span><b>${Number(s[prop])}</b><i>${icon(glyph,21)}</i>
      ${key==='missing'?`<small>含未打卡 ${Number(s.pending)}</small>`:''}</button>`).join('')}
    </section>`;
}

function mapContent(full = false) {
  const { width, height } = data.project;
  return `<div class="drawing">${planmap(data, compact.matches && !full)}
    <small class="scale">${Number(width)/10} × ${Number(height)/10} m</small>
    </div>`;
}
function statsTable(rows) {
  return rows?.length ? `<div class="scroll"><table class="stats"><thead><tr><th>${group==='area'?'区域':'施工队'}</th><th>完成 / 总数</th><th>缺项</th><th>不符</th><th>待整改</th></tr></thead>
    <tbody>${rows.map(r => `<tr>
      <td><b>${esc(r.name)}</b><div class="mini">${bar(r.rate)}${pct(r.rate)}%</div></td>
      <td><strong>${r.passed}</strong> / ${r.total}</td><td>${r.missing_total}</td><td>${r.mismatch}</td><td>${r.rectifying}</td>
    </tr>`).join('')}</tbody></table></div>` : empty('当前项目暂无统计数据');
}
async function updateGroup(nextGroup) {
  group = nextGroup;
  const v = ++groupVersion;
  document.querySelectorAll('[data-group]').forEach(b => b.setAttribute('aria-pressed', b.dataset.group === group));
  try {
    const {rows} = await api.stats(data.project.id, group);
    if (v===groupVersion) $('#stats').innerHTML = statsTable(rows);
  } catch(err) {
    if (v===groupVersion) failure(err, () => updateGroup(group), $('#stats'));
  }
}

function renderList(scroll = false) {
  const points = data.points.filter(p => filter === 'all' || (filter === 'issues' ? p.status !== 'passed' :
    filter === 'missing' ? ['pending','missing'].includes(p.status) : p.status === filter));
  const issues = new Map((summary?.issues || []).map(i=>[i.point_id,i]));
  const title = filter === 'issues' ? '问题与缺项清单' : (filter === 'all' ? '全部点位' : filters.find(f => f[0] === filter)[1]);
  $('#list').innerHTML = `<div class="section-head"><h2>${icon('list',20)}${title} <small>${points.length}</small></h2>
    <div class="seg"><button data-filter="issues" aria-pressed="${filter==='issues'}">待跟进</button>
    <button data-filter="all" aria-pressed="${filter==='all'}">全部点位</button></div></div>
    ${points.length ? `<div class="list-head"><span>点位</span><span>区域 / 施工队</span><span>验收状态</span><span>差异原因</span><span>操作</span></div>
    ${points.map(p => {
      const issue = issues.get(p.id);
      return `<div class="point-row" data-point="${esc(p.id)}">
        <button class="plain name-cell"><em>${esc(p.code)}</em>${esc(p.name)}</button>
        <div class="team-cell">${esc(p.area_name)}<small>${esc(p.team_name)}</small></div>
        <div>${badge(p.status)}</div>
        <div class="reason-cell">${issue?.diff_url ? picture(issue.diff_url,'红框差异标注图','thumb'):''}
        <span>${esc(p.reasons?.[0] || (p.status==='pending'?'等待施工人员提交现场照':'暂无差异记录'))}</span></div>
        <div class="row-actions">${canRectify(p)?`<button class="link" data-rectify="${esc(p.id)}">下发整改</button>`:
          qrButton(p)}
          <button class="link">详情 ${icon('right',14)}</button></div></div>`;
    }).join('')}` : empty(filter==='issues' ? '当前没有待跟进的点位。' : '该状态暂无点位。')}`;
  document.querySelectorAll('#kpis [data-filter]').forEach(b=>b.setAttribute('aria-pressed', b.dataset.filter === filter));
  if (scroll) $('#list').scrollIntoView({block:'start',behavior: matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
}

async function load(id, reset = false, background = false) {
  const v = ++version;
  const grouping = groupVersion;
  loading = true;
  if (reset) {
    filter = 'issues';
    app.innerHTML = empty('正在切换项目…');
  }
  try {
    const projects = await api.projects();
    if (v !== version || (background && !canPoll())) return;
    const selected = selectedProject(projects, id);
    if (!selected) {
      data = null;
      app.innerHTML = `<section class="card empty"><p>暂无项目，请先导入方案或新建项目。</p><a class="btn primary" href="/admin">管理项目</a></section>`;
      return;
    }
    const pid = selected.id;
    const [detail, grouped, report] = await Promise.all([api.project(pid),api.stats(pid,group).catch(()=>null),api.report(pid).catch(()=>null)]);
    if (v !== version) return;
    if (background && (!canPoll() || grouping !== groupVersion)) return;
    if (background && (!grouped || !report)) {
      $('#sync').textContent = '更新未完成 · 显示上次数据';
      return;
    }
    if (background && JSON.stringify(detail) === JSON.stringify(data) && summary && grouped && report && $('#stats table') && projects.length === $('#project').options.length) {
      $('#sync').textContent = '已更新 ' + new Date().toTimeString().slice(0,8);
      return;
    }
    groupVersion++;
    data = detail;
    summary = report;
    const { project,stats,points } = detail;
    if (!background) local('project', pid);
    if (location.search) history.replaceState(null,'','/');
    app.innerHTML = `<section class="project-head">
      <div class="project-title"><h1>${projectSelect(projects,pid)}</h1>
        <div class="meta">${icon('pin',15)}<span>${esc(project.venue_name || '施工现场')}</span><i></i><button class="link" id="refresh">${icon('refresh',13)}<span id="sync">已更新 ${new Date().toTimeString().slice(0,8)}</span></button></div></div>
      <div class="tools"><button id="import">${icon('upload')}一键导入 #26 方案</button>
        <button data-export="xlsx">${icon('xlsx')}导出 Excel 进度表</button>
        <button data-export="pdf">${icon('pdf')}导出 A4 PDF 报告</button>
        <button class="primary" id="wechat">${icon('chat',19)}一键复制微信汇报</button></div>
      </section>
      ${kpis(stats)}
      <div class="board">
        <section class="card map-card">
          <div class="section-head"><h2>${icon('map',20)}施工点位平面图</h2>
            <div class="legend">${['passed','pending','missing','mismatch','rectifying'].map(s=>`<span class="${s}"><i></i>${s==='pending'?'未打卡': s==='mismatch'?'不符':labels[s]}</span>`).join('')}</div>
            <button id="expand" class="square" title="放大平面图" aria-label="放大平面图">${icon('expand')}</button></div>
          <div id="planmap">${mapContent()}</div></section>
        <section class="card summary">
          <div class="section-head"><h2>${icon('chart',20)}进度统计</h2>
            <div class="seg"><button data-group="area" aria-pressed="${group==='area'}">按区域</button><button data-group="team" aria-pressed="${group==='team'}">按施工队</button></div></div>
          <div id="stats">${grouped ? statsTable(grouped.rows): empty('统计加载失败，请点击分组重试。')}</div>
          <div class="cover">${picture(selected.cover_url || points[0]?.target_url, '项目效果图')}<b>${icon('photo')}项目效果图</b></div>
        </section>
      </div>
      <section class="card" id="list"></section>`;
    renderList();
    if (!summary) toast('差异缩略图暂不可用，请打开点位详情查看。');
    $('#project').onchange = e => load(e.target.value, true);
    $('#refresh').onclick = () => load(pid);
    $('#import').onclick = () => importModal(newId => load(newId,true));
    $('#wechat').onclick = run(e => busy(e.currentTarget, () => wechat(pid)));
    $('#expand').onclick = () => {
      const d = modal('施工点位平面图', mapContent(true), 'wide map-large');
      $('.drawing', d).addEventListener('click', pointClick);
    };
    if (grouped && grouped.group_by!==group) updateGroup(group);
  } catch(err) {
    if (v!==version || (background && !canPoll())) return;
    if (background) $('#sync').textContent = '连接中断 · 显示上次数据';
    else failure(err, () => load(id));
  } finally {
    if (v===version) loading = false;
  }
}
async function wechat(pid) {
  const {wechat_text} = await api.report(pid);
  const d = modal('微信汇报预览', `<textarea rows="14" readonly>${esc(wechat_text)}</textarea>
    <div class="actions"><button data-close>关闭</button><button class="primary">${icon('copy')}一键复制</button></div>`);
  $('.primary', d).onclick = run(() => copyText(wechat_text, $('textarea',d)));
}
async function download(format) {
  const pid = data.project.id;
  const blob = await api.export(pid, format);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = 'saig28_progress_'+pid+'.'+format;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}

function review(p, action, refresh) {
  const rectify = action === 'rectify';
  const title = rectify ? '下发整改单' : '人工复核通过';
  const d = modal(title, `<form class="stack">
    <b>${esc(p.code)}　${esc(p.name)}</b>
    <label>负责人<input id="actor" required maxlength="40" value="${esc(local('actor') || '项目负责人')}"></label>
    ${rectify?`<label>指派施工队<input id="assignee" maxlength="80" value="${esc(p.team_name)}"></label>`:''}
    <label>${rectify?'整改要求':'复核说明'}<textarea id="reason" rows="4" maxlength="500" ${rectify?'required':''}>${rectify?esc(p.reasons?.join('\n')):''}</textarea></label>
    <div class="actions"><button type="button" data-close>取消</button><button class="primary">确认${rectify?'下发':'通过'}</button></div></form>`);
  $('form',d).onsubmit = run(async e => {
    e.preventDefault();
    const actor = $('#actor',d).value.trim(), reason = $('#reason',d).value.trim();
    if (!actor || (rectify && !reason)) throw new Error('请填写负责人和操作要求。');
    await busy($('.primary',d),async () => {
      await api[action](p.id, { actor,reason, ...(rectify?{assignee:$('#assignee',d).value.trim()}:{}) });
      local('actor',actor);
      d.close();
      toast(rectify?'整改单已下发，等待复拍。':'人工复核已通过。');
      await refresh();
    });
  });
}
function pointClick(e) {
  const target = e.target.closest('[data-point]');
  if (target && !e.target.closest('a,[data-view],[data-rectify]')) drawer(target.dataset.point);
}
function drawer(id) {
  const d = modal('点位验收详情', empty('正在加载点位…'), 'drawer');
  const body = $('.dialog-body', d);
  const pid = data.project.id;
  const refresh = () => Promise.all([load(pid), render()]);
  async function render() {
    try {
      const {point:p,checkins} = await api.point(id);
      if (!d.open) return;
      const latest = checkins[0];
      body.innerHTML = `<div class="row"><h2 class="point-title"><em>${esc(p.code)}</em>${esc(p.name)}</h2>${badge(p.status)}</div>
        <div class="specs"><dl>${[['区域',p.area_name],['施工队',p.team_name],['规格',p.spec],['材质',p.material]].map(([k,v]) => `<dt>${k}</dt><dd>${esc(v||'—')}</dd>`).join('')}</dl>
        <button class="plain" id="qr" title="查看本点位二维码"><img src="${esc(qrPath(id))}" alt="点位二维码"></button></div>
        <div class="tags">${tags(p.checklist)}</div>
        <div class="operations">
          <button class="primary" data-qr>${icon('qr')}手机扫码打卡二维码</button>
          <button id="target">${icon('photo')}更换目标效果图</button>
          <button id="rectify" ${canRectify(p)?'':'disabled'}>下发整改单</button>
          <button id="accept" ${p.status==='passed'?'disabled':''}>人工复核通过</button>
        </div>
        <h3>最新对照 ${latest?`<small>匹配度 ${pct(latest.score)} / 100</small>`:''}</h3>
        ${latest?compare(latest,p.target_url):picture(p.target_url,'目标效果图')}
        ${!latest?'<p>尚未打卡，提交现场照后即可查看对比结果。</p>':''}
        <h3>打卡记录 <small>${checkins.length} 轮</small></h3>
        ${checkins.map((c,i) => `<details class="history" ${i===0?'open':''}>
          <summary>Round ${esc(c.round_no)}　${badge(c.verdict)}　${pct(c.score)} 分</summary>
          <p>${stamp(c.created_at)}　${esc(c.worker || '未署名')} ${c.is_demo?'（演示）':''}</p>
          ${c.note?`<p>备注　${esc(c.note)}</p>`:''}<ul class="reasons">${c.reasons.map(r=>`<li>${esc(r)}</li>`).join('')}</ul>
          ${i?compare(c,p.target_url):''}</details>`).join('') || empty('暂无打卡记录')}`;
      $('#qr',d).onclick = $('[data-qr]',d).onclick = () => qrModal(p);
      $('#rectify',d).onclick = () => review(p,'rectify',refresh);
      $('#accept',d).onclick = () => review(p,'accept',refresh);
      $('#target',d).onclick = () => targetModal(p,refresh);
    } catch(err) { failure(err,render,body); }
  }
  render();
}

app.addEventListener('click', run(async e => {
  const b = e.target.closest('button');
  if (b?.dataset.filter) { filter = b.dataset.filter; renderList(b.classList.contains('kpi')); }
  else if (b?.dataset.group) await updateGroup(b.dataset.group);
  else if (b?.dataset.export) await busy(b,()=>download(b.dataset.export),'生成中…');
  else if (b?.dataset.qr) qrModal(data.points.find(p=>p.id===b.dataset.qr));
  else if (b?.dataset.rectify) review(data.points.find(p=>p.id===b.dataset.rectify),'rectify',()=>load(data.project.id));
  else pointClick(e);
}));
document.addEventListener('keydown',e=>{
  if (['Enter',' '].includes(e.key) && e.target.matches('.map-point')) { e.preventDefault(); drawer(e.target.dataset.point); }
});
compact.addEventListener('change',()=>{ if ($('#planmap')) $('#planmap').innerHTML = mapContent(); });
function canPoll() {
  return document.visibilityState === 'visible' && data && $('#sync') && !$('.tools button:disabled, dialog[open]')
    && !document.activeElement?.matches('select, input, textarea');
}
function poll() {
  if (!loading && canPoll()) load(data.project.id,false,true);
}
setInterval(poll,3000);
document.addEventListener('visibilitychange', poll);
load();
