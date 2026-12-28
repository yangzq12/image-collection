// 方案预览、确认页、复制和下载都以服务端整理的输入为准。只读案例使用离线归档。
import { $, $$, panel, api, show, icon, panelClose, copy, escape as e, options, toast, cut } from './ui.js'
import { asFile, textOf, nativeBlock, refs, nativeHint, galleryPreview } from './exchange.js'

function lookup(m, version = '') {
  const task = m.job?.token || ''
  const item = !version
    ? m.art
    : version === 'base'
      ? null
      : m.record.art.find((a) => a.token === version && a.number === m.selected && a.source === task)
  if (version && version !== 'base' && !item?.digest) throw new Error('这一版没有归档完整的请求。')
  const art = item?.digest ? item : null
  const query = art
    ? { id: m.record.id, art: art.token }
    : { id: m.record.id, source: task, number: m.selected, revision: m.record.revision }
  const key = m.demo || JSON.stringify(query)
  m.inputs ||= new Map()
  if (!m.inputs.has(key)) {
    const request = m.demo ? api('example/' + m.demo + '-inputs.json') : api('render-input', query)
    m.inputs.set(key, request)
    request.catch(() => m.inputs.delete(key))
  }
  return m.inputs.get(key).then((value) => {
    // 选择的是实际提交的那版。若输出图附加了图库参考，它会与方案起初的输入不同。
    const packet = !m.demo
      ? value
      : art
        ? Object.values(value).find((input) => input.digest === art.digest)
        : value[String(m.selected)]
    if (!packet || !packet.request || (art && packet.digest !== art.digest))
      throw new Error('本版输入与成图记录不一致，无法显示。')
    return { packet, query, art }
  })
}

async function transfer(packet, query) {
  const archive = packet.archive
  if (archive && /^(?:case|book|price)-(?:[123]|poster|revision)\.zip$/.test(archive)) {
    const a = document.createElement('a')
    a.href = '/api/example/' + archive
    a.download = '生图输入-' + packet.digest.slice(0, 8) + '.zip'
    a.click()
    return
  }
  const blob = await api('render-files', { ...query, digest: packet.digest })
  if (!(blob instanceof Blob)) throw new Error('无法下载输入包，请重试。')
  asFile(blob, '生图输入-' + packet.digest.slice(0, 8) + '.zip')
}

export function promptCard(m) {
  if (!m.job && m.art && !m.art.digest)
    return '<p class="team-note">此版手稿只保存了最初的制图说明，无法核对当时的完整请求。</p>'
  return `<section class="input-summary" aria-label="生图输入"><div class="input-title"><h3>生图输入</h3>
     <small>正在核对提示词与附件…</small></div></section>`
}
function facts(packet, art) {
  const n = packet.images.length
  return [
    art ? (art.ready ? '此版已提交' : '此版已保存') : '可直接提交',
    packet.ratio,
    n ? n + ' 张参考图' : '无图片附件',
  ]
    .filter(Boolean)
    .join(' · ')
}

export function previewInput(m) {
  const target = $('.input-summary')
  if (!target) return
  lookup(m)
    .then(({ packet: p, art }) => {
      if (!target.isConnected) return
      const excerpt =
        p.sections.find((r) => r.key === 'layout') || p.sections.find((r) => r.key === 'manuscript')
      target.innerHTML = `<div class="input-title">
       <h3>生图输入</h3><small>${e(m.art && !art ? '旧稿重整 · 未保存当时的完整输入' : facts(p, art))}</small></div>
       <div class="input-peek">${refs(p, art?.token, true)}
       <p>${e(cut(excerpt?.text || textOf(p), 106))}</p></div>
       <div class="input-links">
       <button type="button" class="text-link read-prompt" data-act="journey-input">查看完整输入 ${icon('right', 14)}</button>
       <button type="button" class="subtle" data-act="journey-copy">${icon('copy', 15)}复制提示词</button>
       <button type="button" class="subtle" data-act="journey-zip">${icon('download', 15)}下载输入包</button></div>`
    })
    .catch((err) => {
      if (target.isConnected)
        target.innerHTML = `<div class="input-title"><h3>生图输入</h3><small>${e(err.message)}</small>
      <button type="button" class="text-link" data-act="journey-input">重试</button></div>`
    })
}

const help = '输入包包含完整提示词、请求字段和本次所有图片附件。单独复制只带文字。'
const buttons = (
  accent = 'accent',
) => `<button type="button" class="btn plain" data-send="copy">${icon('copy', 16)}复制提示词</button>
   <button type="button" class="btn ${accent}" data-send="download">${icon('download', 16)}下载输入包</button>`

function attachTools(container, getValue) {
  for (const btn of $$('[data-send]', container)) {
    btn.onclick = async () => {
      if (btn.disabled) return
      const current = getValue()
      if (!current) return
      const { packet, query } = current
      btn.disabled = true
      try {
        if (btn.dataset.send === 'copy') await copy(textOf(packet), btn)
        else await transfer(packet, query)
      } catch (err) {
        toast(err.message)
      } finally {
        if (btn.isConnected && getValue()) btn.disabled = false
      }
    }
  }
}

function formatted(p) {
  return `<div class="render-paragraphs">${p.sections
    .map(
      (r) => `<div class="render-line"><h4>${e(r.title)}</h4>
    <p>${e(r.text)}</p></div>`,
    )
    .join('')}</div>`
}
function raw(p) {
  return `<details class="expander"><summary>请求字段与附件校验 ${icon('down', 16)}</summary>${nativeHint}
        ${nativeBlock({ version: p.version, digest: p.digest, ratio: p.ratio, request: p.request, images: p.images, policy: p.policy }, 'Codex 生图输入')}</details>`
}

export async function inputAction(m, btn) {
  const { act, key } = btn.dataset
  const selected = m.selected
  const preview = await lookup(m, key)
  if (!btn.isConnected || m.selected !== selected) return
  const { packet: p, query, art } = preview
  if (act === 'journey-copy') return copy(textOf(p), btn)
  if (act === 'journey-zip') return transfer(p, query)
  const list = m.record.art.filter((a) => a.number === selected && a.source === (m.job?.token || '') && a.ready)
  const edition =
    art?.ready && list.length > 1
      ? '第 ' + (list.length - list.findIndex((a) => a.token === art.token)) + ' 版'
      : ''
  const label = [
    selected ? '方向 ' + selected : '手稿',
    key === 'base' ? '未加图库参考的方案输入' : edition,
    facts(p, art),
  ]
    .filter(Boolean)
    .join(' · ')
  const previous = art?.parent && list.find((a) => a.token === art.parent && a.digest)
  const returnToCurrent = key && m.art?.digest && m.art.token !== art?.token
  const compose = m.job?.network.calls.some((c) => c.stage === '统稿' && c.path === selected)
  const links = [
    previous
      ? `<button type="button" class="text-link" data-act="journey-input" data-key="${e(previous.token)}">${icon('back', 14)}修改前的输入</button>`
      : '',
    art && compose && !art.parent && p.images.some((im) => im.kind === 'guide')
      ? '<button type="button" class="text-link" data-act="journey-input" data-key="base">加参考图前的输入</button>'
      : '',
    returnToCurrent
      ? `<button type="button" class="text-link" data-act="journey-input">回到当前版 ${icon('next', 14)}</button>`
      : '',
    compose
      ? '<button type="button" class="text-link" data-act="journey-log" data-key="compose">统稿记录</button>'
      : '',
    art?.ready
      ? `<button type="button" class="text-link" data-act="journey-log" data-key="paint" data-art="${e(art.token)}">该版生图记录</button>`
      : '',
  ].join('')
  show(
    `<div class="dialog-bar inspector-bar"><h2 id="panel-name">生图输入</h2>${panelClose}</div>
    <div class="packet-content">
     <div class="packet-intro"><b>${e(label)}</b>
     <p>${help}</p>
     ${links ? `<div class="packet-links">${links}</div>` : ''}</div>
     ${p.images.length ? `<h3>图片附件 <small>按实际图序排列</small></h3>${refs(p, art?.token)}` : ''}
     <h3>完整提示词 <small>${textOf(p).length.toLocaleString('zh-CN')} 字符</small></h3>
     ${formatted(p)}${raw(p)}
    </div>
    <div class="dialog-foot">${buttons()}</div>`,
    'input-dialog',
  )
  attachTools(panel, () => ({ packet: p, query }))
}

function available(p) {
  if (!p.available.length) return ''
  return `<details class="choose-references expander">
     <summary>图库参考 <small>可选，最多两张</small>${icon('down', 15)}</summary>
     <p>${p.available.some((item) => item.saved) ? '已沿用上次指定的参考图。可更改用途，或选「不发送」取消。' : '仅发送选定的图片。'}图库案例只借鉴所选特征，主体与文字以你的资料为准。</p>
     <div class="guide-list">${p.available
       .map(
         (item, i) => `<div class="guide-row">
       <a href="${e(galleryPreview(item, true))}" target="_blank" rel="noopener noreferrer"><img src="${e(galleryPreview(item))}" loading="lazy" alt="查看参考图 ${i + 1}"></a>
       <b>${item.saved ? '<small>上次参考</small> ' : ''}${e(cut(item.title, 34))}</b>
       <select data-guide="${e(item.id)}" aria-label="参考图 ${i + 1} 的用途">${options([['', '不发送'], ...Object.entries(p.uses)], item.saved?.use || '')}</select>
       </div>`,
       )
       .join('')}</div>
    </details>`
}

export function paintPreview() {
  return `<div class="paint-packet">
      <div class="paint-available"></div>
      <div class="preview-status" aria-live="polite">正在准备生图输入…</div>
      <div class="paint-pictures"></div>
      <details class="paint-details print-preview" hidden>
        <summary>查看完整生图提示词 ${icon('down', 15)}</summary><pre></pre>
      </details>
      <div class="paint-handoff" hidden>${buttons('plain')}</div></div>`
}

// 一个表单只允许提交最近一次核对通过的输入。修改备注或参考用途后，旧响应必须失效。
export function connectPreview(form, base) {
  const box = $('.paint-packet', form),
    text = $('.print-preview', box),
    actions = $('.paint-handoff', box),
    ready = $('.preview-status', box),
    area = $('.paint-available', box),
    photos = $('.paint-pictures', box)
  const submit = $('[type=submit]', form),
    error = $('.paint-error', form)
  const note = form.elements.note
  let timer,
    controller,
    last = null,
    built = false
  const guides = () =>
    $$('[data-guide]', area)
      .filter((s) => s.value)
      .map((s) => ({ id: s.dataset.guide, use: s.value }))
  const chosen = () => ({ ...base, note: note.value.trim(), guides: guides() })
  const matches = () => last && JSON.stringify(last.query) === JSON.stringify(chosen())
  const valid = () => !!matches() && (!base.parent || !!note.value.trim())
  function sync() {
    const busy = form.dataset.busy
    submit.disabled = !!busy || !valid()
    for (const b of $$('[data-send]', box)) b.disabled = !!busy || !matches()
    const chosenCount = guides().length
    for (const s of $$('[data-guide]', area)) s.disabled = !!busy || (!s.value && chosenCount >= 2)
    const label = $('summary small', area)
    if (label) label.textContent = chosenCount ? '已选 ' + chosenCount + ' 张，可更改' : '可选，最多两张'
    note.readOnly = !!busy
  }
  function changed(now = false) {
    controller?.abort()
    clearTimeout(timer)
    last = null
    sync()
    error.hidden = true
    text.hidden = true
    $('pre', text).textContent = ''
    actions.hidden = true
    ready.textContent = '正在核对提示词与图片…'
    if (now) run()
    else timer = setTimeout(run, 240)
  }
  async function run() {
    if (!form.isConnected || !panel.open) return
    const ticket = (controller = new AbortController())
    const query = chosen()
    try {
      const packet = await api('render-input', query, ticket.signal)
      if (ticket !== controller || !form.isConnected || !panel.open) return
      if (!built) {
        area.innerHTML = available(packet)
        built = true
        for (const option of $$('[data-guide]', area)) {
          option.onchange = () => changed(true)
        }
      }
      last = { packet, query }
      if (!matches()) return changed(true)
      ready.textContent =
        '生图输入 · ' +
        [
          packet.ratio,
          packet.images.length ? packet.images.length + ' 张参考图' : '无图片附件',
          textOf(packet).length.toLocaleString('zh-CN') + ' 字符',
        ]
          .filter(Boolean)
          .join(' · ')
      photos.innerHTML = refs(packet)
      text.hidden = false
      $('pre', text).textContent = textOf(packet)
      actions.hidden = false
      sync()
    } catch (err) {
      if (ticket !== controller || err.name === 'AbortError' || !form.isConnected) return
      ready.innerHTML = `暂时无法核对输入。${e(err.message)} <button type="button" class="text-link">重试</button>`
      $('button', ready).onclick = () => changed(true)
      photos.innerHTML = ''
    }
  }
  attachTools(box, () => (matches() ? last : null))
  note.addEventListener('input', () => changed())
  panel.addEventListener(
    'close',
    () => {
      clearTimeout(timer)
      controller?.abort()
    },
    { once: true },
  )
  changed(true)
  return {
    current() {
      if (!valid()) {
        changed(true)
        return null
      }
      return { ...last.query, digest: last.packet.digest }
    },
    sync,
    refresh: () => changed(true),
  }
}
