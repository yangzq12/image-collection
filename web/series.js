/* 只读同题成稿。复问示范和实际记录共用同一份展示字段与筛选规则。 */
'use strict';

const RoundReview=(()=>{
  const label=post=>posts.get(post)?.name || (post==='X'?'直说':post);
  const getItem=key=>items.get(key)||TrialRoom.find(key);
  const name=key=>getItem(key)?.name || key || '按本题设计';
  const demoRows=()=>samples.flatMap((s,index)=>s.series?.example==='umbrella'?[{...s.series,index,art:s.art}]:[]);
  const href=(row,idea)=>(row.session?(row.trial?'#six/':'#result/')+row.session:'#demo/'+row.index)+'/'+idea.index;
  const imageFor=row=>Object.values(row.art||{})[0];

  function homeCard(){
    const rows=demoRows();
    if(rows.length!==2 || rows.some(r=>!imageFor(r)))return null;
    return link('#repeat','making-link repeat-link',
      hasArt?div('making-posters',rows.map(v=>el('img',{src:imageFor(v).path,alt:imageFor(v).alt,loading:'lazy'}))):icon('refresh',28),
      div('making-lead',span('同题对照','eyebrow'),el('h2',{},'一把旧伞，两次提问'),
        el('p','minor','复问时，怎样从小鲸鱼想到一只弯柄？')),
      span(['看两轮六稿',icon('right',16)],'text-link'));
  }
  function showcase(rows){
    const captions=['留下伞上的小鲸鱼','在筐口接住旧伞'];
    return el('section','repeat-showcase',div('repeat-preface',
      span('分步写作示范　/　两轮六稿','eyebrow'),
      el('h1',{},'一把旧伞，两次提问'),
      el('p','series-topic',rows[0].topic),
      el('p','minor','同样从「人心」出发，第一轮让孩子指着自己画的鲸鱼，第二轮在丢伞的瞬间，用招牌勾住伞柄。'),
      el('p','micro','示范稿由 Codex 分步填写，走过实际选岗和同题避重。两张图由内置工具按文字生成，不计入考试。')),
      div('repeat-pictures',rows.map((r,i)=>{
        const art=imageFor(r), idea=r.ideas[art.index];
        return el('figure',{},hasArt&&btn('repeat-image',()=>showPicture(art.path,art.alt),
          el('img',{src:art.path,alt:art.alt,width:1024,height:1536}),span(icon('expand',16),'corner')),
          el('figcaption',{},link(href(r,idea),'',span(i?'复问':'首问','micro'),el('strong',{},captions[i]),icon('external',15))));
      })));
  }
  function methodLink(key) {
    return getItem(key)?btn('series-method',()=>methodSheet(getItem(key)),name(key),icon('external',13)):span(name(key));
  }
  function ideaCard(r,idea,plain){
    const picked=idea.good===true?span('已采纳','positive'):idea.good===false?span('不合适','inactive'):null;
    const badge=hasArt&&r.art?.[idea.index]?span('有成图','tag'):null;
    const detail=div('series-source',div('series-core',
      span(label(idea.post)),methodLink(idea.item),idea.repeat<0&&el('span',
        {className:'mono',title:'这份稿派工时，上次出过场的创意岗位会扣分，给其他岗位机会。'},'同题 '+idea.repeat)),
      Object.entries(idea.layers).map(([layer,nodes])=>div('series-roles',span(layer,'micro'),
        div('',nodes.map(v=>getItem(v.item)?btn('role-link',()=>methodSheet(getItem(v.item)),label(v.post),' · ',name(v.item)):
          span(label(v.post)+' · 按本题设计'))))));
    return el('article','series-idea',div('row-head',span('画面 '+pad(idea.index+1),'mono'),
      !plain&&div('actions',picked,badge)),
      el('p','series-picture',idea.picture),
      !plain&&idea.line&&el('blockquote',{},idea.line),
      !plain&&detail,
      link(href(r,idea),'text-link',!plain&&badge?'看成图和实际指令':'看完整思路',icon('right',15)));
  }

  function exportRounds(data,filter,plain){
    const out=['# 同题对照','',data.topic,''];
    for(const r of data.rounds){
      out.push('## 第 '+r.number+' 轮','');
      if(r.topic!==data.topic)out.push(r.topic,'');
      for(const d of r.ideas.filter(d=>!filter||d.post===filter)){
        out.push('### 画面 '+pad(d.index+1),'',d.picture,'');
        if(plain)continue;
        if(d.line)out.push('> '+d.line,'');
        out.push('创意　'+label(d.post)+' · '+name(d.item),'');
        for(const [layer,nodes] of Object.entries(d.layers)){
          out.push(layer+'　'+nodes.map(v=>label(v.post)+' · '+name(v.item)).join(' / '),'');
        }
      }
    }
    saveFile('同题对照-'+(plain?'画面':'思路')+'.md',out.join('\n'),'text/markdown');
  }
  async function page(seq,sid='',offset=''){
    const trial=sid.startsWith('six-'),ref=sid;
    if(trial)sid=sid.slice(4);
    const demo=!sid&&!trial;
    if(!demo&&(!/^[a-f0-9]{32}$/.test(sid)||offset&&!/^\d{1,6}$/.test(offset)))throw Error('同题对照地址不正确。');
    if(trial)await TrialRoom.getKit();
    const rows=demo?demoRows():null;
    if(demo&&(rows.length!==2||rows.some(r=>!imageFor(r))))throw Error('同题示范暂时不可用。');
    const data=demo?{topic:rows[0].topic,rounds:rows,total:rows.length,offset:0,limit:2}:
      await api((trial?'trial-series/':'series/')+sid+(offset?'?offset='+offset:''));
    if(trial)data.rounds.forEach(r=>{r.trial=true;});
    if(seq!==pageID)return;
    let filter='',plain=false;
    const all=data.rounds.flatMap(r=>r.ideas);
    const used=new Set(all.map(i=>i.item).filter(Boolean));
    const counts=new Map();
    for(const d of all)counts.set(d.post,(counts.get(d.post)||0)+1);
    const back=demo?link('#create','back',icon('left',16),'想画面'):
      link((trial?'#six/':'#result/')+sid,'back',icon('left',16),'回到第 '+data.number+' 轮');
    const title=demo?showcase(rows):div('series-intro',span('同题共 '+data.total+' 轮','eyebrow'),
      el('h1',{},trial?'试用版同题对照':'同题对照'),el('p','series-topic',data.topic));
    const filters=div('series-filters'),grid=div('series-grid');
    const hint=el('p',{className:'minor series-hint','aria-live':'polite'});
    const toggle=btn('outline',()=>{
      plain=!plain;
      draw();
      if(tools.getBoundingClientRect().top<0)tools.scrollIntoView({block:'start'});
    },icon('sliders',16),'只看画面');
    const tools=div('actions',toggle,btn('outline',()=>exportRounds(data,filter,plain),
      icon('download',16),'导出当前对照'),btn('outline',()=>trial?TrialRoom.again(data.topic):revise(data.topic),icon('refresh',16),'再想一次'));
    const first=data.offset+1,last=data.offset+data.rounds.length;
    const name=data.total>data.limit?'第 '+first+' 至 '+last+' 轮':'各轮画面';
    const choices=[['','全部',all.length],...Array.from(counts,([id,total])=>[id,label(id),total])];
    function draw(){
      toggle.setAttribute('aria-pressed',plain);
      if(demo)title.classList.toggle('pictures-hidden',plain);
      filters.hidden=plain;
      toggle.lastChild.textContent=plain?'显示制作信息':'只看画面';
      [...filters.children].forEach((b,i)=>b.setAttribute('aria-pressed',choices[i][0]===filter));
      const show=all.filter(d=>!filter||d.post===filter);
      const stat=filter?label(filter)+' · '+show.length+' 条画面':
        '本页 '+all.length+' 条画面，'+counts.size+' 个创意岗位，选用 '+used.size+' 种创意方法';
      hint.textContent=plain?(filter?'已筛出 '+show.length+' 条。':'')+'只保留画面描述。看看谁在做什么、画面靠什么成立，有没有只是换了一句文案。':
        stat+'。岗位和方法的变化可以追溯，画面是否真的不同请看原稿。';
      grid.replaceChildren(...data.rounds.map(row=>{
        const group=row.ideas.filter(d=>!filter||d.post===filter);
        const stamp=row.created?fmt.format(new Date(row.created*1000)):row.number===1?'首问':'复问';
        return el('section','series-round',div('row-head',el('h3',{},'第 '+row.number+' 轮'),
          div('actions',row.session===sid&&span('本轮','tag'),span(stamp,'micro'))),
          row.topic!==data.topic&&el('p','minor',row.topic),
          group.length?group.map(idea=>ideaCard(row,idea,plain)):el('p','minor series-none','本轮没有这个岗位的成稿。'));
      }));
    }
    for(const [id,text,n] of choices)filters.append(btn('tab',()=>{filter=id;draw();},text,span(n,'mono')));
    draw();
    const target=i=>'#series/'+ref+'/'+i;
    const paging=div('paging',first>1&&link(target(Math.max(0,data.offset-data.limit)),'outline',icon('left',16),'更早的稿'),
      last<data.total&&link(target(last),'outline','后面的稿',icon('right',16)));
    main.replaceChildren(div('series',back,title,div('row-head series-tools',el('h2',{},name),tools),
      hint,filters,grid,paging));
  }
  return {page,homeCard};
})();
