#!/usr/bin/env node
// Use a separate demo instance. All check-ins are real HTTP uploads tagged is_demo=1.
import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { join, resolve } from 'node:path';

const { chromium } = await import(process.env.PLAYWRIGHT_CORE_PATH
  ? pathToFileURL(resolve(process.env.PLAYWRIGHT_CORE_PATH)).href : 'playwright-core');

const base = 'http://127.0.0.1:8728';
const root = fileURLToPath(new URL('../', import.meta.url));
const output = join(root, 'deliverables/screenshots');
const projectId = 'saig-26';
const fixture = kind => join(root, 'data/fixtures', 'saig_' + kind + '.jpg');
const errors = [];
const pictures = new Map();
let requests = 0;

function local(url) {
  const u = new URL(url);
  return ['data:', 'blob:'].includes(u.protocol) ||
    (u.origin === base && !u.username && !u.password);
}

async function api(route, options = {}) {
  const url = new URL('/api/' + route, base);
  assert(local(url));
  const response = await fetch(url, { ...options, redirect: 'error', signal: AbortSignal.timeout(30000) });
  assert(response.ok, route + ' returned ' + response.status);
  return response.json();
}

async function checkHealth() {
  const h = await api('health');
  assert.equal(h.service, 'saig28-site-checkin');
  assert(h.ok && h.outbound_requests === 0 && h.mm_hook_enabled === false);
  const overview = await api('privacy/overview');
  assert.equal(overview.counts.real, 0, '请改用独立演示服务，避免截入正式施工记录');
  assert.equal(overview.policy.outbound_requests, 0);
}

async function pageFor(browser, width, height, isMobile) {
  const ctx = await browser.newContext({
    viewport: { width, height }, isMobile, hasTouch: isMobile, locale: 'zh-CN',
    deviceScaleFactor: 2, reducedMotion: 'reduce', serviceWorkers: 'block',
  });
  ctx.setDefaultTimeout(15000);
  ctx.on('page', page => {
    page.on('pageerror', e => errors.push('pageerror: ' + e.message));
    page.on('console', m => {
      if (m.type() === 'error') errors.push('console.error: ' + m.text());
    });
  });
  ctx.on('request', req => {
    requests++;
    if (!local(req.url())) errors.push('external request: ' + new URL(req.url()).origin);
  });
  ctx.on('response', res => {
    if (res.status() >= 400) errors.push(res.status() + ' ' + new URL(res.url()).pathname);
  });
  await ctx.route('**/*', route => {
    if (local(route.request().url())) return route.continue();
    errors.push('blocked external URL: ' + new URL(route.request().url()).origin);
    return route.abort('blockedbyclient');
  });
  await ctx.routeWebSocket('**/*', socket => {
    errors.push('unexpected WebSocket: ' + new URL(socket.url()).origin);
    return socket.close();
  });
  return ctx.newPage();
}

async function capture(page, name) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.all([...document.images].filter(i => i.currentSrc || i.getAttribute('src')).map(i => i.decode()));
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    if (document.documentElement.scrollWidth > innerWidth + 1) throw new Error('页面横向溢出');
  });
  assert.deepEqual(errors, []);
  const png = await page.screenshot({ type: 'png', animations: 'disabled', scale: 'css', caret: 'hide' });
  const { width, height } = page.viewportSize();
  assert.equal(png.readUInt32BE(16), width);
  assert.equal(png.readUInt32BE(20), height);
  pictures.set(name + '.png', png);
}

async function mobileFlow(page, points) {
  await page.goto(base + '/m?project_id=' + projectId);
  const led = page.locator('#point-list [data-code="S02"]');
  await led.waitFor();
  assert.equal(await page.locator('#point-list .point-card').count(), 10);
  await capture(page, '01_mobile_step1_select');
  await led.click();
  await page.locator('#photo').setInputFiles(fixture('hue'));
  await page.locator('#preview').waitFor();
  await page.locator('#worker').fill('搭建一队');
  await page.locator('#note').fill('主屏上电，核对画面配色');
  await page.locator('#demo').check();
  await page.locator('#worker').blur();
  await page.evaluate(() => window.scrollTo(0, 0));
  await capture(page, '02_mobile_step2_upload');
  const sent = page.waitForResponse(r => new URL(r.url()).pathname === '/api/checkins' && r.request().method() === 'POST');
  await page.locator('#submit').click();
  const response = await sent;
  assert(response.ok(), 'POST /api/checkins HTTP ' + response.status());
  await page.locator('#result.mismatch').getByText('与效果图不符').waitFor();
  // Chromium can evict the POST body from DevTools. Verify the persisted round via the point API.
  const result = await api('points/' + encodeURIComponent(points.S02.id));
  const latest = result.checkins[0];
  assert.equal(latest.verdict, 'mismatch');
  assert(latest.is_demo && latest.point_id === points.S02.id && result.point.status === 'mismatch');
  assert.equal(latest.round_no, points.S02.round_no + 1);
  assert.equal(await page.locator('#result .metric').count(), 4);
  await page.locator('[data-pane="diff"] img').waitFor();
  await capture(page, '03_mobile_step3_mismatch_diff');
  // Open the same direct route encoded in the point QR via the UI.
  await page.locator('#next').click();
  await page.locator('[data-qr="' + points.S01.id + '"]').click();
  const qr = page.getByRole('dialog', { name: '点位二维码' });
  await qr.locator('img').evaluate(img => img.decode());
  await qr.getByRole('link', { name: '2 步打卡' }).click();
  await page.waitForURL(base + '/m/point/' + encodeURIComponent(points.S01.id));
  await page.getByText(/2 步极速打卡/).waitFor();
  await page.locator('#checkin').waitFor();
  assert.match(await page.locator('.point-title').innerText(), /S01/);
  await capture(page, '04_mobile_qr_2step');
}

async function dashboard(page, points) {
  // Render mixed states by exercising the same application transitions as the crew.
  for (const [code, kind] of Object.entries({
    S01: 'pass', S03: 'pass', S04: 'pass', S05: 'empty', S06: 'pass', S07: 'missing_part', S09: 'pass',
  })) {
    const id = points[code].id;
    const query = new URLSearchParams({ point_id: id, worker: '演示施工队', is_demo: '1', note: '现场验收演示' });
    const res = await api('checkins?' + query, {
      method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: await readFile(fixture(kind)),
    });
    assert(res.checkin.is_demo);
    if (kind === 'pass') assert.equal(res.checkin.verdict, 'passed');
    else assert(['missing', 'mismatch'].includes(res.checkin.verdict));
    if (code === 'S07' && res.point.status !== 'rectifying') {
      const feedback = await api('points/' + encodeURIComponent(id) + '/rectify', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ actor: '项目负责人', reason: '核对签到墙画面并补拍', assignee: points[code].team_name }),
      });
      assert.equal(feedback.point.status, 'rectifying');
    }
  }
  await page.goto(base + '/?project_id=' + projectId);
  const led = page.locator('#planmap svg.plan .map-point[data-code="S02"]');
  await led.waitFor();
  assert.equal(await page.locator('#planmap .map-point').count(), 10);
  await page.locator('#stats tbody tr').first().waitFor();
  await capture(page, '05_dashboard_overview_planmap');
  await page.locator('[data-group="team"]').click();
  await page.getByRole('columnheader', { name: '施工队', exact: true }).waitFor();
  // Keyboard activation works even if this thin screen footprint overlaps another label.
  await led.press('Enter');
  const drawer = page.getByRole('dialog', { name: '点位验收详情' });
  await drawer.locator('[data-pane="diff"] img').waitFor();
  assert(await drawer.locator('#rectify').isEnabled());
  await capture(page, '06_dashboard_drawer_wechat');
  await drawer.getByRole('button', { name: '关闭', exact: true }).click();
  await page.locator('#wechat').click();
  const preview = page.getByRole('dialog', { name: '微信汇报预览' });
  const summary = await preview.locator('textarea').inputValue();
  assert(summary.includes('S02') && summary.includes('%'));
  await capture(page, '06b_dashboard_wechat');
}

async function operations(page) {
  await page.goto(base + '/admin');
  await page.locator('#logs tbody tr').first().waitFor();
  await page.locator('#node .weights').waitFor();
  assert.equal(await page.locator('#node .weights > div').count(), 4);
  assert(await page.locator('#import').isVisible());
  await capture(page, '07_admin_backend');
  await page.locator('[data-log="audit"]').click();
  await page.getByRole('columnheader', { name: '操作人', exact: true }).waitFor();
  await page.locator('.log-card').scrollIntoViewIfNeeded();
  await capture(page, '07b_admin_audit');

  await page.goto(base + '/privacy');
  await page.locator('#audit tbody tr').first().waitFor();
  await page.getByText('仅在本机离线处理', { exact: true }).waitFor();
  assert.equal(await page.locator('.rules .bad').count(), 0);
  await capture(page, '08b_privacy_policy');
  await page.locator('[data-scope="demo"]').click();
  const dialog = page.getByRole('dialog', { name: '确认销毁演示测试照' });
  await dialog.waitFor();
  assert(await dialog.locator('#purge').isDisabled());
  await dialog.locator('#confirm').fill('PURGE');
  assert(await dialog.locator('#purge').isEnabled());
  await capture(page, '08_privacy_redline_purge');
  await dialog.getByRole('button', { name: '取消' }).click();
}

await checkHealth();
const detail = await api('projects/' + projectId);
const points = Object.fromEntries(detail.points.map(p => [p.code, p]));
assert.equal(detail.project.source, 'builtin');
assert.equal(detail.points.length, 10);
assert(detail.points.every(p => p.status === 'pending' && p.round_no === 0), '请使用干净演示实例');
const browser = await chromium.launch({
  channel: 'chrome', headless: true, args: ['--disable-background-networking', '--no-proxy-server'],
});
try {
  const phone = await pageFor(browser, 390, 844, true);
  await mobileFlow(phone, points);
  await phone.context().close();
  const desktop = await pageFor(browser, 1440, 900, false);
  await dashboard(desktop, points);
  await operations(desktop);
  await desktop.context().close();
} finally {
  await browser.close();
  assert.deepEqual(errors, [], '外部请求、页面异常或控制台错误：' + JSON.stringify(errors));
}
await checkHealth();
assert(requests > 0 && pictures.size === 11);
const summary = await api('report/summary?project_id=' + projectId);
assert.equal(summary.stats.rate, 50);
assert.deepEqual(summary.issues.map(item => item.code), ['S02', 'S05', 'S07']);
const demo = join(root, 'deliverables/demo');
const reports = new Map([['wechat_report_sample.txt', summary.wechat_text + '\n']]);
for (const format of ['xlsx', 'pdf']) {
  const response = await fetch(base + '/api/export/' + format + '?project_id=' + projectId,
    { redirect: 'error', signal: AbortSignal.timeout(30000) });
  assert(response.ok);
  const bytes = Buffer.from(await response.arrayBuffer());
  assert(bytes.toString('ascii', 0, 2) === (format === 'pdf' ? '%P' : 'PK'));
  reports.set('progress_sample.' + format, bytes);
}
await mkdir(output, { recursive: true });
await mkdir(demo, { recursive: true });
for (const [name, data] of pictures) await writeFile(join(output, name), data);
for (const [name, data] of reports) await writeFile(join(demo, name), data);
console.log('PASS  ' + pictures.size + ' PNG · 3 reports · ' + requests + ' requests · 0 external · 0 HTTP errors · 0 pageerror · 0 console.error');
