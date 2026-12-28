// 切换大图模式复用同一张图片和详情 DOM，关闭后保留已展开的证据和滚动位置。
import { $, $$, panel, panelClose, media, escape as e, iconBtn, thumb } from './ui.js'

const mainButton = () => $('.photo-main', panel)
export const expanded = () => panel.classList.contains('large-image')
export const magnified = () => panel.classList.contains('magnified')

export function neighbours(button) {
  const region = button.closest('.examples,.mini-pics,.chosen-images,.read-images,.suggest-grid')
  return region ? $$('[data-act=photo]', region).map((b) => b.dataset.key) : null
}
export function frame(p, index, total) {
  const arrows = index >= 0 && total > 1
  return `${panelClose}<div class="detail-image">
    <div class="zoom-top"><span>${e(p.title)}</span><button class="subtle" data-act="scale" aria-pressed="false">放大细节</button>${iconBtn('close', '返回详情', 'collapse')}</div>
    <div class="photo-pan">
      <button type="button" class="photo-main" data-act="expand" ${p.hasImage ? 'aria-label="放大图片"' : 'disabled'}>
      ${media(p, { full: true, eager: true })}
      </button>
    </div>
    <div class="photo-tools">
       ${arrows ? `<div class="image-arrows">${iconBtn('left', '上一张', 'prev', index === 0 ? 'disabled' : '')}<span aria-live="polite">${index + 1} / ${total}</span>${iconBtn('right', '下一张', 'next', index + 1 >= total ? 'disabled' : '')}</div>` : ''}
       ${p.hasImage ? `<div class="zoom-action">${iconBtn('expand', '查看大图', 'expand')}</div>` : ''}
    </div>
   </div>`
}

let returnPoint
export function expandPhoto(trigger) {
  const button = mainButton()
  if (!button || button.disabled || expanded()) return
  returnPoint = { trigger, top: panel.scrollTop, detail: $('.detail-scroll', panel).scrollTop }
  panel.classList.add('large-image')
  button.classList.add('zoom-full')
  button.setAttribute('aria-label', '放大细节')
  panel.scrollTop = 0
  button.focus({ preventScroll: true })
}
export function collapsePhoto() {
  if (!expanded()) return
  if (magnified()) scalePhoto()
  panel.classList.remove('large-image')
  const button = mainButton()
  button.classList.remove('zoom-full')
  button.setAttribute('aria-label', '放大图片')
  panel.scrollTop = returnPoint.top
  $('.detail-scroll', panel).scrollTop = returnPoint.detail
  const trigger = returnPoint.trigger
  ;(trigger?.isConnected ? trigger : button).focus({ preventScroll: true })
  returnPoint = null
}
export function scalePhoto(at) {
  if (!expanded()) return
  const pad = $('.photo-pan', panel),
    button = mainButton(),
    img = $('img', button)
  if (!img?.naturalWidth && !magnified()) return
  const enlarge = panel.classList.toggle('magnified')
  const scale = $('[data-act=scale]', panel)
  scale.textContent = enlarge ? '适应屏幕' : '放大细节'
  scale.setAttribute('aria-pressed', String(enlarge))
  button.setAttribute('aria-label', scale.textContent)
  if (!enlarge) {
    button.style.removeProperty('width')
    button.style.removeProperty('height')
    pad.scrollTo(0, 0)
    return
  }
  const { width, height, left, top } = pad.getBoundingClientRect()
  const factor = Math.min(width / img.naturalWidth, height / img.naturalHeight) * 2.5
  const w = Math.max(width, img.naturalWidth * factor),
    h = Math.max(height, img.naturalHeight * factor)
  button.style.width = w + 'px'
  button.style.height = h + 'px'
  pad.scrollLeft = (w - width) / 2 + (at ? (at.x - left - width / 2) * 1.5 : 0)
  pad.scrollTop = (h - height) / 2 + (at ? (at.y - top - height / 2) * 1.5 : 0)
}

// 手指轻扫翻图。放大后交还原生触摸滚动，鼠标拖动也能查阅边角。
export function installViewer(step) {
  let swipe,
    drag,
    moved = false
  panel.addEventListener(
    'touchstart',
    (ev) => {
      swipe = ev.touches.length === 1 && !magnified() && ev.target.closest('.photo-main') ? ev.touches[0] : null
    },
    { passive: true },
  )
  panel.addEventListener(
    'touchmove',
    (ev) => {
      if (!swipe || ev.touches.length !== 1 || !ev.cancelable) return
      const touch = ev.touches[0]
      const x = Math.abs(touch.clientX - swipe.clientX),
        y = Math.abs(touch.clientY - swipe.clientY)
      if (x > 8 && x > y * 1.5) ev.preventDefault()
      else if (y > 8) swipe = null
    },
    { passive: false },
  )
  panel.addEventListener('touchcancel', () => (swipe = null))
  panel.addEventListener(
    'touchend',
    (ev) => {
      if (!swipe) return
      const point = ev.changedTouches[0]
      const x = point.clientX - swipe.clientX,
        y = point.clientY - swipe.clientY
      swipe = null
      if (Math.abs(x) > 46 && Math.abs(x) > Math.abs(y) * 1.5) {
        if (ev.cancelable) ev.preventDefault()
        step(x < 0 ? 1 : -1)
      }
    },
    { passive: false },
  )
  panel.addEventListener('pointerdown', (ev) => {
    moved = false
    const pad = ev.target.closest('.photo-pan')
    if (!pad || !magnified() || ev.pointerType !== 'mouse' || ev.button !== 0) return
    drag = { pad, x: ev.clientX, y: ev.clientY, left: pad.scrollLeft, top: pad.scrollTop }
  })
  panel.addEventListener('pointermove', (ev) => {
    if (!drag || !ev.buttons) return
    const { pad, x, y, left, top } = drag
    if (!moved && Math.hypot(ev.clientX - x, ev.clientY - y) < 5) return
    if (!moved) pad.setPointerCapture(ev.pointerId)
    moved = true
    pad.scrollTo(left + x - ev.clientX, top + y - ev.clientY)
  })
  for (const name of ['pointerup', 'pointercancel', 'close'])
    panel.addEventListener(name, () => {
      drag = null
    })
  panel.addEventListener('close', () => {
    returnPoint = null
  })
  panel.addEventListener('click', (ev) => {
    if (!expanded() || !ev.target.closest('.photo-main')) return
    ev.stopPropagation()
    if (!moved || !ev.detail) scalePhoto(ev.detail ? ev : null)
  })
  panel.addEventListener('cancel', (ev) => {
    if (!expanded()) return
    ev.preventDefault()
    collapsePhoto()
  })
  window.addEventListener('resize', () => {
    if (magnified()) scalePhoto()
  })
}

export function retryOriginal(p) {
  const button = mainButton()
  if (!button || !p) return
  const img = $('img', button)
  if (img) img.src = thumb(p, true)
  else button.innerHTML = media(p, { full: true, eager: true })
  $('.retry-original', panel)?.remove()
}

function failed(img) {
  const fallback = document.createElement('span')
  fallback.className = 'no-photo'
  fallback.textContent = img.closest('.inspect-product') ? '重新加载' : '图片未加载'
  fallback.dataset.retry = img.getAttribute('src')
  fallback.dataset.alt = img.alt
  img.replaceWith(fallback)
}
document.addEventListener(
  'error',
  (ev) => {
    const img = ev.target
    if (img.tagName !== 'IMG' || img.src.startsWith('blob:') || !img.isConnected) return
    const original = img.closest('.photo-main') && img.src.endsWith('?full=1')
    if (img.closest('.art-port')) return
    if (!original) return failed(img)
    if (magnified()) scalePhoto()
    img.src = img.src.split('?')[0]
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'retry-original'
    button.dataset.act = 'retry-original'
    button.textContent = '重新加载原图'
    $('.photo-pan', panel).after(button)
  },
  true,
)

window.addEventListener('online', () => {
  for (const box of $$('.no-photo[data-retry]')) {
    const img = new Image()
    img.alt = box.dataset.alt
    img.loading = 'lazy'
    img.src = box.dataset.retry
    box.replaceWith(img)
  }
})
