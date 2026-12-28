/* 交稿前的单稿校样。仅在当前标签页保留修改，确认核对时才把本次编辑发给同源工作台。 */
'use strict';
const Revision=(()=>{
  const ratios=['','1:1','2:3','3:4','4:5','9:16','3:2','4:3','5:4','16:9'];
  const storageKey=(ref,i)=>'gallery.proof.v1.'+ref+'.'+i;
  function openData(ref,i){
    try{return JSON.parse(sessionStorage.getItem(storageKey(ref,i)));}catch{return null;}
  }
  function editLink(r,demo,i){
    const ref=r.trial?'six-'+(r.origin||r.session):demo?'demo-'+samples.indexOf(r):r.session;
    if(!ref)return null;
    return link('#edit/'+ref+'/'+i,'outline edit-one',icon('pen',16),openData(ref,i)?'继续修订':'修订这一稿');
  }
  function sourceFields(idea){
    const c=idea['创意'];
    const list=[
      {id:'picture',section:'画面',label:'画面描述',value:c['画面'],help:'先看动作、物件和它们的关系，能否从一张图读懂？'},
      {id:'line',section:'画面',label:'主文案',value:c['主要的一句字'],help:'可以留空。文案、道具或字体设计中另有指定文字时，请一并核对。'},
      {id:'ratio',section:'画面',label:'成图画幅',value:''}
    ];
    for(const section of ['元素','表现']){
      for(const [id,v] of Object.entries(idea[section])){
        list.push({id,section,label:v['岗位'],value:v['决定'],reason:v['为什么']});
      }
    }
    return list;
  }
  function exportSheet(proof,labels){
    const d=proof.checks;
    const changes=proof.changed.map(key=>labels[key]||key);
    const sections=['# 单稿制作校样','',changes.length?'已修订　'+changes.join('、'):'沿用原稿','',
      '## 制作说明','',proof.prompt,'','## 交付前核对',''];
    for(const note of d.notes)sections.push('- **'+note.title+'**　'+notesText(note)+'。'+note.advice);
    if(d.overlaps.length)sections.push('- **相同短句**　'+overlapText(d.overlaps));
    sections.push('','请核实商品资料、作品用字和画面中每项行为。以上提示只按文字比对。','');
    return sections.join('\n');
  }

  async function page(seq,ref,part){
    const demo=/^demo-\d$/.test(ref);
    const six=/^six-(?:breakfast|exchange|[a-f0-9]{32})$/.test(ref);
    if(!/^[0-2]$/.test(part)||(!demo&&!six&&!/^[a-f0-9]{32}$/.test(ref)))throw Error('请选择需要修订的思路。');
    const i=Number(part);
    const source=six?await TrialRoom.source(ref.slice(4)):demo?samples[Number(ref.slice(5))]:await api('result/'+ref);
    if(seq!==pageID)return;
    const proposal=source?.ideas?.[i];
    if(!proposal)throw Error('这份稿件暂时无法打开。');
    const back=(six?'#six/'+ref.slice(4):demo?'#demo/'+ref.slice(5):'#result/'+ref)+'/'+part;
    const base=proposal['制作说明'];
    const saved=openData(ref,i), fields=sourceFields(proposal);
    const labels=Object.fromEntries(fields.map(v=>[v.id,v.label]));
    const input=new Map(), refresh=new Map();
    const fileKey=storageKey(ref,i);
    let undo=null,busy=false,revision=0,stale=saved && saved.base!==base;
    const stamp=el('p',{className:'micro save-proof','aria-live':'polite'});
    const status=div('proof-summary');
    const result=div('proof-body');
    const changeBar=div('proof-change-bar');
    const check=btn('primary',()=>preview(),icon('check',17),'核对并预览');
    const mobile=btn('primary mobile-proof',()=>preview(true),icon('check',17),'核对并预览');
    const returnToEdit=btn('text-link back-to-edit',()=>{
      const node=form.querySelector('.changed')||form;
      node.scrollIntoView({block:'center'});
    },icon('pen',15),'回到编辑');
    const side=el('aside',{className:'proof-panel','aria-label':'校样预览'},
      div('proof-top',status,check,returnToEdit),result);
    const form=div('edit-input');
    const workspace=div('revision',link(back,'back',icon('left',16),'回到原稿'),
      div('edit-intro',div('',span('画面 '+pad(i+1)+'　/　'+proposal['创意']['岗位'],'eyebrow'),
        el('h1',{},'修订这一稿')),
        div('edit-lede',el('p',{},source.topic),el('p','minor',
          six?'校样只做文字比对。原稿的盲读与排名仅适用于当时的文字，改后请另交新读者复核。不会重新扣费或写入试用记录。':
          '只改当前稿的制作说明。点核对时送到知识库服务，不调用模型，不改原稿、同题记忆或评价。'))),
      div('proof-state',stamp,changeBar),div('edit-workspace',form,side),div('proof-dock',mobile));
    const firstState={prompt:base,changed:[],checks:source.preflight?.drafts[i]||{notes:[],overlaps:[]},suggestions:[]};

    function edits(){
      return Object.fromEntries(fields.filter(f=>input.get(f.id).value!==f.value)
        .map(f=>[f.id,input.get(f.id).value]));
    }
    function persist(){
      const values=edits();
      if(stale)return;
      try{
        if(Object.keys(values).length){
          sessionStorage.setItem(fileKey,JSON.stringify({base,values}));
          stamp.textContent='修改已暂存在当前标签页。关页前请下载校样。';
        }else{
          sessionStorage.removeItem(fileKey);
          stamp.textContent='修改只暂存在当前标签页。';
        }
      }catch{stamp.textContent='浏览器无法暂存修改。离开前请先复制或下载。';}
    }
    function load(values){
      fields.forEach(f=>{const value=values?.[f.id];
        input.get(f.id).value=typeof value==='string'&&(f.id!=='ratio'||ratios.includes(value))?value:f.value;
      });
    }
    function restore(){
      const old=edits();
      if(undo){load(undo);undo=null;}
      else{load({});undo=old;}
      update(true);
    }
    function update(allowUndo=false){
      if(allowUndo!==true)undo=null;
      revision++;
      for(const refreshField of refresh.values())refreshField();
      const current=edits();
      const total=Object.keys(current).length;
      changeBar.replaceChildren();
      if(total||undo)changeBar.append(btn('subtle restore-proof',restore,icon('refresh',14),undo?'撤销恢复':'恢复整稿'));
      persist();
      if(!total){render(firstState);return;}
      status.replaceChildren(el('h2',{},'校样待核对'),span('已调整 '+total+' 处','micro'));
      check.hidden=mobile.hidden=false;
      result.replaceChildren(
        div('proof-wait',el('strong',{},'将核对哪些地方'),el('p','minor','标题有没有旧引用，画幅方向是否一致，有没有新增数字、承诺、笼统道具或与其他画面相同的短句。')),
        div('proof-compare',Object.entries(current).map(([key,value])=>div('',el('b',{},labels[key]),
          el('p',{},value||'留空')))),
        toggle('查看原制作说明',el('p','long-copy',base)));
    }
    function buildField(f){
      const id='revision-'+f.id;
      const node=f.id==='ratio'?
        el('select',{id,'data-edit':f.id},ratios.map(r=>el('option',{value:r},r||'沿用原稿，不另指定'))):
        el('textarea',{id,value:f.value,rows:f.id==='picture'?4:f.id==='line'?2:3,'data-edit':f.id,autocomplete:'off',
          placeholder:f.id==='line'?'无主文案，按需填写':'写出具体的决定'});
      input.set(f.id,node);
      const reset=btn('text-link',()=>{node.value=f.value;update();node.focus();},'还原');
      reset.setAttribute('aria-label','还原'+f.label);
      const count=span('','mono');
      const box=div('draft-field edit-field',
        div('row-head',el('label',{htmlFor:id},f.label),div('actions',count,reset)),node,
        f.help&&el('p','micro',f.help),
        f.reason&&toggle('原设计依据',el('p','minor',f.reason)));
      node.oninput=()=>update();
      refresh.set(f.id,()=>{
        const changed=node.value!==f.value;
        reset.hidden=!changed;
        box.classList.toggle('changed',changed);
        count.hidden=!changed||f.id==='ratio';
        const n=Array.from(node.value).length;
        count.textContent=n+' / 1000';
        count.classList.toggle('over',n>1000);
      });
      return box;
    }
    for(const title of ['画面','元素','表现']){
      const list=fields.filter(f=>f.section===title);
      if(!list.length)continue;
      form.append(el('section','proof-section',el('h2',{},title),
        title==='画面'&&proposal['发布前核对']&&div('callout',el('strong',{},'沿用发布前核对'),el('p',{},proposal['发布前核对'])),
        list.map(buildField)));
    }

    function render(view){
      const notes=view.checks.notes;
      const overlaps=view.checks.overlaps;
      const revised=view.changed.length>0;
      check.hidden=mobile.hidden=true;
      const parts=view.changed.map(x=>labels[x]);
      status.replaceChildren(el('h2',{},revised?'修订预览':'原制作说明'),
        el('p','micro',revised?'本次改动　'+parts.join('、'):'可修改稿件中的任意一处，再核对校样。'));
      const warnings=div('proof-warnings',
        notes.map(n=>div('check-note',el('strong',{},n.title),el('p',{},notesText(n)),el('p','minor',n.advice))),
        overlaps.length>0&&div('check-note',el('strong',{},'有相同的短句'),el('p',{},overlapText(overlaps)),
          el('p','minor','请核对动作和画面关系。只有相同短句会被标出。')));
      if(view.suggestions.length){
        const suggestions=view.suggestions;
        const apply=btn('outline sync-title',async()=>{
          for(const change of suggestions)input.get(change.key).value=change.value;
          update();
          await preview(true);
        },icon('refresh',16),'同步 '+suggestions.length+' 处完整引用');
        warnings.append(div('proof-fixes',el('strong',{},'可以同步的引用'),
          suggestions.map(s=>div('',span(s.label,'micro'),el('p',{},s.value))),apply));
      }
      const file='画面-'+pad(i+1)+(revised?'-修订':'-原稿');
      const tools=div('actions proof-download',
        btn('primary',()=>copy(view.prompt),icon('copy',16),'复制制作说明'),
        btn('outline',()=>saveFile(file+'.txt',view.prompt),icon('download',16),'存为文本'),
        btn('text-link',()=>saveFile(file+'-校样.md',exportSheet(view,labels),'text/markdown'),'下载校样单',icon('download',15)));
      result.replaceChildren(warnings,tools,el('p','micro','复制和文本下载只含本稿制作说明。校样单另附检查提示，交付前仍需核实资料。'),
        el('p','proof-copy',view.prompt));
      side.scrollTop=0;
    }
    function invalid(){
      for(const f of fields){
        const node=input.get(f.id);
        if(Array.from(node.value).length>1000)return [node,f.label+'请控制在 1000 字以内。'];
        if(!['ratio','line'].includes(f.id)&&!node.value.trim())return [node,'请补充'+f.label+'，或还原这一格。'];
      }
    }
    async function preview(move=false){
      if(busy)return;
      const bad=invalid();
      if(bad){
        bad[0].focus();
        notice(bad[1]);
        return;
      }
      busy=check.disabled=mobile.disabled=true;
      const at=revision;
      const changes=edits();
      const ratio=changes.ratio||'';
      delete changes.ratio;
      try{
        const view=await api('proof',{ref,index:i,base,edits:changes,ratio});
        if(seq!==pageID||revision!==at)return;
        render(view);
        if(move||matchMedia('(max-width: 860px)').matches)side.scrollIntoView({block:'start'});
      }catch(e){
        if(seq!==pageID||revision!==at)return;
        result.replaceChildren(warning(e.message,()=>preview(true)));
        if(move)side.scrollIntoView({block:'start'});
      }finally{
        busy=check.disabled=mobile.disabled=false;
      }
    }
    if(stale){
      const message=div('message proof-expired',
        span('这个标签页存有旧版本的修改。请先下载旧稿文字，再按新版本修订。'),
        btn('outline',()=>saveFile('旧校样.txt',saved.base+'\n\n'+JSON.stringify(saved.values,null,2)),'下载旧稿'),
        btn('text-link',()=>{stale=false;message.remove();form.inert=false;persist();},'清除旧版并继续'));
      workspace.prepend(message);
      form.inert=true;
    }else if(saved?.values)load(saved.values);
    update();
    main.replaceChildren(workspace);
  }
  return {page,editLink};
})();
