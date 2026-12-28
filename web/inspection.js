// 对照原始素材和任意成图。只在用户打开大图时读取原文件，放大查看不改变图片和下载内容。
import { $, $$, show, panel, panelClose, icon, escape as e } from './ui.js'

const steps = [1, 1.5, 2, 3, 4, 6]
const clamp = (n) => Math.max(0, Math.min(1, n))

function frame(caption) {
  return `<figure>
    <div class="art-port" tabindex="0" role="region" aria-label="${e(caption)}，可用方向键移动放大的图片"></div>
    <figcaption>${e(caption)}</figcaption>
  </figure>`
}

export function inspectArtwork(target, sources, download) {
  const paired = !!sources.length
  const start = target.width + ' × ' + target.height
  const chooser =
    sources.length > 1
      ? `<label class="compare-source">对照<select aria-label="选择对照图片">
        ${sources.map((s, i) => `<option value="${i}">${e(s.label)}</option>`).join('')}
        </select>${icon('down', 14)}</label>`
      : ''
  show(
    `<div class="dialog-bar"><h2 id="panel-name">${paired ? '对比画面' : '成图预览'}</h2>${download}${panelClose}</div>
    <div class="inspect-controls">
      ${chooser}
      <span class="inspect-hint">点图放大，拖动查看细节</span>
      <div class="inspect-zoom" role="group" aria-label="查看细节">
        <button type="button" aria-label="缩小" title="缩小" class="shrink" disabled>${icon('minus', 17)}</button>
        <button type="button" title="还原为全图" aria-label="还原为全图" class="fit"><span aria-live="polite">全图</span></button>
        <button type="button" aria-label="放大" title="放大" class="grow">${icon('plus', 17)}</button>
      </div>
    </div>
    <div class="art-compare ${paired ? 'paired' : ''}">
      ${paired ? frame(sources[0].label) : ''}
      ${frame(paired ? target.label + ' · ' + start : start)}
    </div>`,
    'image-view',
  )

  const root = $('.art-compare', panel)
  const shrink = $('.shrink', panel),
    grow = $('.grow', panel),
    fit = $('.fit', panel)
  const controls = $('.inspect-controls', panel)
  const states = $$('.art-port', root).map((el) => ({ el, x: 0.5, y: 0.5 }))
  let level = 0
  const layout = (v) => {
    const { el, img } = v
    if (!img?.naturalWidth || !el.isConnected || !el.clientWidth || !el.clientHeight) return
    const factor =
      Math.min(el.clientWidth / img.naturalWidth, el.clientHeight / img.naturalHeight) * steps[level]
    img.style.width = Math.round(img.naturalWidth * factor) + 'px'
    img.style.height = Math.round(img.naturalHeight * factor) + 'px'
    el.scrollLeft = v.x * img.offsetWidth - el.clientWidth / 2
    el.scrollTop = v.y * img.offsetHeight - el.clientHeight / 2
  }
  const setLevel = (n, point) => {
    const next = Math.max(0, Math.min(steps.length - 1, n))
    if (next === level) return
    level = next
    root.classList.toggle('magnified', level > 0)
    shrink.disabled = level === 0
    grow.disabled = level === steps.length - 1
    $('span', fit).textContent = level ? steps[level] + '×' : '全图'
    for (const v of states) {
      if (point || !level) {
        v.x = point?.x ?? 0.5
        v.y = point?.y ?? 0.5
      }
      layout(v)
    }
  }
  shrink.onclick = () => setLevel(level - 1)
  fit.onclick = () => setLevel(0)
  grow.onclick = () => setLevel(level + 1)

  function display(v, src) {
    const { el } = v
    const img = new Image()
    v.img = img
    v.x = v.y = 0.5
    el.setAttribute('aria-busy', 'true')
    img.alt = src.label
    img.draggable = false
    img.onload = () => {
      if (img !== v.img) return
      el.removeAttribute('aria-busy')
      layout(v)
    }
    img.onerror = () => {
      if (img !== v.img || !el.isConnected) return
      el.removeAttribute('aria-busy')
      el.innerHTML = '<button type="button" class="btn plain retry-art">图片未加载，重试</button>'
      $('.retry-art', el).onclick = () => display(v, src)
    }
    el.replaceChildren(img)
    img.src = src.url
  }
  if (paired) display(states[0], sources[0])
  display(states.at(-1), target)
  const selector = $('.compare-source select', panel)
  if (selector)
    selector.onchange = () => {
      const choice = sources[Number(selector.value)]
      const v = states[0]
      $('figcaption', v.el.parentElement).textContent = choice.label
      v.el.setAttribute('aria-label', choice.label + '，可用方向键移动放大的图片')
      display(v, choice)
    }
  let resizeFrame
  function detach() {
    cancelAnimationFrame(resizeFrame)
    resize.disconnect()
  }
  const resize = new ResizeObserver(() => {
    if (!root.isConnected) return detach()
    cancelAnimationFrame(resizeFrame)
    resizeFrame = requestAnimationFrame(() => {
      if (root.isConnected) for (const v of states) layout(v)
    })
  })
  panel.addEventListener('close', detach, { once: true })

  function keys(ev) {
    if (ev.altKey || ev.ctrlKey || ev.metaKey || ev.target.tagName === 'SELECT') return
    if (['+', '='].includes(ev.key)) setLevel(level + 1)
    else if (ev.key === '-') setLevel(level - 1)
    else if (ev.key === '0') setLevel(0)
    else if (ev.key === 'Enter' && ev.target.matches('.art-port')) setLevel(level ? 0 : 2)
    else return
    ev.preventDefault()
  }
  root.onkeydown = controls.onkeydown = keys
  for (const v of states) {
    const { el } = v
    resize.observe(el)
    el.onscroll = () => {
      if (el.scrollWidth > el.clientWidth) v.x = clamp((el.scrollLeft + el.clientWidth / 2) / el.scrollWidth)
      if (el.scrollHeight > el.clientHeight) v.y = clamp((el.scrollTop + el.clientHeight / 2) / el.scrollHeight)
    }
    el.onclick = (ev) => {
      if (level || ev.target !== v.img || !v.img?.naturalWidth) return
      const box = v.img.getBoundingClientRect()
      setLevel(2, {
        x: clamp((ev.clientX - box.left) / box.width),
        y: clamp((ev.clientY - box.top) / box.height),
      })
    }
    let start
    el.onpointerdown = (ev) => {
      if (!level || ev.pointerType !== 'mouse' || ev.button !== 0 || ev.target !== v.img) return
      el.setPointerCapture(ev.pointerId)
      start = { x: ev.clientX, y: ev.clientY, left: el.scrollLeft, top: el.scrollTop }
    }
    el.onpointermove = (ev) => {
      if (!start || !el.hasPointerCapture(ev.pointerId)) return
      el.scrollLeft = start.left + start.x - ev.clientX
      el.scrollTop = start.top + start.y - ev.clientY
    }
    el.onlostpointercapture = () => {
      start = null
    }
  }
}
