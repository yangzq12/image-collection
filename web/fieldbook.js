'use strict';
const $=s=>document.querySelector(s);
const material=JSON.parse($('#material').textContent);
$('#material').remove();
const {cases,methods}=material;
const main=$('#main'),big=$('#big');
function e(tag,attrs,...nodes){
  const node=document.createElement(tag);
  if(typeof attrs==='string')node.className=attrs;
  else for(const [k,v] of Object.entries(attrs))if(k.startsWith('aria-'))node.setAttribute(k,v);else node[k]=v;
  node.append(...nodes.flat(Infinity).filter(v=>v!==null&&v!==undefined&&v!==false));
  return node;
}
const block=(c,...n)=>e('div',c,...n);
const p=(t,c='')=>e('p',c,t);
const small=t=>e('small',{},t);
const a=(t,href,c='')=>e('a',{href,className:c},t);
const b=(t,fn,c='')=>e('button',{type:'button',onclick:fn,className:c},t);
const pad=i=>('0'+i).slice(-2);
const method=id=>methods.find(m=>m.id===id);
const url=v=>'data:image/png;base64,'+v.image;
const close=()=>{big.close();$('#viewer').removeAttribute('src');};
$('#close').onclick=close;
big.onclick=event=>{if(event.target===big)close();};
function enlarge(v){
  const im=$('#viewer');
  im.alt=v.alt;im.src=url(v);big.showModal();
}
function image(v){
  return e('figure','',
    b([e('img',{src:url(v),alt:v.alt}),e('span','zoom','↗')],()=>enlarge(v),'poster'),
    e('figcaption','',block('row',e('strong',{},v.title),e('a',{className:'get',href:url(v),download:v.file},'存原图 ↓')),
      p(v.review,'caption'),v.ids.length?block('links',v.ids.map(k=>a(method(k).name,'#method-'+k,'tag'))):null,
      e('details',{},e('summary',{},'实际生图指令'),p(v.prompt,'prompt'))));
}
function project(n){
  const r=cases[n];
  const next=(n+1)%cases.length;
  const tabs=block('chapters',cases.map((c,i)=>e('a',{href:'#case-'+(i+1),'aria-current':n===i?'step':'false'},
    e('span','num',pad(i+1)),c.name)));
  const info=block('side',small(pad(n+1)+'　/　'+r.kicker),e('h1',{},r.title),p(r.topic,'brief'),p(r.copy),
    p(r.note,'note'),a('下一题　'+cases[next].name+' →','#case-'+(next+1),'next'));
  main.replaceChildren(tabs,block('project',info,block(r.art.length===2?'art':'art single',r.art.map(image))));
}
let needle='',group='全部';
function detail(v){
  return block('explanation',p(v.why,'why'),e('dl',{},
    [['先问',v.check],['做法',v.how],['适合',v.when],['慎用',v.not_when]].filter(x=>x[1]).map(([title,text])=>[e('dt',{},title),e('dd',{},text)])),
    v.examples.map(x=>block('old',p(x.say||'例子','note'),p(x.see))));
}
function catalog(){
  const list=block('list');
  const total=e('p',{className:'stat','aria-live':'polite'});
  const query=e('input',{type:'search',value:needle,placeholder:'搜索做法、岗位或原例中的词','aria-label':'查方法'});
  query.oninput=()=>{needle=query.value;refresh();};
  const tabs=block('filters',['全部','创意','元素','表现','试用新增'].map(t=>b(t,()=>{group=t;refresh();})));
  function refresh(){
    const words=needle.toLowerCase().trim().split(/\s+/);
    const rows=methods.filter(v=>(group==='全部'||group===v.layer||group==='试用新增'&&v.trial)&&
      words.every(w=>[v.id,v.post,v.name,v.why,v.how,v.check,v.when,v.not_when,...v.examples.flatMap(x=>[x.say,x.see])].join(' ').toLowerCase().includes(w)));
    for(const el of tabs.children)el.setAttribute('aria-pressed',el.textContent===group);
    total.textContent='找到 '+rows.length+' 条方法';
    list.replaceChildren(...rows.map(v=>e('details','method',
      e('summary',{},small(v.id+'　'+v.layer+' · '+v.post+(v.trial?'　试用':'')),e('h3',{},v.name),p(v.why,'note')),detail(v))));
    if(!rows.length)list.append(p('可以删去几个词，或者试试“箭头”“场景”“字体”。'));
  }
  main.replaceChildren(block('intro',small('90 条原版方法　+　6 条试用方法'),e('h1',{},'从道理找到做法'),
    p('按原文查找。多个词用空格分开，展开条目可查看判断问题、做法与真实案例的文字观察。','note')),
    block('tools',query,tabs),total,list);
  refresh();
}
function results(){
  main.replaceChildren(block('intro',small('不同题目和标准分开读'),e('h1',{},'哪些结论有证据？'),
    p('先问画面能否让人读出要点，再问它是否值得多看一眼。不同的判断标准可能给出不同的答案。','note')),
    block('outcomes',[
      ['29 / 48','正式文字考试','原版与同档通用写手比较。三次独立提示，按题多数。预先约定需赢 31 题，实际少两题。评审使用同一模型。'],
      ['4 / 6','同一题再来一次','六道复问题里，有四道达到两轮交足六稿、至少五幅画面不同的要求。'],
      ['1 → 6','同样十题，两种标准','另一场研究把旧稿做成 58 张图。按稳妥选，知识库赢 1 题。按专业和出挑选，赢 6 题。三位评委为不同的 Claude 型号。'],
      ['20 → 30','修改前后各读四十次','另一组 20 对图。每幅图由两名模型读者在不知道题目的条件下单独读。修改后仍有四题无人读对。']
    ].map(([n,t,body])=>e('article','result',small(t),e('h2',{},n),p(body)))),
    block('footnote',e('h3',{},'第六版还要继续测什么？'),
      p('试用版把产品稿和出挑稿分开，要求独立盲读、只改一次、复核核心。当前尚未按原办法重新考过独立新题。浏览样稿和按词查方法不会提交数据。'),
      a('看一次实际修改 →','#case-1','next')));
}
function route(){
  if(big.open)close();
  const key=location.hash.slice(1);
  const found=key.startsWith('method-')&&method(key.slice(7));
  const tab=found||key==='methods'?1:key==='results'?2:0;
  [...document.querySelectorAll('nav a')].forEach((v,i)=>v.setAttribute('aria-current',i===tab?'page':'false'));
  if(found)main.replaceChildren(block('entry',a('← 方法索引','#methods','note'),small(found.id+'　/　'+found.layer+' · '+found.post),
    e('h1',{},found.name),detail(found),b('返回上一页',()=>{if(history.length>1)history.back();else location.hash='#case-1';},'next')));
  else if(tab===1)catalog();
  else if(tab===2)results();
  else project(/^case-[1-4]$/.test(key)?Number(key.at(-1))-1:0);
  window.scrollTo(0,0);
}
window.addEventListener('hashchange',route);
route();
