import { $, escape as e, icon, panelClose, media, main, show, state } from './ui.js'

const linkTo = (key) => location.origin + location.pathname + '#share/' + key

export function delivery(result, link, changed) {
  const current = link && !changed
  const sharing = link
    ? `<label>只读链接<input readonly aria-label="只读链接" value="${e(linkTo(link.key))}"></label>
        <p>${current ? '对方能查看这份内容，也可以另存。' : '对方看到的仍是上次分享的内容。更新后沿用原链接。'}</p>
        <div class="share-actions">
          <button class="subtle" data-act="revoke">取消分享</button>
          <button class="btn plain" data-act="copy-share">复制链接</button>
          ${current ? '' : '<button class="btn light" data-act="publish">更新分享</button>'}
        </div>`
    : `<p>持有链接的人可以查看和另存这版方案。以后修改的内容不会自动分享。</p>
      <button class="btn light" data-act="publish">保存并生成只读链接</button>`
  show(
    `<div class="dialog-bar"><h2 id="panel-name">${result.complete ? '制作说明' : '创作简报'}</h2>${panelClose}</div>
      <div class="export-body">
        ${!result.complete ? '<p class="muted">主画面尚未填写，当前可导出需求和参考清单。</p>' : ''}
        ${result.notes.map((n) => `<div class="warning"><b>${e(n.title)}</b> · ${n.quotes.map((q) => e(q.text)).join('、')}<p>${e(n.advice)}</p></div>`).join('')}
        <pre class="prose">${e(result.prompt)}</pre>
        <section id="sharing" class="sharing" hidden>${sharing}</section>
      </div>
      <footer class="dialog-foot delivery-foot">
        <button class="subtle" data-act="share-options" aria-controls="sharing" aria-expanded="false">${icon('link', 16)} ${link ? '已分享' : '分享'}</button>
        <button class="btn plain" data-act="copy">${icon('copy', 16)} 复制</button>
        <button class="btn accent" data-act="download">${icon('download', 16)} 下载文本</button>
      </footer>`,
    'method-detail',
  )
  const input = $('#sharing input')
  if (input) input.addEventListener('click', () => input.select())
}
export function shareOptions() {
  const options = $('#sharing')
  options.hidden = !options.hidden
  $('[data-act=share-options]').setAttribute('aria-expanded', String(!options.hidden))
  if (!options.hidden) {
    options.scrollIntoView({ block: 'end' })
    $('input,button', options).focus({ preventScroll: true })
  }
}

export function sharedView(data) {
  const title = data.title || '分享的设计方案'
  document.title = title + ' · 图片知识库'
  const sections = [
    ['设计需求', data.topic],
    ['主画面', data.picture],
    ['主文案', data.line],
    ['构图与表现', data.design],
    ['制作前核对', data.confirm],
  ]
  main.innerHTML = `<article class="read-plan">
      <header><small>只读方案${data.ratio ? '　·　画幅 ' + e(data.ratio) : ''}</small>
        <h1>${e(title)}</h1>
      </header>
      ${sections
        .filter(([, v]) => v)
        .map(([k, v]) => `<section><h2>${k}</h2><p class="prose">${e(v)}</p></section>`)
        .join('')}
      ${
        data.references.length
          ? `<section><h2>参考图</h2><div class="read-images">${data.references
              .map(
                (p) =>
                  `<button data-act="photo" data-key="${e(p.id)}">${media(p, { eager: true })}<span>${e(p.title)}</span></button>`,
              )
              .join('')}</div></section>`
          : ''
      }
      ${
        data.methods.length
          ? `<section><h2>设计方法</h2>${data.methods
              .map((k) => state.named.get(k))
              .filter(Boolean)
              .map(
                (m) =>
                  `<button class="method-hint" data-act="method" data-key="${e(m.id)}"><b>${e(m.name)} ${icon('right', 15)}</b><span>${e(m.why)}</span></button>`,
              )
              .join('')}</section>`
          : ''
      }
      <footer>
        <button class="btn plain" data-act="print">打印</button>
        <button class="btn accent" data-act="save-shared">存到我的方案</button>
      </footer>
    </article>`
}
