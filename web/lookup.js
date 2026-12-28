/* 按原题查方法。查询和临时清单只留在本次打开的页面内。 */
'use strict';
const MethodFinder=(()=>{
  let topic='',answer=null,preferred=false,section='',submitOnOpen=false,writer='six';
  const writeTopic=()=>writer==='six'?TrialRoom.again(answer.query):revise(answer.query);
  const shortlist=new Map();
  const welcome=[
    ['C13',0,'安静的早餐','静音破壁机。想让刚有宝宝的家庭知道，早起打豆浆也不用担心吵醒孩子。'],
    ['E1-pair',0,'弯得动的鞋','一张平底鞋主图。要一眼看清鞋底多柔软，演示弯折时也能认出鞋子的样子。'],
    ['P1-read',0,'清楚的说明图','一张说明图要让人先看标题，接着找到关键部位，再按顺序照着操作。']
  ];
  function open(text='',run=true,from='six'){
    writer=from;
    if(text.trim()){
      topic=text.trim().slice(0,800);
      submitOnOpen=run;
    }
    goto('lookup');
  }
  function exportText(){
    const parts=['# 图片方法参考','',answer.query,'',
      '每一条都先核对适用性。按题目给出的事实另想画面，避免把几个案例拼在一起。',''];
    for(const it of shortlist.values()){
      parts.push('## '+it.layer+' · '+it.post_name+'　'+it.name,'',
        '- 先问　'+it.check,'- 依据　'+it.why,'- 做法　'+it.how,
        '- 适合　'+it.when,'- 慎用　'+it.not_when,'- 知识编号　'+it.id,'');
    }
    return parts.join('\n');
  }
  function showList(refresh){
    const wrap=div('inside shortlist',el('p','minor',answer.query));
    for(const v of shortlist.values()){
      const remove=btn('subtle',()=>{
        shortlist.delete(v.id);
        refresh();
        if(shortlist.size)showList(refresh);
        else dialog.close();
      },icon('close',15),'移除');
      wrap.append(el('section','short-item',div('row-head',span(v.layer+' · '+v.post_name,'eyebrow'),remove),
        el('h3',{},v.name),el('p','check-question',v.check),el('p',{},v.how),
        v.not_when&&el('p','minor','慎用　'+v.not_when)));
    }
    const toDraft=()=>{dialog.close();writeTopic();};
    wrap.append(el('p','minor','清单供判断方法是否适用。带回写作页时只填入原题，写作时会按实际审题结果和历史选岗。'),
      div('actions',btn('primary',()=>saveFile('图片方法参考.md',exportText(),'text/markdown'),icon('download',16),'下载参考清单'),
        btn('outline',()=>copy(exportText()),icon('copy',16),'复制清单'),btn('outline',toDraft,'带原题去写作',icon('right',16))));
    openSheet('参考清单 · '+shortlist.size+' 条',wrap);
  }

  async function showOld(method){
    const old=method.related;
    if(!old)return;
    const pic=old.pic;
    const host=div('inside','正在读取旧例…');
    openSheet('同一张旧卡里的需求',host,'wide');
    try{
      const resp=await fetch('/api/record/'+pic,{cache:'no-store',signal:AbortSignal.timeout(10000)});
      if(!resp.ok)throw Error('unavailable');
      const doc=await resp.json();
      if(!host.isConnected||!dialog.open)return;
      const figure=btn('lookup-old-photo',()=>showPicture(src(pic,true),old.core),thumb(pic,old.core,false),
        !textOnly&&span(icon('expand',16),'corner'));
      figure.disabled=textOnly;
      host.replaceChildren(div('lookup-old',figure,div('lookup-old-copy',
        span(origin(pic)+'　/　旧卡关联','eyebrow'),el('h3',{},old.core),
        el('p','minor',old.purpose),el('p',{},doc.idea),
        div('callout',el('strong',{},'与这次需求共同出现的词'),el('p',{},old.words.join('、'))),
        el('p','minor','这张图在第一代记录中与「'+method.name+'」有关。这里只比较用途和核心意思。它不增加当前方法的证据数。'),
        btn('text-link',()=>methodSheet(items.get(method.id),method.example),'看现用方法和核对依据',icon('right',15)))));
    }catch{
      if(host.isConnected)host.replaceChildren(warning('暂时读不到旧例。',()=>showOld(method)));
    }
  }
  function card(v,layer,refresh){
    const item=items.get(v.id);
    if(!item)return null;
    const ex=item.examples[v.example]||item.examples[0];
    const open=()=>methodSheet(item,v.example);
    const image=btn('lookup-photo',open,thumb(ex.pic,ex.say),span(icon('external',17),'corner'));
    image.setAttribute('aria-label','查看'+v.name+'的案例');
    const add=btn('outline lookup-add',()=>{
      if(shortlist.has(v.id))shortlist.delete(v.id);
      else shortlist.set(v.id,{...v,layer});
      refresh();
    });
    add.dataset.key=v.id;
    const related=v.related;
    const clue=v.direct?'名称或编号精确命中':v.rule.length?'适用词　'+v.rule.join('、'):
      v.matched.length?'方法原文　'+v.matched.join('、'):'仅旧例有共同用词';
    return el('article',{className:'lookup-card','data-method':v.id},image,
      div('lookup-description',
        div('row-head',span(layer+' · '+v.post_name,'micro'),span(v.id,'mono')),
        el('h3',{},btn('',open,v.name)),el('p','lookup-clue'+(v.rule.length?' direct':''),clue),
        el('p','lookup-check',v.check),
        related&&btn('archive-link',()=>showOld(v),icon('layers',14),span('旧例也提到「'+related.words.join('、')+'」'),icon('external',14)),
        div('row-head lookup-end',btn('text-link',open,'看做法',icon('right',15)),add)));
  }

  async function page(seq){
    const input=el('textarea',{value:topic,rows:2,maxLength:800,'aria-label':'按整段需求找方法',
      placeholder:'写下是什么、给谁看、想突出的差别或具体的制作困难。'});
    const error=div('form-error');
    error.setAttribute('role','alert');
    const oldBadge=el('p','micro query-context');
    const run=el('button',{type:'submit',className:'primary find-run'},icon('search',17),'查找方法');
    const mode=el('input',{type:'checkbox',checked:preferred,id:'prefer-terms'});
    const form=el('form','finder-query',input,div('query-end',
      el('label',{htmlFor:mode.id,title:'最多将两条命中适用表达的方法放在前面。'},mode,'适用词优先'),
      run));
    const result=div('finder-result');
    const title=div('finder-heading',link('#methods','back',icon('left',16),'方法库'),
      el('h1',{},'按需求找方法'),el('p','intro','按需求查找 90 条已有方法。第六版新增的 6 条可到方法库按关键词筛选。查询不调用模型。'));
    const exampleBar=div('finder-examples',span('试查','minor'),welcome.map(([, ,label,text])=>
      btn('suggest',()=>{input.value=text;start();},label)));
    const box=div('finder',title,form,error,exampleBar,oldBadge,result);
    main.replaceChildren(box);
    let busy=false;
    function previous(){
      const different=answer&&(input.value.trim().replace(/\s+/g,' ')!==answer.query||mode.checked!==answer.prioritize);
      oldBadge.textContent=different?'下方仍为上次查询的结果　'+answer.query:'';
    }
    function empty(){
      result.replaceChildren(el('h2',{},'从一个具体的问题开始'),
        div('finder-grid lookup-start',welcome.map(([k,i,name,text])=>{
          const ex=items.get(k)?.examples[i];
          return btn('query-sample',()=>{input.value=text;start();},
            ex&&div('lookup-photo',thumb(ex.pic,ex.say)),
            div('row-head',el('h3',{},name),icon('right',18)),el('p','minor',text));
        })),el('p','minor','上图来自现用方法的案例。点任意一题试查，或直接输入你手上的需求。'));
    }
    function draw(){
      if(!answer){empty();return;}
      const list=div('finder-grid');
      const tabs=div('finder-tabs');
      const summary=div('finder-measure');
      const collected=btn('outline lookup-list',()=>showList(refresh));
      function refresh(){
        collected.replaceChildren(icon('bookmark',15),'参考清单 '+shortlist.size);
        collected.disabled=!shortlist.size;
        for(const button of list.querySelectorAll('.lookup-add')){
          const picked=shortlist.has(button.dataset.key);
          button.replaceChildren(icon(picked?'check':'bookmark',15),picked?'已加入':'加到清单');
          button.setAttribute('aria-pressed',picked);
        }
      }
      function pick(key){
        section=key;
        const group=answer.groups.find(g=>g.name===section)||answer.groups[0];
        [...tabs.children].forEach((b,i)=>b.setAttribute('aria-pressed',answer.groups[i]===group));
        list.replaceChildren(...group.methods.flatMap(v=>card(v,group.name,refresh)||[]));
        if(!group.methods.length){
          list.append(div('finder-none',el('h3',{},'这层没有找到明确线索'),
            el('p','minor','试着补充动作、性质或制作难点，例如「安静」「一只手」「用箭头标出关键部位」。也可以逐条看现有方法。'),
            link('#methods','text-link','去方法库',icon('right',16))));
        }
        summary.replaceChildren(span((answer.prioritize?'适用词优先':'综合排序')+' · 每层最多 5 条','micro'),
          btn('text-link',writeTopic,'带原题去写作',icon('right',15)));
        refresh();
      }
      for(const g of answer.groups){
        tabs.append(btn('tab',()=>pick(g.name),g.name,span(g.methods.length,'mono')));
      }
      const explain=toggle('这些方法是怎样找到的',div('trail',
        el('p',{},'创意层既查适用词和方法原文，也在 '+answer.evidence+' 张已归卡图的需求里找相近用词。元素和表现按当前岗位的方法检索。只出现通用字词时可能没有结果。'),
        el('p',{},'勾选「适用词优先」会把最多两条明确命中的方法提到前面。词相同，含义也可能不同。请先问每张卡上的问题，再看使用条件。'),
        el('p',{},'清单只在当前打开的页面中保留。换题查询时会清空，请先下载需要带走的内容。')));
      result.replaceChildren(div('finder-control',tabs,collected),summary,list,explain);
      pick(answer.groups.find(g=>g.name===section&&g.methods.length)?.name||
        answer.groups.find(g=>g.methods.length)?.name||'创意');
    }
    async function start(){
      if(busy)return;
      const query=input.value.trim();
      if(!query){error.textContent='先写下一个图像需求或点下面的例题。';input.focus();return;}
      const current=mode.checked;
      error.replaceChildren();
      busy=run.disabled=mode.disabled=true;
      topic=input.value;
      run.lastChild.textContent='查找中…';
      try{
        const reply=await api('find-methods',{topic:query,n:5,prioritize:current});
        if(seq!==pageID)return;
        if(!answer||answer.query!==reply.query){shortlist.clear();section='';}
        answer=reply;
        preferred=current;
        draw();
        previous();
      }catch(e){
        if(seq===pageID)error.textContent=e.message;
      }finally{
        busy=run.disabled=mode.disabled=false;
        run.lastChild.textContent='查找方法';
      }
    }
    input.oninput=()=>{topic=input.value;error.replaceChildren();previous();};
    input.onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing&&!e.shiftKey){e.preventDefault();start();}
    };
    mode.onchange=()=>{preferred=mode.checked;previous();if(input.value.trim())start();};
    form.onsubmit=e=>{e.preventDefault();start();};
    if(submitOnOpen){
      submitOnOpen=false;
      await start();
      if(!result.children.length){draw();previous();}
    }else{
      draw();
      previous();
    }
  }
  return {open,page};
})();
