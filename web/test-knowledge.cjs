// 两人可以对同一案例独立补充证据。不会把另一人的文字带进编辑表单。
const assert = require('node:assert/strict')
module.exports = async function contribute(browser, host, tag) {
  const pages = await Promise.all(
    [390, 1280].map((width) =>
      browser.newPage({
        viewport: { width, height: 800 },
        hasTouch: width < 600,
        isMobile: width < 600,
      }),
    ),
  )
  const action = (page, name) =>
    page
      .locator('[data-act="' + name + '"]')
      .first()
      .click()
  const address = host + '/#photo/pitt/ef5e548996aaeb4f'
  for (const p of pages) p.setDefaultTimeout(5500)
  try {
    for (const [i, p] of pages.entries()) {
      await p.goto(address)
      await action(p, 'edit-note')
      const note = p.locator('#note-form [name=insight]')
      assert.equal(await note.inputValue(), '')
      assert.equal(await p.locator('#note-form [name=title]').count(), 0)
      await note.fill(tag + i)
      await p.locator('#note-form footer [type=submit]').click()
      await p
        .locator('.observation')
        .filter({ hasText: tag + i })
        .waitFor()
      if (i === 1) assert.equal(await p.locator('.observation').filter({ hasText: tag }).count(), 2)
    }
    for (const [i, p] of pages.entries()) {
      await action(p, 'close')
      await p.locator('#categories [data-key=mine]').click()
      await p.waitForFunction(() => document.querySelectorAll('.photo-open').length === 1)
      await p.locator('.photo-open').first().click()
      await p.locator('.detail-scroll').waitFor()
      assert.equal(p.url(), address)
      await p.reload()
      await action(p, 'edit-note')
      assert.equal(await p.locator('#note-form [name=insight]').inputValue(), tag + i)
      await p.locator('.remove-note summary').click()
      await action(p, 'remove-observation')
      await p.locator('.detail-scroll').waitFor()
      assert.equal(await p.locator('.observation').filter({ hasText: tag }).count(), 1 - i)
    }
    const page = pages[0]
    await action(page, 'learn-from')
    await page.waitForFunction(() => document.querySelectorAll('#picked button').length === 1)
    await page.locator('.pick-photo[aria-pressed=false]').first().click()
    await page.locator('#pick-done').click()
    await page.locator('#compare').waitFor()
    assert.equal(await page.locator('#compare .learning-example').count(), 2)
    await page.locator('#compare input[name=subject]').first().fill('热茶')
    page.once('dialog', (dialog) => dialog.accept())
    await page.locator('#clear-study').click()
    await page.locator('#compare').waitFor({ state: 'detached' })
    assert.equal(await page.evaluate(() => localStorage.getItem('ic.learning')), null)
    console.log('多人补充、独立修改和移除观察、从图片提炼与清除草稿通过')
  } finally {
    for (const p of pages) await p.close()
  }
}
