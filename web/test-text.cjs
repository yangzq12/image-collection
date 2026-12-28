/* 在无媒体的新克隆上运行。仅检查本机预发布网页，不创建任务或选票。 */
'use strict';
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const origin = 'http://127.0.0.1:13395';
const password = fs.readFileSync(path.join(__dirname,'../data/password.txt'),'utf8').trim();

async function visit(browser,width){
  const context = await browser.newContext({locale:'zh-CN',viewport:{width,height:860},
    httpCredentials:{username:'gallery',password,origin},reducedMotion:'reduce'});
  const p = await context.newPage();
  const errors=[];
  p.setDefaultTimeout(6000);
  p.on('pageerror',e=>errors.push(e.message));
  p.on('response',r=>{if(r.status()>=400 && r.status()!==401)errors.push(new URL(r.url()).pathname);});
  await p.route('**/*', route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.protocol==='data:')return route.continue();
    if(url.origin!==origin || req.resourceType()==='image' ||
       (req.method()!=='GET' && url.pathname!=='/api/think/find-methods')){
      errors.push(req.method()+' '+url.pathname);
      return route.abort();
    }
    return route.continue();
  });
  async function load(url,selector){
    await p.goto(origin+url);
    await p.locator(selector).first().waitFor();
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1),
      width+'px '+url);
  }
  try{
    await load('/think','.six-compose');
    assert.equal(await p.locator('body[data-no-art][data-no-photos][data-no-comparison]').count(),1);
    assert.equal(await p.locator('a[data-view=history]').getAttribute('href'),'#six/recent');
    const query='告诉大家破壁机很安静，早起打豆浆不会吵醒孩子。';
    await p.locator('textarea').fill(query);
    await p.locator('.find-from-topic').click();
    await p.locator('.finder-measure .text-link').click();
    await p.locator('.six-compose').waitFor();
    assert.equal(await p.locator('textarea').inputValue(),query);
    await p.locator('.switch-classic').click();
    await p.locator('.home-hero').waitFor();
    assert.equal(await p.locator('a[data-view=history]').getAttribute('href'),'#history');
    assert.equal(await p.locator('textarea').inputValue(),query);
    await p.locator('.visit-six').click();
    await p.locator('.six-compose').waitFor();
    await load('/think#methods','.filter-summary');
    assert.equal(await p.locator('.filter-summary').innerText(),'共 96 条方法');
    await p.getByRole('searchbox').fill('E5-target');
    await p.locator('.method-card[data-id="E5-target"]').click();
    await p.locator('.method-layout').waitFor();
    await p.keyboard.press('Escape');
    for(const key of ['six/breakfast/2','six/exchange/1','demo/1','demo/3']){
      await load('/think#'+key,'.poster-example-note');
      assert.equal(await p.locator('.finished-poster, .poster-example a[download]').count(),0);
      await p.locator('.poster-example-note .text-link').first().click();
      await p.locator('#sheet .long-copy').waitFor();
      await p.keyboard.press('Escape');
    }
    await load('/think#repeat','.series-idea');
    assert.equal(await p.locator('.series-idea').count(),6);
    await load('/think#learning','.lesson-card');
    await load('/think#study','.report');
    await load('/think#compare','.pic-answer');
    assert.equal(await p.locator('[data-pick]').count(),0);
    await load('/think#compare/p08','.pic-answer');
    assert.equal(await p.locator('.pic-answer').count(),2);
    await load('/think#compare/summary','.pic-research');
    await load('/library','.text-cases button');
    await p.locator('.text-cases button').first().click();
    await p.locator('.text-record #record h2').waitFor();
    assert.ok(!(await p.locator('#record').innerText()).includes('还原提示词'));
    await p.keyboard.press('Escape');
    await load('/library#pics','#pics button');
    await load('/','#grid a');
    assert.deepEqual(errors,[]);
    console.log(width+'px 纯文字浏览、配图缺失处理、跨版本带题返回和观察详情通过');
  }finally{await context.close();}
}
(async()=>{
  const b=await chromium.launch({args:['--no-sandbox','--no-proxy-server']});
  try{for(const w of [360,1280])await visit(b,w);}finally{await b.close();}
})().catch(e=>{console.error(e.message.slice(0,500));process.exitCode=1;});
