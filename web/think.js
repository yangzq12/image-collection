'use strict';

const $ = selector => document.querySelector(selector);
const main = $('#main'), dialog = $('#sheet'), viewer = $('#viewer');
const glyphs = {
  pen: 'm15 5 4 4M4 20l4.5-1L21 6.5a1.5 1.5 0 0 0 0-2l-1.5-1.5a1.5 1.5 0 0 0-2 0L5 15.5 4 20Z',
  right: 'M5 12h14m-6-6 6 6-6 6', left: 'M19 12H5m6-6-6 6 6 6',
  next: 'm9 6 6 6-6 6', prev: 'm15 6-6 6 6 6',
  external: 'M6 18 18 6M7 6h11v11',
  sliders: 'M3 7h5m4 0h9M3 17h10m4 0h4M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  copy: 'M8 8h12v13H8zM15 5V3H4v13h1',
  close: 'M6 6l12 12M18 6 6 18',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  spark: 'M10 4q0 8-8 8 8 0 8 8 0-8 8-8-8 0-8-8ZM18 2v6m-3-3h6M19 16v4m-2-2h4',
  refresh: 'M4 10a8 8 0 0 1 14-3l2 3m0-6v6h-6M20 14A8 8 0 0 1 6 17l-2-3m0 6v-6h6',
  check: 'm4 12 5 5L20 6',
  expand: 'M4 9V4h5M15 4h5v5M4 15v5h5m6 0h5v-5',
  bookmark: 'M6 4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17l-6-4-6 4z',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  layers: 'm3 7 9-4 9 4-9 4-9-4Zm0 5 9 4 9-4M3 17l9 4 9-4',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v6m0-10v.5',
  network: 'M9 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM21 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM9 6l6 5M9 18l6-5',
  grid: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
};
function icon(name, size = 18) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  for (const [k,v] of Object.entries({width:size,height:size,viewBox:'0 0 24 24',fill:'none',
    stroke:'currentColor','stroke-width':1.75,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':true})) svg.setAttribute(k,v);
  const path = document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d',glyphs[name]);
  svg.append(path);
  return svg;
}

document.querySelectorAll('[data-icon]').forEach(el => el.replaceChildren(icon(el.dataset.icon,16)));

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  if (typeof attrs === 'string') node.className = attrs;
  else for (const [k,v] of Object.entries(attrs)) {
    if (v === undefined || v === null) continue;
    if (k.startsWith('aria-') || k.startsWith('data-') || k === 'role') node.setAttribute(k,v);
    else node[k] = v;
  }
  node.append(...children.flat(Infinity).filter(x => x !== null && x !== undefined && x !== false));
  return node;
}
const div = (cls,...nodes) => el('div',cls,...nodes);
const span = (text,cls = '') => el('span',cls,text);
const btn = (cls,onclick,...nodes) => el('button',{className:cls, type:'button',onclick}, ...nodes);
const action = (name,label,onclick) => el('button',{type:'button',className:'square',title:label,'aria-label':label,onclick},icon(name));
const link = (href,cls,...nodes) => el('a',{href,className:cls},...nodes);
const pad = number => String(number).padStart(2,'0');
const modelName = 'gpt-6.1-sol';
const fmt = new Intl.DateTimeFormat('zh-CN', {month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const id = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),x => x.toString(16).padStart(2,'0')).join('');
const setting = {
  get(key, fallback = '') { try { return localStorage.getItem('gallery.v2.' + key) || fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem('gallery.v2.' + key, value); } catch {} }
};
const visitor = setting.get('study', id());
setting.set('study', visitor);
let health, net, samples = [], posts, items, offset = 0, pageID = 0, ticker, timer;
let draft = '', count = [1,2,3].includes(Number(setting.get('n'))) ? Number(setting.get('n')) : 3;
let memory = new Set(setting.get('saved').split(',').filter(Boolean));
const ROOT = '/api/think/';
const STEP = ['审题','创意','元素','表现'];

async function api(path, body) {
  const headers = {'X-Image-Library':'1'};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (path === 'study') headers['X-Study'] = visitor;
  let res;
  try {
    res = await fetch(ROOT + path,{cache:'no-store',method:body === undefined ? 'GET':'POST',
      headers,body:body === undefined ? undefined:JSON.stringify(body), signal:AbortSignal.timeout(20000)});
  } catch { throw Error('网络连接暂时中断，请重新尝试。'); }
  let data;
  try { data = await res.json(); }
  catch { throw Error('服务返回的内容不完整，请刷新页面。'); }
  if (!res.ok) throw Error(res.status === 401 ? '需要重新登录图片知识库。' : data.error || '暂时无法完成请求。');
  return data;
}

function notice(message) {
  const host = dialog.open ? dialog : document.body;
  const bar = $('#notice') || el('div',{id:'notice',role:'status','aria-live':'polite'});
  host.append(bar);
  bar.textContent = message;
  bar.classList.add('show');
  clearTimeout(timer);
  timer = setTimeout(() => bar.classList.remove('show'), 3600);
}
function openSheet(title, body, cls='') {
  dialog.className = cls;
  dialog.replaceChildren(div('sheet-top',el('h2',{id:'sheet-title'},title),
    action('close','关闭',()=>dialog.close())),body);
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
function showPicture(url, alt) {
  viewer.replaceChildren(el('img',{src:url, alt}), action('close','关闭大图',()=>viewer.close()));
  viewer.showModal();
}
for (const node of [dialog,viewer]) node.addEventListener('click',e=>{
  if (e.target !== node) return;
  const r = node.getBoundingClientRect();
  if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) node.close();
});
async function copy(value) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(value);
    else {
      const temp = el('textarea',{className:'copy-temp',value});
      (dialog.open ? dialog:document.body).append(temp);
      temp.focus(); temp.select();
      const done = document.execCommand('copy');
      temp.remove();
      if (!done) throw Error('clipboard');
    }
    notice('已复制');
  } catch {
    const input = el('textarea',{value,readOnly:true,className:'manual-copy'});
    openSheet('选中后复制',div('inside',input));
    input.select();
  }
}
function saveFile(name, text, type='text/plain') {
  const url = URL.createObjectURL(new Blob([text],{type:type+';charset=utf-8'}));
  const a = el('a',{download:name,href:url});
  document.body.append(a);
  a.click(); a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function updateHealth(data) {
  health = data;
  $('#info').classList.toggle('disabled', !health.ready);
  $('#info').title = health.ready ? '服务已连接 · 用量与接入' : '暂不可自动写作 · 查看原因';
}
async function loadNet() {
  net = await api('net');
  posts = new Map(net.posts.map(p=>[p.id,p]));
  items = new Map(net.items.map(i=>[i.id,i]));
}
function goto(key) {
  if (location.hash === '#' + key) route();
  else location.hash = key;
}
function metric(n,label) {return div('metric',el('b',{},n),span(label));}
function warning(text, retry) {
  return div('message',icon('info',22),span(text),retry && btn('text-link',retry,'再试一次',icon('refresh',15)));
}
function labelPair(label,value) {return div('pair-line',el('dt',{},label),el('dd',{},value));}
function closeOnGo(href, text){return btn('outline',()=>{dialog.close();goto(href)},text,icon('right',16));}
const src = (pic, large=false) => '/' + (large ? 'big' : 'small') + '/' + pic + '.jpg';
const textOnly=document.body.dataset.noPhotos==='1';
const hasArt=document.body.dataset.noArt!=='1';
const hasComparison=document.body.dataset.noComparison!=='1';
function thumb(pic, alt, lazy = true) {
  const missing=()=>div('missing',icon('layers'),span(alt||'案例原图尚未同步'),span('案例文字','micro'));
  if(textOnly)return missing();
  const img = el('img',{src:src(pic),alt,loading:lazy?'lazy':'eager',decoding:'async',
    onerror:()=>{img.replaceWith(missing());}});
  return img;
}
const origin = pic => ({jd:'京东主图',pitt:'平面广告',pku:'电商海报',cgl:'信息流广告',
  chasm:'社交图',pexels:'摄影图','pexels-ads':'商业摄影'})[pic.split('/')[0]] || '图库';

const deck = [['C06',0],['C03',0],['C12',1],['C01',1],['C02',1],['C17',1]];
const selected = [['C01',1],['C03',0],['E3-trace',0],['C02',1],['C12',1],
  ['E4-turn',0],['C47',0],['C23',0],['C24',0],['P3-surface',0],
  ['C13',1],['C27',0],['P5-shape',0],['C63',0],['C19',1]];
const exampleTopics = [
  ['静音破壁机','破壁机的主图，就说它静音，早上六点打豆浆都吵不醒孩子。'],
  ['桂花护手霜','桂花味的护手霜，涂完手上就是秋天楼下那棵桂花树的味儿，隔着屏幕也得让人闻见。'],
  ['社区夜跑','周六五公里夜跑招人，不计时，走完也算。想让从没参加过的人也愿意来。']
];
let heroIndex = 0;

function posterStack() {
  const frame = div('deck');
  if(textOnly&&hasArt&&samples[1]?.art){
    let face=0;
    function draw(){
      const tiles=samples[1].art.map((art,k)=>link('#demo/1/'+k,'poster '+(face===k?'front':'behind after'),
        el('img',{src:art.path,alt:art.alt})));
      const flip=()=>{face=1-face;draw();};
      frame.replaceChildren(div('posters demo-deck',tiles),
        div('deck-foot',action('prev','上一个案例',flip),
          link('#demo/1/'+face,'deck-name',span(pad(face+1)+' / 02','mono'),el('strong',{},'地铁站的还书海报'),icon('external',15)),
          action('next','下一个案例',flip)));
    }
    draw();
    return frame;
  }
  function fill() {
    const get = delta => deck[(heroIndex + delta + deck.length) % deck.length];
    const tile = (delta,cls) => {
      const [key, imageNo] = get(delta), method = items.get(key);
      if (!method) return null;
      const ex = method.examples[imageNo] || method.examples[0];
      const poster = btn('poster ' + cls,()=>methodSheet(method,imageNo),thumb(ex.pic,ex.say,false));
      poster.setAttribute('aria-label','了解方法，' + method.name);
      return poster;
    };
    const [key, imageNo] = get(0);
    const featured = items.get(key);
    if (!featured) return;
    const flip = n=>{heroIndex=(heroIndex + n + deck.length)%deck.length;fill();};
    frame.replaceChildren(div('posters',tile(-1,'behind before'),tile(1,'behind after'),tile(0,'front')),
      div('deck-foot',action('prev','上一个案例',()=>flip(-1)),
        btn('deck-name',()=>methodSheet(featured,imageNo),span(pad(heroIndex+1)+' / '+pad(deck.length),'mono'),
          el('strong',{},featured.name),icon('external',15)),
        action('next','下一个案例',()=>flip(1))));
  }
  fill();
  return frame;
}

function ideaForm() {
  const area = el('textarea',{maxLength:800,rows:4,'aria-label':'写下图片需求',value:draft,
    placeholder:'例如，想给户外手表做张海报，告诉徒步的人充一次电能用 20 天，进山一周也不用带充电线。'});
  const length = span('','limit mono');
  const group = div('segments');
  group.setAttribute('role','group');
  group.setAttribute('aria-label','希望获得几条思路');
  const numbers = [1,2,3].map(n=>btn('',()=>setCount(n),String(n)));
  function setCount(n) {
    count=n;
    setting.set('n',n);
    numbers.forEach((b,i)=>{b.setAttribute('aria-pressed',i+1===n);b.setAttribute('aria-label',i+1+' 条');});
  }
  setCount(count);
  group.append(...numbers);
  const canGuide=health?.guided&&typeof GuidedWriting!=='undefined';
  const guideFirst=canGuide&&!health?.ready;
  const start = el('button',{type:'submit',className:'primary submit'},icon(guideFirst?'grid':'spark',19),guideFirst?'分步写作':'生成思路');
  const err = div('form-error');
  err.setAttribute('role','alert');
  function showLength() {
    draft = area.value;
    length.textContent = draft.length + ' / 800';
    length.hidden = !draft.length;
    err.replaceChildren();
  }
  area.addEventListener('input',showLength);
  showLength();
  let sending = false;
  let lastRequest;
  const submit = async (e,guided=guideFirst)=>{
    e.preventDefault();
    if (sending) return;
    const topic = area.value.trim();
    if (!topic) {err.textContent='先写下你希望这张图传达什么。';area.focus();return;}
    if (!guided&&!health?.ready) {showInfo();return;}
    if (!lastRequest || lastRequest.topic!==topic || lastRequest.n!==count || lastRequest.guided!==guided)
      lastRequest = {topic,n:count,token:id(),guided};
    start.disabled=sending=true;
    if(manual)manual.disabled=true;
    err.replaceChildren();
    try {
      const r = await api(guided?'guide':'create',{topic,n:count,token:lastRequest.token});
      if(!guided)rememberPending(r.token);
      draft='';
      if(area.isConnected) goto(guided?'guide/'+r.session:'job/'+r.token);
    } catch (error) {
      err.replaceChildren(error.message,' ',link('#history','text-link','查看记录'));
    } finally {start.disabled=sending=false;if(manual)manual.disabled=false;}
  };
  const form = el('form',{className:'composer',onsubmit:submit},area,
    div('controls',div('choose-count',span('生成'),group,span('条')),length,start));
  area.addEventListener('keydown',e=>{
    if ((e.metaKey || e.ctrlKey) && e.key==='Enter' && !e.isComposing) form.requestSubmit();
  });
  const suggest = div('suggestions',span('试试'),
    exampleTopics.map(([label,txt])=>btn('suggest',()=>{area.value=txt;showLength();area.focus();},label)));
  const cost = btn('cost',showInfo,icon('info',14),health?.ready?'只生成文字思路，使用 97API 按量计费':'自动写作暂不可用，查看原因');
  const manual=canGuide&&!guideFirst?btn('text-link open-guide',e=>submit(e,true),'分步写作',icon('grid',14)):null;
  if(manual)manual.title='逐项填写或复制给自己的智能体，知识库不调用模型';
  const find=typeof MethodFinder!=='undefined'&&btn('text-link find-from-topic',()=>{if(!sending)MethodFinder.open(area.value,true,'create');},
    icon('search',15),'免费找方法');
  const options = div('hint-line',cost,manual,find,samples.length && samples[0] ? link('#demo/0','text-link','查看完整样例',icon('right',15)):null);
  if(health?.trial&&typeof TrialRoom!=='undefined')options.append(btn('text-link visit-six',TrialRoom.goFromHome,'用第六版写作',icon('right',15)));
  return div('form-block',form,err,suggest,options);
}

function rememberPending(token) {setting.set('pending',token);}
function methodCard(method, which=0) {
  const post = posts.get(method.post);
  const ex = method.examples[which] || method.examples[0];
  const tile = btn('method-card',()=>methodSheet(method,which),
    div('card-image',thumb(ex.pic,ex.say),div('go',icon('external'))),
    div('card-tag',span(post.layer+' · '+post.name), memory.has(method.id) ? icon('bookmark',15) : null),
    el('h3',{},method.name));
  tile.setAttribute('data-id',method.id);
  if(method.trial) tile.append(span('第六版','tag'));
  else if (method.status !== '在用') tile.append(span(method.status,'inactive'));
  return tile;
}

async function home(seq) {
  const stack = posterStack();
  const hero = el('section','home-hero',
    div('home-intro',div('sequence',span('创意'),icon('right',15),span('元素'),icon('right',15),span('表现')),
      el('h1',{},'这张图，想说什么',el('em',{},'？')),
      el('p','intro','写下主角、受众和目的，看看有哪些画面方案。'),ideaForm()),stack);
  const grid = div('card-grid featured');
  function refresh() {
    grid.replaceChildren(...selected.slice(offset,offset+5).flatMap(([key,i])=>items.has(key)?[methodCard(items.get(key),i)]:[]));
  }
  refresh();
  const head = div('row-head',el('h2',{},'从好图里学方法'),
    div('links',btn('subtle',()=>{offset=(offset+5)%selected.length;refresh()},icon('refresh',16),'换一组'),
      link('#methods','text-link','全部方法',icon('right',16))));
  const pending = div('continue');
  main.replaceChildren(pending,hero,el('section','featured-section',head,grid));
  if(samples[1]?.art) {
    const books=link('#demo/1','making-link',
      hasArt?div('making-posters',samples[1].art.map(v=>el('img',{src:v.path,alt:v.alt,loading:'lazy'}))):icon('layers',28),
      div('making-lead',span('分步写作实例','eyebrow'),el('h2',{},'还书到站，两张海报'),
        el('p','minor','看一捺变成投书口，一份晚餐说出晚归的难处。')),
      span([hasArt?'从想法看到成图':'看两条制作指令',icon('right',16)],'text-link'));
    const pair=typeof RoundReview!=='undefined'&&RoundReview.homeCard();
    main.append(pair?div('case-links',books,pair):books);
  }
  const token=setting.get('pending');
  if (/^[\w-]{16,64}$/.test(token)) {
    try {
      const r=await api('job/'+token);
      if (seq!==pageID) return;
      pending.append(link('#job/'+token,'continue-link',icon('clock'),span(r.state==='done'?'最近一题已完成':'上次写作 · '+r.stage),
        el('strong',{},r.topic),icon('right')));
    } catch {}
  }
}

function methodRecord(method) {
  const state=net.stats.items[method.id]||{};
  const log=net.review.filter(r=>r.subject===method.id);
  const summary=method.manual?'已手动调整，恢复自动规则后为“'+method.automatic+'”。':
    method.status==='停用·条件'?'多次核对适用条件后都没有选用。':
    method.status==='停用·评价'?'已有至少 6 条评价，采纳率低于 30%。':'按实际使用和采纳情况调整排序。';
  return toggle('使用与评价 · '+method.status,div('method-tally',
    div('metrics',metric(state.checked||0,'核对条件'),metric(state.used||0,'用进稿件'),
      metric(state.judged||0,'已评价'),metric(state.won||0,'被采纳')),
    el('p','micro',summary),
    log.map(a=>el('p','micro',fmt.format(new Date(a.created*1000))+'　'+a.change.before+' → '+a.change.after))));
}

function methodSheet(method, which=0) {
  const post = posts.get(method.post);
  const examples = method.examples.concat(method.additional||[]);
  const selected = examples[which]?which:0;
  const ex = examples[selected];
  const image = textOnly ? div('example-large',thumb(ex.pic,ex.say,false)):btn('example-large',()=>{
    if(!image.querySelector('img'))return notice('请先同步案例图片。');
    showPicture(src(ex.pic,true),ex.say);
  },thumb(ex.pic,ex.say,false),span(icon('expand',18),'corner'));
  if(!textOnly)image.setAttribute('aria-label','查看案例原图');
  const source = div('filmstrip',examples.map((e,i)=>{
    const b=btn(i===selected?'selected':'',()=>methodSheet(method,i),thumb(e.pic,e.say,false));
    b.setAttribute('aria-label','案例 '+(i+1));
    return b;
  }));
  const star = btn('outline',()=>{
    if(memory.has(method.id)) memory.delete(method.id); else memory.add(method.id);
    setting.set('saved',[...memory].join(','));
    star.replaceChildren(icon('bookmark',17),memory.has(method.id)?'已收藏':'收藏方法');
    star.classList.toggle('marked',memory.has(method.id));
    if(location.hash.startsWith('#methods')) drawCatalog();
  },icon('bookmark',17),memory.has(method.id)?'已收藏':'收藏方法');
  star.classList.toggle('marked',memory.has(method.id));
  const summary = div('method-notes',
    div('eyebrow',span(post.layer+' / '+post.name),span(method.id,'mono')),
    el('h3',{},method.name),
    el('p','big-why',method.why),
    div('callout',el('strong',{},'用之前先问'),el('p',{},method.check)),
    el('dl','notes',labelPair('做法',method.how), labelPair('适合',method.when || '请结合条件判断'),
      method.not_when && labelPair('慎用',method.not_when)),
    method.support.subjects && el('p','micro support','证据覆盖 '+method.support.pics+' 张图（展示案例 '+method.examples.length+' 张）、'+method.support.subjects+' 个主体、'+method.support.cats+' 个品类。'),
    method.trial?span('第六版试用 · 与正式方法分开','micro'):methodRecord(method),div('tag-row',method.terms.slice(0,10).map(t=>span(t,'tag'))),
    div('actions',star,btn('outline',()=>copy([method.name,method.why,method.check,method.how].join('\n')),icon('copy',16),'复制方法')));
  const example = div('example-detail',image,source,
    div('eyebrow',span([selected>=method.examples.length?'补充依据':null,origin(ex.pic),ex.category,ex.subject].filter(Boolean).join(' · ')),span(pad(selected+1)+' / '+pad(examples.length),'mono')),
    el('p','say',ex.say),el('p','see',ex.see));
  openSheet('方法与案例',div('method-layout',example,summary),'wide');
}

let catalog = {filter:'全部', post:'', keyword:'', limit:20};
function catalogPage() {
  const input = el('input',{type:'search',value:catalog.keyword,'aria-label':'查找方法',
    placeholder:'关键词筛选，按回车用整段需求查找'});
  input.addEventListener('keydown',e=>{
    if(e.key==='Enter'&&!e.isComposing&&typeof MethodFinder!=='undefined'){
      e.preventDefault(); MethodFinder.open(input.value);
    }
  });
  input.addEventListener('input',()=>{
    catalog.keyword=input.value;
    catalog.limit=20;
    drawCatalog();
  });
  const info = div('section-heading',div('',el('h1',{},'方法库'),el('p','intro',
    '每条方法都带着适用条件、判断依据和真实案例。第六版新增的 6 条可按关键词查找。')),
    div('actions',typeof MethodFinder!=='undefined'&&btn('primary open-lookup',()=>MethodFinder.open(input.value),icon('search'),'按需求找方法'),
      typeof LearningRoom!=='undefined'&&link('#learning','outline',icon('layers'),'新方法复核'),
      link('#network','outline',icon('network'),'岗位与连接')));
  const search = el('label','searchbox',icon('search',19),input);
  const filters = div('method-filters');
  const names=['全部','创意','元素','表现','已收藏'];
  function controls(){
    filters.replaceChildren(...names.map(name=>{
      const b=btn('tab',()=>{catalog.filter=name;catalog.post='';catalog.limit=20;controls();drawCatalog();},name);
      b.setAttribute('aria-pressed',name===catalog.filter);
      return b;
    }));
  }
  controls();
  main.replaceChildren(info,div('method-tools',filters,search),div('post-filter'),
    div('filter-summary'),div('card-grid all-methods'),div('more'));
  drawCatalog();
}
function drawCatalog(){
  const grid=main.querySelector('.all-methods');
  if (!grid) return;
  let filtered = net.items.concat(TrialRoom.extra());
  const c=catalog;
  const filter=main.querySelector('.post-filter');
  const onLayer=STEP.slice(1).includes(c.filter);
  filter.hidden=!onLayer;
  if(onLayer){
    filtered=filtered.filter(i=>posts.get(i.post).layer===c.filter);
    const options=[{id:'',name:'全部岗位'},...net.posts.filter(p=>p.layer===c.filter)];
    filter.replaceChildren(...options.map(p=>{
      const b=btn('suggest',()=>{c.post=p.id;c.limit=20;drawCatalog();},p.name);
      b.setAttribute('aria-pressed',p.id===c.post);
      return b;
    }));
    if(c.post)filtered=filtered.filter(i=>i.post===c.post);
  }else if(c.filter==='已收藏') filtered=filtered.filter(i=>memory.has(i.id));
  const words=c.keyword.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if(words.length){
    const score = method => {
      const p=posts.get(method.post);
      const strong=[method.name,method.id,p.name,p.job,...method.terms].join(' ').toLowerCase();
      const broad=[method.why,method.how,method.when,method.check,...method.examples.concat(method.additional||[]).flatMap(e=>[e.subject,e.category,e.say,e.see])].join(' ').toLowerCase();
      const part=words.map(w=>strong.includes(w)?4:broad.includes(w)?1:0);
      return part.includes(0)?0:part.reduce((a,b)=>a+b,0);
    };
    filtered=filtered.map(i=>[i,score(i)]).filter(x=>x[1]).sort((a,b)=>b[1]-a[1]).map(x=>x[0]);
  }
  const count=filtered.length;
  main.querySelector('.filter-summary').textContent='共 '+count+' 条方法';
  grid.replaceChildren(...filtered.slice(0,c.limit).map(i=>{
    const featured=selected.find(s=>s[0]===i.id);
    return methodCard(i,featured?.[1]||0);
  }));
  const more=main.querySelector('.more');
  more.replaceChildren();
  if(count>c.limit) more.append(btn('outline',()=>{c.limit+=20;drawCatalog();},'再看 '+Math.min(count-c.limit,20)+' 条',icon('right')));
  if(!count)more.append(div('empty',icon('bookmark',28),
      span(c.filter==='已收藏' && !words.length?'打开感兴趣的方法，即可收藏在当前浏览器。':'没找到匹配的方法，换个词或清除筛选。'),
      c.keyword.trim()&&typeof MethodFinder!=='undefined'&&btn('primary',()=>MethodFinder.open(c.keyword),'用这段需求查找',icon('right',16)),
      btn('outline',()=>{catalog={filter:'全部',post:'',keyword:'',limit:20};catalogPage();},'显示全部方法')));
}

function showChanges() {
  const paused=net.items.filter(i=>i.status!=='在用');
  const custom=net.items.filter(i=>i.manual);
  const judged=Object.values(net.stats.posts).reduce((n,x)=>n+(x.judged||0),0);
  const manual=custom.map(i=>i.id);
  const attention=custom.concat(paused.filter(i=>!manual.includes(i.id)));
  const timeline=net.review.map(row=>div('change-item',span(fmt.format(new Date(row.created*1000)),'micro'),
    span(items.get(row.subject)?.name || row.subject),span(row.change.before+' → '+row.change.after,'micro')));
  openSheet('方法的使用和调整',div('inside info-body',
    div('metrics',metric(net.items.length-paused.length,'在用方法'),metric(paused.length,'已暂停'),
      metric(custom.length,'人工设定'),metric(net.history,'已有题目')),
    el('p','minor','采纳与放弃会更新对应岗位、方法和搭配。每稿保留最近一次选择，撤销评价会扣回该票。'),
    el('p','minor',judged?'一次评价会计入该稿的多个岗位。':'目前还没有线上评价。开发和盲测记录单独保存。'),
    el('h3',{},'哪些方法会自动暂停'),
    el('p',{},'方法获得至少 6 份评价后，采纳率不足 30%，或核对适用条件至少 8 次却从未入稿时，暂停用于新稿。'),
    el('p','minor','原案例和历史稿件仍可查阅。管理员可复核后恢复，调整留有记录。'),
    attention.length>0&&el('h3',{},'已暂停或设为人工管理'),
    div('related-methods',attention.map(i=>btn('text-link',()=>methodSheet(i),i.name,span(i.status,'inactive')))),
    el('h3',{},'近期调整'),
    timeline.length ? timeline :el('p','minor','还没有方法发生状态变化。')));
}

function showEdges(active,peers) {
  const changing=peers.filter(([,v])=>v.used||v.judged);
  const detail=div('edges');
  function paint(recent) {
    const rows=recent?changing:peers;
    const filter=div('judge-views');
    for(const [value,name] of [[false,'全部搭配 · '+peers.length],[true,'用过的搭配 · '+changing.length]]){
      const b=btn('',()=>paint(value),name);
      b.setAttribute('aria-pressed',recent===value);
      filter.append(b);
    }
    const view=rows.map(([key,v])=>{
      const [a,b]=key.split('>');
      const title=(posts.get(a)?.name||'直说')+' → '+posts.get(b).name;
      const tag=v.prior?'学习图 '+v.learn+' 次，旧标注 '+v.labels+' 次':'首次出现在实际使用中';
      return div('edge-row',div('',el('strong',{},title),el('p','micro',tag)),
        div('edge-more',span('使用 '+(v.used||0)+' 次，'+(v.judged?'采纳 '+v.won+' / '+v.judged+' 票':'尚未评价'),'minor'),span(v.score.toFixed(2),'mono')));
    });
    detail.replaceChildren(filter,...(view.length?view:[el('p','minor','还没有把这些岗位配在一起使用。')]));
  }
  paint(false);
  openSheet(active.name+' · 岗位搭配',div('inside',
    el('p','minor','右侧数值是连接强度。起初看两岗在同一张图里共现的次数和平均值相比有多高，随后逐步考虑实际采用情况。'),
    el('p','micro','使用次数包含未评价的稿件。即便尚未评价，罕见的组合也可能因同现偏少而得负分。'),detail));
}

function networkPage(start='D4') {
  const active = posts.get(start) || net.posts[0];
  const heading = div('section-heading',div('',link('#methods','back',icon('left'),'方法库'),el('h1',{},'岗位与连接'),
    el('p','intro','点选一个岗位，查看和它一起工作的岗位、证据和可用方法。')),
    btn('outline changes',showChanges,icon('clock',16),'方法调整记录'));
  const columns = div('columns');
  for(const layer of STEP.slice(1)){
    const group=net.posts.filter(p=>p.layer===layer);
    const stack=div('post-stack',el('h3',{},layer,span(pad(group.length),'mono')));
    for(const p of group){
      const edge=net.links[active.id+'>'+p.id] || net.links[p.id+'>'+active.id];
      const item=btn('post-choice',()=>{
        networkPage(p.id);
        if (window.innerWidth<=950) $('.post-detail').scrollIntoView({block:'start'});
      },div('',span(p.id,'mono'),el('b',{},p.name)),
        span(p.count+' 条','minor'));
      if(edge && edge.prior){
        item.style.setProperty('--amount',Math.min(100,Math.sqrt(edge.prior)*19)+'%');
        item.classList.add('linked');
        item.title='已有样本同现 '+edge.prior+' 次，连接强度 '+edge.score;
      }
      if(edge?.used){
        item.classList.add('used-together');
        item.title=(item.title?item.title+'，':'')+'一起使用 '+edge.used+' 次';
      }
      item.setAttribute('aria-pressed',p.id===active.id);
      stack.append(item);
    }
    columns.append(stack);
  }
  const tally=net.stats.posts[active.id]||{};
  const list=net.items.filter(i=>i.post===active.id);
  const peers=Object.entries(net.links).filter(([k])=>k.split('>').includes(active.id))
    .sort((a,b)=>b[1].score-a[1].score);
  const explain=div('post-detail',div('eyebrow',span(active.id+' / '+active.job),span(active.layer)),
    el('h2',{},active.name),el('p',{},active.owns),el('p','minor',active.how),
    div('metrics',metric(active.count,'在用方法'),metric(tally.used||0,'使用'),metric(tally.judged||0,'已评价'),metric(tally.won||0,'采纳')),
    div('peers-title',el('h3',{},'常见搭配'),
      peers.length>0&&btn('text-link all-edges',()=>showEdges(active,peers),'全部 '+peers.length+' 组',icon('next',15))),
    peers.length ? div('peer-list',peers.slice(0,4).map(([k,v])=>{
      const peer=k.split('>').find(pid=>pid!==active.id);
      const name=posts.get(peer)?.name || '直说';
      const note=v.used?'同现 '+v.prior+' 次，使用 '+v.used+' 次':v.note || '同现 '+v.prior+' 次';
      return div('peer-line',el('strong',{},name),span(note),span(v.score.toFixed(2),'mono'));
    })):el('p','minor','还没有同现记录。'),
    el('p','micro','右侧为连接强度，来自历史同现和实际评价。0 表示接近平均。'),
    el('h3',{},'岗位方法'), div('related-methods',list.map(i=>btn('text-link',()=>methodSheet(i),i.name,
      i.status!=='在用'?span(i.status,'inactive'):icon('external',14)))));
  main.replaceChildren(heading,div('network-frame',div('',columns,
    el('p','minor','橙色条越长，两个岗位在真实图样中共同出现的次数越多。绿点表示曾一起用于实际稿件。')),explain));
}

const stateLabels = {manual:'填写中',queued:'排队中', running:'写作中', done:'已完成', stopping:'正在停止', stopped:'已停止', failed:'待恢复'};

async function historyPage(seq, start=0) {
  const d = await api('recent?offset='+start);
  if (seq!==pageID) return;
  const heading = div('section-heading',div('',el('h1',{},'原版记录'),
    el('p','intro','这里保存原版网页与 MCP 的写作记录。同一实例的使用者共享这些记录。')),
    div('actions',link('#six/recent','outline','第六版记录'),link('#six','primary',icon('spark'),'新建思路')));
  const list = div('history-list');
  for(const row of d.rows) {
    const done = row.state==='done';
    const info = done ? row.count + ' 条思路' : row.phase;
    const badge = row.liked ? span('采纳 '+row.liked+' 条','positive') : span(stateLabels[row.state],'status '+row.state);
    const href=done?'#result/'+row.sid:row.state==='manual'?'#guide/'+row.sid:'#job/'+row.token;
    const title = link(href,'history-row',
      div('date',icon('clock',15),fmt.format(new Date(row.updated*1000))),
      div('history-content',el('h3',{},row.topic),div('muted',span(row.kind==='auto'?'自动写作':'分步填写'),span(info))),
      badge,icon('next',20));
    list.append(done&&row.rounds>1&&row.count?div('history-group',title,
      link('#series/'+row.sid,'text-link','同题 '+row.rounds+' 轮',icon('right',16))):title);
  }
  if(!d.rows.length) list.append(div('empty',icon('clock',28),el('h2',{},'还没有写作记录'),
    span('提交一道题目后，可以回来查看思路、复制制作说明或评价方案。'),link('#create','outline','去想画面',icon('right'))));
  const pages = div('paging',start>0 && btn('outline',()=>historyPage(seq,Math.max(0,start-24)),'上一页'),
    d.more && btn('outline',()=>historyPage(seq,start+24),'下一页'));
  main.replaceChildren(heading,list,pages);
}

function revise(topic) {
  draft=topic;
  goto('create');
  requestAnimationFrame(()=>main.querySelector('textarea')?.focus());
}
async function jobPage(seq, token) {
  let view = null, errorCount=0;
  async function refresh() {
    if (seq!==pageID) return;
    try {
      const status=await api('job/'+token);
      if (seq!==pageID) return;
      errorCount=0;
      if(status.state==='done') {
        if(setting.get('pending')===token)rememberPending('');
        history.replaceState(null,'','#result/'+status.session);
        await loadNet().catch(()=>null);
        if(seq===pageID) resultPage(status.result,false);
        return;
      }
      const mark=status.stage+status.state+status.error;
      const continuing=['queued','running','stopping'].includes(status.state);
      if (view!==mark){
        view=mark;
        const send=async actionName=>{
          try {await api(actionName,{token});clearTimeout(ticker);if(seq===pageID)refresh();}
          catch(e){notice(e.message);}
        };
        const heading=div('job-title',span(stateLabels[status.state],'status '+status.state),
          el('h1',{},status.state==='queued'?'已加入写作队列':continuing?'正在完成第 '+(status.completed+1)+' 步':'写作已保存进度'),
          el('p','job-topic',status.topic));
        const steps=el('ol','steps',STEP.map((step,i)=>el('li',
          i<status.completed?'finished':i===status.completed?'current':'',
          span(i<status.completed?icon('check',17):pad(i+1),'step-index'),el('strong',{},step))));
        const details=div('job-notes');
        if(status.read)details.append(labelPair('要说的事',status.read.message),labelPair('难处',status.read.hard));
        if(status.posts.length)details.append(labelPair('创意方向',status.posts.map(p=>posts.get(p)?.name||'直说').join(' / ')));
        const hints=continuing?'可以离开此页，写作会继续。点击我的记录可随时返回。':'已完成的步骤会复用，继续写作会调用 97API。';
        const actions=div('actions',link('#history','outline','我的记录'),
          status.state==='stopping'?span('本步结束后停止','minor'):continuing?btn('outline',()=>send('stop'),'停止后续步骤'):
            [btn('outline',()=>revise(status.topic),'修改题目'),
              health?.guided&&link('#guide/'+status.session,'outline','分步接手'),
              btn('primary',()=>send('retry'),'继续自动写作',icon('right'))]);
        main.replaceChildren(div('job',heading,steps,details,status.error && warning(status.error),
          el('p','minor',hints),actions));
      }
      if(continuing) ticker=setTimeout(refresh,2000);
    } catch(error) {
      if(seq!==pageID) return;
      if(++errorCount<3){ticker=setTimeout(refresh,3000);return;}
      view=null;
      main.replaceChildren(warning(error.message,refresh),link('#history','back',icon('left'),'我的记录'));
    }
  }
  await refresh();
}

function toggle(title, ...content) {
  return el('details','fold',el('summary',{},span(title),icon('next',17)),...content);
}
function trailInfo(data) {
  const getItem=k=>items.get(k)||(typeof TrialRoom!=='undefined'&&TrialRoom.find(k));
  const candidate = getItem(data['知识编号']);
  const list = data['候选'] || [];
  const common = div('trail',
    el('p',{},(data['上场原因']||[]).join(' ')),
    Object.keys(data['分项']||{}).length>0 && div('factors',
      Object.entries(data['分项']).map(([name,value])=>span(name+' '+value,'tag')),
      span('合计 '+data['得分'],'tag total')),
    data['适用判断'] && div('basis',el('b',{},'适用判断'),el('p',{},data['适用判断'])));
  if(candidate) {
    common.append(btn('method-ref',()=>methodSheet(candidate),
      thumb(candidate.examples[0].pic,candidate.name),
      div('',el('strong',{},candidate.name),el('p',{},candidate.why)),icon('external',17)));
  }
  if(list.length) common.append(div('ranking',span('候选顺序','minor'),
    list.filter(x=>getItem(x.id)).map(x=>btn('micro-link',()=>methodSheet(getItem(x.id)),
      getItem(x.id).name+'  '+x.score))));
  return toggle('为什么这样选',common);
}

function layerPanel(label, slots) {
  const rows=Object.entries(slots);
  return el('section','layer-panel',div('row-head',el('h3',{},label==='元素'?'画面里有什么':'怎么让人看到'),
    span(label,'tag')),rows.map(([pid,s])=>div('slot',
      el('h4',{},s['岗位'],span(pid,'mono')),
      el('p','decision',s['决定']),el('p','explain',s['为什么']),trailInfo(s))),
    rows.length?null:el('p','minor','其余按常规设计。'));
}

function notesText(group) {
  const quotes=group.quotes.map(x=>x.field+'里的「'+x.text+'」');
  return quotes.join('、')+(group.more?'等 '+(quotes.length+group.more)+' 处':'');
}
function overlapText(list) {
  return list.map(x=>x.group+' '+pad(x.number)+' 也有「'+x.quotes.join('」「')+'」').join('。');
}
const compareHint='遮住标题再看。谁做了什么？两件东西是什么关系？只换了道具、背景或镜头，能否让其中一条改用另一件事来说？';
function checkNotes(draft,compare) {
  if(!draft || !(draft.notes.length||draft.overlaps.length))return null;
  const group=el('aside',{className:'preflight','aria-label':'交稿核对'});
  for(const note of draft.notes)group.append(div('check-note',el('b',{},note.title),el('p',{},notesText(note)),
    el('p','minor',note.advice)));
  if(draft.overlaps.length)group.append(div('check-note',el('b',{},'有相同的短句'),
    el('p',{},overlapText(draft.overlaps)),btn('text-link',compare,'核对画面差异',icon('right',15))));
  return group;
}
function markPicture(text,quotes) {
  const p=el('p','compare-picture');
  const ranges=[];
  for(const q of new Set(quotes)) {
    const i=text.indexOf(q);
    if(i!==-1 && q)ranges.push([i,i+q.length]);
  }
  let pos=0;
  for(const [from,to] of ranges.sort(([a],[b])=>a-b)) {
    if(to<=pos)continue;
    if(pos<from)p.append(text.slice(pos,from));
    p.append(el('mark',{},text.slice(Math.max(from,pos),to)));
    pos=to;
  }
  p.append(text.slice(pos));
  return p;
}
function compareSheet(r,current,select) {
  const check=r.preflight;
  const old=check?.previous||[];
  const rows=check?.drafts||[];
  const drafts=r.ideas.map((idea,i)=>{
    const quotes=rows[i]?.overlaps.flatMap(o=>o.quotes)||[];
    const open=()=>{
      dialog.close();
      select(i);
      const tab=main.querySelectorAll('.idea-tab')[i];
      tab.focus({preventScroll:true});
      tab.scrollIntoView({block:'center'});
    };
    return el('article','comparison-draft'+(i===current?' current':''),
      div('row-head',span('本次 '+pad(i+1),'mono'),i===current&&span('正在看','tag')),
      markPicture(idea['创意']['画面'],quotes),
      btn('text-link',open,'看第 '+(i+1)+' 条',icon('right',15)));
  });
  const history=old.map((picture,i)=>{
    const quotes=rows.flatMap(row=>row.overlaps.filter(o=>o.group==='旧稿'&&o.number===i+1).flatMap(o=>o.quotes));
    return div('compare-older',span('旧稿 '+pad(i+1),'mono'),markPicture(picture,quotes));
  });
  const body=div('inside compare-body',el('p','compare-hint',compareHint),
    rows.some(d=>d.overlaps.length)&&el('p','minor','着色处是原文中相同的片段。请自行判断画面是否重复，意思相近的改写也可能没有标记。'),
    div('compare-grid',drafts));
  if(old.length)body.append(el('h3',{},'同题旧稿'),el('p','minor','只列写这组思路时用于避重的最近 '+old.length+' 条画面。'),...history);
  openSheet('只看画面',body,'wide');
}

function exportText(r) {
  const read=r.read;
  const parts=['# '+r.topic,'','## 需求','',read.message,'',read.hard,''];
  for(const [i,idea] of r.ideas.entries()) {
    const c=idea['创意'];
    const path=r.trial?' · 路径 '+r.trail[i].no+' · '+TrialRoom.flag(r.trail[i].post):'';
    parts.push('## '+(i+1)+'　'+c['岗位'].split(' ').slice(1).join(' ')+path,'',c['靠的真相'],'',c['画面'],'');
    if(c['主要的一句字'])parts.push('> '+c['主要的一句字'],'');
    for(const layer of ['元素','表现']){
      parts.push('### '+layer,'');
      if(!Object.keys(idea[layer]).length)parts.push('按常规处理。');
      for(const s of Object.values(idea[layer])) parts.push('- **'+s['岗位']+'**　'+s['决定']+' '+s['为什么']);
      parts.push('');
    }
    const draft=r.preflight?.drafts[i];
    if(draft) {
      const notes=draft.notes.map(g=>'- **'+g.title+'**　'+notesText(g)+'。'+g.advice);
      if(draft.overlaps.length)notes.push('- **相同短句**　'+overlapText(draft.overlaps)+'。');
      if(idea['发布前核对'])notes.unshift('- **发布前核对**　'+idea['发布前核对']);
      parts.push('### 交稿核对','',...notes,notes.length?'':'请核对商品资料、数字和画面文字。','');
    }
    parts.push('### 制作说明','',idea['制作说明'],'');
  }
  if(r.trial){
    parts.push('## 第六版试用记录','',r.origin==='exchange'?'读者回答和判断均为手写流程演示。':'盲读只评画面描述和图上文字。','');
    for(const v of r.trial.readings)parts.push('### 路径 '+v.no+(v.revision?' 修改后':' 初稿'),'',v['画面'],v['图上文字'],'',
      '读者理解　'+v.reader.message,'',(v.pass?'通过':'退回')+'　'+v.check.why,'');
    for(const [n,note] of Object.entries(r.trial.edits||{}))parts.push('编辑改动 · 路径 '+n+'　'+note,'');
    for(const [i,v] of r.trial.order.entries())parts.push('### 第 '+(i+1)+' 位 · 路径 '+v.no,'',v.craft,v.interest,v.difference,'');
    for(const d of r.dropped||[])parts.push('未交稿　'+d.post+' '+d.reason,'');
  }
  return parts.join('\n');
}
function finishedPoster(art) {
  const preview=hasArt?btn('finished-poster',()=>showPicture(art.path,art.alt),el('img',{src:art.path,alt:art.alt}),
    span(icon('expand',18),'corner')):null;
  preview?.setAttribute('aria-label','查看成图样稿');
  const showPrompt=()=>openSheet('实际生图指令',div('inside',
    el('p','minor','使用内置生图工具，只提供本条文字说明。没有上传知识库原图。'),
    el('p','long-copy',art.prompt),btn('primary',()=>copy(art.prompt),icon('copy',17),'复制实际指令')));
  return el('aside','poster-example',preview,div('poster-example-note',
    div('row-head',el('strong',{},hasArt?'内置生图样稿':'样稿说明'),btn('text-link',showPrompt,'实际指令',icon('external',14))),
    !hasArt&&el('p',{},art.alt),el('p','minor',art.review),
    hasArt?el('a',{className:'micro-link',href:art.path,download:art.path.split('/').pop()},'保存原图'):
      el('p','micro','此处仅有文字。恢复网页配图后可查看原图。')));
}

function resultPage(r, demo, index=0) {
  const experiment=!!r.trial;
  const title=demo?(r.source||'样例')+' · 不计费':'图片思路';
  const read=r.read;
  const back=demo?link('#create','back',icon('left'),'想画面'):link('#history','back',icon('left'),'我的记录');
  const heading=div('result-heading',experiment?TrialRoom.top(r):div('row-head',back,span(title,'eyebrow')),
    demo&&!experiment&&samples.length>1&&div('sample-tabs',samples.map((s,k)=>{
      const tab=link('#demo/'+k,'',s.label||'样例 '+(k+1));
      if(s===r)tab.setAttribute('aria-current','page');
      return tab;
    })),
    r.series?.total>1&&link(demo?'#repeat':'#series/'+(experiment?'six-':'')+r.session,'text-link series-go',
      icon('layers',17),'同题 '+r.series.total+' 轮 · 对照各轮画面',icon('right',15)),
    el('h1',{},r.topic),
    div('readout',div('',el('b',{},'要说的一件事'),el('p',{},read.message)),
      div('',el('b',{},'表达难点'),el('p',{},read.hard))),
    toggle('审题与岗位评分',div('read-detail',
      el('dl','notes',labelPair('用在哪',read.use),labelPair('受众',read.audience),
        labelPair('事实',read.facts.join(' / ')||'未提供')),
      read.fit.map(f=>div('fit',el('b',{},posts.get(f.post)?.name||f.post),span(f.score+' / 2','mono'),el('p',{},f.why))))));
  if(experiment)heading.append(TrialRoom.adapt(r));
  const compare=()=>compareSheet(r,index,choose);
  const choose=i=>{
    if(experiment)history.replaceState(null,'','#six/'+(r.origin||r.session)+'/'+i);
    else if(demo)history.replaceState(null,'','#demo/'+samples.indexOf(r)+'/'+i);
    else if(r.session)history.replaceState(null,'','#result/'+r.session+'/'+i);
    select(i);
  };
  if(experiment&&r.trial.order.length>1)heading.append(TrialRoom.order(r,choose));
  const actions=div('actions',
    (r.ideas.length>1 || r.preflight?.previous?.length>0) && btn('outline',compare,icon('sliders',16),'对照画面'),
    btn('outline',()=>experiment?TrialRoom.again(r.topic):revise(r.topic),icon('refresh',16),demo?'用这道题再想':'修改或再想'),
    r.ideas.length>0 && btn('outline',()=>saveFile('图片思路-'+read.subject+'.md',exportText(r),'text/markdown'),icon('download',16),'导出全部'));
  const tabs=div('result-tabs');
  const content=div('result-body');
  const select=i=>{
    index=i;
    tabs.querySelectorAll('button').forEach((b,j)=>b.setAttribute('aria-pressed',index===j));
    const idea=r.ideas[index];
    const c=idea['创意'];
    const cta=div('actions',
      btn('primary',()=>copy(idea['制作说明']),icon('copy',17),'复制制作说明'),
      btn('outline',()=>openSheet('制作说明',div('inside',el('p','long-copy',idea['制作说明']),
        btn('primary',()=>copy(idea['制作说明']),icon('copy',17),'复制'))), '查看全文'),
      typeof Revision!=='undefined'&&Revision.editLink(r,demo,i));
    if(experiment&&!demo)cta.append(TrialRoom.adopt(r,i,()=>select(i)));
    if(!demo&&!experiment){
      const iid=idea['编号'];
      const good=r.ratings?.[iid];
      const feedback=div('feedback');
      let sending=false;
      const vote=async flag=>{
        if(sending)return;
        sending=true;
        try{
          const next=good===flag?null:flag;
          await api('credit',{idea:iid,good:next});
          r.ratings=r.ratings||{};
          if(next===null) delete r.ratings[iid]; else r.ratings[iid]=next;
          notice(next===null?'已撤销评价':next?'已采纳这条思路':'已记录这条思路不合适');
          if(index===i && content.isConnected)select(i);
        }catch(e){notice(e.message);}
        finally{sending=false;}
      };
      const choices=[true,false].map(v=>{
        const b=btn('outline',()=>vote(v),icon(v?'check':'close',16),
          v?(good===true?'已采纳':'采纳'):(good===false?'已放弃':'不合适'));
        b.setAttribute('aria-pressed',good===v);
        b.title=good===v?'再次点击撤销评价':v?'采纳这条思路':'这条思路不合适';
        return b;
      });
      feedback.append(...choices);
      cta.append(feedback);
    }
    const mainIdea=el('article','main-idea',div('row-head',span('画面 '+pad(i+1),'eyebrow'),span(c['岗位'],'mono')),
      el('h2',{},c['画面']),
      c['主要的一句字'] ? el('blockquote',{},c['主要的一句字']):el('p','minor','无需主文案'),
      div('truth',el('b',{},'创意依据'),span(c['靠的真相'])),
      idea['发布前核对'] && div('callout',el('strong',{},'发布前核对'),el('p',{},idea['发布前核对'])),
      checkNotes(r.preflight?.drafts[i],compare),trailInfo(c),cta);
    const art=demo&&r.art?.[i];
    const principal=experiment&&art?TrialRoom.illustrate(mainIdea,art):
      art?div('draft-to-art',mainIdea,finishedPoster(art)):mainIdea;
    content.replaceChildren(principal,...(experiment?[TrialRoom.review(r,i)]:[]),div('layer-grid',layerPanel('元素',idea['元素']),layerPanel('表现',idea['表现'])),
      el('p','minor',idea['其余']+' 交付前请核对商品资料、数字和画面文字。'));
  };
  r.ideas.forEach((idea,i)=>{
    const c=idea['创意'];
    const b=btn('idea-tab',()=>choose(i),span(pad(i+1),'mono'),el('strong',{},
        experiment?TrialRoom.flag(r.trail[i].post)+' · ':'',c['岗位'].split(' ').slice(1).join(' '),
        (r.series||experiment)&&r.art?.[i]&&span(hasArt?'有成图':'有指令','has-art')),
      span(c['用的知识'] || '按本题设计','minor'));
    tabs.append(b);
  });
  const dropped= r.dropped?.length?toggle('未采用的方向 · '+r.dropped.length,
    div('dropped',r.dropped.map(d=>el('p',{},el('b',{},(posts.get(d.post)?.name||'说明')+'　'),d.reason)))):null;
  main.replaceChildren(div('result',heading,div('row-head result-tools',el('h2',{},r.ideas.length+' 条思路'),actions),tabs,content,
    !r.ideas.length && warning('这次没有新的合适路径。请补充具体用途、受众或事实再试。'),dropped));
  if(r.ideas.length)select(index);
}

let imageURLs = [];
function clearImages() {
  imageURLs.forEach(u=>URL.revokeObjectURL(u));
  imageURLs=[];
}
async function loadTrialURL(k,side,seq) {
  const response=await fetch('/think/trial/'+k+'/'+side,{headers:{'X-Study':visitor},signal:AbortSignal.timeout(40000)});
  if(!response.ok) throw Error('图片暂时不可用，请刷新重试。');
  const blob=await response.blob();
  if(seq!==pageID)return '';
  const url=URL.createObjectURL(blob);
  imageURLs.push(url);
  return url;
}
function reviewDraft(item,letter,side,selected,group) {
  const info = (name,list) => div('review-section',el('h4',{},name),
    list.map(row=>div('',el('p',{},row.design),el('p','minor',row.why))));
  return el('article','review-draft'+(selected?' picked':''),
    div('review-head',el('b','mono',letter),span(side,'micro'),
      selected&&span('本票首选','positive'),group && span('第 '+group+' 组','tag')),
    el('p','review-main',item.picture),
    !group && item.line && el('blockquote',{},item.line),
    !group && toggle('依据和制作细节',div('review-section',el('h4',{},'依据'),el('p',{},item.truth)),
      info('元素',item.elements),info('表现',item.look)));
}

async function showVote(qid,start='general') {
  const host = div('inside vote-body','正在核对原稿…');
  openSheet(qid+' · 文字盲评',host,'wide');
  let record;
  try {record=await api('exam/'+qid);}
  catch (error) {
    host.replaceChildren(warning(error.message,()=>showVote(qid,start)));
    return;
  }
  if (!host.isConnected || !dialog.open) return;
  const {comparisons,arms}=record;
  const names=['委托方','视觉编辑','传播策划'];
  const modeBar=div('vote-mode');
  const judges=div('judge-views');
  const view=div('vote-detail');
  host.replaceChildren(el('h3',{},record.topic),modeBar,judges,view);
  let mode=start, j=0;
  function paint() {
    const again=mode==='again';
    const result=comparisons[mode], vote=result.votes[j];
    const labels=again?['首次','复问']:['知识库','无库写手'];
    for(const b of modeBar.children) b.setAttribute('aria-pressed',b.dataset.mode===mode);
    for(const [k,b] of Array.from(judges.children).entries()) b.setAttribute('aria-pressed',k===j);
    if (!vote) {view.replaceChildren(el('p','minor','没有交付可供分组的画面。'));return;}
    const drafts=vote.order.map(([team,i],k)=>{
      const letter='ABCDEF'[k];
      const number=again?vote.groups.findIndex(g=>g.includes(letter))+1:null;
      return reviewDraft(arms[team?mode:'system'][i],letter,labels[team]+' '+(i+1),
        letter===vote.best,number);
    });
    let decision;
    if(again) decision='分为 '+vote.groups.length+' 组　'+vote.groups.join(' / ');
    else if(vote.best) decision='首选 '+vote.best+'　'+labels[vote.order['ABCDEF'.indexOf(vote.best)][0]];
    else decision='一方缺交，本题未实际投票';
    const dropped=['system',...(again?['again']:[])].flatMap(k=>
      (record.dropped?.[k]||[]).map(x=>el('p','minor',(k==='again'?'复问':'首次')+' · '+
        (posts.get(x.post)?.name||x.post)+'　'+x.reason)));
    view.replaceChildren(
      div('reason',el('strong',{},decision),el('p',{},vote.why),vote.risk&&el('p','minor','其他稿件的风险　'+vote.risk)),
      ...(dropped.length?[toggle('未交稿的方向和原因 · '+dropped.length,...dropped)]:[]),
      el('p','micro',again?'评审只看画面描述。相同组号表示核心动作、证据或视觉关系相近。':
        '按这次评审看到的顺序排列。稿件来源在评审结束后标明，切换角度时字母会改变。'),
      div('draft-grid',drafts));
  }
  for (const [name,label] of [['general','首选盲评'],['again','两次画面分组']]) {
    if(!comparisons[name]||!comparisons.again) continue;
    const b=btn('',()=>{mode=name;paint();},label);
    b.dataset.mode=name;
    modeBar.append(b);
  }
  judges.append(...names.map((name,k)=>btn('',()=>{j=k;paint();},name)));
  paint();
}

function textReport(report) {
  const options=div('report-filters');
  const list=div('score-list');
  function update(name) {
    let n=0;
    const lines=[];
    for (const r of report.rows) {
      if ((name==='知识库获选'&&!r.chosen)||(name==='无库写手获选'&&r.chosen)
        || (name==='有分歧'&&!['1/3','2/3'].includes(r.score))) continue;
      const score=div('row-score',span(r.score,'mono'),icon('next',15));
      const b=btn('score-line'+(r.chosen?' won':''),()=>showVote(r.id),span(r.id,'mono'),span(r.topic),score);
      b.dataset.qid=r.id;
      lines.push(b);
      n++;
    }
    for(const b of options.children) b.setAttribute('aria-pressed',b.textContent===name);
    list.replaceChildren(el('p','micro','共 '+n+' 题，右侧为知识库所得首选票。点题目查看每一票。'),...lines);
  }
  for (const name of ['全部','知识库获选','无库写手获选','有分歧']) options.append(btn('',()=>update(name),name));
  update('全部');
  const repeated=report.repeat.map(r=>btn('repeat-id',()=>showVote(r.id,'again'),
    span(r.id,'mono'),el('b',{},r.count+' / '+r.size),span(r.count>=5&&r.size===6?'通过':'未通过','micro')));
  const recoveries=report.interruptions.filter(i=>i.group.startsWith('首次'));
  const affected=new Set(recoveries.map(i=>i.id));
  const strict=report.rows.filter(r=>r.chosen&&!affected.has(r.id)).length;
  return [
    div('section-heading',el('h2',{},'文字方案盲评'),span('封版 '+report.version,'micro mono')),
    el('p','intro',report.summary),div('metrics',report.metrics.map(m=>metric(m.value,m.name))),
    el('p','minor',report.note),
    !!recoveries.length && el('p','minor',[...affected].join('、')+' 有 '+recoveries.length+
      ' 次不完整响应，按原参数恢复。将受影响的题都判负时，知识库获选 '+strict+' 题。'),
    toggle('查看逐题结果',options,list),
    toggle('同题复问与对照试验',el('p','minor','不同画面数 / 两次交付数。点题号，核对每次分组的理由。'),
      div('repeat-grid',repeated),
      el('p','minor','下列两项仅使用八道开发题，不能并入正式盲选。'),
      div('control-list',report.controls.map(c=>div('control-row',span('对比'+c.name),
        el('b',{},'知识库获选 '+c.wins+' / '+c.n+' 题')))))];
}

let trialIndex=null;
async function studyPage(seq) {
  const [study,report]=await Promise.all([api('study'),api('report')]);
  if(seq!==pageID) return;
  const title=div('section-heading study-heading',el('h1',{},'盲选实验'),
    el('p','intro','同一题目，两种设计。选出你愿意使用的那张图。'));
  const quiz=div('study-panel');
  const reportArea=div('report');
  main.replaceChildren(title,quiz,PictureChoice.invite(),reportArea);
  if(report.summary) reportArea.append(...textReport(report));
  if(!study.rows.length){
    quiz.append(div('empty',icon('layers',30),el('h2',{},'暂时还没有可投票的成图'),
      link('#methods','text-link',textOnly?'浏览文字案例':'先看真实图例',icon('right'))));
    return;
  }
  if(trialIndex===null||trialIndex>=study.rows.length) {
    let last;
    try{last=sessionStorage.getItem('gallery.v2.currentTrial');}catch{}
    const saved=study.rows.findIndex(r=>r.id===last);
    trialIndex=saved>=0?saved:Math.max(0,study.rows.findIndex(r=>!r.vote));
  }
  const row=study.rows[trialIndex];
  try{sessionStorage.setItem('gallery.v2.currentTrial',row.id);}catch{}
  const picked=study.rows.filter(r=>r.vote).length;
  const change=step=>{
    trialIndex=(trialIndex+step+study.rows.length)%study.rows.length;
    route();
  };
  const head=div('row-head',span('第 '+(trialIndex+1)+' / '+study.rows.length+' 题','eyebrow'),
    div('actions',span('已投 '+picked+' 题','minor'),action('prev','上一题',()=>change(-1)),action('next','下一题',()=>change(1))));
  const panel=div('study-images');
  const sampleNote=row.notice || '商品外形和场景可能有差异。';
  quiz.append(head,el('h2','brief',row.topic),
    el('p','minor trial-note','两张均为 AI 设计样稿。'+sampleNote+'点击图片可以放大。'),
    panel,el('p','micro','左右顺序为本浏览器单独分配。每题记录首次选择，投票后揭晓来源。'
      +'两张图用同一工具按各自的文字方案生成。盲选票与文字评审分开统计。'));
  let sending=false;
  const vote=async side=>{
    if(sending || row.vote)return;
    sending=true;
    try {
      await api('study',{id:row.id,side});
      if(seq===pageID)route(false);
    } catch(e){notice(e.message);}
    finally {sending=false;}
  };
  for(const side of ['a','b']){
    const letter=side.toUpperCase();
    const frame=div('study-card'+(row.vote===side?' picked':''));
    const holder=div('trial-image',span('正在读取图片…'));
    panel.append(frame);
    frame.append(holder);
    const button=btn('outline',()=>vote(side),'选择 '+letter);
    button.disabled=true;
    if(!row.vote) frame.append(button);
    else {
      const result=row[side];
      const detail=()=>openSheet('方案 '+letter+' · '+result.source,div('inside trial-detail',
        result.pixels && el('p','micro','目标画幅 '+row.ratio+'　原图 '+result.pixels.join(' × ')+' 像素'),
        result.review && div('callout',el('strong',{},'正式制作前'),el('p',{},result.review)),
        el('h3',{},'本次生图指令'),
        el('p','long-copy',result.prompt),
        btn('primary',()=>copy(result.prompt),icon('copy',16),'复制指令')));
      frame.append(div('revealed',div('row-head',el('h3',{},letter+'　'+result.source),
        row.vote===side && span('你的选择','positive')),
        el('p',{},result.picture),result.line && el('p','minor',result.line),
        result.prompt && btn('micro-link details-link',detail,'制作核对与指令')));
    }
    loadTrialURL(row.id,side,seq).then(url=>{
      if(!url||seq!==pageID)return;
      const img=el('img',{src:url,alt:'方案 '+letter});
      const zoom=btn('enlarge',()=>showPicture(url,'方案 '+letter),img,span(icon('expand'),'corner'));
      zoom.setAttribute('aria-label','放大方案 '+letter);
      img.decode().then(()=>{
        holder.replaceChildren(zoom);
        if(panel.querySelectorAll('img').length===2) panel.querySelectorAll('button').forEach(b=>b.disabled=false);
      }).catch(()=>holder.replaceChildren(span('未能读取图片，请重试。')));
    }).catch(e=>holder.replaceChildren(span(e.message)));
  }
  if(row.vote&&study.rows.length>1) {
    const left=study.rows.findIndex(x=>!x.vote);
    const next=()=>{if(left!==-1){trialIndex=left;route();}else change(1);};
    quiz.append(div('row-end',left===-1?span('已完成全部盲选，可翻看各题来源。','minor'):null,
      btn('primary',next,left===-1?'继续回看':'下一道未选题',icon('right'))));
  }
}

function remainingBudget(b=health?.budget){
  if(!b)return '';
  const amount=Math.max(0,b.limit-b.spent-b.reserved);
  return '本阶段可用约 $'+amount.toFixed(4);
}
async function showInfo() {
  openSheet('服务与接入',div('inside','正在查询服务…'));
  try {updateHealth(await api('health'));}catch{}
  if (!dialog.open) return;
  const budget=health?.budget;
  const info=div('inside info-body',
    el('h3',{},'自动写作'),
    el('p',{},'97API · '+modelName+'　'+(health?.ready?'可用':'暂不可用')),
    el('p','minor','每次请求发送题目和必要的文字知识，不发送案例原图。查询方法、浏览案例和分步填写不使用付费模型。'),
    budget && div('metrics',metric('$'+budget.spent.toFixed(3),'已估算'),metric('$'+budget.reserved.toFixed(3),'预留中'),metric('$'+budget.limit.toFixed(2),'本阶段上限')),
    budget&&el('p','minor',remainingBudget(budget)+'。金额按用量估算，'+budget.pending+' 笔未确认请求保留预留额度。各版本共用，渠道实际余额另查。'),
    el('p','micro','原版三稿通常需 8 次文字请求。第六版三稿若分别由产品和出挑岗起稿，一轮通过约需 8 至 14 次。每份退改会增加编辑与盲读，随后再核对本轮。'),
    el('p','micro','命中已保存的相同请求不重复计费。额度不足时，已完成的步骤可转到免费分步继续。'),
    health?.ready?null:warning('请核对本机 97API 语言密钥、连接和余额，或使用下方工具自行填写。'),
    el('h3',{},'接入 MCP'),
    el('p',{},'在运行知识库的机器上，使用 Streamable HTTP 添加服务。'),
    ...[['图片思路','http://127.0.0.1:3397/mcp'],['旧版观察库','http://127.0.0.1:3396/mcp']].map(([name,url])=>
      div('endpoint',div('',span(name,'micro'),el('code',{},url)),action('copy','复制 '+name+' 地址',()=>copy(url)))),
    el('dl','notes',labelPair('think','自动写完 1 至 3 套思路，调用 97API。'),
      labelPair('think_search','免费按需求查创意、元素与表现的做法、适用判断和词组。'),
      labelPair('think_open','新建分步任务，取回审题格式。'),
      labelPair('think_step','只传会话号可取回进度或接手中断任务。按格式提交答案，继续下一步。'),
      labelPair('think_feedback','采纳、放弃或撤销已完成思路的评价。'),
      labelPair('think_v6','开启独立试用，默认免费分步。paid=true 会付费生成，逐稿盲读会多用请求。'),
      labelPair('think_v6_step','提交时带上本步 revision。每份盲读任务分别交给未见过题目的读者。'),
      labelPair('think_v6_select','传会话号与交付路径号选定一稿，0 撤销。')),
    closeOnGo('network','查看岗位与连接'));
  openSheet('服务与接入',info);
}

async function route(scroll=true) {
  const seq=++pageID;
  clearTimeout(ticker);
  if(viewer.open)viewer.close();
  if(dialog.open)dialog.close();
  clearImages();
  const [page='six',key='',part='']=(location.hash.slice(1)||'six').split('/');
  const active=({six:key==='recent'?'history':'create',compare:'study',demo:'create',repeat:'create',edit:/^(demo|six)-/.test(key)?'create':'history',series:key.startsWith('six-')?'create':'history',job:'history',guide:'history',result:'history',network:'methods',learning:'methods',lookup:'methods',main:'create'})[page]||page;
  document.querySelectorAll('#primary a').forEach(a=>{
    if(a.dataset.view===active)a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  const nav=$('#primary [aria-current]');
  const latest=page==='six'||page==='main'||key.startsWith('six-');
  $('#primary [data-view="history"]').href=latest?'#six/recent':'#history';
  document.title=(nav?nav.textContent+' · ':'')+'图片知识库';
  if(scroll)window.scrollTo(0,0);
  const loading=setTimeout(()=>{
    if(seq===pageID)main.replaceChildren(div('pending','正在读取…'));
  },350);
  try {
    if(!net){
      await Promise.all([loadNet(),api('health').then(updateHealth),
        api('examples').then(data=>{samples=data;}).catch(()=>{})]);
    }
    if(seq!==pageID)return;
    switch(page){
      case 'create': await home(seq);break;
      case 'main':
      case 'six': await TrialRoom.page(seq,key,part);break;
      case 'methods': await TrialRoom.getKit();if(seq===pageID)catalogPage();break;
      case 'lookup':
        if(typeof MethodFinder==='undefined')throw Error('请刷新页面后再打开需求检索。');
        await MethodFinder.page(seq);break;
      case 'learning':
        if(typeof LearningRoom==='undefined')throw Error('请刷新后再查看复核材料。');
        await LearningRoom.page(seq,key);break;
      case 'network': await loadNet();if(seq===pageID)networkPage(key||'D4');break;
      case 'history': await historyPage(seq);break;
      case 'guide':
        if(!/^[a-f0-9]{32}$/.test(key))throw Error('会话编号不正确。');
        if(!health?.guided||typeof GuidedWriting==='undefined')throw Error('分步写作尚未启用，请刷新后再试。');
        await GuidedWriting.page(seq,key);break;
      case 'job':
        if(!/^[a-zA-Z0-9_-]{16,64}$/.test(key))throw Error('任务标识不正确。');
        await jobPage(seq,key);break;
      case 'edit':
        if(typeof Revision==='undefined')throw Error('请刷新页面，再打开校样。');
        await Revision.page(seq,key,part);break;
      case 'repeat':
      case 'series':
        if(typeof RoundReview==='undefined')throw Error('请刷新页面后再看同题对照。');
        if(page==='series'&&!key)throw Error('请选择一份同题记录。');
        await RoundReview.page(seq,page==='series'?key:'',part);break;
      case 'result': {
        if(!/^[a-f0-9]{32}$/.test(key))throw Error('记录编号不正确。');
        const r=await api('result/'+key);
        const selectedNo=Number(part);
        if(seq===pageID)resultPage(r,false,r.ideas[selectedNo]?selectedNo:0);break;
      }
      case 'demo': {
        const n=Number(key);
        if(!Number.isInteger(n)||!samples[n])throw Error('此样例暂时不可用。');
        const first=Number(Object.keys(samples[n].art||{})[0]||0);
        const selectedNo=part?Number(part):first;
        resultPage(samples[n],true,samples[n].ideas[selectedNo]?selectedNo:first);break;
      }
      case 'compare': await PictureChoice.page(seq,key);break;
      case 'study': await studyPage(seq);break;
      default: goto('six');
    }
  } catch(error) {
    if (seq===pageID) main.replaceChildren(div('empty',warning(error.message,()=>{net=null;route();}),link('#create','outline','返回想画面')));
  } finally {clearTimeout(loading);}
}
$('#info').onclick=showInfo;
$('#connect').onclick=showInfo;
window.addEventListener('hashchange',()=>route());
route();
