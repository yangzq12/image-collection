// 由 test_writing.py 启动。只允许连接临时样本站点，所有步骤均为手写样本。
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const port = Number(process.argv[2])
assert(Number.isInteger(port) && port > 1024 && port < 65536 && ![3395, 13395].includes(port))
const host = 'http://127.0.0.1:' + port

async function main() {
  const info = await (await fetch(host + '/api/info', { redirect: 'error' })).json()
  assert.equal(info.model, 'offline-writing-example')
  const browser = await chromium.launch()
  const p = await browser.newPage({ viewport: { width: 360, height: 740 }, hasTouch: true })
  p.setDefaultTimeout(8900)
  const errors = [],
    submitted = []
  p.on('pageerror', (err) => errors.push(err.message))
  p.on('request', (req) => {
    assert.equal(new URL(req.url()).origin, host)
    if (req.method() === 'POST') submitted.push([new URL(req.url()).pathname, req.postDataJSON()])
  })
  const select = (s) => p.locator(s).first()
  const click = (s) => select(s).click()
  const act = (a) => click('[data-act="' + a + '"]:visible')
  const open = (s) => select(s).waitFor()
  const closed = () => p.locator('dialog[open]').waitFor({ state: 'detached' })
  const confirm = () => click('#paid-form [type=submit]')
  const paid = () => submitted.filter(([path, data]) => path === '/api/generate' || data.paid)
  try {
    await p.goto(host + '/#plan/new')
    const topic = '写作检查，失物招领找钥匙海报'
    await p.fill('[name=topic]', topic)
    await p.selectOption('[name=ratio]', '3:4')
    await p.fill('[name=picture]', '只留在我的手稿')
    await act('generate')
    await open('#paid-form')
    assert.equal(await p.inputValue('#paid-form [name=n]'), '1')
    assert.match(await p.innerText('.writing-topic'), /3:4/)
    assert(!(await p.innerText('#paid-form')).includes('只留在我的手稿'))
    await click('#paid-form [data-act=close]')
    await closed()
    assert.equal(submitted.filter(([s]) => s === '/api/save').length, 0)
    assert.equal(paid().length, 0)
    // 即使点击了确认，若在保存阶段关掉对话框，也只保存手稿。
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
    await p.locator('[data-act=save]').first().waitFor({ state: 'hidden' })
    assert.equal(submitted.filter(([s]) => s === '/api/save').length, 1)
    assert.equal(paid().length, 0)
    await act('generate')
    await p.selectOption('#paid-form [name=n]', '3')
    await confirm()
    await open('#progress [data-act=stop]')
    await act('stop')
    await open('[data-act=retry]')
    assert.equal(paid().length, 1)
    assert.equal(paid()[0][1].n, 3)
    await act('retry')
    await open('#paid-form')
    await p.keyboard.press('Escape')
    await closed()
    assert.equal(paid().length, 1)
    await act('retry')
    await confirm()
    await open('#progress [data-act=read-run]')
    assert.equal(paid().length, 2)
    assert.equal(paid()[1][1].action, 'retry')
    assert.equal(paid()[1][1].token, paid()[0][1].token)
    await act('read-run')
    await open('.result')
    assert.equal(await p.locator('.result').count(), 3)
    assert.match(await p.innerText('.export-body .brief-data'), /3:4/)
    await act('adopt')
    await act('back-results')
    await open('.result')
    assert.equal(await p.inputValue('[name=picture]'), '只留在我的手稿')
    await act('adopt')
    await act('confirm-adopt')
    await closed()
    const picture = await p.inputValue('[name=picture]')
    assert.match(picture, /钥匙/)
    assert.equal(await p.inputValue('[name=topic]'), topic)
    await act('read-run')
    await click('[data-act=adopt][data-key="0"]')
    await closed()
    assert.equal(await p.inputValue('[name=picture]'), picture)
    await p.selectOption('[name=ratio]', '16:9')
    await act('save')
    await p.locator('[data-act=save]').first().waitFor({ state: 'hidden' })
    await act('read-run')
    await open('.warning')
    assert.match(await select('.warning').innerText(), /已变化/)
    assert.equal(await p.locator('[data-act=adopt]').count(), 0)
    assert.equal(paid().length, 2)
    assert.deepEqual(errors, [])
    console.log('手写样本验收通过。确认与取消、停止与续写、比较三稿、采用与撤回、改变画幅后保护原稿。')
  } catch (error) {
    console.error((await p.locator('body').innerText()).slice(-440), errors)
    throw error
  } finally {
    await browser.close()
  }
}
main().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
