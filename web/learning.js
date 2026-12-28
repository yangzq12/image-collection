/* 两轮观察的证据和检索题。与正式方法分开，页面只有读取和本机导出。 */
'use strict';

const LearningRoom=(()=>{
  let shelf=null, scope='全部', query='', last='';
  const labelOf=m=>posts.get(m.post)?.name||m.post;
  const nameOf=id=>items.get(id)?.name||shelf.methods.find(m=>m.id===id)?.name||id;
  const howMany=m=>m.support.subjects+' 个主体 · '+m.rounds.length+' 轮';
  const href=m=>'#learning/'+m.id;
  const sample=(e,full=false)=>{
    const blank=()=>div('no-study-image',span(e.subject),span('案例文字','micro'));
    if(!e.thumbnail||textOnly)return blank();
    const picture=thumb(e.pic,e.subject,!full);
    if(!full||!e.full)return picture;
    const big=btn('read-original',()=>showPicture(src(e.pic,true),e.subject),
      picture,span(icon('expand',16),'corner'));
    big.setAttribute('aria-label','查看'+e.subject+'原图');
    return big;
  };
  function badge(m) {
    return span(m.status,m.status==='待验证'?'lesson-flag':'lesson-flag need');
  }
  function cover(m) {
    const examples=[m.examples[0]];
    if(m.examples.length>1)examples.push(m.examples.find(e=>e.ref.split('-')[0]!==m.examples[0].ref.split('-')[0])||m.examples[1]);
    const tile=link(href(m),'lesson-card',
      div('lesson-pair',examples.map(e=>div('lesson-thumb',sample(e)))),
      div('lesson-caption',div('row-head',span(labelOf(m)+' · '+howMany(m),'micro'),badge(m)),
        el('h3',{},m.name,icon('external',16)),el('p','minor',m.check)));
    tile.dataset.id=m.id;
    tile.addEventListener('click',()=>{last=m.id;});
    return tile;
  }
  function probeRow(r) {
    const verdict = r.extra.indexOf(r.goal);
    const at=(label,row)=>div('probe-list',span(label,'micro'),
      div('',row.slice(0,2).map((k,i)=>el('p',k===r.goal?'hit':'',span(String(i+1),'mono'),nameOf(k)))));
    return el('article','probe',div('row-head',span(r.code+' · '+(posts.get(r.post)?.name||r.post),'mono'),
      span(verdict<2?'第 '+(verdict+1)+' 位':'前二未找到',verdict<2?'positive':'lesson-flag need')),
      el('h4',{},r.brief),el('p','minor','预期方法　'+nameOf(r.goal)),
      r.new?null:at('原版',r.base),at('只加方法',r.text),at('加适用词',r.extra));
  }
  function probes() {
    const {summary,rows}=shelf.tests;
    const list=div('probe-rows');
    const filters=div('method-filters');
    const choices=[['前二未找到',r=>r.extra.indexOf(r.goal)>1],['新方法',r=>r.new],['原有方法',r=>!r.new]];
    const choose=(n)=>{
      const active=rows.filter(choices[n][1]);
      list.replaceChildren(...active.map(probeRow));
      if(!active.length)list.append(el('p','minor','当前没有这类记录。'));
      [...filters.children].forEach((b,i)=>b.setAttribute('aria-pressed',i===n));
    };
    choices.forEach(([name],i)=>filters.append(btn('tab',()=>choose(i),name)));
    choose(0);
    openSheet('方法能不能被找到',div('inside',el('p','minor',
      '先指定一个岗位，再排它能用的方法。每种方法写两道检查题，预期答案在排序前登记。前两条里能否找到预期方法，只反映检索情况。整稿盲比单独计分。'),
      div('probe-summary',div('probe-head',span('题目'),span('检索版本'),span('首位'),span('前二')),
        summary.map(x=>div('probe-head',span(x.group),span(x.version),span(x.first+' / '+x.n,'mono'),span(x.top_two+' / '+x.n,'mono')))),
      filters,list),'wide');
  }
  function listing(){
    const all=shelf.methods;
    const total=f=>shelf.rounds.reduce((n,r)=>n+r[f],0);
    const count=all.filter(m=>m.status==='待验证').length;
    const input=el('input',{type:'search','aria-label':'查找提案',placeholder:'查找做法、物件或岗位',value:query});
    const summary=div('filter-summary');
    summary.setAttribute('aria-live','polite');
    const grid=div('lesson-grid');
    const filters=div('method-filters');
    const names=['全部','待验证','待补图',...new Set(all.map(labelOf))];
    const draw=()=>{
      const terms=query.toLowerCase().trim().split(/\s+/).filter(Boolean);
      const rows=all.filter(m=>{
        if(scope!=='全部'&&scope!==m.status&&scope!==labelOf(m))return false;
        const data=[m.name,m.check,m.id,labelOf(m),m.how,m.why,m.when,m.not_when,
          ...m.examples.flatMap(e=>[e.subject,e.category,e.see,e.move,e.reason])].join(' ').toLowerCase();
        return terms.every(t=>data.includes(t));
      });
      [...filters.children].forEach((b,i)=>b.setAttribute('aria-pressed',names[i]===scope));
      summary.textContent=rows.length+' 条提案';
      grid.replaceChildren(...rows.map(cover));
      if(!rows.length)grid.append(warning('没有相符的提案。',()=>{scope='全部';input.value=query='';draw();}));
    };
    input.addEventListener('input',()=>{query=input.value;draw();});
    names.forEach(name=>filters.append(btn('tab',()=>{scope=name;draw();},name)));
    main.replaceChildren(div('learning',
      link('#methods','back',icon('left',16),'方法库'),
      div('section-heading',div('',el('h1',{},'新方法复核'),el('p','intro',
        shelf.rounds.length+' 轮共看了 '+total('count')+' 张图，留下 '+total('points')+' 个要点。点击提案，逐张检查依据。')),
        btn('outline',probes,icon('search',16),'检索例题')),
      div('learning-intro',el('p',{},el('strong',{},count+' 条待验证'),'已有不同主体的例证，还要检验实际写作效果。'),
        el('p',{},el('strong',{},(all.length-count)+' 条待补图'),'证据只覆盖一个主体，继续找独立例证。'),
        el('p','micro','这里的提案都未进入自动写作。原广告里的数字和说法仅作观察材料。')),
      div('method-tools',filters,el('label','searchbox',icon('search',18),input)),summary,grid));
    draw();
    if(last){
      const card=[...grid.children].find(a=>a.dataset.id===last);
      if(card){card.focus({preventScroll:true});card.scrollIntoView({block:'nearest'});}
      last='';
    }
  }
  function text(m) {
    const lines=[m.name+'（'+m.id+' · '+m.status+'）','仅供复核，尚未进入自动写作。','',
      '先问　'+m.check,'道理　'+m.why,'做法　'+m.how,'适合　'+m.when,'慎用　'+m.not_when,''];
    for(const e of m.examples)lines.push(e.ref+'　'+e.subject+'　'+e.pic,e.see,e.reason,e.move,'');
    return lines.join('\n');
  }
  function evidence(e) {
    return el('article','lesson-evidence',div('evidence-image',sample(e,true)),
      div('evidence-text',div('row-head',span(origin(e.pic)+' · '+e.category,'micro'),span(e.ref,'mono')),
        el('h3',{},e.subject),el('p','evidence-see',e.see),el('p','evidence-why',e.reason),
        toggle('从这张图学什么',el('p','minor',e.move))));
  }
  function entry(m){
    const i=shelf.methods.indexOf(m);
    const next=shelf.methods[i+1]||shelf.methods[0];
    const rows=shelf.tests.rows.filter(r=>r.goal===m.id);
    last=m.id;
    main.replaceChildren(div('learning lesson',
      div('row-head',link('#learning','back',icon('left',16),'新方法复核'),
        link(href(next),'text-link','下一条',icon('right',16))),
      div('lesson-description',
        div('lesson-base',div('actions',badge(m),span(labelOf(m)+' · '+howMany(m),'micro'),span(m.id,'mono')),
          el('h1',{},m.name),el('p','lesson-reason',m.why),
          div('actions',btn('outline',()=>saveFile(m.id+'-复核.txt',text(m)),icon('download',16),'下载复核记录'),
            btn('text-link',()=>copy(text(m)),icon('copy',16),'复制文字'))),
        div('lesson-how',el('strong',{},m.check),el('dl','notes',labelPair('做法',m.how),labelPair('适合',m.when),labelPair('慎用',m.not_when)))),
      div('row-head',el('h2',{},'原图依据'),span(m.examples.length+' 张','micro')),
      el('p','minor','例图只说明设计手法。原图中的主张、数字与事件未经这里核实。'),
      div('lesson-evidence-grid',m.examples.map(evidence)),
      rows.length?el('section','lesson-retrieval',el('h2',{},'检索例题'),
        el('p','minor','指定'+labelOf(m)+'岗位，在隔离网络中比较两种排法。命中只说明能找到这条方法。'),
        div('probe-rows',rows.map(probeRow))):warning('还缺另一个主体的独立例证，暂不进入检索试验。'),
      link(href(next),'lesson-next',div('',span('下一条提案','micro'),el('h3',{},next.name)),icon('right',22))));
  }
  async function page(seq,key) {
    if(!shelf)shelf=await api('learning');
    if(seq!==pageID)return;
    if(!shelf?.methods?.length){shelf=null;throw Error('复核材料还没有同步。');}
    const row=key&&shelf.methods.find(m=>m.id===key);
    if(row)entry(row);
    else listing();
  }
  return {page};
})();
