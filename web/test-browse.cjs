// 浏览、恢复现场和跨类别选用收藏。只在隔离的浏览器中执行。
const assert = require('node:assert/strict')

module.exports = async function browse(browser, host) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  page.setDefaultTimeout(6500)
  const errors = []
  page.on('pageerror', (err) => errors.push(err.message))
  const find = (sel) => page.locator(sel)
  const click = (sel) => find(sel).first().click()
  const visible = (sel) => find(sel).first().waitFor()
  const act = (k) => click('[data-act=' + k + ']')
  try {
    await page.goto(host)
    await page.fill('#query', 'absent778812xy')
    await page.press('#query', 'Enter')
    await visible('#listing .empty')
    assert.equal(await page.evaluate(() => document.activeElement.id), 'query')
    await page.fill('#query', '不要出现价格和优惠')
    await visible('#summary .excluded')
    assert.match(await page.innerText('#summary'), /按文字记录排除「价格、优惠」/)
    assert.equal(await find('.related-method, [data-act=brief]').count(), 0)
    assert.ok(await find('.photo-card').count())
    await page.fill('#query', '汽车')
    await page.press('#query', 'Enter')
    await page.waitForFunction(
      () =>
        history.state?.browse?.current?.query === '汽车' &&
        document.activeElement === document.querySelector('#listing .photo-open'),
    )
    await act('more')
    await page.waitForFunction(() => document.querySelectorAll('.photo-card').length > 36)
    const target = find('#wall .photo-open').nth(37)
    await target.click()
    await visible('.detail-scroll')
    const anchor = page.url()
    const start = await page.evaluate(() => [scrollY, document.querySelectorAll('.photo-card').length])
    assert.ok(start[0] > 0)
    await page.reload()
    await visible('.detail-scroll')
    assert.equal(page.url(), anchor)
    await page.keyboard.press('ArrowLeft')
    await page.waitForFunction((url) => location.href !== url, anchor)
    await page.goBack()
    await find('dialog[open]').waitFor({ state: 'detached' })
    for (const from of ['详情', '方法']) {
      if (from === '方法') {
        await click('[data-tab=methods]')
        await visible('.method-card')
        await page.goBack()
      }
      await page.waitForFunction(
        ([y, n]) => document.querySelectorAll('.photo-card').length === n && Math.abs(scrollY - y) < 12,
        start,
      )
      assert.equal(await page.inputValue('#query'), '汽车', from)
    }
    await page.goto(host + '/#home')
    await visible('.photo-card')
    await click('#wall .heart')
    await find('#wall .heart').nth(1).click()
    await click('[data-tab=methods]')
    await click('.method-card .heart')
    await click('[data-tab=saved]')
    await visible('.photo-card')
    await act('pick-saved')
    await click('.photo-open')
    await find('.photo-open').nth(1).click()
    await visible('[data-act=learn-saved]')
    await click('[data-act=saved-tab][data-key=method]')
    await click('.method-card > button')
    assert.match(await page.innerText('#selection'), /2 张图 · 1 种方法/)
    await act('batch')
    await visible('#editor')
    assert.equal(await find('.chosen-image').count(), 2)
    assert.equal(await find('#editor [name=methods]').count(), 1)
    await page.fill('[name=topic]', '给年轻人做一张轻盈跑鞋海报')
    await act('selector')
    await visible('.pick-photo')
    assert.match(await find('.pick-photo').first().innerText(), /跑鞋/)
    await click('.pick-photo')
    await page.fill('#select-q', '冰淇淋')
    await page.waitForFunction(() => document.querySelector('.pick-photo')?.innerText.includes('冰淇淋'))
    assert.equal(await find('#picked button').count(), 3)
    await click('#pick-done')
    assert.equal(await find('.chosen-image').count(), 3)
    await click('.chosen-image [data-act=photo]')
    await visible('.detail-scroll')
    await page.goBack()
    await find('dialog[open]').waitFor({ state: 'detached' })
    assert.match(await page.inputValue('[name=topic]'), /轻盈跑鞋/)
    assert.equal(await find('.chosen-image').count(), 3)
    assert.deepEqual(errors, [])
    console.log('手机端翻页、返回、刷新、收藏组合和跨搜索选图通过')
  } finally {
    await page.close()
  }
}
