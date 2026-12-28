// 同一浏览器的两个标签页共享收藏，保留各自的阅读位置和已选项。
const assert = require('node:assert/strict')

module.exports = async function favorites(browser, host) {
  const context = await browser.newContext({ viewport: { width: 950, height: 740 } })
  context.setDefaultTimeout(7500)
  const list = await context.newPage(),
    second = await context.newPage()
  const errors = []
  for (const page of [list, second]) page.on('pageerror', (error) => errors.push(error.message))
  const photos = list.locator('#wall .photo-open')
  const click = (s) => list.locator(s).first().click()
  const count = (n) =>
    list.waitForFunction((n) => document.querySelectorAll('#wall .photo-open').length === n, n)
  const write = (keys) =>
    second.evaluate((keys) => localStorage.setItem('ic.saved.image', JSON.stringify(keys)), keys)
  try {
    await list.goto(host + '/#home')
    await count(36)
    await click('[data-act=more]')
    await count(72)
    await photos.nth(48).scrollIntoViewIfNeeded()
    const y = await list.evaluate(() => scrollY)
    assert.ok(y > 0)
    const keys = await photos.evaluateAll((items) => items.map((button) => button.dataset.key))
    await second.goto(host + '/#home')
    let refreshed = 0
    list.on('request', (req) => {
      if (req.url().endsWith('/api/search')) refreshed++
    })
    await second.locator('#wall .heart').first().click()
    await list.bringToFront()
    await list.locator('#wall .heart[aria-pressed=true]').first().waitFor()
    assert.equal(refreshed, 0)
    assert.equal(await photos.count(), 72)
    assert.ok(Math.abs(y - (await list.evaluate(() => scrollY))) < 10)
    await write(keys.slice(0, 48))
    await list.waitForFunction(() => document.querySelectorAll('#wall .heart[aria-pressed=true]').length === 48)
    await click('[data-tab=saved]')
    await count(36)
    await click('[data-act=pick-saved]')
    await photos.nth(0).click()
    await photos.nth(1).click()
    await list.locator('[data-act=learn-saved]').waitFor()
    await write(keys.slice(1, 48))
    await list.locator('[data-act=learn-saved]').waitFor({ state: 'detached' })
    await list.waitForFunction((key) => document.querySelector('.photo-open')?.dataset.key === key, keys[1])
    assert.match(await list.innerText('#selection'), /1 张图/)
    assert.equal(await photos.nth(0).getAttribute('aria-pressed'), 'true')
    await click('#selection [data-act=pick-saved]')
    await photos.nth(35).click()
    await click('dialog .heart')
    await list.keyboard.press('ArrowRight')
    await list.waitForFunction((k) => document.querySelector('dialog .heart')?.dataset.key === k, keys[37])
    await list.keyboard.press('Escape')
    await count(46)
    assert.equal(await photos.nth(35).getAttribute('data-key'), keys[37])
    await write({ bad: '旧的收藏数据' })
    await list.locator('#listing .empty').waitFor()
    assert.deepEqual(errors, [])
    console.log('多标签页收藏、勾选同步及取消收藏后跨页浏览通过')
  } finally {
    await context.close()
  }
}
