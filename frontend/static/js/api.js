// Restrict API, media and redirect destinations to this installation.
export const enc = encodeURIComponent;
export const pointPath = id => '/m/point/' + enc(id);
export const qrPath = id => '/api/points/' + enc(id) + '/qr.png?base=' + enc(location.origin);

export function mediaURL(value) {
  if (!value) return '';
  try {
    const url = new URL(value, location.origin);
    if (url.origin === location.origin && /^\/api\/media\/(photo|diff|target)\//.test(url.pathname)) {
      return url.pathname + url.search;
    }
  } catch { /* unknown media */ }
  return '';
}

async function request(path, body, binary = false) {
  const controller = new AbortController();
  const writing = body !== undefined;
  const timer = setTimeout(() => controller.abort(), binary || writing ? 60000 : 12000);
  const options = { cache: 'no-store', mode: 'same-origin', redirect: 'error', signal: controller.signal };
  if (writing) {
    const file = body instanceof Blob;
    options.method = 'POST';
    options.headers = { 'Content-Type': file ? body.type || 'image/jpeg' : 'application/json' };
    options.body = file ? body : JSON.stringify(body);
  }
  try {
    const response = await fetch('/api/' + path, options);
    if (!response.ok) {
      const { detail } = await response.json().catch(() => ({}));
      throw new Error(typeof detail === 'string' ? detail : '请求失败（' + response.status + '），请检查输入后再试。');
    }
    return await (binary ? response.blob() : response.json());
  } catch (error) {
    if (error.name === 'AbortError' || error instanceof TypeError) {
      throw new Error('本机服务连接中断或超时。' + (writing ? '请先刷新核对操作结果，避免重复提交。' : '请检查 8728 端口后刷新。'));
    }
    if (error instanceof SyntaxError) throw new Error('服务响应格式异常，请刷新后重试。');
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  health: () => request('health'),
  config: () => request('config'),
  projects: async () => (await request('projects')).projects,
  project: id => request('projects/' + enc(id)),
  import26: body => request('projects/import26', body),
  custom: body => request('projects/custom', body),
  checkin: (params, file) => request('checkins?' + new URLSearchParams(params), file),
  checkinInfo: id => request('checkins/' + enc(id)),
  point: id => request('points/' + enc(id)),
  rectify: (id, body) => request('points/' + enc(id) + '/rectify', body),
  accept: (id, body) => request('points/' + enc(id) + '/accept', body),
  target: (id, file) => request('points/' + enc(id) + '/target', file),
  stats: (id, group) => request('stats?project_id=' + enc(id) + '&group_by=' + group),
  report: id => request('report/summary?project_id=' + enc(id)),
  export: (id, format) => request('export/' + format + '?project_id=' + enc(id), undefined, true),
  overview: () => request('admin/overview'),
  logs: type => request('admin/' + type + '?limit=100'),
  privacy: () => request('privacy/overview'),
  purge: scope => request('privacy/purge', { scope, confirm: 'PURGE' }),
};

export function validateImage(file) {
  if (!file || !file.size) throw new Error('请先选择一张现场照片。');
  if (file.size > 15 * 1024 * 1024) throw new Error('照片超过 15 MB，请压缩后重新选择。');
  if (!['image/jpeg', 'image/png'].includes(file.type)) throw new Error('请选择 JPG 或 PNG 图片。');
}

export function base64(file) {
  if (!file || file.size > 15 * 1024 * 1024) throw new Error('请选择不超过 15 MB 的文件。');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(new Error('无法读取文件，请重新选择。'));
    reader.readAsDataURL(file);
  });
}
