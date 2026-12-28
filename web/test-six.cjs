/* 复用原始早餐店与说明题文字作为表单数据。只测程序行为，不统计成效。 */
'use strict';
const {chromium}=require('playwright');
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const port=Number(process.argv[2]);
assert(port>20000&&port<65536&&!process.env.API97_EXPERT_KEY);
const base='http://127.0.0.1:'+port, root=base+'/api/think/';
const password=fs.readFileSync(path.join(__dirname,'../data/password.txt'),'utf8').trim();
const errors=[];
const allowed=['trial-guide','trial-submit','trial-select','proof'];
const click=(p,name)=>p.getByRole('button',{name,exact:true}).click();

async function check(p,data,n){
  await p.goto(base+'/think#six');
  await p.locator('.six-compose textarea').fill(data.topic);
  await p.locator('.six-compose .segments button').nth(n-1).click();
  const [open]=await Promise.all([p.waitForResponse(r=>r.url()===root+'trial-guide'),click(p,'免费分步')]);
  let current=await open.json();
  const sid=current.session;
  for(const step of data.steps){
    assert.equal(step.stage,current.stage);
    await p.locator('.six-step h1',{hasText:current.stage}).waitFor();
    let rows=structuredClone(step.answers);
    if(current.stage==='核对'&&n===3){
      for(const row of rows.gate.rows)Object.assign(row,{core:'窗口取餐 '+row.no,same_core:true,
        self_contained:row.readable,principle_ok:true,principle_why:'未申报额外的创意方法。'});
    }
    if(current.stage==='修改'){
      const v=rows.idea.ideas[0];
      rows={'fix-3':{ok:true,picture:v.picture,line:v.line,note:'补充工牌与前方写字楼。'}};
      assert.equal(current.tasks.length,1);
    }
    if(current.stage==='元素'&&n===3){
      // 8.6 旧接入稿在修改时把 E3 换成了 E2。8.10 保留原点名，只给 E3 独立的场景说明。
      rows['E-3']={slots:[{post:'E3',item:'',basis:'保持沿街取餐的实际空间关系。',
        design:'店窗面向街道，前方保留可见的写字楼入口。',why:'一眼能看到取餐到上班的方向。'}]};
    }
    if(current.stage==='盲读'){
      assert(!('topic' in current));
      assert(!(await p.locator('.six-step').textContent()).includes(data.topic));
      for(const t of current.tasks)assert.deepEqual(Object.keys(JSON.parse(t.input)),['画面','图上文字']);
    }
    if(current.stage==='创意'){
      const product=current.tasks.find(t=>t.id==='product'),creative=current.tasks.find(t=>t.id==='idea');
      assert(!creative.input.includes('例子　')&&!creative.input.includes('【岗位 D2'));
      assert(product.input.includes('【岗位 D2')&&product.input.includes('例子　'));
      rows={product:{ideas:rows.idea.ideas.slice(0,1)},idea:{ideas:rows.idea.ideas.slice(1)}};
    }
    assert.equal(await p.locator('.six-answer textarea').count(),current.tasks.length);
    if(current.stage==='审题'){
      await click(p,'提交本步');
      await p.locator('.form-error',{hasText:'JSON'}).waitFor();
    }
    if(current.stage==='创意'||current.stage==='审题'){
      await p.getByRole('button',{name:'填入结构'}).last().click();
      const t=current.tasks.at(-1),entry=p.getByLabel(t.id+' 的回答',{exact:true});
      const template=JSON.parse(await entry.inputValue());
      assert.deepEqual(template,current.templates[t.id]);
      if(t.id==='idea')assert.deepEqual(template.ideas.map(x=>x.path),[2,3]);
      if(t.id==='read')assert.equal(template.fit.length,5);
      await p.reload();
      await p.getByText('已恢复本轮未提交的草稿',{exact:false}).waitFor();
      assert.deepEqual(JSON.parse(await entry.inputValue()),template);
    }
    if(current.stage==='盲读'){
      const [taskFile]=await Promise.all([p.waitForEvent('download'),
        p.getByRole('button',{name:'下载任务'}).first().click()]);
      const taskText=fs.readFileSync(await taskFile.path(),'utf8');
      assert.ok(taskText.includes(current.tasks[0].input));
      assert.ok(!taskText.includes(data.topic)&&!taskText.includes(sid));
      if(current.tasks.length>1)assert.ok(!taskText.includes(current.tasks[1].input));
    }
    for(const t of current.tasks)await p.getByLabel(t.id+' 的回答',{exact:true}).fill(JSON.stringify(rows[t.id]));
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    const [response]=await Promise.all([p.waitForResponse(r=>r.url()===root+'trial-submit'),click(p,'提交本步')]);
    assert.equal(response.status(),200);
    current=await response.json();
    assert(!current.errors,JSON.stringify(current.errors));
  }
  await p.locator('.six-pick').waitFor();
  assert.equal(current.done,true);
  assert.equal(await p.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith('gallery.v2.six-answer.')).length),0);
  assert.equal(await p.locator('.idea-tab').count(),n);
  assert.equal(current.trial.edition,'8.12');
  if(n===3){
    await p.getByText('查看匿名优选顺序',{exact:true}).click();
    await p.locator('.six-ranked').first().click();
    const winner=current.trail.findIndex(r=>r.no===current.trial.order[0].no);
    assert.equal(await p.locator('.idea-tab').nth(winner).getAttribute('aria-pressed'),'true');
    await p.locator('.idea-tab').nth(2).click();
    assert.equal(await p.locator('.six-reading').count(),2);
    assert.match(await p.locator('.six-reason').textContent(),/工牌与前方写字楼/);
    for(const [i,category] of [[2,'奇'],[0,'稳'],[0,'']]){
      await p.locator('.idea-tab').nth(i).click();
      const [resp]=await Promise.all([p.waitForResponse(r=>r.url()===root+'trial-select'),p.locator('.six-pick').click()]);
      const v=await resp.json();
      assert.equal(v.preference,category);
      await p.waitForFunction(([key,c])=>(JSON.parse(localStorage.getItem('gallery.v2.six-picks')||'{}')[key]||'')===c,[sid,category]);
    }
  }else{
    assert.equal(await p.locator('.layer-grid .slot').count(),2);
  }
  const [file]=await Promise.all([p.waitForEvent('download'),click(p,'导出全部')]);
  const text=fs.readFileSync(await file.path(),'utf8');
  assert(text.includes('第六版试用记录')&&text.includes('读者理解'));
  await p.locator('.edit-one').click();
  const edit=p.locator('[data-edit=line]');
  await edit.fill('本次校样只替换当前标题');
  const [proof]=await Promise.all([p.waitForResponse(r=>r.url()===root+'proof'),
    p.locator('.revision button.primary:visible').last().click()]);
  assert.equal(proof.status(),200);
  assert.ok((await proof.json()).prompt.includes('本次校样只替换当前标题'));
  await p.locator('.revision .back').click();
  await p.locator('.six-pick').waitFor();
  assert.ok(p.url().includes('#six/'+sid+'/'));
  assert.ok(!(await p.locator('.main-idea').innerText()).includes('本次校样只替换当前标题'));
  await p.goto(base+'/think#series/six-'+sid);
  await p.locator('.series-grid .series-idea').first().waitFor();
  assert.equal(await p.locator('.series-grid .series-idea').count(),n);
  await p.locator('.series-idea a').first().click();
  await p.locator('.six-pick').waitFor();
  assert.ok(p.url().endsWith('#six/'+sid+'/0'));
  await p.goto(base+'/think#six/recent');
  await p.locator('.six-log',{hasText:data.topic}).first().click();
  await p.locator('.six-reason').waitFor();
  assert.equal(await p.locator('.idea-tab').count(),n);
}

(async()=>{
  const b=await chromium.launch({args:['--no-sandbox','--no-proxy-server']});
  try{
    const c=await b.newContext({httpCredentials:{username:'gallery',password,origin:base},locale:'zh-CN',
      viewport:{width:360,height:820},reducedMotion:'reduce',acceptDownloads:true});
    const p=await c.newPage();p.setDefaultTimeout(7500);
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/*',route=>{
      const req=route.request(),u=new URL(req.url());
      if(['blob:','data:'].includes(u.protocol))return route.continue();
      if(u.origin!==base||(req.method()==='POST'&&!allowed.includes(u.pathname.replace('/api/think/','')))){
        errors.push(u.pathname);return route.abort();
      }
      return route.continue();
    });
    assert.equal((await (await p.request.get(root+'health')).json()).ready,false);
    await check(p,require('./examples/breakfast-steps.json'),3);
    await p.setViewportSize({width:1280,height:810});
    await check(p,require('./examples/info-steps.json'),2);
    assert.deepEqual(errors,[]);
    console.log('两版试用表单、三次选稿变动、盲读隔离、单稿修改、说明跳步和导出通过');
  }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
