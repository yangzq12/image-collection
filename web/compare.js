/* 旧稿成图对照。只读服务器，选择存在本机。 */
'use strict';
const PictureChoice=(()=>{
  let index;
  const labels={steady:'稳妥',fresh:'出挑',chosen:'会用'};
  const criteria=Object.keys(labels);
  const url=(code,l)=>'/think/compare/'+code+'-'+l+'.jpg';
  const href=code=>'#compare'+(code?'/'+code:'');
  function valid(code,v){
    if(!/^F(?:0[26]|1[048]|2[26]|3[048])$/.test(code)||!v)return false;
    const last=['F14','F18'].includes(code)?'E':'F';
    return criteria.every(k=>typeof v[k]==='string'&&/^[A-F]$/.test(v[k])&&v[k]<=last);
  }
  function saved(){
    try{
      const picks=JSON.parse(setting.get('picture-picks','{}'));
      return Object.fromEntries(Object.entries(picks).filter(([k,v])=>valid(k,v)));
    }catch{return {};}
  }
  function write(picks){
    const body=JSON.stringify(picks);
    setting.set('picture-picks',body);
    if(setting.get('picture-picks')!==body){
      notice('浏览器未保存选择。可以继续查看对照。');return false;
    }
    if(!Object.keys(picks).length)setting.set('use-picture','0');
    return true;
  }
  const lean=v=>v.steady===v.fresh?'':v.chosen===v.steady?'steady':v.chosen===v.fresh?'fresh':'';
  function preference(){
    const n={steady:0,fresh:0};
    for(const v of Object.values(saved())){
      const k=lean(v);
      if(k)n[k]++;
    }
    return n;
  }
  function invite(){
    if(!hasComparison)return link(href('summary'),'pic-invite',icon('layers',26),
      div('',span('成图研究 · 文字记录','eyebrow'),el('h3',{},'换一个标准，答案会变吗？'),
        el('p','minor','查看两组实验的画面描述、原票和读者判断。恢复网页配图后可以选图。')),span(icon('right',20),'pic-go'));
    return link(href(),'pic-invite',
      div('pic-stack',['A','B','C'].map(l=>el('img',{alt:'',loading:'lazy',src:url('F22',l)}))),
      div('',span('旧稿看图 · 98 张','eyebrow'),el('h3',{},'稳妥和出挑，你会选同一张吗？'),
        el('p','minor','换两种标准选图，再看哪些修改让人更容易读懂。')),
      span(icon('right',20),'pic-go'));
  }
  function tabs(active){
    const nav=el('nav',{'aria-label':'两组成图与个人偏好',className:'pic-nav'});
    [['','两种标准'],['p01','修改前后'],['summary','结果与偏好']].forEach(([code,title],i)=>{
      const a=link(href(code),'',title);
      if(i===active)a.setAttribute('aria-current','page');
      nav.append(a);
    });return nav;
  }
  function summary(){
    const picks=saved(),n=preference(),ok=n.steady+n.fresh>0;
    const box=el('input',{type:'checkbox',id:'pic-use',disabled:!ok,checked:ok&&setting.get('use-picture')==='1'});
    box.onchange=()=>{
      setting.set('use-picture',box.checked?'1':'0');
      if((setting.get('use-picture')==='1')!==box.checked){box.checked=!box.checked;notice('偏好未保存，请检查浏览器设置。');}
    };
    const rows=Object.entries(picks).map(([q,v])=>link(href(q),'pic-log',
      el('b','mono',q),span('稳 '+v.steady+' · 奇 '+v.fresh+' · 用 '+v.chosen),
      span(labels[lean(v)]||'不计入',lean(v)?'positive':'tag'),icon('next',15)));
    const clear=btn('subtle pic-clear',()=>{
      const yes=btn('primary',()=>{
        if(write({})){dialog.close();route(false);}
      },'确认清空选图');
      openSheet('清空这台设备的选图？',div('pic-delete',el('p',{},'会一起关闭成图偏好。试用稿的采用记录和六题盲选会保留。'),
        div('actions',btn('outline',()=>dialog.close(),'保留'),yes)));
    },'清空本机选图');
    const a=index.scores.comparison,{o,r}=index.scores.revision;
    return div('pic-summary',
      el('section','pic-personal',span('我的选择 · 仅本机','eyebrow'),el('h1',{},'稳妥 '+n.steady+' 次，出挑 '+n.fresh+' 次'),
        el('p','minor','已选 '+rows.length+' / 10 题。两种标准选出不同图片，并且最终会用其中一张，才计一次偏好。'),
        el('label','pic-opt',box,span('将这些次数用于第六版试用')),
        el('p','micro','启用后，试用出稿时会把两类次数与本机采用次数相加。选图明细留在浏览器里。'),
        rows.length?div('pic-logbook',rows):link(href(),'outline',hasComparison?'开始看图':'阅读逐题记录',icon('right',16)),
        div('actions',link('#six','text-link','去试用一稳两奇',icon('right',15)),rows.length?clear:null)),
      div('pic-research',el('section','',span('研究记录 · 旧版创意','eyebrow'),
        el('h2',{},'换一个标准，答案会变'),
        el('p',{},'从 40 道新题里等距取 10 题，58 张成图打乱来源。三位模型评委每人每题各选两次。按两种标准选中同一张图的情况只有 '+a.same+' / 30 次。'),
        div('pic-facts',metric(a.steady_topics+' / 10','稳妥 · 知识库占多数'),metric(a.fresh_topics+' / 10','出挑 · 知识库占多数')),
        el('p','minor','按票数算，稳妥选中知识库 '+a.steady+' / 30 次，出挑选中 '+a.fresh+' / 30 次。被点名难懂的次数是知识库 '+a.mentions.S+'、通用 '+a.mentions.G+'，分别涉及 '+a.distinct.S+' 和 '+a.distinct.G+' 张不同的图。')),
        el('section','',span('研究记录 · 另一组 20 对','eyebrow'),el('h2',{},'改过之后，读得懂了吗？'),
          el('p',{},'每张图单独给两位没看过题目的模型读者。读出题目要点的次数从 '+o.right+' / 40 增至 '+r.right+' / 40。两位都读对的图从 '+o.both+' 张增至 '+r.both+' 张。'),
          el('p','minor','看着题目成对选，修改后更好懂 '+r.clear+' 票，修改前 '+o.clear+' 票，平 '+(60-r.clear-o.clear)+' 票。比出挑分别是 '+r.fresh+'、'+o.fresh+'、'+(60-r.fresh-o.fresh)+' 票。'),
          el('h4',{},'改后仍然没人读对的 '+r.none+' 题'),div('actions pic-misses',index.misses.map(q=>link(href(q),'outline',q,icon('right',14))))),
        el('p','minor','图片和评价来自另一场研究。小样本、Claude 模型判断，仅供复盘。这里没有收集真人投票，结果与第六版试用和正式考试分开。')));
  }
  function round(seq,topic){
    const id=topic.id, pair=id[0]==='p';
    const group=index.topics.filter(t=>t.id[0]===id[0]),pos=group.indexOf(topic);
    const past=saved(),seen=past[id],state={...seen};
    const rack=div('pic-rack'+(pair?' pic-pair':''));
    const prompt=el('h1','pic-question',pair?'只看这两张图，各自在说什么？':topic.topic);
    const intro=el('p','minor',pair?'先想一句自己的答案。揭晓后看原题、两版画面和两位独立读者的判断。':
      '哪张最稳妥，哪张最出挑，最后你会用哪张？每项各选一次，可以选同一张。');
    const footer=div('pic-bar');
    const steps=div('pic-steps',group.map((t,i)=>{
      const a=link(href(t.id),past[t.id]?'picked':'',pad(i+1));
      if(t===topic)a.setAttribute('aria-current','step');
      a.title=t.id+(past[t.id]?' · 已选':'');
      return a;
    }));
    const scope=el('section','pic-round',div('pic-head',
      span((pair?'修改前后':'两种标准')+'　'+pad(pos+1)+' / '+group.length,'eyebrow'),steps),
      prompt,intro,rack,footer);
    const next=link(href(group[pos+1]?.id||(pair?'summary':'p01')),'primary',pos<group.length-1?'下一题':pair?'结果与偏好':'看修改前后',icon('right',16));
    if(!hasComparison){
      prompt.textContent='正在读取文字记录…';
      intro.textContent='本机没有完整对照图。这里保留原稿和当时的模型评审结果，不记录选图。';
      api('picture-study/'+id).then(data=>{
        if(seq!==pageID)return;
        prompt.textContent=data.topic;
        for(const [letter,t] of Object.entries(data.letters)){
          rack.append(el('article','pic-card',div('pic-answer',
            el('h3',{},letter+' · '+t.label),el('p',{},t.picture),
            t.line&&el('p','minor','图上文字　'+t.line),
            pair&&el('p','minor','读对 '+t.correct+' / 2'),
            el('p','micro',(pair?'好懂 ':'稳妥 ')+t.steady+' / 3　出挑 '+t.fresh+' / 3'))));
        }
      }).catch(e=>{if(seq===pageID)prompt.textContent=e.message;});
      footer.append(link(href('summary'),'text-link','研究结果'),next);
      return scope;
    }
    const commit=btn('primary',()=>reveal(true),'揭晓并记住');
    const line=el('div',{className:'pic-status','aria-live':'polite'});
    function refresh(){
      for(const node of rack.querySelectorAll('[data-pick]')){
        node.setAttribute('aria-pressed',state[node.dataset.pick]===node.dataset.letter);
      }
      commit.disabled=!valid(id,state);
      line.replaceChildren(...criteria.map(k=>span(labels[k]+' '+(state[k]||'—'),state[k]?'filled':'')));
    }
    const boxes=new Map();
    for(const l of topic.letters){
      const alt='匿名图 '+l,src=url(id,l);
      const img=el('img',{src,alt,decoding:'async'});
      const open=btn('pic-img',()=>showPicture(src,img.alt),img,span(l,'pic-code'),span(icon('expand',16),'pic-zoom'));
      open.setAttribute('aria-label','放大图片 '+l);
      const box=div('pic-controls');
      if(!pair){
        box.append(...criteria.map(k=>el('button',{type:'button','data-pick':k,'data-letter':l,
          'aria-label':l+' · '+labels[k],onclick:()=>{state[k]=state[k]===l?'':l;refresh();}},labels[k])));
      }
      boxes.set(l,{box,img});
      rack.append(el('article','pic-card',open,box));
    }
    const skip=btn(pair?'primary':'subtle',()=>reveal(false),pair?'查看题目与修改':'只看结果');
    let waiting=false;
    async function reveal(save){
      if(waiting||(save&&!valid(id,state)))return;
      waiting=true;skip.disabled=commit.disabled=true;
      try{
        const data=await api('picture-study/'+id);
        if(seq!==pageID)return;
        let recorded=seen;
        if(save){
          if(write({...saved(),[id]:state})){
            recorded=state;
            steps.querySelector('[aria-current]').classList.add('picked');
          }
        }
        const fail=pair&&Object.values(data.letters).some(t=>t.label==='修改后'&&!t.correct);
        prompt.textContent=data.topic;
        intro.textContent=pair?(fail?'修改后两人仍未读出要点。这一稿应该换思路。':'读对看独立盲读。好懂与出挑由三位看着题目的模型评委成对比较。'):
          '来源已揭晓。稳妥和出挑各有三票，来自三位模型评委。点开图下的画面说明可以看原稿。';
        if(fail)intro.classList.add('pic-warning');
        for(const [l,t] of Object.entries(data.letters)){
          const {box,img}=boxes.get(l);
          img.alt=t.picture;
          box.className='pic-answer';
          const title=div('row-head',el('b',{},t.label),pair?span('读对 '+t.correct+' / 2',t.correct?'positive':'lesson-flag need'):span(l,'mono'));
          box.replaceChildren(title,
            el('p','minor',(pair?'好懂 ':'稳妥 ')+t.steady+' / 3　出挑 '+t.fresh+' / 3'),
            el('p','micro',(pair?'':'难懂 '+t.unclear+' 票　')+'错字或画坏 '+t.errors+' 票'),
            toggle('画面说明',el('p',{},t.picture),el('p','minor','图上文字　'+(t.line||'无'))));
          if(recorded){
            const chosen=criteria.filter(k=>recorded[k]===l);
            if(chosen.length)box.prepend(div('actions',chosen.map(k=>span('我选 · '+labels[k],'tag total'))));
          }
        }
        const undo=btn('subtle pic-undo',()=>{
          const picks=saved();delete picks[id];if(write(picks))route(false);
        },'撤销本题选择');
        footer.replaceChildren(div('actions',recorded?undo:btn('subtle',()=>route(),'重新看图'),
          link(href('summary'),'text-link','结果与偏好')),next);
        window.scrollTo(0,0);prompt.tabIndex=-1;prompt.focus({preventScroll:true});
      }catch(e){notice(e.message);}
      finally{waiting=false;skip.disabled=false;commit.disabled=!valid(id,state);}
    }
    if(pair)footer.append(span('原题和顺序已隐藏','minor'),skip);
    else{refresh();footer.append(line,div('actions',skip,commit));}
    scope.append(div('pic-fine',span(pair?'20 组成对样本，左右顺序已打乱。':'选择只存在本机。应用到第六版试用需另行开启。','micro'),
      link(href(group[(pos+1)%group.length].id),'subtle','跳过本题',icon('next',15))));
    return scope;
  }
  async function page(seq,key){
    if(!index)index=await api('picture-study');
    if(seq!==pageID)return;
    if(!index.topics.length)throw Error('此实例尚未同步成图资料。');
    const row=key?index.topics.find(v=>v.id===key):index.topics[0];
    if(!row&&key!=='summary')throw Error('未找到这组图片。');
    main.replaceChildren(div('pic-page',div('pic-top',link('#study','back',icon('left',16),'盲选实验'),
      tabs(row?Number(row.id.startsWith('p')):2),link('#six','text-link','第六版试用',icon('right',16))),
      row?round(seq,row):summary()));
  }
  return {invite,preference,page};
})();
