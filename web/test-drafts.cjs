const assert = require('node:assert/strict')

module.exports = async function drafts(browser, host) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 760 },
    isMobile: true,
    hasTouch: true,
  })
  context.setDefaultTimeout(6500)
  const errors = []
  context.on('page', (p) => p.on('pageerror', (e) => errors.push(e.message)))
  const act = (p, k) =>
    p
      .locator('[data-act="' + k + '"]:visible')
      .first()
      .click()
  const opened = (p) => p.locator('#editor').waitFor()
  const type = (p, value) => p.fill('#editor [name=topic]', value)
  const see = (p, text) =>
    p.waitForFunction((s) => document.querySelector('#save-state')?.innerText.includes(s), text)
  const tab = (p, key) => p.locator('[data-tab=' + key + ']').click()
  const plan = /#plan\/[a-f0-9]{32}$/
  const a = await context.newPage()
  try {
    await a.goto(host + '/#plans')
    await a.locator('#plan-list .empty').waitFor()
    assert.equal(await a.getByRole('button', { name: '新建方案' }).count(), 1)
    assert.equal(await a.locator('#plans-query:visible').count(), 0)
    await a.evaluate(() =>
      localStorage.setItem('ic.draft.new', JSON.stringify({ topic: '蓝天旧草稿', images: [], methods: [] })),
    )
    await a.reload()
    await a.locator('.local-draft').filter({ hasText: '蓝天旧草稿' }).waitFor()
    await act(a, 'new')
    await type(a, '跑鞋创作')
    const b = await context.newPage()
    await b.goto(a.url())
    await opened(b)
    assert.equal(await b.inputValue('[name=topic]'), '跑鞋创作')
    await type(a, '跑鞋创作·广场')
    await type(b, '跑鞋创作·草地')
    assert.notEqual(a.url(), b.url())
    await tab(b, 'plans')
    await b.waitForFunction(() => document.querySelectorAll('.local-draft').length === 3)
    await b.fill('#plans-query', '草地')
    await b.waitForFunction(() => document.querySelectorAll('.local-draft').length === 1)
    assert.match(await b.innerText('.local-draft'), /跑鞋创作·草地/)
    await act(b, 'remove-draft')
    await act(b, 'close')
    assert.equal(await b.locator('.local-draft').count(), 1)
    await act(b, 'remove-draft')
    await act(b, 'delete-draft')
    await b.locator('#plan-list .empty').waitFor()
    await act(b, 'reset-plans')
    await b.waitForFunction(() => document.querySelectorAll('.local-draft').length === 2)
    let unlock
    const pause = new Promise((resolve) => {
      unlock = resolve
    })
    await a.route(
      '**/api/save',
      async (route) => {
        const response = await route.fetch()
        await pause
        await route.fulfill({ response })
      },
      { times: 1 },
    )
    await act(a, 'save')
    await see(a, '正在保存')
    await type(a, '跑鞋创作·运动场')
    unlock()
    await a.waitForURL(plan)
    await see(a, '草稿已暂存')
    await a.reload()
    await opened(a)
    assert.equal(await a.inputValue('[name=topic]'), '跑鞋创作·运动场')
    await act(a, 'save')
    await see(a, '已保存')
    const original = a.url()
    await b.goto(original)
    await opened(b)
    await type(a, '新要求，插图上出现一双鞋')
    await act(a, 'save')
    await see(a, '已保存')
    await type(b, '另一份需求，蓝天与草地')
    await act(b, 'save')
    await act(b, 'save-copy')
    await b.waitForURL((url) => plan.test(url.href) && url.href !== original)
    await see(b, '已保存')
    assert.match(await b.inputValue('[name=topic]'), /另一份需求/)
    await a.reload()
    await opened(a)
    assert.match(await a.inputValue('[name=topic]'), /新要求/)
    await act(a, 'export')
    await act(a, 'share-options')
    await act(a, 'publish')
    await a.locator('#sharing input').waitFor()
    await act(a, 'close')
    await tab(a, 'plans')
    const shared = a.locator('.plan-card').filter({ hasText: '新要求' })
    await shared.locator('.share-state').waitFor()
    a.once('dialog', (dialog) => dialog.dismiss())
    await shared.locator('[data-act=archive]').click()
    await shared.locator('.share-state').waitFor()
    a.once('dialog', (dialog) => dialog.accept())
    await shared.locator('[data-act=archive]').click()
    await shared.waitFor({ state: 'detached' })
    await act(a, 'new')
    await type(a, '暂时没有 Cookie 仍能导出')
    await context.clearCookies()
    await act(a, 'save')
    await a.waitForFunction(() => document.querySelector('#toast').textContent.includes('Cookie'))
    await act(a, 'export')
    await a.locator('.export-body pre').waitFor()
    assert.match(await a.innerText('.export-body pre'), /没有 Cookie/)
    assert.deepEqual(errors, [])
    console.log('旧草稿保留、多窗口写入、慢网络、另存冲突、归档提示和禁用 Cookie 检查通过')
  } finally {
    await context.close()
  }
}
