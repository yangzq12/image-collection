// test_writing.py 启动隔离站点。所有岗位交付和生成图都是本地测试样本。
const browserType = process.env.TEST_BROWSER || 'chromium'
const engine = require('playwright')[browserType]
const assert = require('node:assert/strict')
const { join } = require('node:path')
const port = Number(process.argv[2])
const folder = process.argv[3]
assert(Number.isInteger(port) && port > 1024 && port < 65536 && ![3395, 13395].includes(port))
const host = 'http://127.0.0.1:' + port

async function main() {
  const info = await (await fetch(host + '/api/info', { redirect: 'error' })).json()
  assert.equal(info.model, 'offline-writing-example')
  assert(['chromium', 'firefox', 'webkit'].includes(browserType))
  const browser = await engine.launch()
  const context = await browser.newContext({ viewport: { width: 360, height: 740 }, hasTouch: true })
  const p = await context.newPage()
  p.setDefaultTimeout(8800)
  const errors = [],
    submitted = []
  p.on('pageerror', (err) => errors.push(err.message))
  p.on('request', (req) => {
    assert.equal(new URL(req.url()).origin, host)
    if (req.method() === 'POST' && req.headers()['content-type']?.includes('application/json'))
      submitted.push([new URL(req.url()).pathname, req.postDataJSON()])
  })
  const select = (s) => p.locator(s).first()
  const click = (s) => select(s).click()
  const act = (a) => click('[data-act="' + a + '"]:visible')
  const open = (s) => select(s).waitFor()
  const closed = () => p.locator('dialog[open]').waitFor({ state: 'detached' })
  const confirm = () => click('#generate-form [type=submit]')
  const count = (path) => submitted.filter(([s]) => s === '/api/' + path).length
  const generation = () =>
    submitted.filter(([path, data]) => path === '/api/generate' || data.action === 'retry')
  const saved = () =>
    p.waitForFunction(() => document.querySelector('#save-state')?.textContent.startsWith('已保存'))
  const layout = async () => {
    for (const width of [320, 360, 390, 600, 768, 859, 887, 960, 1024, 1366, 1600]) {
      await p.setViewportSize({ width, height: 785 })
      await p.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
      const bad = await p.evaluate(() => {
        const rows = Array.from(
          document.querySelectorAll(
            '.net-post,.process,.directions,.result-sheet,.work-progress,.journey-toolbar,.proposal,.art-caption,.picture-pane',
          ),
        )
        return [document.documentElement, ...rows]
          .filter((el) => el.scrollWidth > el.clientWidth + 2)
          .map((el) => [el.className, el.scrollWidth - el.clientWidth])
      })
      assert.deepEqual(bad, [], `${width}px 中发生溢出 ${JSON.stringify(bad)}`)
    }
    await p.setViewportSize({ width: 360, height: 740 })
  }
  try {
    await p.goto(host + '/#plan/new')
    const topic = '写作检查，失物招领找钥匙海报'
    await p.fill('[name=topic]', topic)
    await p.selectOption('[name=ratio]', '3:4')
    await p.fill('[name=picture]', '只留在我的手稿')
    await act('generate')
    await open('#generate-form')
    assert.equal(await p.inputValue('#generate-form [name=n]'), '2')
    assert.match(await p.innerText('.writing-topic'), /3:4/)
    assert(!(await p.innerText('#generate-form')).includes('只留在我的手稿'))
    await click('#generate-form [data-act=close]')
    await closed()
    assert.equal(count('save'), 0)
    assert.equal(generation().length, 0)
    let resume
    const wait = new Promise((resolve) => {
      resume = resolve
    })
    await p.route(
      '**/api/save',
      async (route) => {
        await wait
        await route.continue()
      },
      { times: 1 },
    )
    await act('generate')
    const saving = p.waitForRequest('**/api/save')
    await confirm()
    await saving
    await p.keyboard.press('Escape')
    await closed()
    resume()
    await saved()
    assert.equal(count('save'), 1)
    assert.equal(generation().length, 0)
    await act('generate')
    await p.selectOption('#generate-form [name=n]', '3')
    await confirm()
    await open('.work-progress')
    await p.reload()
    await open('[data-act=journey-stop]')
    const home = await context.newPage(),
      listing = await context.newPage()
    for (const tab of [home, listing]) {
      tab.setDefaultTimeout(15500)
      tab.on('pageerror', (err) => errors.push(err.message))
      tab.on('request', (r) => {
        if (r.method() === 'POST' && !/^\/api\/(?:plans|progress|search)$/.test(new URL(r.url()).pathname))
          errors.push(r.url())
      })
    }
    await Promise.all([home.goto(host + '/'), listing.goto(host + '/#plans')])
    await home.waitForSelector('#recent-projects [data-progress]')
    await listing.waitForSelector('#plan-list [data-progress]')
    assert.match(await home.innerText('[data-progress]'), /看进度/)
    await home.fill('#request', '这里是新需求')
    await listing.focus('#plans-query')
    await act('journey-stop')
    await open('[data-act=journey-retry]')
    await Promise.all([
      listing.waitForFunction(() => document.querySelector('[data-progress]')?.textContent === '已停止'),
      home.waitForFunction(() => document.querySelector('[data-progress]')?.textContent === '继续任务'),
    ])
    assert.equal(await home.inputValue('#request'), '这里是新需求')
    assert.equal(await listing.evaluate(() => document.activeElement.id), 'plans-query')
    await Promise.all([home.close(), listing.close()])
    console.log('创作中离开页面，首页和方案卡片自动同步，保留当前输入和焦点。')
    assert.equal(generation().length, 1)
    assert.equal(generation()[0][1].n, 3)
    await act('journey-retry')
    await open('#generate-form')
    await p.keyboard.press('Escape')
    await closed()
    assert.equal(generation().length, 1)
    await act('journey-retry')
    await confirm()
    await open('.result-sheet')
    assert.equal(generation().length, 2)
    assert.equal(generation()[1][1].token, generation()[0][1].token)
    assert.equal(generation()[1][1].action, 'retry')
    assert.equal(await p.locator('.directions button[aria-pressed]').count(), 3)
    await act('journey-brief')
    assert.match(await p.innerText('.brief-summary'), /3:4/)
    await act('close')
    await act('journey-all')
    assert.equal(
      await p.locator('.net-column:is([data-layer="1"],[data-layer="3"],[data-layer="4"]) .net-post').count(),
      16,
    )
    await layout()
    await act('journey-all')
    await click('[data-node="blind-2"]')
    assert.match(await p.innerText('#role-detail'), /读者看到钥匙/)
    assert.equal(await p.getAttribute('.directions [aria-pressed=true]', 'data-key'), '2')
    await click('[data-node="E1"]')
    assert.match(await p.innerText('#role-detail'), /保留钥匙的真实轮廓/)
    await p.reload()
    await open('#role-detail')
    assert.match(await p.innerText('#role-detail'), /保留钥匙的真实轮廓/)
    assert((await p.locator('.net-lines path').count()) > 6)
    await act('journey-adopt')
    await act('close')
    assert.equal(count('adopt'), 0)
    await act('journey-adopt')
    await act('journey-confirm')
    await saved()
    const picture = await p.inputValue('[name=picture]')
    assert.match(picture, /钥匙/)
    assert.equal(await p.inputValue('[name=topic]'), topic)
    await act('read-run')
    await click('[data-act=journey-adopt][data-key="0"]')
    await open('[data-act=journey-adopt][data-key="2"]')
    await click('.journey-tools a')
    await saved()
    assert.equal(await p.inputValue('[name=picture]'), picture)
    await p.selectOption('[name=ratio]', '16:9')
    await act('save')
    await saved()
    await act('read-run')
    await open('.warning')
    assert.match(await select('.warning').innerText(), /已变化/)
    assert.equal(await p.locator('[data-act=journey-adopt],[data-act=journey-paint]').count(), 0)
    assert.equal(generation().length, 2)
    await click('.journey-tools a')
    await act('paint-draft')
    await click('#paint-form button[type=submit]')
    await open('.proof-retry')
    const proofCount = () =>
      submitted.filter(([path, d]) => path === '/api/painting' && d.action === 'review').length
    const img = await p.getAttribute('.painting img', 'src')
    await act('journey-proof')
    await act('close')
    await closed()
    assert.equal(proofCount(), 0)
    await act('journey-proof')
    await act('journey-confirm-proof')
    await open('.proof-card')
    assert.equal(proofCount(), 1)
    assert.equal(img, await p.getAttribute('.painting img', 'src'))
    assert.equal(count('paint'), 1)
    console.log('保留成图，单独确认并恢复校对，不重复生图。')
    assert.match(await p.innerText('.proposal'), /钥匙/)
    await click('.journey-tools a')
    await act('open-art')
    await open('.painting')
    await click('.journey-tools a')
    await saved()
    await p.fill('[name=picture]', '更新后的标题与景物')
    await act('save')
    await saved()
    await act('open-art')
    await open('.warning')
    assert.match(await select('.warning').innerText(), /手稿或素材已变化/)
    assert.match(await p.innerText('.proposal'), /钥匙/)
    assert.doesNotMatch(await p.innerText('.proposal'), /更新后的标题与景物/)
    assert.equal(await p.locator('[data-act=journey-paint]').count(), 0)
    console.log('手写样本通过。保存前取消、停止和续写、三条方向、16 岗、选择与撤销、需求变动、手稿生图。')

    await click('[data-tab=create]')
    await click('.start-go')
    await open('.start-error')
    await p.setInputFiles('#start-form .products-input', [
      join(folder, 'sample.png'),
      join(folder, 'sample2.png'),
    ])
    await open('.prioritize')
    const id = await p.getAttribute('.prioritize', 'data-primary')
    await click('.prioritize')
    assert.equal(await p.getAttribute('.inspect-product', 'data-product'), id)
    await click('.inspect-product')
    await open('.material-full')
    await act('close')
    await click('.product-thumb:last-child .remove-photo')
    await click('.my-materials')
    await open('[data-discard]')
    assert.equal(await p.locator('[data-select-photo]').count(), 2)
    assert.equal(await p.locator('[data-discard]').count(), 1)
    await click('[data-select-photo]:enabled')
    await click('.use-photos')
    await closed()
    assert.equal(await p.locator('.product-thumb').count(), 2)
    await click('.product-thumb:last-child .remove-photo')
    await click('.my-materials')
    p.once('dialog', (d) => d.dismiss())
    await click('[data-discard]')
    assert.equal(count('discard-material'), 0)
    p.once('dialog', (d) => d.accept())
    await click('[data-discard]')
    await p.locator('[data-discard]').waitFor({ state: 'detached' })
    assert.equal(count('discard-material'), 1)
    assert.equal(await p.locator('[data-select-photo]').count(), 1)
    await act('close')
    await click('.add-intro')
    await p.setInputFiles('.notes-input', {
      name: '委托.md',
      mimeType: 'text/markdown',
      buffer: Buffer.from('我的个人介绍，想做一张失物招领海报'),
    })
    await p.waitForFunction(() => document.querySelector('#description').value.includes('个人介绍'))
    await p.selectOption('[name=ratio]', '3:4')
    await p.route('**/api/material/' + id, (r) => r.abort(), { times: 1 })
    await p.reload()
    await open('.material-recovery')
    await click('.inspect-product')
    await open('.inspect-product img')
    await p.waitForFunction(() => document.querySelector('.inspect-product img')?.naturalWidth > 0)
    assert(!(await p.locator('.material-recovery').isVisible()))
    await open('.inspect-product')
    assert.equal(await p.getAttribute('.inspect-product', 'data-product'), id)
    assert.match(await p.inputValue('#description'), /个人介绍/)
    await p.check('[name=draw]')
    await click('.start-go')
    await open('.proof-card')
    await layout()
    assert.match(await p.innerText('.journey-title h1'), /钥匙/)
    assert.equal(generation().length, 3)
    assert.equal(generation()[2][1].draw, true)
    assert.equal(count('paint'), 1)
    await click('[data-node="intake"]')
    assert.match(await p.innerText('#role-detail'), /我的个人介绍/)
    await click('.proof-card summary')
    assert.match(await p.innerText('.proof-card'), /请对照原始标签/)
    await act('journey-compare')
    assert.equal(await p.locator('.paired img').count(), 2)
    await act('close')
    await act('journey-revise-advice')
    assert.equal(await p.inputValue('#paint-form textarea'), '核对文案')
    await click('#paint-form [data-act=close]')
    assert.equal(count('paint'), 1)
    await act('journey-paint')
    await p.fill('#paint-form textarea', '保留轮廓，减小标题')
    await click('#paint-form [type=submit]')
    await open('.art-versions button:nth-child(2)')
    await open('.proof-card')
    assert.equal(count('paint'), 2)
    await act('journey-compare')
    assert.match(await p.innerText('.paired'), /调整前/)
    await act('close')
    await click('.art-versions button:nth-child(2)')
    const download = p.waitForEvent('download')
    await click('.art-caption [download]')
    assert.match((await download).suggestedFilename(), /\.png$/i)
    await click('[data-tab=plans]')
    await open('.plan-card:first-child a')
    assert.match(await p.innerText('.plan-card:first-child h3'), /钥匙/)
    await click('.plan-card:first-child a')
    await open('.painting')
    assert.equal(generation().length, 3)
    assert.equal(count('paint'), 2)
    // 保存尚未返回时仍允许改题，旧需求不能被擅自提交给岗位。
    await click('[data-tab=create]')
    await p.fill('#request', '这条先保存')
    let allowSave
    const slow = new Promise((resolve) => {
      allowSave = resolve
    })
    await p.route(
      '**/api/save',
      async (r) => {
        await slow
        await r.continue()
      },
      { times: 1 },
    )
    const pending = p.waitForRequest('**/api/save')
    await click('.start-go')
    await pending
    await p.fill('#request', '还没写完的下一条需求')
    await p.locator('#request').press('Control+Enter')
    allowSave()
    await open('.start-error')
    assert.match(await p.innerText('.start-error'), /输入有变化/)
    assert.equal(await p.inputValue('#request'), '还没写完的下一条需求')
    assert.equal(generation().length, 3)

    // 切换到新的匿名空间，已失效的照片可移除，文字能单独导出。
    await p.goto(host + '/#plan/new')
    await p.fill('#editor [name=topic]', '这份方案需要重新附上照片')
    await p.setInputFiles('#editor .products-input', join(folder, 'sample.png'))
    await open('.inspect-product')
    await context.clearCookies()
    await p.evaluate(() => fetch('/api/info'))
    await act('save')
    await open('.material-recovery')
    assert.equal(await p.locator('[data-act=save-copy]').count(), 0)
    await act('export')
    await open('.export-body pre')
    assert.match(await p.innerText('.export-body pre'), /重新附上照片/)
    await act('close')
    await click('.remove-photo')
    await act('save')
    await saved()
    assert.match(await p.inputValue('[name=topic]'), /重新附上照片/)
    assert.equal(generation().length, 3)
    // 信息题只经过一次图形标注岗，在盲读前交稿。
    await click('[data-tab=create]')
    await p.fill('#request', '给店里画一张价目表')
    await p.selectOption('[name=ratio]', '3:4')
    await p.selectOption('[name=n]', '1')
    await click('.start-go')
    await open('.result-sheet')
    const paths = () => p.locator('.diagram [data-node]').evaluateAll((n) => n.map((b) => b.dataset.node))
    assert.deepEqual(await paths(), ['intake', 'sources', 'read', 'E5', 'blind-1', 'P1', 'rank'])
    await act('journey-all')
    assert.equal(
      await p.locator('.net-column:is([data-layer="1"],[data-layer="3"],[data-layer="4"]) .net-post').count(),
      16,
    )
    await click('[data-node=D1]')
    assert.match(await p.innerText('#role-detail'), /岗位职责/)
    await layout()
    await act('journey-all')
    await click('.from-start')
    const flow = []
    for (let i = 0; i < 9; i++) {
      flow.push(await p.getAttribute('.net-post[aria-pressed=true]', 'data-node'))
      if (!(await p.locator('.node-pager [aria-label^="下一步"]').count())) break
      await click('.node-pager [aria-label^="下一步"]')
    }
    assert.deepEqual(flow, await paths())
    assert.equal(generation().length, 4)
    assert.equal(count('paint'), 2)
    // 新一轮只在确认后提交，旧稿、匿名空间和阅读位置独立。
    const original = p.url()
    const keep = '保留色调，内容排成横向，不加 <script> 标签'
    await act('journey-again')
    assert.equal(await p.locator('#generate-form [name=draw]').isChecked(), false)
    await p.fill('[name=adjustment]', keep)
    await act('close')
    await closed()
    assert.equal(generation().length, 4)
    await act('journey-again')
    await p.fill('[name=adjustment]', keep)
    await p.selectOption('#generate-form [name=n]', '1')
    await confirm()
    await open('.round-note')
    await open('.result-sheet')
    const next = p.url()
    assert.notEqual(next, original)
    assert.equal(generation().length, 5)
    const alt = generation().at(-1)[1]
    assert.equal(alt.basedOn, alt.previous)
    assert.equal(alt.number, 1)
    assert.equal(alt.draw, false)
    assert.equal(alt.adjustment, keep)
    assert.equal(count('paint'), 2)
    assert((await p.innerText('.round-note')).includes(keep))
    assert((await p.innerText('.result-sheet')).includes('餐巾'))
    assert.equal(await p.locator('#run-history option').count(), 2)
    await layout()
    await click('[data-node=intake]')
    assert((await p.innerText('#role-detail')).includes(keep))
    await act('journey-again')
    assert.equal(await p.inputValue('[name=adjustment]'), keep)
    await act('close')
    await closed()
    await act('journey-brief')
    await act('journey-origin')
    await p.waitForURL(original)
    await open('.result-sheet')
    assert.equal(await p.locator('.round-note').count(), 0)
    assert(!(await p.innerText('.result-sheet')).includes('餐巾'))
    await p.selectOption('#run-history', alt.token)
    await p.waitForURL(next)
    await open('.round-note')
    await open('.result-sheet')
    assert.equal(generation().length, 5)
    console.log('从已选方向换个思路、保留原稿、回看画面偏好通过。')
    assert.deepEqual(errors, [])
    console.log('手稿历史、改题保护、素材失效恢复和说明题按真实分工回放通过。')
    console.log('从首页上传和调整主图、导入介绍、照片起稿、连同生图、校对、修改前后对比与下载原图通过。')
  } catch (error) {
    console.error((await p.locator('body').innerText()).slice(-580), errors)
    throw error
  } finally {
    await browser.close()
  }
}
main().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
