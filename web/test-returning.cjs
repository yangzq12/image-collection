// 一位多次使用平台的创作者可以继续整理早期方案。只使用预发布库。
const assert = require('node:assert/strict')

module.exports = async function returning(browser, host) {
  assert.equal(host, 'http://127.0.0.1:13395')
  const p = await browser.newPage({ viewport: { width: 375, height: 740 }, isMobile: true, hasTouch: true })
  const errors = []
  p.on('pageerror', (e) => errors.push(e.message))
  p.setDefaultTimeout(7000)
  const first = (s) => p.locator(s).first()
  const click = (s) => first(s).click()
  const wait = (s) => first(s).waitFor()
  const act = (k) => click('[data-act="' + k + '"]:visible')
  try {
    await p.goto(host + '/#home')
    await wait('.photo-open')
    const old = await p.evaluate(async () => {
      const headers = { 'X-Image-Library': '1', 'Content-Type': 'application/json', 'X-Image-Browser': '1' }
      const info = await (await fetch('/api/info')).json()
      if (info.codex !== false || info.imageApi?.ready !== false || location.port !== '13395')
        throw new Error('需隔离站点')
      let first
      for (let j = 0; j < 26; j++) {
        const response = await fetch('/api/save', {
          method: 'POST',
          headers,
          body: JSON.stringify({
            topic: j ? '轮次' + j : '旧委托，给家乡的信',
            title: j ? '早春系列 ' + j : '一封家书',
          }),
        })
        if (!response.ok) throw new Error('写入验收方案失败')
        if (!j) first = (await response.json()).id
      }
      return first
    })
    await click('.photo-open')
    await act('use-image')
    await wait('#older-plans')
    assert.equal(await p.locator('.choose-item').count(), 24)
    await click('#older-plans')
    await wait('[data-act=attach-to][data-key="' + old + '"]')
    assert.equal(await p.locator('.choose-item').count(), 26)
    await p.fill('#destination-query', '早春')
    await p.fill('#destination-query', '家乡')
    await wait('[data-act=attach-to][data-key="' + old + '"]')
    assert.equal(await p.locator('.choose-item').count(), 1)
    assert.match(await p.innerText('.choose-item'), /一封家书/)
    await click('.choose-item')
    await wait('.chosen-image')
    assert(p.url().endsWith(old))
    assert.equal(await p.inputValue('[name=topic]'), '旧委托，给家乡的信')
    assert.equal(await p.locator('.chosen-image').count(), 1)
    await act('save')
    await first('[data-act=save]').waitFor({ state: 'hidden' })
    await p.reload()
    await wait('.chosen-image')
    await click('[data-tab=plans]')
    await wait('.plan-card')
    await p.fill('#plans-query', '早春')
    await p.waitForFunction(() => history.state?.browse?.query === '早春')
    await act('load-plans')
    await p.waitForFunction(() => document.querySelectorAll('.plan-card').length === 25)
    const last = p.locator('.plan-card a').last()
    await last.scrollIntoViewIfNeeded()
    const y = await p.evaluate(() => scrollY)
    assert(y > 0)
    const position = () =>
      p.waitForFunction(
        (top) =>
          document.querySelectorAll('.plan-card').length === 25 &&
          document.querySelector('#plans-query')?.value === '早春' &&
          Math.abs(scrollY - top) < 14,
        y,
      )
    await last.click()
    await wait('#editor')
    await click('.plan-toolbar a')
    await position()
    await p.reload()
    await position()
    await last.click()
    await wait('#editor')
    await p.goBack()
    await position()
    await click('[data-tab=home]')
    await wait('.photo-open')
    await click('[data-tab=plans]')
    await wait('.plan-card')
    assert.equal(await p.inputValue('#plans-query'), '')
    assert.deepEqual(errors, [])
    console.log('跨页整理旧方案、搜索与加入参考、保存、返回及刷新恢复通过')
  } finally {
    await p.close()
  }
}
