import { esc, labels } from './ui.js';

const trim = (s,n) => s.length > n ? s.slice(0,n-1)+'…' : s;
const number = value => Number.isFinite(+value) ? +value : 0;
const overlap = (a,b) => Math.max(0,Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x)) *
  Math.max(0,Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y));

// Keep the physical footprint exact. Only the annotation positions may move.
function callout(r, width, height, bounds, obstacles) {
  const {cx,cy,w,h} = r;
  const dx = (width+w)/2 + 14, dy = (height+h)/2 + 13;
  const candidates = [[0,dy],[0,-dy],[dx,0],[-dx,0],[dx,dy],[-dx,dy],[dx,-dy],[-dx,-dy]];
  let best, min = Infinity;
  for (const [i,[x,y]] of candidates.entries()) {
    const pos = { x: Math.max(6, Math.min(bounds.w-width-6,cx+x-width/2)),
      y: Math.max(5,Math.min(bounds.h-height-5,cy+y-height/2)), w:width, h:height };
    const cost = obstacles.reduce((n,obj)=>n+overlap(pos,obj),0) + i;
    if (cost < min) { best = pos; min = cost; }
  }
  obstacles.push(best);
  return best;
}

function furniture(kind,w,h) {
  if (kind === 'seating') {
    const cols = Math.min(22, Math.floor(w/18)), rows = Math.min(8, Math.floor(h/17));
    let seats = '';
    for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
      if (x === Math.floor(cols/2)) continue;
      seats += `<path d="M${(x+.5)*w/cols-5} ${(y+.5)*h/rows-3}v6h10v-6"/>`;
    }
    return seats;
  }
  if (kind === 'tent') {
    const n = Math.max(1,Math.round(h/w));
    return Array.from({length:Math.min(n,16)},(_,i) =>
      `<path d="M0 ${i*h/n}h${w}l-${w} ${h/n}h${w}ZM0 ${i*h/n}l${w} ${h/n}"/>`).join('');
  }
  if (kind === 'stage' && w>80 && h>35)
    return `<path d="M10 10H${w-10}v7H10ZM10 ${h-10}h${w-20}m-${w*.65} -5h${w*.3}"/>`;
  return '';
}

export function planmap({project, points}, compact = false) {
  const W = Math.max(1,number(project.width)), H = Math.max(1,number(project.height));
  const k = Math.min(760/W, 530/H);
  const left = compact ? 30 : 110, top = compact ? 32 : 48;
  const bounds = {w: W*k + left*2, h:H*k + top*2};
  const rects = points.map(p => {
    const x = left+number(p.x)*k, y = top+number(p.y)*k, w = number(p.w)*k, h = number(p.d)*k;
    return { x,y,w,h,cx:x+w/2,cy:y+h/2 };
  });
  const obstacles = [...rects];
  const blocks = points.map((p,i) => {
    const {x,y,w,h,cx,cy} = rects[i], small = w < 91 || h < 62;
    const text = esc(p.name), code = esc(p.code), status = esc(p.status);
    const scored = p.score != null;
    const tooltip = `${code} ${text} · ${labels[p.status]}${scored?' · '+esc(p.score)+' 分':''}`;
    let label;
    if (compact) {
      label = `<g transform="translate(${cx} ${cy})"><rect class="code-bg" x="-36" y="-19" width="72" height="38" rx="7"/><text class="code-text" y="10">${code}</text></g>`;
    } else if (small) {
      const name = trim(p.name,12);
      const textWidth = Array.from(name).reduce((sum,ch)=>sum+(ch.charCodeAt(0)<128?9:16),0);
      const lw = 58 + textWidth + (scored ? 33 : 0);
      const pos = callout(rects[i],lw,32,bounds,obstacles);
      label = `<path class="leader" d="M${cx} ${cy}L${pos.x+lw/2} ${pos.y+16}"/><circle fill="var(--tone)" cx="${cx}" cy="${cy}" r="4"/>
        <g transform="translate(${pos.x} ${pos.y})"><rect class="map-tag" width="${lw}" height="32" rx="6"/>
        <text class="map-code" x="25" y="21">${code}</text><text x="${48+textWidth/2}" y="21">${esc(name)}</text>
        ${scored?`<text class="map-code" x="${lw-21}" y="21">${esc(p.score)}</text>`:''}</g>`;
    } else {
      const name = trim(p.name,Math.floor(w/17));
      const lines = w < 115 && p.name.length > 4 ? [p.name.slice(0,3),trim(p.name.slice(3),4)] : [name];
      label = `<g transform="translate(${cx} ${cy})">
        <rect class="label-wash" x="${-Math.min(w-6,Math.max(72,name.length*18+12))/2}" y="${-15-lines.length*10}" width="${Math.min(w-6,Math.max(72,name.length*18+12))}" height="${30+lines.length*20}" rx="7"/>
        <text class="map-code" y="${5-lines.length*10}">${code}</text>
        ${lines.map((l,j)=>`<text y="${26-lines.length*10+j*20}">${esc(l)}</text>`).join('')}</g>
        ${scored ? `<g transform="translate(${x+w-37} ${y+5})"><rect class="code-bg" width="32" height="21" rx="6"/><text class="code-text" x="16" y="15">${esc(p.score)}</text></g>` : ''}`;
    }
    return `<g role="button" tabindex="0" aria-label="${tooltip}" data-point="${esc(p.id)}" data-code="${code}" class="map-point ${status}">
      <title>${tooltip}</title><rect class="footprint" x="${x}" y="${y}" width="${w}" height="${h}" rx="4"/>
      <g class="furniture" transform="translate(${x} ${y})">${furniture(p.kind,w,h)}</g>${label}</g>`;
  }).join('');
  const ticks = Array.from({length:11},(_,i) => `<path d="M${left+W*k*i/10} ${top-8}v5M${left-8} ${top+H*k*i/10}h5"/>`).join('');
  return `<svg class="plan ${compact?'compact':''}" viewBox="0 0 ${bounds.w} ${bounds.h}" aria-label="施工点位平面图，选择点位查看详情">
    <rect class="boundary" x="${left}" y="${top}" width="${W*k}" height="${H*k}"/>
    <g class="calibration">${ticks}</g>${blocks}</svg>`;
}
