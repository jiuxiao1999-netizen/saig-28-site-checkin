import { api } from './api.js';
import { $, app, esc, icon, run, busy, failure, toast, modal, auditTable } from './ui.js';

let version = 0;
function confirmPurge(scope, counts) {
  const all = scope === 'all';
  const d = modal(all ? '确认销毁全部项目照片' : '确认销毁演示测试照', `<form class="stack">
    <div class="danger-box">${icon('mismatch',23)}<div><b>文件将移入本机废纸篓，应用内无法撤销</b>
      <p>${all ? '将销毁所有项目的演示和真实打卡照' : '将销毁所有项目的演示测试照，保留真实打卡照'}，当前共 ${Number(all?counts.total:counts.demo)} 条。原图、水印图和差异图将一并删除，相关点位状态将重新计算。</p></div></div>
    <label>请输入大写 <b>PURGE</b> 确认<input id="confirm" type="text" autocomplete="off" spellcheck="false" placeholder="PURGE" required></label>
    ${all?'<label class="check"><input type="checkbox" required id="aware">我已知晓全部销毁</label>':''}
    <div class="actions"><button type="button" data-close>取消</button>
    <button type="submit" class="danger" id="purge" disabled>${icon('trash')}确认销毁</button></div>
  </form>`, 'danger-dialog');
  const form = $('form',d), submit = $('#purge',d);
  const ready = () => $('#confirm',d).value === 'PURGE' && (!all || $('#aware',d).checked);
  form.oninput = () => submit.disabled = !ready();
  form.onsubmit = run(async e => {
    e.preventDefault();
    if (!ready()) return;
    await busy(submit, async () => {
      const fields = d.querySelectorAll('input, [data-close]');
      fields.forEach(f=>f.disabled=true);
      try {
        const result = await api.purge(scope);
        d.close();
        toast('已销毁 '+result.deleted_checkins+' 条打卡记录、'+result.deleted_files+' 个文件，剩余 '+result.remaining_total+' 条。');
        await load();
      } finally { fields.forEach(f=>f.disabled=false); }
    },'销毁中…');
  });
}

function sample(text) {
  return `<div class="watermark" aria-label="45° 平铺水印样例">
    <svg viewBox="0 0 400 176" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <path fill="#263d57" d="M0 150L202 93 400 150V176H0Z"/><path fill="#435871" d="M80 130V54L220 12 333 50V132L220 98Z"/>
      <path fill="#7390a9" d="M80 130V54L220 12V98Z"/>
      <path stroke="#bdd1dd" stroke-width="2" fill="none" d="M80 130V54L220 12 333 50V132L220 98Z M80 89L220 46 333 83 M80 112L220 74 333 109 M220 12V98 M105 46V123 M133 38V115 M162 30V108 M191 21V102 M250 22V107 M281 32V116 M309 42V124"/>
      <path fill="#172a40" d="M0 172L220 108 400 166V176H0Z"/>
    </svg><div>${Array.from({length:12},()=>`<span>${esc(text)}</span>`).join('')}</div><b>防泄密水印样例 · 45° 平铺</b></div>`;
}
async function load() {
  const v = ++version;
  try {
    const [data,h,config] = await Promise.all([api.privacy(),api.health().catch(()=>null),api.config().catch(()=>null)]);
    if (v!==version) return;
    const {policy:p,counts:c,recent_audit,purge_history} = data;
    const off = h?.mm_hook_enabled === false;
    const policies = [
      ['元数据清理',p.exif_stripped===true,'自动剥离 EXIF、GPS 定位及设备信息'],
      ['原图隔离',p.raw_dir_exposed===false,'raw/ 目录物理隔离，不对外暴露'],
      ['水印规则',!!p.watermark_text,p.watermark_text],
      ['网络出站策略',p.outbound_policy==='deny-all',p.outbound_policy],
      ['照片比对',p.outbound_requests===0,'仅在本机离线处理'],
      ['外部复核',off,off?'默认关闭':'请核验本机配置']
    ];
    app.innerHTML = `<div class="page-heading"><h1>内部保密中心</h1><button id="reload">${icon('refresh')}刷新状态</button></div>
      <section class="card policy">
        <div><h2>${icon('shield',28)}照片只用于项目内部施工验收，严禁外传</h2>
        <div class="rules">${policies.map(([title,ok,value])=>`<div class="${ok?'good':'bad'}">${icon(ok?'passed':'mismatch',18)}
          <div><b>${title}</b><span>${ok?esc(value):'状态异常或未核验，请检查配置'}</span></div></div>`).join('')}</div></div>
        ${sample(p.watermark_text)}</section>
      <section class="storage card">${[['内部照片总量',c.total],['演示测试照',c.demo],['真实打卡照',c.real],['占用空间',Number(c.photos_mb).toFixed(2)]].map(([title,val],i)=>
        `<div><span>${title}</span><b>${esc(val)}<small>${i===3?' MB':' 张'}</small></b></div>`).join('')}</section>
      <section class="card destruction"><div class="section-head"><h2>${icon('trash',20)}照片销毁</h2><small>移入本机废纸篓，保留操作审计</small></div>
        <div class="purge-options">${['demo','all'].map(scope=>`<div><div><h3>${scope==='demo'?'仅销毁演示测试照':'销毁全部项目照片'}</h3>
          <p>${scope==='demo'?'只清理标记为演示的记录，保留真实打卡照。':'清理全部打卡照及差异图，影响所有项目。'}</p></div>
          <button class="${scope==='all'?'danger':'danger-outline'}" data-scope="${scope}" ${config?.purge_available===false?'disabled':''}>
          ${scope==='demo'?'销毁演示测试照':'全部销毁'}</button></div>`).join('')}</div>
        ${config?.purge_available===false?'<p class="hint">本机已关闭销毁功能。</p>':''}</section>
      <section class="card log-card"><div class="section-head"><h2>照片访问与销毁审计</h2>
        <div class="seg"><button data-tab="all" aria-pressed="true">最近操作</button><button data-tab="purge" aria-pressed="false">销毁记录</button></div>
      </div><div id="audit">${auditTable(recent_audit)}</div></section>`;
    $('#reload').onclick = load;
    document.querySelectorAll('[data-scope]').forEach(b=>b.onclick=()=>confirmPurge(b.dataset.scope,c));
    document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{
      document.querySelectorAll('[data-tab]').forEach(el=>el.setAttribute('aria-pressed',b===el));
      $('#audit').innerHTML = auditTable(b.dataset.tab==='all'?recent_audit:purge_history);
    });
  } catch(err){ if (v===version) failure(err, load); }
}
load();
