/* 由 test-guide.py 临时创建仅分步可用的服务。 */
const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const base='http://127.0.0.1:'+Number(process.argv[2]);
const password=fs.readFileSync(path.join(__dirname,'..','data','password.txt'),'utf8').trim();
const answers=require('./examples/answers.json');
const expected=require('./examples/return.json');
const errors=[];
const counts=new Map();
const port=Number(process.argv[2]);
assert.ok(port>20000 && port<65536 && !process.env.API97_EXPERT_KEY);

async function run(browser) {
  const ctx=await browser.newContext({locale:'zh-CN',viewport:{width:390,height:844},reducedMotion:'reduce',
    httpCredentials:{username:'gallery',password,origin:base},acceptDownloads:true});
  const p=await ctx.newPage();
  p.setDefaultTimeout(8000);
  p.on('pageerror',e=>errors.push(e.message));
  await p.route('**/*',async r=>{
    const req=r.request();
    const u=new URL(req.url());
    if(u.protocol==='blob:'||u.protocol==='data:')return r.continue();
    if(u.origin!==base||req.method()==='POST'&&!['/api/think/guide','/api/think/guide-step','/api/think/proof'].includes(u.pathname)){
      errors.push('不允许的请求 '+u.pathname);
      return r.abort();
    }
    if(req.method()==='POST')counts.set(u.pathname,1+(counts.get(u.pathname)||0));
    await r.continue();
  });
  const item=key=>p.locator('[data-key='+key+']');
  const go=p.locator('.send-guide');
  const form=p.locator('.guide-form');
  const human=p.locator('.guide-tabs button').first();
  const agent=p.locator('.guide-tabs button').last();
  const code=p.locator('.answer-code');
  async function layout() {
    const result=await p.evaluate(()=>[document.body.scrollWidth,document.documentElement.clientWidth]);
    assert.ok(result[0]<=result[1]+1,'出现横向溢出 '+result);
  }
  async function submit(data,ok=true) {
    await agent.click();
    await code.fill(typeof data==='string'?data:JSON.stringify(data));
    const [resp]=await Promise.all([p.waitForResponse(r=>r.url()===base+'/api/think/guide-step'),go.click()]);
    assert.equal(resp.status(),200);
    const result=await resp.json();
    if(ok)assert.ok(!result.errors,JSON.stringify(result.errors));
    return result;
  }
  try{
    await p.goto(base+'/think#create');
    const health=await (await p.request.get(base+'/api/think/health')).json();
    assert.equal(health.ready,false);
    await p.locator('.submit').waitFor();
    assert.match(await p.locator('.submit').innerText(),/分步写作/);
    if(process.argv[3]==='series'){
      const source=require('./examples/umbrella-steps.json');
      const drafts=require('./examples/umbrella.json');
      const ids=[];
      for(const [n,answers] of source.rounds.entries()){
        if(n>0)await p.getByText('修改或再想',{exact:true}).click();
        await p.locator('textarea').waitFor();
        if(n===0)await p.locator('textarea').fill(source.topic);
        else assert.equal(await p.locator('textarea').inputValue(),source.topic);
        await p.locator('.submit').click();
        await form.waitFor();
        const first=await submit({read:source.read});
        assert.equal(first.fields.previous.length,n*3);
        assert.deepEqual(first.fields.previous,drafts[n].previous);
        if(n>0){
          await human.click();
          await p.getByText('同题以前交过的画面 · 3').click();
          await p.locator('.guide-form').getByText(/小鲸鱼/).first().waitFor();
          await layout();
        }
        let result;
        for(const input of answers)result=await submit(input);
        assert.equal(result.series.number,n+1);
        assert.deepEqual(result.ideas.map(v=>v['制作说明']),drafts[n].ideas.map(v=>v['制作说明']));
        ids.push(result.session);
        await p.locator('.main-idea').waitFor();
        await layout();
      }
      await p.locator('.series-go').click();
      await p.locator('.series-idea').first().waitFor();
      assert.equal(await p.locator('.series-idea').count(),6);
      assert.equal(await p.locator('.repeat-image').count(),0);
      assert.ok(p.url().endsWith('#series/'+ids[1]));
      await p.locator('.series-filters button').filter({hasText:'产品'}).click();
      assert.equal(await p.locator('.series-idea').count(),2);
      await p.locator('.series-idea a').last().click();
      await p.locator('.main-idea h2').waitFor();
      assert.ok(p.url().endsWith('#result/'+ids[1]+'/2'));
      await p.reload();
      assert.equal(await p.locator('.main-idea h2').textContent(),drafts[1].ideas[2]['创意']['画面']);
      await p.locator('a[data-view=history]').click();
      await p.locator('.history-group').first().waitFor();
      assert.equal(await p.locator('.history-group').count(),2);
      await layout();
      await p.locator('.history-group .text-link').last().click();
      await p.locator('.series-idea').first().waitFor();
      assert.ok(p.url().endsWith('#series/'+ids[0]));
      await p.setViewportSize({width:1200,height:800});
      await layout();
      await p.locator('.series-round').last().locator('.role-link').first().click();
      await p.locator('#sheet .method-layout').waitFor();
      await p.keyboard.press('Escape');
      await p.getByRole('button',{name:'只看画面'}).click();
      assert.equal(await p.locator('.series-source').count(),0);
      const [f]=await Promise.all([p.waitForEvent('download'),p.getByText('导出当前对照').click()]);
      const text=fs.readFileSync(await f.path(),'utf8');
      assert.ok(drafts.every(d=>d.ideas.every(v=>text.includes(v['创意']['画面']))));
      assert.ok(!ids.some(id=>text.includes(id))&&!text.includes('人心'));
      await require('./test-revision.cjs')(p,base,ids[1],drafts[1],layout,counts);
      assert.equal(counts.get('/api/think/guide'),2);
      assert.equal(counts.get('/api/think/guide-step'),8);
      assert.deepEqual(errors,[]);
      console.log('两次分步交稿、历史、复问对照、单稿地址、隐藏制作信息与脱机导出通过');
      return;
    }
    await p.locator('textarea').fill(expected.topic);
    await p.getByRole('button',{name:'2 条',exact:true}).click();
    await p.locator('.submit').click();
    await form.waitFor();
    assert.match(p.url(),/#guide\/[0-9a-f]{32}$/);
    await layout();
    const r=answers[0].read;
    for (const key of ['subject','use','audience','message','hard','facts'])
      await item(key).fill(key==='facts'?r.facts.join('\n'):r[key]);
    await item('kind').selectOption(r.kind);
    for (const [i,f] of r.fit.entries()) {
      await item('score').nth(i).selectOption(String(f.score));
      await item('why').nth(i).fill(f.why);
    }
    await p.reload();
    await form.waitFor();
    assert.equal(await item('message').inputValue(),r.message);
    await agent.click();
    await p.getByRole('button',{name:'带入表单或空模板'}).click();
    assert.deepEqual(JSON.parse(await code.inputValue()),answers[0]);
    await human.click();
    await go.click();
    await p.locator('.keep-idea').first().waitFor();
    await layout();
    assert.equal(await p.locator('.guide-path').count(),2);
    assert.ok(await p.locator('.guide-main').evaluate(e=>e.getBoundingClientRect().width>250));
    await item('ok').first().uncheck();
    await p.locator('.drop-idea').first().waitFor();
    await item('ok').first().check();
    await item('item').first().selectOption('C38');
    await p.locator('.guide-needs .text-link').first().click();
    await p.locator('.given-need select').first().selectOption('E5');
    await p.locator('.given-need input,.given-need textarea').first().fill('交代字形');
    await p.getByRole('button',{name:'移除岗位'}).click();
    await agent.click();
    await p.locator('.guide-agent [type=checkbox]').check();
    const [file]=await Promise.all([p.waitForEvent('download'),p.getByText('下载任务',{exact:true}).click()]);
    const submitted=fs.readFileSync(await file.path(),'utf8');
    assert.ok(submitted.includes('〔C01〕')&&submitted.includes('〔C64〕'));
    assert.ok(!submitted.includes(p.url().split('/').at(-1))&&!submitted.includes('API97_'));
    await code.fill('{');
    await go.click();
    await p.getByText(/没有读出完整/).waitFor();
    assert.equal(counts.get('/api/think/guide-step'),1);
    const rejected=await submit({idea:{ideas:[]}},false);
    assert.equal(rejected.stage,'创意');
    assert.ok(rejected.errors.length>0);
    await p.locator('a[data-view=history]').click();
    await p.locator('.history-row .manual').waitFor();
    await p.locator('.history-row').click();
    await code.waitFor();
    assert.deepEqual(JSON.parse(await code.inputValue()),{idea:{ideas:[]}});
    const entry=await submit('\x60\x60\x60json\n'+JSON.stringify(answers[1].idea)+'\n\x60\x60\x60');
    assert.equal(entry.stage,'元素');
    await form.waitFor();
    await layout();
    await p.setViewportSize({width:1290,height:865});
    for(const [i,slot] of Object.values(answers[2]).flatMap(t=>t.slots).entries()){
      await item('item').nth(i).selectOption(slot.item);
      for(const k of ['basis','design','why'])await item(k).nth(i).fill(slot[k]);
    }
    await go.click();
    await p.locator('.guide-side h2').filter({hasText:'表现'}).waitFor();
    await layout();
    const done=await submit({answers:answers[3]});
    assert.equal(done.done,true);
    assert.equal(done.ideas.length,2);
    await p.locator('.main-idea').waitFor();
    await p.reload();
    await p.locator('.main-idea').waitFor();
    for(const [i,v] of done.ideas.entries())assert.equal(v['制作说明'],expected.ideas[i]['制作说明']);
    const [exported]=await Promise.all([p.waitForEvent('download'),p.getByText('导出全部').click()]);
    const text=fs.readFileSync(await exported.path(),'utf8');
    assert.ok(expected.ideas.every(idea=>text.includes(idea['制作说明'])));
    assert.equal(text.match(/### 交稿核对/g).length,2);
    assert.equal(done.preflight.drafts.length,2);
    await p.getByText('对照画面',{exact:true}).click();
    await layout();
    assert.equal(await p.locator('.comparison-draft').count(),2);
    await p.getByText('看第 2 条',{exact:true}).click();
    assert.equal(await p.locator('.main-idea h2').textContent(),done.ideas[1]['创意']['画面']);
    // 仅在本浏览器返回一条模拟旧稿，验证相同短句的原文标记和纯文本显示。
    await p.locator('.idea-tab').first().click();
    const similar=structuredClone(done);
    const quote=done.ideas[0]['创意']['画面'].slice(0,8);
    similar.preflight.previous=[quote+'<em>旧稿保密</em>'];
    similar.preflight.drafts[0].overlaps=[{group:'旧稿',number:1,quotes:[quote]}];
    similar.preflight.drafts[0].notes=[{title:'对照原始资料',quotes:[{field:'画面',text:'三十天'}],advice:'核实后使用',more:0}];
    await p.route('**/api/think/result/'+done.session,r=>r.fulfill({json:similar}));
    await p.reload();
    await p.locator('.preflight').waitFor();
    await p.getByText('核对画面差异',{exact:true}).click();
    assert.equal(await p.locator('.compare-older mark').textContent(),quote);
    assert.equal(await p.locator('.compare-older em').count(),0);
    assert.equal(await p.locator('.comparison-draft mark').first().textContent(),quote);
    assert.equal(await p.locator('#sheet').evaluate(e=>e.clientWidth===e.scrollWidth),true);
    await p.keyboard.press('Escape');
    const [dl]=await Promise.all([p.waitForEvent('download'),p.getByText('导出全部').click()]);
    const checked=fs.readFileSync(await dl.path(),'utf8');
    assert.ok(checked.includes('三十天')&&checked.includes('旧稿 01')&&!checked.includes('旧稿保密'));
    await p.goto(base+'/think#demo/1/1');
    await p.locator('.poster-example-note').waitFor();
    const withArt=await p.locator('[data-no-art]').count()===0;
    for(const [i,v] of expected.art.entries()){
      await p.locator('.idea-tab').nth(i).click();
      if(withArt){
        await p.locator('.finished-poster img').evaluate(i=>i.decode());
        await p.locator('.finished-poster').click();
        await p.locator('#viewer img').waitFor();
        await p.keyboard.press('Escape');
      }else{
        assert.ok((await p.locator('.poster-example-note').innerText()).includes(v.alt));
        assert.equal(await p.locator('.finished-poster').count(),0);
      }
      await p.getByText('实际指令',{exact:true}).click();
      assert.equal(await p.locator('#sheet .long-copy').textContent(),v.prompt);
      await p.keyboard.press('Escape');
      if(withArt){
        const [image]=await Promise.all([p.waitForEvent('download'),p.getByText('保存原图').click()]);
        assert.equal(crypto.createHash('sha256').update(fs.readFileSync(await image.path())).digest('hex'),v.sha256);
      }else assert.equal(await p.getByText('保存原图').count(),0);
    }
    await p.setViewportSize({width:320,height:740});
    await layout();
    const stage=await (await p.request.get(base+'/api/think/health')).json();
    assert.equal(stage.ready,false);
    assert.equal(counts.get('/api/think/guide'),1);
    assert.equal(counts.get('/api/think/guide-step'),5);
    assert.deepEqual(errors,[]);
    console.log('手机表单、任务下载、未完成恢复、答案修正、全稿导出与示范指令通过',withArt?'含示范原件':'仅文字');
  }finally{await ctx.close();}
}
(async()=>{
 const browser=await chromium.launch({args:['--no-sandbox','--no-proxy-server']});
 try{await run(browser);}finally{await browser.close();}
})().catch(e=>{console.error(e.stack.slice(0,1000));process.exitCode=1;});
