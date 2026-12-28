/* Playwright 真实浏览器回归。默认只读备用实例，不把密钥或密码放进 URL。 */
const {chromium} = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const live = process.argv.includes('--live');
const cached = process.argv.includes('--cached');
const trials = process.argv.includes('--study');
const report = process.argv.includes('--report');
if (live && (cached || trials)) throw Error('线上测试只读');
const drill = process.argv.includes('--drill');
if (drill && (!live || process.env.GALLERY_HOST!=='127.0.0.1' || process.env.API97_EXPERT_KEY ||
    fs.existsSync(path.join(__dirname,'../.env')) || !/^[0-9]{5}$/.test(process.env.PORT||'')))
  throw Error('恢复演练只在隔离回环端口运行');
const base = 'http://127.0.0.1:' + (drill ? process.env.PORT : live ? 3395 : 13395);
const password = fs.readFileSync(path.join(__dirname,'../data/password.txt'),'utf8').trim();
const errors = [];
const counts = new Map();

async function watch(browser,width,height) {
  const context = await browser.newContext({
    locale:'zh-CN', viewport:{width,height}, reducedMotion:'reduce',
    httpCredentials:{username:'gallery',password,origin:base},
    acceptDownloads:true,
  });
  const p = await context.newPage();
  p.setDefaultTimeout(8000);
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>{
    const url = new URL(r.url());
    if (!['blob:','data:'].includes(url.protocol) && url.origin!==base)errors.push('外部资源 '+url.origin);
    if (r.method()==='POST')counts.set(url.pathname,1+(counts.get(url.pathname)||0));
  });
  p.on('response',r=>{
    if(r.status()>=400 && r.status()!==401)errors.push(new URL(r.url()).pathname+' '+r.status());
  });
  return [p,context];
}

async function layout(p,label) {
  await p.evaluate(()=>document.fonts.ready);
  const widths=await p.evaluate(()=>[document.body.scrollWidth,document.documentElement.clientWidth]);
  assert.ok(widths[0]<=widths[1]+1,label+' 页面横向溢出 '+widths);
}

async function waitPage(p,selector) {
  await p.locator(selector).first().waitFor({state:'visible'});
  await p.evaluate(()=>document.fonts.ready);
}

async function finder(browser,width) {
  const [p,c] = await watch(browser,width,850);
  const topic='静音破壁机。想让刚有宝宝的家庭知道，早起打豆浆也不用担心吵醒孩子。';
  const operations=[];
  p.on('request',r=>{if(r.method()==='POST')operations.push(new URL(r.url()).pathname);});
  try {
    await p.goto(base+'/think');
    await p.locator('textarea').fill(topic);
    await p.locator('.find-from-topic').click();
    await waitPage(p,'.lookup-card');
    await layout(p,'整段查找');
    assert.ok(p.url().endsWith('#lookup'));
    assert.equal(await p.locator('.finder-query textarea').inputValue(),topic);
    assert.ok(await p.locator('.lookup-card').count()<=5);
    await p.locator('.archive-link').first().click();
    await waitPage(p,'.lookup-old-copy');
    assert.ok((await p.locator('.lookup-old-copy').innerText()).includes('孩子'));
    await p.locator('.lookup-old-photo').click();
    await waitPage(p,'#viewer img');
    await p.locator('#viewer img').evaluate(i=>i.decode());
    await p.keyboard.press('Escape');
    await p.locator('.lookup-old-copy .text-link').click();
    await waitPage(p,'.method-layout');
    await p.keyboard.press('Escape');
    await p.locator('.lookup-add').first().click();
    await p.locator('.finder-tabs button').nth(1).click();
    await p.locator('.lookup-add').first().click();
    await p.locator('.lookup-list').click();
    await waitPage(p,'.short-item');
    assert.equal(await p.locator('.short-item').count(),2);
    await layout(p,'临时清单');
    const [file]=await Promise.all([p.waitForEvent('download'),p.getByText('下载参考清单').click()]);
    const text=fs.readFileSync(await file.path(),'utf8');
    assert.equal(text.match(/知识编号/g).length,2);
    assert.ok(text.includes('先问')&&text.includes(topic)&&text.includes('慎用'));
    assert.ok(!text.includes('restore_prompt')&&!text.includes('/home/')&&!text.includes('jd/'));
    await p.locator('.short-item button').first().click();
    assert.equal(await p.locator('.short-item').count(),1);
    await p.keyboard.press('Escape');
    const [sort]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/find-methods')),p.locator('#prefer-terms').check()]);
    assert.equal((await sort.json()).prioritize,true);
    await waitPage(p,'.finder-measure');
    await p.getByText(/适用词优先 · 每层/).waitFor();
    await p.locator('.finder-tabs button').first().click();
    assert.equal(await p.locator('.lookup-clue').first().evaluate(n=>n.classList.contains('direct')),true);
    await p.locator('.finder-measure .text-link').click();
    await waitPage(p,'.six-compose');
    assert.equal(await p.locator('textarea').inputValue(),topic);
    await p.locator('a[data-view="methods"]').click();
    await p.getByRole('searchbox').fill('需要一张平面广告。');
    await p.getByRole('searchbox').press('Enter');
    await waitPage(p,'.finder-none');
    assert.equal(await p.locator('.lookup-list').isDisabled(),true);
    assert.equal(await p.locator('.lookup-card').count(),0);
    await p.locator('.finder-query textarea').fill('P4-only');
    await p.locator('.find-run').click();
    await waitPage(p,'.lookup-card[data-method="P4-only"]');
    assert.equal(await p.locator('.lookup-card').count(),1);
    assert.ok(!p.url().includes('P4-only'));
    assert.equal(operations.length,4);
    assert.ok(operations.every(v=>v==='/api/think/find-methods'));
  }finally{await c.close();}
}

async function basic(browser) {
  const [p,c] = await watch(browser,1366,900);
  try {
    await p.goto(base+'/think');
    await waitPage(p,'.six-compose');
    await p.locator('.switch-classic').click();
    await waitPage(p,'.home-hero');
    await layout(p,'桌面首页');
    assert.equal(await p.locator('.method-card').count(),5);
    await p.locator('.submit').click();
    assert.match(await p.locator('.form-error').textContent(),/先写/);
    await p.getByRole('button',{name:'1 条',exact:true}).click();
    await p.getByRole('button',{name:'社区夜跑',exact:true}).click();
    assert.match(await p.locator('textarea').inputValue(), /夜跑/);
    const name=await p.locator('.deck-name').textContent();
    await p.getByRole('button',{name:'下一个案例'}).click();
    assert.notEqual(name,await p.locator('.deck-name').textContent());
    await p.locator('.front').click();
    await waitPage(p,'#sheet[open]');
    await p.locator('.filmstrip button').last().click();
    await p.locator('.example-large').click();
    await waitPage(p,'#viewer img');
    await p.keyboard.press('Escape');
    await p.getByRole('button',{name:'收藏方法',exact:true}).click();
    await p.keyboard.press('Escape');
    await p.locator('a[data-view="methods"]').click();
    await waitPage(p,'.filter-summary');
    assert.equal(await p.locator('.filter-summary').innerText(),'共 96 条方法');
    await p.getByRole('searchbox').fill('E5-target');
    await p.locator('.method-card[data-id="E5-target"]').click();
    await waitPage(p,'.method-layout');
    await p.keyboard.press('Escape');
    await p.getByRole('searchbox').fill('');
    await p.getByRole('button',{name:'已收藏',exact:true}).click();
    assert.equal(await p.locator('.method-card').count(),1);
    await p.getByRole('button',{name:'全部',exact:true}).click();
    await p.getByRole('searchbox').fill('静音');
    assert.ok(await p.locator('.method-card').count()>=2);
    await p.getByRole('searchbox').fill('P4-only');
    await p.locator('.method-card').first().click();
    assert.equal(await p.locator('.filmstrip button').count(),4);
    await p.locator('.filmstrip button').last().click();
    assert.match(await p.locator('.example-detail .eyebrow').innerText(),/补充依据/);
    assert.match(await p.locator('.micro.support').innerText(),/4 张图/);
    await p.keyboard.press('Escape');
    await p.getByRole('searchbox').fill('不可能匹配的随机字符串zzztest');
    assert.equal(await p.locator('.method-card').count(),0);
    await p.getByRole('button',{name:'显示全部方法'}).click();
    await p.getByRole('button',{name:'表现',exact:true}).click();
    await p.getByRole('button',{name:'光影',exact:true}).click();
    assert.equal(await p.locator('.method-card').count(),2);
    await p.getByText('岗位与连接',{exact:true}).click();
    await waitPage(p,'.post-choice');
    assert.equal(await p.locator('.post-choice').count(),16);
    await p.locator('.post-choice').filter({hasText:'商品'}).click();
    assert.equal(await p.locator('.post-detail h2').innerText(),'商品');
    await p.locator('.all-edges').click();
    await waitPage(p,'.edge-row');
    assert.doesNotMatch(await p.locator('.edges').textContent(),/undefined|NaN/);
    await p.locator('.edges button').last().click();
    await p.keyboard.press('Escape');
    await p.locator('.changes').click();
    await waitPage(p,'.info-body');
    assert.match(await p.locator('.info-body').innerText(),/采纳率不足 30%/);
    await p.keyboard.press('Escape');
    await p.locator('.related-methods button').first().click();
    await p.locator('.method-notes summary').first().click();
    await waitPage(p,'.method-tally');
    assert.match(await p.locator('.method-tally').innerText(),/用进稿件/);
    await p.keyboard.press('Escape');
    await p.locator('#info').click();
    await waitPage(p,'.endpoint');
    assert.match(await p.locator('.endpoint').first().textContent(),/127\.0\.0\.1:3397/);
    await p.keyboard.press('Escape');
    await p.locator('a[data-view="create"]').click();
    await p.locator('.switch-classic').click();
    await p.getByText('查看完整样例').click();
    await waitPage(p,'.idea-tab');
    assert.equal(await p.locator('.idea-tab').count(),3);
    await p.getByRole('button',{name:'对照画面',exact:true}).click();
    assert.equal(await p.locator('.compare-picture').count(),3);
    assert.equal(await p.locator('.compare-picture').first().textContent(),await p.locator('.main-idea h2').textContent());
    assert.equal(await p.locator('.comparison-draft blockquote').count(),0);
    await p.getByText('看第 3 条',{exact:true}).click();
    assert.equal(await p.locator('.idea-tab').nth(2).getAttribute('aria-pressed'),'true');
    await p.locator('.main-idea summary').click();
    await p.locator('.main-idea .method-ref').click();
    await waitPage(p,'.method-layout');
    await p.keyboard.press('Escape');
    await p.getByRole('button',{name:'查看全文'}).click();
    await waitPage(p,'.long-copy');
    assert.ok(!(await p.locator('.long-copy').textContent()).includes('restore_prompt'));
    await p.keyboard.press('Escape');
    const [download]=await Promise.all([p.waitForEvent('download'),p.getByText('导出全部').click()]);
    assert.match(download.suggestedFilename(),/\.md$/);
    const content=fs.readFileSync(await download.path(),'utf8');
    assert.equal(content.match(/### 制作说明/g).length,3);
    assert.equal(content.match(/### 交稿核对/g).length,3);
    await p.goto(base+'/think#create');
    await p.locator('.repeat-link').click();
    await waitPage(p,'.series-round');
    assert.equal(await p.locator('.series-idea').count(),6);
    assert.equal(await p.locator('.repeat-pictures img').count(),2);
    await p.locator('.repeat-image').last().click();
    await waitPage(p,'#viewer img');
    assert.match(await p.locator('#viewer img').getAttribute('src'),/umbrella-catch/);
    await p.keyboard.press('Escape');
    await p.locator('.series-filters button').filter({hasText:'人心'}).click();
    assert.equal(await p.locator('.series-idea').count(),2);
    assert.equal(await p.locator('.series-method').last().textContent(),'先替他说出顾虑');
    await p.locator('.series-method').first().click();
    await waitPage(p,'.method-layout');
    await p.keyboard.press('Escape');
    await p.getByRole('button',{name:'只看画面'}).click();
    assert.equal(await p.locator('.series-idea').count(),2);
    assert.equal(await p.locator('.series-source,.series-idea blockquote').count(),0);
    assert.equal(await p.locator('.repeat-pictures').isVisible(),false);
    const [pair]=await Promise.all([p.waitForEvent('download'),p.getByText('导出当前对照').click()]);
    const pictures=fs.readFileSync(await pair.path(),'utf8');
    assert.equal(pictures.match(/### 画面/g).length,2);
    assert.ok(pictures.includes('小鲸鱼')&&pictures.includes('弯弯的伞柄')&&!pictures.includes('人心')&&!pictures.includes('换一根伞骨，鲸鱼'));
    await p.getByText('显示制作信息').click();
    await p.locator('.series-idea a').last().click();
    await waitPage(p,'.finished-poster');
    assert.match(p.url(),/#demo\/3\/1$/);
    assert.ok((await p.locator('.main-idea h2').innerText()).includes('弯弯的伞柄'));
    await p.locator('.idea-tab').first().click();
    assert.equal(await p.locator('.finished-poster').count(),0);
    await p.locator('.has-art').click();
    await waitPage(p,'.finished-poster');
    await p.getByText('实际指令',{exact:true}).click();
    assert.equal(await p.locator('#sheet .long-copy').textContent(),require('./examples/umbrella-art.json')[1].prompt);
    await p.keyboard.press('Escape');
    await p.locator('.series-go').click();
    await waitPage(p,'.series-round');
    await p.locator('a[data-view="study"]').click();
    await waitPage(p,'.study-panel');
    await p.locator('a[data-view="history"]').click();
    await waitPage(p,'.history-list');
    await p.goto(base+'/library');
    await waitPage(p,'.ideas-home');
    await p.locator('.ideas-home').click();
    await waitPage(p,'.six-compose');
    await p.goto(base+'/');
    await waitPage(p,'.ideas-home');
  } finally {await c.close();}
}

async function responsive(browser) {
  const [p,c] = await watch(browser,390,844);
  try {
    for(const width of [320,375,390,600,760,768,820,980,1160,1700]) {
      await p.setViewportSize({width,height:820});
      for(const [part,selector] of [['create','.home-hero'],['methods','.method-card'],['network','.post-choice'],
          ['demo/0','.main-idea'],['history','.history-list'],['study','.study-panel'],
          ['repeat','.repeat-showcase'],['demo/3','.finished-poster'],['edit/demo-2/0','.proof-copy'],
          ['learning','.lesson-card'],['learning/P5-units','.lesson-evidence'],['lookup','.query-sample']]){
        await p.goto(base+'/think#'+part);
        await waitPage(p,selector);
        await layout(p,part+' at '+width);
        if(part==='create'){
          await p.locator('.front').click();
          await waitPage(p,'.example-large');
          await layout(p,'案例弹窗 at '+width);
          await p.keyboard.press('Escape');
          await p.locator('#info').click();
          await waitPage(p,'.endpoint');
          await layout(p,'接入弹窗 at '+width);
          await p.keyboard.press('Escape');
        }
      }
    }
  } finally {await c.close();}
}

async function learning(browser) {
  const [p,c]=await watch(browser,1240,850);
  const button=name=>p.getByRole('button',{name,exact:true});
  try {
    await p.goto(base+'/think#methods');
    await p.getByRole('link',{name:'新方法复核',exact:true}).click();
    await waitPage(p,'.lesson-grid');
    const lessons=JSON.parse(fs.readFileSync(path.join(__dirname,'../data/think/learn/rounds/catalog.json'),'utf8'));
    assert.equal(await p.locator('.lesson-card').count(),lessons.methods.length);
    await button('待补图').click();
    assert.equal(await p.locator('.lesson-card').count(),3);
    await p.locator('.lesson-card').first().click();
    await waitPage(p,'.lesson-description');
    assert.equal(await p.locator('.lesson-evidence').count(),1);
    assert.equal(await p.locator('.probe').count(),0);
    await p.getByText('新方法复核',{exact:true}).click();
    await p.getByRole('button',{name:'图形标注',exact:true}).click();
    await p.getByRole('searchbox',{name:'查找提案'}).fill('泳衣');
    assert.equal(await p.locator('.lesson-card').count(),1);
    await p.locator('.lesson-card').click();
    await waitPage(p,'.lesson-description');
    assert.match(p.url(),/#learning\/E5-insets$/);
    await p.reload();
    await waitPage(p,'.lesson-description');
    assert.equal(await p.locator('.lesson-evidence').count(),2);
    assert.equal(await p.locator('.probe').count(),2);
    const [download]=await Promise.all([p.waitForEvent('download'),button('下载复核记录').click()]);
    const text=fs.readFileSync(await download.path(),'utf8');
    const ex=lessons.methods.find(x=>x.id==='E5-insets').examples;
    for(const x of ex)for(const key of ['ref','pic','see','reason','move'])assert.ok(text.includes(x[key]),key);
    assert.ok(!text.includes('restore_prompt')&&!text.includes('password'));
    if(await p.locator('.read-original').count()) {
      await p.locator('.read-original').last().click();
      await p.locator('#viewer img').evaluate(i=>i.decode());
      await p.keyboard.press('Escape');
    }
    await p.getByText('新方法复核',{exact:true}).click();
    await button('检索例题').click();
    await waitPage(p,'.probe');
    assert.equal(await p.locator('#sheet .probe').count(),2);
    for(const width of [320,390,730,1024]) {
      await p.setViewportSize({width,height:770});
      assert.ok(await p.locator('#sheet').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
    }
    await button('新方法').click();
    assert.equal(await p.locator('#sheet .probe').count(),20);
    await button('原有方法').click();
    assert.equal(await p.locator('#sheet .probe').count(),12);
    await p.keyboard.press('Escape');
    await p.goto(base+'/think#learning/P5-block');
    await waitPage(p,'.lesson-evidence');
    assert.equal(await p.locator('.lesson-evidence').count(),5);
    await p.locator('.lesson-evidence summary').first().click();
    await layout(p,'提案的第五份例证');
    assert.equal(counts.size,0);
  } finally {await c.close();}
}

async function exerciseStudy(browser) {
  const [p,c]=await watch(browser,1366,900);
  const buttons=p.locator('.study-card > .outline');
  try {
    const [response]=await Promise.all([
      p.waitForResponse(r=>r.url()===base+'/api/think/study'),
      p.goto(base+'/think#study')
    ]);
    const blind=await response.json();
    assert.equal(blind.preview,true,'测试不能向正式投票数据库写入');
    assert.equal(blind.rows.length,6);
    for(const r of blind.rows) {
      assert.ok(Object.keys(r).every(k=>['topic','ratio','id','notice'].includes(k)));
    }
    for(let i=0;i<6;i++) {
      if(i===2) await p.setViewportSize({width:320,height:812});
      const next=p.locator('.study-panel .eyebrow');
      await next.filter({hasText:'第 '+(i+1)+' / 6'}).waitFor();
      await waitPage(p,'.study-panel .enlarge img');
      await buttons.nth(1).waitFor();
      await p.waitForFunction(()=>document.querySelectorAll('.study-images img').length===2);
      if(i===0) {
        const rect=await buttons.first().boundingBox();
        assert.ok(rect.y+rect.height<=900,'首屏未能完整显示投票按钮');
        await p.getByRole('button',{name:'放大方案 A'}).click();
        await waitPage(p,'#viewer img');
        await p.keyboard.press('Escape');
      }
      if(i===4) assert.match(await p.locator('.trial-note').innerText(),/界面与金额均为虚构示意/);
      assert.equal(await p.locator('.revealed').count(),0);
      const index=i%2;
      const [vote]=await Promise.all([
        p.waitForResponse(r=>r.url()===base+'/api/think/study'&&r.request().method()==='POST'),
        buttons.nth(index).click()
      ]);
      const actual=(await vote.json()).rows[i];
      assert.equal(actual.vote,index?'b':'a');
      assert.deepEqual(new Set([actual.a.source,actual.b.source]),new Set(['图片知识库','通用模型']));
      assert.ok(actual.a.prompt&&actual.a.review&&actual.b.prompt&&actual.b.review);
      await waitPage(p,'.study-card.picked .revealed');
      await layout(p,'盲选揭晓 '+i);
      await p.locator('.details-link').nth(index).click();
      await waitPage(p,'.trial-detail');
      assert.equal(await p.locator('.trial-detail .long-copy').innerText(),actual[actual.vote].prompt);
      assert.ok((await p.locator('.trial-detail .callout').innerText()).includes(actual[actual.vote].review));
      await p.keyboard.press('Escape');
      if(i===0 || i===4){
        await p.reload();
        await waitPage(p,'.study-card.picked .revealed');
        assert.equal(await p.locator('.revealed').count(),2);
        assert.equal(await buttons.count(),0);
        assert.match(await next.innerText(),new RegExp('第 '+(i+1)+' / 6'));
      }
      if(i<5) await p.getByRole('button',{name:'下一道未选题'}).click();
    }
    await waitPage(p,'.study-panel .row-end');
    assert.match(await p.locator('.study-panel .row-end').innerText(),/已完成全部盲选/);
  } finally { await c.close(); }
}

async function ratings(browser,width) {
  const [p,c]=await watch(browser,width,875);
  try {
    await p.goto(base+'/think#study');
    await waitPage(p,'.report .metrics');
    assert.equal(await p.locator('.report .metric').count(),4);
    const report=(await (await p.request.get(base+'/api/think/report')).json());
    assert.equal(report.rows.length,48);
    await p.getByText('查看逐题结果',{exact:true}).click();
    const rows=p.locator('.score-line');
    assert.equal(await rows.count(),48);
    await p.locator('.report-filters button').last().click();
    assert.equal(await rows.count(),report.rows.filter(r=>['1/3','2/3'].includes(r.score)).length);
    await p.locator('.report-filters button').first().click();
    await layout(p,'题目列表 '+width);
    for(const qid of ['F01','F26','H08']) {
      const [response]=await Promise.all([
        p.waitForResponse(r=>r.url()===base+'/api/think/exam/'+qid),
        p.locator('.score-line[data-qid='+qid+']').click()
      ]);
      const data=await response.json();
      await waitPage(p,'.review-draft');
      const selected=p.locator('.review-draft.picked');
      assert.equal(await p.locator('.review-draft').count(),data.arms.system.length+data.arms.general.length);
      for (const [idx,v] of data.comparisons.general.votes.entries()) {
        await p.locator('.judge-views button').nth(idx).click();
        assert.equal(await selected.locator('b.mono').textContent(),v.best);
        assert.ok((await p.locator('.reason').textContent()).includes(v.why));
        const [arm,i]=v.order['ABCDEF'.indexOf(v.best)];
        const picked=data.arms[arm?'general':'system'][i];
        assert.equal(await selected.locator('.review-main').textContent(),picked.picture);
        await selected.locator('summary').click();
        assert.ok((await selected.innerText()).includes(picked.truth));
        assert.equal(await p.locator('#sheet').evaluate(e=>e.scrollWidth<=e.clientWidth+1),true);
      }
      await p.keyboard.press('Escape');
    }
    await p.getByText('同题复问与对照试验',{exact:true}).click();
    assert.equal(await p.locator('.control-row').count(),2);
    assert.equal(await p.locator('.repeat-id').count(),6);
    for(let k=0;k<6;k++) {
      await p.locator('.repeat-id').nth(k).click();
      await waitPage(p,'.vote-mode');
      for(let j=0;j<3;j++) {
        await p.locator('.judge-views button').nth(j).click();
        assert.equal(await p.locator('.review-draft .tag').count(),report.repeat[k].size);
        assert.match(await p.locator('.reason strong').textContent(),/分为/);
      }
      await p.locator('.vote-mode button').first().click();
      await waitPage(p,'.review-draft.picked');
      await p.keyboard.press('Escape');
    }
    await layout(p,'复问 '+width);
  } finally {await c.close();}
}

async function compareAndTry(browser,width) {
  const [p,c]=await watch(browser,width,820);
  const posts=[];
  const pick=(k,l)=>p.locator('[data-pick="'+k+'"][data-letter="'+l+'"]').click();
  p.on('request',r=>{if(r.method()==='POST')posts.push(r.url());});
  try {
    await p.goto(base+'/think#six');
    await waitPage(p,'.six-examples');
    await layout(p,'第六版试用');
    await p.locator('.six-example').first().click();
    await waitPage(p,'.six-reason');
    await layout(p,'接力取餐');
    assert.equal(await p.locator('.six-version').count(),2);
    await p.locator('.six-version .finished-poster img').evaluateAll(img=>Promise.all(img.map(i=>i.decode())));
    await p.locator('.six-version .poster-example-note .text-link').first().click();
    await waitPage(p,'#sheet .long-copy');
    assert.ok((await p.locator('#sheet .long-copy').innerText()).includes('早餐从这里递出来。'));
    await p.keyboard.press('Escape');
    assert.equal(await p.locator('.six-reason .six-reading').count(),2);
    await p.goto(base+'/think#six/exchange/1');
    await waitPage(p,'.six-reason h3:has-text("说明图")');
    await layout(p,'换书日');
    await p.locator('.six-horizontal .finished-poster img').evaluate(i=>i.decode());
    await p.goto(base+'/think#six');
    await p.locator('.pic-invite').click();
    await waitPage(p,'.pic-rack');
    await layout(p,'两种标准');
    assert.equal(await p.locator('.pic-card').count(),6);
    assert.equal(await p.locator('.pic-answer').count(),0);
    assert.ok(!/通用写手|知识库 · 人心/.test(await p.locator('.pic-page').innerText()));
    await p.locator('.pic-img').first().click();
    await waitPage(p,'#viewer img');
    await p.locator('#viewer img').evaluate(i=>i.decode());
    await p.keyboard.press('Escape');
    const save=p.locator('.pic-bar .primary');
    assert.ok(await save.isDisabled());
    await pick('steady','A');await pick('fresh','B');await pick('chosen','A');
    await save.click();await waitPage(p,'.pic-answer');
    await layout(p,'选图结果');
    assert.deepEqual(await p.evaluate(()=>PictureChoice.preference()),{steady:1,fresh:0});
    await p.locator('.pic-answer .fold summary').first().click();
    await layout(p,'图下说明');
    await p.reload();await waitPage(p,'.pic-controls');
    assert.equal(await p.locator('.pic-controls [aria-pressed=true]').count(),3);
    await pick('fresh','A');await save.click();await waitPage(p,'.pic-answer');
    assert.deepEqual(await p.evaluate(()=>PictureChoice.preference()),{steady:0,fresh:0});
    await p.locator('.pic-undo').click();await waitPage(p,'.pic-controls');
    assert.ok(await save.isDisabled());
    await pick('steady','A');await pick('fresh','B');await pick('chosen','C');
    await save.click();await waitPage(p,'.pic-answer');
    assert.deepEqual(await p.evaluate(()=>PictureChoice.preference()),{steady:0,fresh:0});
    await p.locator('.pic-bar .primary').click();await waitPage(p,'.pic-controls');
    await pick('steady','A');await pick('fresh','B');await pick('chosen','B');
    await save.click();await waitPage(p,'.pic-answer');
    await p.locator('.pic-nav a').last().click();
    await waitPage(p,'.pic-log');
    await layout(p,'结果和偏好');
    assert.equal(await p.locator('.pic-log').count(),2);
    assert.equal(await p.locator('.pic-misses a').count(),4);
    assert.ok(!(await p.locator('#pic-use').isChecked()));
    await p.locator('#pic-use').check();
    await p.locator('.pic-personal a[href="#six"]').click();
    await waitPage(p,'.six-compose');
    assert.match(await p.locator('.six-compose .fold summary').textContent(),/奇 1 次/);
    await p.goto(base+'/think#compare/p08');
    await waitPage(p,'.pic-pair');
    assert.ok(!(await p.locator('.pic-round').innerText()).includes('奶瓶'));
    await p.locator('.pic-bar .primary').click();
    await waitPage(p,'.pic-warning');
    assert.match(await p.locator('.pic-question').innerText(),/奶瓶/);
    assert.equal(await p.locator('.pic-answer').count(),2);
    assert.equal(await p.locator('.pic-answer .need').count(),2);
    await layout(p,'未读对的修改稿');
    await p.locator('.pic-nav a').last().click();
    await p.locator('.pic-clear').click();
    await p.getByRole('button',{name:'确认清空选图'}).click();
    await waitPage(p,'.pic-personal .outline');
    assert.equal(await p.locator('.pic-log').count(),0);
    assert.equal(await p.evaluate(()=>setting.get('use-picture')),'0');
    assert.deepEqual(posts,[]);
  } finally {await c.close();}
}

async function exerciseStaging(browser) {
  const [p,c]=await watch(browser,1280,850);
  try {
    await p.goto(base+'/think#history');
    await waitPage(p,'.history-list');
    if (await p.locator('.history-row').count()) throw Error('本测试只在空白的备用数据库中执行');
    await p.locator('a[data-view="create"]').click();
    await p.locator('.switch-classic').click();
    await p.getByRole('button',{name:'静音破壁机',exact:true}).click();
    await p.getByRole('button',{name:'3 条',exact:true}).click();
    await p.locator('.submit').click();
    await p.waitForURL(/#(?:job|result)\//);
    await p.reload();
    await p.locator('.main-idea').waitFor({timeout:150000});
    assert.equal(await p.locator('.idea-tab').count(),3);
    await p.getByRole('button',{name:'采纳',exact:true}).click();
    await p.getByRole('button',{name:'已采纳',exact:true}).waitFor();
    await p.reload();
    await p.getByRole('button',{name:'已采纳',exact:true}).waitFor();
    await p.getByRole('button',{name:'不合适',exact:true}).click();
    await p.getByRole('button',{name:'已放弃',exact:true}).click();
    await p.getByRole('button',{name:'不合适',exact:true}).waitFor();
    await p.locator('a[data-view="history"]').click();
    await waitPage(p,'.history-list');
    assert.equal(await p.locator('.history-row').count(),1);
    await p.locator('.history-row').first().click();
    await waitPage(p,'.main-idea');
    assert.equal(counts.get('/api/think/create'),1);
    assert.equal(counts.get('/api/think/credit'),3);
  } finally {await c.close();}
}

(async()=>{
  const browser=await chromium.launch({args:['--no-sandbox','--no-proxy-server']});
  try{
    await basic(browser);
    console.log('功能与导出通过');
    await responsive(browser);
    console.log('10 组宽度、12 个页面和 2 个弹窗通过');
    await learning(browser);
    console.log('新方法复核、原图、下载、检索例题和全部遗漏项通过');
    assert.equal(counts.get('/api/think/create'),undefined);
    if(report) {
      await ratings(browser,1366);
      await ratings(browser,360);
      console.log('逐题筛选、评审混排、原稿、六题复问和对照试验通过');
    }
    for(const w of [360,1220])await finder(browser,w);
    console.log('整段查找、词表排序、跨层清单、旧例原图及原题返回通过');
    for(const w of [360,1220])await compareAndTry(browser,w);
    console.log('第六版双示例、匿名选图、撤销、偏好开关、盲读失败题与清空通过');
    if(trials){
      await exerciseStudy(browser);
      console.log('六组匿名成图、放大、首投、制作复核和刷新保留通过');
    }
    if(cached) {
      await exerciseStaging(browser);
      console.log('单次提交、刷新恢复、采纳改票与历史回看通过');
    }
    assert.deepEqual(errors,[]);
  } finally {await browser.close();}
})().catch(e=>{console.error(e.message.slice(0,1100));process.exitCode=1;});
