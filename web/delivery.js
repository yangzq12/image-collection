import {
  $,
  escape as e,
  icon,
  iconBtn,
  panel,
  panelClose,
  media,
  main,
  show,
  state,
  close,
  encode,
} from './ui.js'

const address = (path) => location.origin + location.pathname + '#' + encode(path)
const localAddress = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
const controls = {
  原始需求: ['topic', '设计需求'],
  画面: ['picture', '主画面'],
  主文案: ['line', '主文案'],
  主要的一句字: ['line', '主文案'],
  构图与表现: ['design', '构图与表现'],
  制作前核对: ['confirm', '制作前核对'],
}
function issue(note) {
  const links = note.quotes
    .map((q) => {
      const target = controls[q.field]
      const label = q.original ? q.text + '（资料中为' + q.original + '）' : q.text
      if (!target) return `<span>${e(label)}</span>`
      return `<button type="button" data-act="fix" data-key="${target[0]}" data-quote="${e(q.text)}">${target[1]} · ${e(label)} ${icon('next', 13)}</button>`
    })
    .join('')
  return `<section class="warning">
    <b>${e(note.title)}</b><p>${e(note.advice)}</p>
    <div class="issue-fields">${links}${note.more ? `<span>另有 ${note.more} 处</span>` : ''}</div>
  </section>`
}
export function fixIssue(name, quote) {
  const field = $('#editor')?.elements.namedItem(name)
  if (!field?.focus) return
  close()
  const extra = field.closest('details')
  if (extra) extra.open = true
  field.focus({ preventScroll: true })
  if (quote) {
    const start = field.value.indexOf(quote)
    if (start >= 0) field.setSelectionRange(start, start + quote.length)
  }
  field.scrollIntoView({ block: 'center' })
}

function imageList(data) {
  const byKey = new Map(data.references.map((p) => [p.id, p]))
  return data.images.map((k) => byKey.get(k)).filter(Boolean)
}
function methodList(data) {
  return data.methods.map((k) => state.named.get(k)).filter(Boolean)
}

export function exportText(result, data) {
  // 只补全系统附带的链接。需求、文案、制作说明里的 # 字符保持原样。
  const start = (data.title?.trim() ? data.title.trim().length + 2 : 0) + result.instructions.length
  const appendix = result.prompt.slice(start)
  const labels = new Set([...data.images.map((k) => 'photo/' + k), ...data.methods.map((k) => 'method/' + k)])
  return (
    result.prompt.slice(0, start) +
    appendix.replace(/^#([a-zA-Z0-9/-]+)$/gm, (line, ref) => (labels.has(ref) ? address(ref) : line))
  )
}

function sources(data) {
  const pics = imageList(data)
    .map(
      (
        p,
      ) => `<a href="#photo/${encode(p.id)}" target="_blank" rel="noopener" title="在新标签页打开，${e(p.title)}">
    ${media(p, { eager: true })}<span>${e(p.title)}</span></a>`,
    )
    .join('')
  const methods = methodList(data)
    .map(
      (m) =>
        `<a class="doc-method" href="#method/${encode(m.id)}" target="_blank" rel="noopener">${e(m.name)} ${icon('right', 13)}</a>`,
    )
    .join('')
  return `${pics ? `<h3>参考图</h3><div class="read-images">${pics}</div>` : ''}
    ${methods ? `<h3>设计方法</h3><div class="doc-links">${methods}</div>` : ''}`
}
function sharePanel(link, changed) {
  const current = link && !changed
  const controls = link
    ? `<label>只读链接<input readonly aria-label="只读链接" value="${e(address('share/' + link.key))}"></label>
      <p>${current ? '对方能查看这份内容，也可以另存。' : '对方看到的仍是上次分享的内容。更新后沿用原链接。'}</p>
      <div class="share-actions">
        <button class="subtle" data-act="revoke">取消分享</button>
        <button class="btn plain" data-act="copy-share">复制链接</button>
        ${current ? '' : '<button class="btn light" data-act="publish">更新分享</button>'}
      </div>`
    : `<p>持有链接的人可以查看和另存这版方案的文字、图库参考和方法。素材照片、原始介绍、成图和后续修改不会自动分享。</p>
      <button class="btn light" data-act="publish">保存并生成只读链接</button>`
  return `<section id="sharing" class="sharing" hidden>${controls}
    ${localAddress ? '<small>当前是本机地址。跨设备分享时，请从可访问的内网地址打开本站。</small>' : ''}</section>`
}
export function delivery(result, data, { link, changed, canShare = true }) {
  const attachments = sources(data)
  const heading = result.complete ? '制作说明' : '创作简报'
  show(
    `<div class="dialog-bar"><h2 id="panel-name">${heading}</h2>
       ${iconBtn('print', '打印或存为 PDF', 'print-plan')}${panelClose}</div>
    <div class="export-body">
      ${result.complete ? '' : `<p class="muted">现在可以交付需求和参考清单。<button class="text-link" data-act="fix" data-key="picture">补充主画面 ${icon('next', 14)}</button></p>`}
      ${result.notes.map(issue).join('')}
      ${data.title ? `<h3 class="doc-title">${e(data.title)}</h3>` : ''}
      <pre class="prose">${e(result.instructions)}</pre>
      ${attachments ? `<div class="doc-sources">${attachments}<small>下载文本会附上站内链接。复制只包含上方说明。</small></div>` : ''}
      ${canShare ? sharePanel(link, changed) : ''}
    </div>
    <footer class="dialog-foot delivery-foot">
      ${canShare ? `<button class="subtle" data-act="share-options" aria-controls="sharing" aria-expanded="false">${icon('link', 16)} ${link ? '已分享' : '分享'}</button>` : ''}
      <button class="btn plain" data-act="copy">${icon('copy', 16)} 复制说明</button>
      <button class="btn accent" data-act="download">${icon('download', 16)} 下载文本</button>
    </footer>`,
    'method-detail delivery',
  )
  const input = $('#sharing input')
  if (input) input.onclick = () => input.select()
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

function paper(data, shared) {
  const sections = [
    ['设计需求', data.topic],
    ['主画面', data.picture],
    ['主文案', data.line],
    ['构图与表现', data.design],
    ['制作前核对', data.confirm],
  ]
  const photos = imageList(data)
  const methods = methodList(data)
  const label = data.picture ? '制作说明' : '创作简报'
  return `<header><small>${shared ? '只读方案' : label}${data.ratio ? '　·　画幅 ' + e(data.ratio) : ''}</small>
    ${data.title ? `<h1>${e(data.title)}</h1>` : shared ? `<h1>${label}</h1>` : ''}</header>
    ${sections
      .filter(([, v]) => v)
      .map(([k, v]) => `<section><h2>${k}</h2><p class="prose">${e(v)}</p></section>`)
      .join('')}
    ${
      photos.length
        ? `<section><h2>参考图</h2><div class="read-images">${photos
            .map(
              (p) =>
                `<button data-act="photo" data-key="${e(p.id)}">${media(p, { eager: true })}<span>${e(p.title)}</span></button>`,
            )
            .join('')}</div></section>`
        : ''
    }
    ${
      methods.length
        ? `<section><h2>设计方法</h2>${methods
            .map(
              (m) =>
                `<button class="method-hint" data-act="method" data-key="${e(m.id)}"><b>${e(m.name)} ${icon('right', 15)}</b><span>${e(m.why)}</span></button>`,
            )
            .join('')}</section>`
        : ''
    }`
}
export function sharedView(data) {
  document.title = (data.title || '分享的设计方案') + ' · 图片知识库'
  main.innerHTML = `<article class="read-plan">${paper(data, true)}
    <footer>
      <button class="btn plain" data-act="print">${icon('print', 16)} 打印</button>
      <button class="btn accent" data-act="save-shared">存到我的方案</button>
    </footer>
  </article>`
}
export function preparePrint(data) {
  if ($('#print-document')) return $('#print-document')
  const area = document.createElement('article')
  area.className = 'read-plan'
  area.id = 'print-document'
  area.innerHTML = paper(data, false)
  document.body.append(area)
  return area
}
export async function printPlan(data) {
  const area = preparePrint(data)
  try {
    await Promise.all([...area.querySelectorAll('img')].map((img) => img.decode().catch(() => {})))
    if (panel.open && panel.classList.contains('delivery')) window.print()
  } finally {
    area.remove()
  }
}
