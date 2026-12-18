import { api, base64, pointPath, qrPath, validateImage } from './api.js';
import { $, app, icon, esc, run, busy, toast, failure, empty, stamp, projectSelect, selectedProject, local,
  qrNote, qrButton, qrModal, pct, bar, badge, picture, modal, targetModal, importModal, auditTable } from './ui.js';

const weights = { color_shift:'主色', structure_diff:'结构', emptiness:'空场', coverage:'关键元素' };
const names = {
  sharpness:'最低清晰度',brightness_min:'亮度下限',brightness_max:'亮度上限',missing_emptiness:'空场判缺',
  missing_coverage:'缺项覆盖上限', low_coverage:'低覆盖界限', missing_structure:'缺项结构差',
  score:'合格分数',coverage:'最低覆盖率',emptiness:'空场上限',color_shift:'色偏上限',
  structure_diff:'结构差上限',correlation:'锚点相关性',
  block_bad:'异常格差异线',cluster_size:'连续异常格数',cluster_mean:'异常区均差',local_score_cap:'局部异常分数上限',
  dark_target_min:'目标亮度下限',dark_photo_max:'暗格亮度上限',dark_drop:'最低亮度降幅',dark_cluster_size:'连续强暗格数',
  fine_correlation:'滑窗相关性',change_delta:'局部色差下限',change_with_edge_loss:'边缘丢失时色差下限',change_cluster_size:'连续突变格数',
};
const duration = s => [Math.floor(s/3600),Math.floor(s%3600/60),Math.floor(s%60)].map(v=>String(v).padStart(2,'0')).join(':');
let version=0, ledgerVersion=0, logVersion=0, activeId, logType='logs', wall=false;

function nodeInfo({service,version,port,uptime_s,db,privacy,engine}, health) {
  const secure = privacy.outbound_requests === 0 && privacy.outbound_policy === 'deny-all';
  return `<div class="admin-grid"><section class="card node-card">
    <div class="section-head"><h2>${icon('grid',20)}本机服务</h2>
      ${badge(health?.ok && health.db==='ok'?'passed':'missing',health?.ok && health.db==='ok'?'运行正常':'状态待核验')}</div>
    <div class="node-id"><strong>${esc(service)}</strong><small>v${esc(version)}</small></div>
    <div class="facts">
       ${[['监听端口', port],['运行时长', duration(uptime_s)],['数据库容量',Number(db.size_kb).toFixed(1)+' KB'],['项目',db.projects],['点位',db.points],['打卡记录',db.checkins],['照片总数',db.photos]].map(([label,value])=>
        `<div><small>${label}</small><b>${esc(value)}</b></div>`).join('')}
    </div>
    <div class="policy-line ${secure?'good':'bad'}">${icon('lock')}出站策略 <b>${secure?'禁止外部请求':'请核查配置'}</b></div>
    <div class="policy-line ${privacy.mm_hook_enabled===false?'good':'bad'}">${icon('shield')}多模态复核插槽 <b>${privacy.mm_hook_enabled===false?'已关闭 · 本地比对':'请核查配置'}</b></div>
    </section>
    <section class="card engine">
      <div class="section-head"><h2>${icon('scan',20)}视觉引擎参数</h2><small>${esc(engine.version)}</small></div>
      <div class="weights">${Object.entries(engine.weights).map(([key,v])=>`<div>${esc(weights[key] || key)}<b>${pct(v*100)}%</b>${bar(v*100)}</div>`).join('')}</div>
      <div class="thresholds">${Object.entries(engine.thresholds).map(([key,v])=>`<div title="${esc(key)}"><span>${esc(names[key]||key)}</span><b>${esc(v)}</b></div>`).join('')}</div>
      <p class="hint">参数来自本机引擎。pytest 需在本机单独运行，后台不触发测试。</p>
    </section></div>`;
}
function apiLogs(logs) {
  return !logs.length ? empty('暂无调用记录') : `<div class="scroll"><table><thead><tr><th>时间</th><th>方法</th><th>请求路径</th><th>状态码</th><th>耗时</th><th>详情</th></tr></thead>
    <tbody>${logs.map(l => `<tr><td>${stamp(l.ts)}</td><td>${esc(l.method)}</td><td class="detail">${esc(l.path)}</td>
    <td class="${l.status<400?'good':'bad'}">${esc(l.status)}</td><td>${esc(l.ms)} ms</td><td class="detail">${esc(l.detail || '—')}</td></tr>`).join('')}</tbody></table></div>`;
}
async function logs(type) {
  const v = ++logVersion;
  logType = type;
  document.querySelectorAll('[data-log]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.log===type));
  try {
    const data = await api.logs(type);
    if (v===logVersion) $('#logs').innerHTML = type==='audit' ? auditTable(data.logs) : apiLogs(data.logs);
  } catch (err) { if (v===logVersion && $('#logs')) failure(err,()=>logs(type),$('#logs')); }
}

function newProject() {
  const d = modal('新建现场项目', `<form class="stack">
    <label>项目名称<input required maxlength="80" name="projectName" placeholder="例如，江岸区展览搭建"></label>
    <label>场地名称<input name="venue" maxlength="80" placeholder="选填"></label>
    <div class="pair"><label>场地宽度（米）<input type="number" min="1" max="10000" step="0.1" name="width" value="24" required></label>
    <label>场地纵深（米）<input type="number" min="1" max="10000" step="0.1" name="height" value="16" required></label></div>
    <label>点位清单 <small>每行一个，后四项选填</small><textarea name="points" required rows="5" placeholder="点位名称，区域，施工队，规格，检查项&#10;主舞台，舞台区，搭建一队，10 × 4 米，地毯/背景墙"></textarea></label>
    <label>共用目标效果图（选填）<input type="file" accept="image/jpeg,image/png"></label>
    <small>点位按顺序均匀排列。未上传时使用默认图，请在打卡前到台账更换。</small>
    <div class="actions"><button data-close type="button">取消</button><button class="primary">创建项目</button></div>
  </form>`);
  $('form',d).onsubmit = run(async e => {
    e.preventDefault();
    const fields = new FormData(e.target);
    const name=fields.get('projectName').trim(), width=Math.round(Number(fields.get('width'))*10), height=Math.round(Number(fields.get('height'))*10);
    const rows = fields.get('points').split(/\r?\n/).filter(line=>line.trim());
    if (!name || !rows.length) throw new Error('请填写项目名和至少一个点位。');
    const cols = Math.ceil(Math.sqrt(rows.length)), w = width/cols, h=height/Math.ceil(rows.length/cols);
    const points = rows.map((line,i) => {
      const [name,area='现场',team='现场施工队',spec='',items=''] = line.split(/[,，]/).map(v=>v.trim());
      if (!name) throw new Error('请补充第 '+(i+1)+' 行的点位名称。');
      return { name,area,team,spec,checklist:items.split(/[/、]/).map(s=>s.trim()).filter(Boolean),
        x:(i%cols+.1)*w,y:(Math.floor(i/cols)+.1)*h,w:w*.8,d:h*.8 };
    });
    await busy($('.primary',d),async()=>{
      const body = { name,venue_name:fields.get('venue').trim(),width,height,points };
      const image = $('input[type=file]',d).files[0];
      if (image) { validateImage(image); body.target_image_base64 = await base64(image); }
      const result = await api.custom(body);
      d.close();
      toast('项目已创建，共 '+result.imported_points+' 个点位。');
      await load(result.project_id);
    });
  });
}

function qrWall(project, points) {
  return `<div id="wall"><p class="hint">${qrNote()}</p>
    <div class="qr-grid">${points.map(p=>`<article>
      <img src="${esc(qrPath(p.id))}" alt="${esc(p.code)} 点位二维码">
      <h3>${esc(p.code)}　${esc(p.name)}</h3>
      <small>${esc(project.name)} · ${esc(p.area_name)}</small>
      <a class="link" href="${esc(qrPath(p.id))}" download="${esc(p.code)}.png">${icon('download')}下载二维码</a>
      </article>`).join('')}</div></div>`;
}
function pointTable(points) {
  if (!points.length) return empty('该项目没有点位。');
  return `<div class="scroll"><table class="ledger"><thead><tr><th>目标效果图</th><th>点位编号 / 名称</th><th>区域 / 施工队</th><th>验收状态</th><th>轮次</th><th>点位操作</th></tr></thead>
    <tbody>${points.map(p=>`<tr><td>${picture(p.target_url,'目标效果图','thumb')}</td><td><em>${esc(p.code)}</em>${esc(p.name)}</td>
      <td>${esc(p.area_name)}<small>${esc(p.team_name)}</small></td><td>${badge(p.status)}</td><td>${esc(p.round_no)}</td>
      <td><div class="row-actions"><button class="link" data-target="${esc(p.id)}">更换目标效果图</button>${qrButton(p)}
      <a class="link" href="${pointPath(p.id)}">去打卡 ${icon('right',14)}</a></div></td></tr>`).join('')}</tbody></table></div>`;
}
async function ledger(id) {
  const v = ++ledgerVersion;
  $('#ledger').innerHTML = empty('正在加载点位…');
  try {
    const { project,points,stats } = await api.project(id);
    if (v!==ledgerVersion) return;
    activeId = id;
    local('project',id);
    const el = $('#ledger');
    el.innerHTML = `<div class="section-head"><h2>${wall?'批量二维码打印墙':'点位台账'}</h2>
      <div class="row-actions"><button id="wall-toggle">${icon(wall?'list':'qr')}${wall?'返回台账':'批量二维码打印墙'}</button>
      ${wall?`<button class="primary" id="print">${icon('print')}打印</button>`:''}</div></div>
      <div class="breakdown"><b>共 ${stats.total} 个点位</b>${['passed','pending','missing','mismatch','rectifying'].map(key=>`<span>${badge(key)} ${stats[key]}</span>`).join('')}</div>
      ${wall?qrWall(project,points):pointTable(points)}`;
    $('#wall-toggle').onclick = () => { wall = !wall; ledger(id); };
    if (wall) $('#print').onclick = run(async () => {
      await Promise.all([...el.querySelectorAll('img')].map(image=>image.decode()));
      if (el.querySelectorAll('#wall img').length!==points.length || !points.length) throw new Error('二维码尚未完整加载，请刷新重试。');
      window.print();
    });
    el.onclick = e => {
      const b = e.target.closest('[data-qr],[data-target]');
      if (!b) return;
      const p = points.find(p=>p.id === (b.dataset.qr || b.dataset.target));
      if (b.dataset.qr) qrModal(p);
      else targetModal(p,()=>ledger(id));
    };
  } catch (err) { if (v===ledgerVersion) failure(err,()=>ledger(id),$('#ledger')); }
}
async function load(preferred) {
  const v = ++version;
  try {
    const [info,projects,health] = await Promise.all([api.overview(),api.projects(),api.health().catch(()=>null)]);
    if (v!==version) return;
    const p = selectedProject(projects,preferred);
    app.innerHTML = `<div class="page-heading"><div><h1>管理后台</h1><p>服务状态、项目点位与操作记录</p></div>
      <button id="reload">${icon('refresh')}刷新状态</button></div>
      <div id="node">${nodeInfo(info,health)}</div>
      <section class="project-tools card"><div>${p?projectSelect(projects,p.id):'<b>暂无项目</b>'}</div>
        <div class="row-actions"><button id="import">${icon('upload')}一键导入 #26 方案</button>
        <button id="custom" class="primary">${icon('plus')}新建现场项目</button></div></section>
      <section class="card" id="ledger">${empty(p?'正在加载点位…':'请先导入或创建项目。')}</section>
      <section class="card log-card"><div class="section-head"><div class="seg">
        <button data-log="logs">API 调用日志</button><button data-log="audit">操作审计日志</button></div>
        <button id="log-refresh">${icon('refresh')}刷新</button></div><div id="logs"></div></section>`;
    $('#reload').onclick = () => load(activeId);
    $('#import').onclick = () => importModal(load);
    $('#custom').onclick = newProject;
    $('#log-refresh').onclick = () => logs(logType);
    document.querySelectorAll('[data-log]').forEach(b=>b.onclick=()=>logs(b.dataset.log));
    if (p) {
      $('#project').onchange = e => ledger(e.target.value);
      await ledger(p.id);
    }
    await logs(logType);
  } catch (err) { if (v===version) failure(err,()=>load(preferred)); }
}
setInterval(run(async()=>{
  if (document.hidden || $('dialog[open]') || !$('#node')) return;
  const v = version;
  const [info,health] = await Promise.all([api.overview(),api.health()]);
  if (v!==version || !$('#node')) return;
  $('#node').innerHTML = nodeInfo(info, health);
  if (!$('#logs .scroll')?.scrollTop) await logs(logType);
}),20000);
load();
