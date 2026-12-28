/* 第六版试用。任务、历史、评价和采用次数各自有明确来源。 */
'use strict';

const TrialRoom=(()=>{
  let kit, text='', last=null, amount=3;
  const name=['breakfast','exchange'];
  const sampleNames=['早餐店接力取餐','换书日现场说明'];
  const origins=['8.6 版接口实测 · 3 条创意','手写流程示范 · 2 种说明'];
  const newItems=()=>new Map((kit?.extra||[]).map(v=>[v.id,v]));
  const find=k=>newItems().get(k);
  function local(){
    try{
      const raw=JSON.parse(setting.get('six-picks','{}'));
      return Object.fromEntries(Object.entries(raw||{}).filter(([k,v])=>/^[a-f0-9]{32}$/.test(k)&&['稳','奇'].includes(v)));
    }catch{return {};}
  }
  function profile(){
    const values=Object.values(local());
    const counts={steady:values.filter(v=>v==='稳').length,fresh:values.filter(v=>v==='奇').length};
    if(typeof PictureChoice!=='undefined'&&setting.get('use-picture')==='1'){
      const extra=PictureChoice.preference();
      counts.steady+=extra.steady;counts.fresh+=extra.fresh;
    }
    return counts;
  }
  const profileLine=v=>'稳 '+v.steady+' 次 · 奇 '+v.fresh+' 次';
  function flag(post){
    return ['D1','D2'].includes(post)?'稳':post==='X'?'说明':'奇';
  }
  const back=()=>link('#six','back',icon('left',16),'第六版试用');
  function again(topic){text=topic;goto('six');}
  function adapt(r){
    const a=r.trial.assignment;
    const content=div('six-explanation');
    if(r.origin==='exchange'){
      content.append(el('p','minor','这是手写的流程演示。读者回答、核对和优选也为手写，仅用于解释各步输入。'));
    }else if(r.origin==='breakfast'){
      content.append(el('p','minor','这是早期试用版的文字接入样例，尚未切换到只给道理的写法。每次盲读只收到一条画面和图上文字。未经过真人看图核对。'));
    }
    if(r.sequence)content.append(div('six-stage-list',r.sequence.map(v=>span(v))));
    if(a.length){
      content.append(el('p','minor','审题只淘汰零分。先保留两类来路，再优先同题未走过的岗位。'+(r.trial.edition?'稳妥稿优先用未上场的产品岗。':'')+'合计相同就比较知识与需求的相关度。'),
        el('div','six-score',a.map(v=>div(v.chosen?'selected':'',
          el('b',{},posts.get(v.post)?.name||v.post),span(v.family,'tag'),span(v.fresh?'同题首次':'同题用过'),
          span('得分 '+v.score+' · 相关 '+v.tiebreak,'micro'),span(v.chosen?'已派':'候补')))));
    }else if(r.trial.direct)content.append(el('p','minor','这道题只要找准信息。跳过创意写作，由图形标注定内容，构图版式定阅读顺序。'));
    const dropped=r.trial.readings.filter(v=>!r.trail.some(p=>p.no===v.no));
    if(dropped.length)content.append(el('p','micro','未交稿的盲读记录'),dropped.map(v=>reading(v)));
    return toggle('分配依据与处理顺序',content);
  }
  function reading(v){
    return el('article','six-reading',div('row-head',el('strong',{},v.revision?'修改后':'初稿'),
      span(v.pass?'通过':v.revision?'不交付':'退回修改',v.pass?'positive':'lesson-flag need')),
      !v.pass&&el('p','minor',v['画面']+' '+v['图上文字']),
      el('p',{},'“'+v.reader.message+'”'),
      el('p','minor',v.check.why),
      toggle('读者依据和逐项判断',div('six-checks',el('p','minor',v.reader.evidence),
        v.check.core&&el('p','minor','不可更换的核心　'+v.check.core),
        v.check.principle_why&&el('p','minor','知识核对　'+v.check.principle_why),
        [['切题',v.check.on_topic],['事实有据',v.check.factual],['读出要点',v.check.readable&&v.reader.clear]]
          .map(([k,yes])=>span(k+(yes?' ✓':' ×'),yes?'tag':'lesson-flag need')))));
  }
  function illustrate(body,art){
    if(art.length===1)return div('six-horizontal',body,finishedPoster(art[0]));
    const pair=div('six-versions',art.map(v=>div('six-version',el('h4',{},v.revision?'补上通勤场景':'初稿 · 只看得到手'),finishedPoster(v))));
    return div('six-poster',body,pair,
      el('p','minor','两次盲读只看了文字。两幅示意图分别按初稿和修改稿制作，没有拿成图重新给读者打分。'));
  }
  function review(r,i){
    const no=r.trail[i].no;
    const attempts=r.trial.readings.filter(v=>v.no===no);
    const rank=r.trial.order.findIndex(v=>v.no===no), opinion=r.trial.order[rank];
    const clean=value=>value.replace(/^[A-C][：:]\s*/,'');
    const answer=opinion?el('dl','notes',...['craft','interest','difference'].map((k,j)=>
      labelPair(['专业处理','停留理由','与常见做法的差异'][j],clean(opinion[k])))):null;
    return div('six-reason',div('row-head',el('h3',{},r.origin==='exchange'?'如何核对说明图':'没看题目的读者怎么理解'),
      span(attempts.length>1?'修改后通过':'首轮通过','tag')),
      attempts.map(reading),r.trial.edits?.[no]&&el('p','minor','编辑改动　'+r.trial.edits[no]),
      answer&&toggle((r.origin==='exchange'?'示范顺序':'匿名优选')+' · 第 '+(rank+1)+' 位',answer));
  }
  function order(r,choose){
    const note=r.origin==='exchange'?'手写示范顺序':'查看匿名优选顺序';
    return toggle(note,div('six-order',
      el('p','micro','选稿时按自己的用途判断。排名只在通过核对的稿件之间比较。'),
      r.trial.order.map((row,k)=>{
        const i=r.trail.findIndex(t=>t.no===row.no);
        return btn('six-ranked',()=>{
          choose(i);main.querySelector('.result-tabs').scrollIntoView({block:'start'});
        },span(pad(k+1),'mono'),div('',el('strong',{},'画面 '+pad(i+1)+' · '+r.ideas[i]['创意']['岗位']),
          el('p','minor',row.craft.replace(/^[A-C][：:]\s*/,''))),icon('right',16));
      })));
  }
  function adopt(r,i,redraw){
    const idea=r.ideas[i], selected=!!r.ratings?.[idea['编号']];
    const b=btn('outline six-pick',async()=>{
      b.disabled=true;
      try{
        const v=await api('trial-select',{session:r.session,number:selected?0:r.trail[i].no});
        const history=local();
        if(v.preference) history[r.session]=v.preference;else delete history[r.session];
        setting.set('six-picks',JSON.stringify(history));
        r.ratings=v.ratings;
        if(b.isConnected)redraw();
        notice(selected?'已撤销采用':'本次已采用这一稿。其余稿不计为反对。');
      }catch(e){notice(e.message);}
      finally{b.disabled=false;}
    },icon(selected?'check':'bookmark',16),selected?'已采用 · 撤销':'采用这一稿');
    b.setAttribute('aria-pressed',selected);
    return b;
  }
  function top(r){
    const title=r.origin?origins[name.indexOf(r.origin)]+' · 免费查看':'第六版试用';
    return div('row-head',back(),span(title,'eyebrow'));
  }
  function goFromHome(){text=draft;amount=count;goto('six');}
  function classic(){
    draft=text;
    count=amount;
    goto('create');
  }
  function prefs(){
    const p=profile();
    const selected=p.steady-p.fresh>=3?'两稳一奇':'一稳两奇';
    const on=el('input',{type:'checkbox',checked:setting.get('six-use','1')==='1'});
    on.onchange=()=>{setting.set('six-use',on.checked?'1':'0');desc.textContent=on.checked?'本次三稿偏好 · '+selected:'不应用偏好 · 一稳两奇';};
    const desc=el('b',{},on.checked?'本次三稿偏好 · '+selected:'不应用偏好 · 一稳两奇');
    return toggle('本机偏好 · '+profileLine(p),div('six-prefs',el('label',{},on,desc),
      el('p','minor','两类都交稿时，才把采用结果计入本浏览器。稳妥路线多选至少三次，下一次的第三个名额会给稳妥路线。你可以在原记录里撤销。'),
      setting.get('use-picture')==='1'&&el('p','minor','次数已包括你选择用于试用的成图判断。'),
      el('p','micro','试用记录与每次交付的采用状态由同一服务上的使用者共享。个人偏好存在本浏览器，仅发送两类次数。')));
  }
  function composer(){
    const area=el('textarea',{value:text,maxLength:800,rows:4,'aria-label':'试用版图片需求',placeholder:'主角是谁，给谁看，希望看完后怎么做？'});
    area.oninput=()=>{text=area.value;err.textContent='';};
    const err=div('form-error');err.setAttribute('role','alert');
    const n=div('segments');
    function adjust(v){
      amount=v;
      [...n.children].forEach((button,i)=>button.setAttribute('aria-pressed',i+1===amount));
    }
    for(let i=1;i<=3;i++)n.append(btn('',()=>adjust(i),String(i)));
    adjust(amount);
    const paid=btn('primary',()=>launch(true),'付费生成',icon('right',16));
    const manual=btn(health?.ready?'outline':'primary',()=>launch(false),'免费分步');
    let sending=false;
    const launch=async automatic=>{
      const topic=area.value.trim();
      if(!topic){err.textContent='请先写一句图片需求。';area.focus();return;}
      if(sending)return;
      if(automatic&&!health?.ready){showInfo();return;}
      const profileValues=setting.get('six-use','1')==='1'?profile():{steady:0,fresh:0};
      const signature=JSON.stringify([topic,amount,automatic,profileValues]);
      if(last?.signature!==signature)last={signature,token:id()};
      paid.disabled=manual.disabled=sending=true;
      try{
        const data=await api(automatic?'trial-create':'trial-guide',{topic,n:amount,token:last.token,paid:automatic,profile:profileValues});
        last=null;
        if(area.isConnected){text='';goto('six/'+(automatic?'job-'+data.token:'step-'+data.session));}
      }catch(e){err.replaceChildren(e.message,' ',link('#six/recent','text-link','核对已保存任务'));}
      finally{paid.disabled=manual.disabled=sending=false;}
    };
    return div('six-compose',div('composer',area,div('controls',
      div('choose-count',span('写'),n,span('条')),div('actions',manual,health?.ready?paid:null))),
      err,div('hint-line',btn('cost',showInfo,icon('info',14),
        health?.ready?'自动写作通过 97API 按量计费，含逐稿盲读':'自动写作暂不可用。可免费分步或查看样例。'),
        btn('text-link find-from-topic',()=>MethodFinder.open(area.value,true,'six'),icon('search',15),'免费找方法')),
      health?.ready&&health?.budget&&el('p','micro',remainingBudget()+'，额度不足可转免费分步。'),
      el('p','micro','免费分步提供任务和答案格式，可交给自己的智能体。知识库不请求模型。'),prefs());
  }
  function examples(){
    return div('six-examples',kit.examples.map((r,i)=>link('#six/'+name[i]+(i===0?'/2':'/1'),'six-example',
      div('row-head',span(origins[i],'micro'),icon('right',18)),el('h3',{},sampleNames[i]),
      hasArt&&div('six-preview',Object.values(r.art||{}).flat().map(v=>el('img',{src:v.path,alt:v.alt,loading:'lazy'}))),
      el('p','minor',i?'跳过创意层，看看清单和路线图怎么各自指路。':'为什么一只手说不清“上班路上”？对照两次盲读和两版制作指令。'))));
  }
  function methods(){
    return div('six-kit',div('row-head',el('h2',{},'从说明图里多学了什么'),span('36 张观察 · 6 条试用','micro')),
      div('six-methods',kit.extra.map(m=>btn('six-method',()=>methodSheet(m),
        thumb(m.examples[0].pic,m.examples[0].subject),div('',span(posts.get(m.post)?.name,'micro'),el('h4',{},m.name))))),
      el('p','micro','按主题复核了 36 张新图，保留 28 个要点。每条方法都有两个不同主体的例子，仅供试用版调用。'));
  }
  function landing(){
    return div('six',div('row-head',btn('subtle switch-classic',classic,icon('left',16),'切换到原版写作'),
      link('#six/recent','text-link',icon('clock',16),'第六版记录')),
      div('six-intro',div('',span('第六版 · 图片思路','eyebrow'),el('h1',{},'一稳',el('em',{},'两奇')),
        el('p','intro','留一稿说得直白，优先找产品本身的证据。另两稿从语言、形象和情境中找新意。'),
        el('p','minor','产品稿可看做法，出挑稿先看道理。逐稿盲读后只改误读处。说明图直接安排标注和版式。'),
        div('actions',link('#repeat','text-link','同题复问',icon('right',15)),
          link('#demo/1','text-link','分步写作实例',icon('right',15)))),
        composer()),
      div('row-head',el('h2',{},'先看一遍完整过程'),span('免费查看','micro')),examples(),
      typeof PictureChoice!=='undefined'&&PictureChoice.invite(),methods());
  }
  async function recent(seq,offset){
    const log=await api('trial-recent?offset='+offset);
    if(seq!==pageID)return;
    const body=div('six',div('row-head',back(),link('#history','text-link','原版记录',icon('right',15))),el('h1',{},'第六版记录'));
    if(!log.rows.length)body.append(el('p','minor','还没有试用稿。示例和正式版有单独的记录。'));
    const states={failed:'可恢复',queued:'排队中',running:'写作中',stopping:'正在停止',stopped:'已停止',manual:'分步中',done:'已交稿'};
    for(const row of log.rows){
      const target=row.state==='done'?row.sid:row.state==='manual'?'step-'+row.sid:'job-'+row.token;
      body.append(link('#six/'+target,'six-log',div('',span(fmt.format(new Date(row.updated*1000))+'　'+(states[row.state]||row.phase),'micro'),
        el('h3',{},row.topic),
        row.state==='done'&&el('p','micro',row.count+' 条思路'+(row.rounds>1?' · 同题 '+row.rounds+' 轮':'')+(row.liked?' · 已采用':''))),icon('right',18)));
    }
    body.append(div('paging',offset>0&&link('#six/recent/'+Math.max(0,offset-24),'outline','上一页'),
      log.more&&link('#six/recent/'+(offset+24),'outline','下一页')));
    main.replaceChildren(body);
  }
  async function job(seq,token){
    const data=await api('trial-job/'+token);
    if(seq!==pageID)return;
    if(data.state==='done'){location.replace('#six/'+data.session);return;}
    const active=['queued','running','stopping'].includes(data.state);
    async function change(act,b){
      b.disabled=true;
      try{await api('trial-'+act,{token,paid:act==='retry'});if(pageID===seq)route(false);}
      catch(e){notice(e.message);b.disabled=false;}
    }
    main.replaceChildren(div('six',back(),el('h1',{},data.topic),el('h2',{},data.stage+' · '+
      ({stopping:'正在停止',stopped:'已停止',failed:'已保留进度',queued:'等待中',running:'写作中'})[data.state]),
      el('p','minor',data.error||'可以从试用记录中再打开本次任务。'),
      div('actions',active?(data.state!=='stopping'&&btn('outline',e=>change('stop',e.currentTarget),'停止后续调用')):
        [btn('primary',e=>change('retry',e.currentTarget),'继续付费写作'),link('#six/step-'+data.session,'outline','免费接手')],
        link('#six/recent','text-link','试用记录'))));
    if(active)ticker=setTimeout(()=>{if(seq===pageID)route(false);},2500);
  }
  function tempAnswer(key, value){
    try{
      if(value===undefined)return sessionStorage.getItem(key)||'';
      if(value==='')sessionStorage.removeItem(key);
      else sessionStorage.setItem(key,value);
      return true;
    }catch{return value===undefined?'':false;}
  }
  async function step(seq,sid){
    const data=await api('trial-guide/'+sid);
    if(seq!==pageID)return;
    if(data.done){location.replace('#six/'+sid);return;}
    const blind=data.stage==='盲读', tasks=data.tasks;
    const body=div('six six-step',div('row-head',back(),link('#six/recent','text-link','试用记录')),
      el('h1',{},'分步写作 · '+data.stage),
      el('p','intro',blind?'每稿单独发给没看过题目的读者。不要带入上一轮对话或其他稿件。':data.topic),
      el('p','minor',data.stage==='创意'?'产品稿与其他路线请交给不同上下文。各自只看自己的材料。':'逐份复制任务，粘贴对应的 JSON 答案。提交后才保存本步。'));
    const status=el('p',{className:'micro',role:'status'},'未提交的内容暂存在当前标签页。填入结构后请补齐空白和 null，逐项作出判断。');
    body.append(status);
    const areas=[];
    const rootKey='gallery.v2.six-answer.'+sid+'.'+data.revision+'.';
    for(const t of tasks){
      const instructions=t.rules+'\n\n'+t.input+'\n\n只返回符合下列结构的 JSON 对象，不用外层任务编号。\n'+JSON.stringify(t.schema);
      const key=rootKey+t.id;
      const field=el('textarea',{rows:6,'aria-label':t.id+' 的回答',value:tempAnswer(key),spellcheck:false,placeholder:'粘贴对应的 JSON 对象'});
      field.oninput=()=>{
        status.textContent=tempAnswer(key,field.value)?'本步内容已暂存于当前标签页。提交成功后会清除草稿。':'浏览器无法暂存，请在刷新前另存回答。';
      };
      if(field.value)status.textContent='已恢复本轮未提交的草稿，请核对后提交。';
      const card=div('six-answer',div('row-head',el('strong',{},t.id),div('actions',
        btn('outline',()=>copy(instructions),icon('copy',16),blind?'复制这稿给新读者':'复制任务'),
        btn('text-link',()=>{
          if(field.value.trim()){notice('已有内容。请先清空该输入框，再填入结构。');field.focus();return;}
          const entry=data.templates?.[t.id];
          if(!entry){notice('未取到本轮结构，请重新打开这一步。');return;}
          field.value=JSON.stringify(entry,null,2);field.oninput();field.focus();
        },'填入结构'),
        btn('text-link',()=>saveFile('第六版-'+data.revision+'-'+t.id+'.txt',instructions),'下载任务'))),
        toggle('查看指令与输入',el('p','long-copy',t.rules+'\n\n'+t.input)),field);
      if(blind)card.append(el('p','micro','本稿只包含画面和图上文字。读者不应该知道你的原始委托。'));
      areas.push([t,field]);body.append(card);
    }
    const err=div('form-error');err.setAttribute('role','alert');
    const submit=btn('primary',async()=>{
      const answers={};err.textContent='';
      for(const [t,field] of areas){
        try{
          let row=JSON.parse(field.value.trim().replace(/^```(?:json)?\s*|\s*```$/gi,''));
          if(row&&Object.hasOwn(row,t.id))row=row[t.id];
          if(!row||Array.isArray(row)||typeof row!=='object')throw Error();
          answers[t.id]=row;
        }catch{err.textContent=t.id+' 的回答需要是一个 JSON 对象。';field.focus();return;}
      }
      if(submit.disabled)return;
      submit.disabled=true;
      for(const [,field] of areas)field.readOnly=true;
      try{
        const r=await api('trial-submit',{session:sid,revision:data.revision,answers});
        if(!r.errors?.length)for(const [t] of areas)tempAnswer(rootKey+t.id,'');
        if(seq!==pageID)return;
        if(r.errors?.length){err.textContent=r.errors.join('　');return;}
        if(r.done)goto('six/'+sid);else route();
      }catch(e){err.textContent=e.message;}
      finally{submit.disabled=false;for(const [,field] of areas)field.readOnly=false;}
    },'提交本步',icon('right',16));
    main.replaceChildren(body);body.append(err,div('actions',submit,span('不调用模型','minor')));
  }
  async function getKit(){
    if(!kit)kit=await api('trial-kit');
    return kit;
  }
  async function source(key){
    await getKit();
    const idx=name.indexOf(key);
    if(idx===-1&&!/^[0-9a-f]{32}$/.test(key))throw Error('找不到这份试用稿。');
    return idx>=0?{...kit.examples[idx],origin:key}:api('trial-result/'+key);
  }
  async function page(seq,key,part){
    await getKit();
    if(seq!==pageID)return;
    if(!key){main.replaceChildren(landing());return;}
    if(key==='recent')return recent(seq,/^\d{1,5}$/.test(part)?Number(part):0);
    if(/^job-[\w-]{16,64}$/.test(key))return job(seq,key.slice(4));
    if(/^step-[0-9a-f]{32}$/.test(key))return step(seq,key.slice(5));
    const idx=name.indexOf(key),r=await source(key);
    if(seq!==pageID)return;
    resultPage(r,idx>=0,/^[012]$/.test(part)&&Number(part)<r.ideas.length?Number(part):0);
  }
  return {page,top,adapt,review,again,adopt,flag,find,goFromHome,illustrate,source,getKit,order,
          extra:()=>kit?.extra||[]};
})();
