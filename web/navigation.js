// 详情是一条可以前进、后退的浏览记录。只有目录和条目标识进网址，搜索内容留在当前标签页。
import { encode, unique } from './ui.js'

history.scrollRestoration = 'manual'
const path = () => location.hash.slice(1) || 'create'
const detail = /^(photo|method)\/([A-Za-z0-9-]+(?:\/[a-f0-9]{8,64})?)$/
const fresh = (base, browse) => ({ base, page: unique(), current: base, trail: [], browse, top: 0 })
const valid = () => history.state?.page && history.state.current === path()
const url = (entry) => '#' + entry.current

export function here() {
  if (valid()) return history.state
  const raw = path()
  const match = detail.exec(raw)
  // 直达的条目也有可返回的图片或方法列表。
  const entry = fresh(match ? (match[1] === 'photo' ? 'home' : 'methods') : raw)
  history.replaceState(entry, '', match ? url(entry) : location.href)
  return match ? visit(match[1], match[2]) : entry
}

export function goTo(base, browse) {
  const entry = fresh(base, browse)
  history.pushState(entry, '', url(entry))
}

export function renamePage(base) {
  const entry = { ...here(), base, current: base, trail: [] }
  history.replaceState(entry, '', url(entry))
}

export function remember(browse) {
  if (!valid() || (history.state.trail.length && !browse)) return
  const entry = { ...history.state }
  if (!entry.trail.length) entry.top = window.scrollY
  if (browse) entry.browse = browse
  history.replaceState(entry, '', location.href)
}

let timer
window.addEventListener(
  'scroll',
  () => {
    clearTimeout(timer)
    timer = setTimeout(() => remember(), 240)
  },
  { passive: true },
)
window.addEventListener('pagehide', () => remember())
window.addEventListener('popstate', () => clearTimeout(timer))

export function visit(kind, key, replace = false, previousTop = 0, group = null) {
  remember()
  const entry = structuredClone(here())
  const current = kind + '/' + encode(key)
  const trail = entry.trail
  const swap = replace || current === entry.current || trail.length >= 20
  if (swap) trail.pop()
  else if (trail.length) {
    trail.at(-1).top = previousTop
    history.replaceState(entry, '', location.href)
  }
  trail.push({ kind, key, top: 0, group })
  entry.current = current
  history[swap ? 'replaceState' : 'pushState'](entry, '', url(entry))
  return entry
}

export function leaveDetails() {
  if (valid() && history.state.trail.length) history.go(-history.state.trail.length)
}
