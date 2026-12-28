// 图库筛选、记录观察和创作都通过同一处选择方法。搜索只使用本页已有的文字。
import { $, $$, state, escape as e, icon, saved } from './ui.js'
import { limits } from './picker.js'

const fieldIds = (box) =>
  $$('input[type=hidden]', box)
    .map((el) => el.value)
    .filter(Boolean)
const skip = (box) => box.dataset.exclude.split(',').filter(Boolean)
const titles = { editor: '设计方法', note: '关联方法', filter: '关联方法' }

export function methodField(ids = [], scope = 'editor', excluded = []) {
  const filtering = scope === 'filter'
  const canAdd = filtering || ids.length < limits.methods
  const tags = ids
    .map((k) => {
      const method = state.named.get(k)
      const name = e(method?.name || '方法不可用')
      const label = method && method.status !== '在用' ? name + '（已暂停）' : name
      return `<div class="method-tag">
      <input type="hidden" name="${filtering ? 'method' : 'methods'}" value="${e(k)}">
      ${
        scope === 'editor' && method
          ? `<button type="button" data-act="method" data-key="${e(k)}" class="chosen-method"><b>${label} ${icon('right', 14)}</b><small>${e(method.why)}</small></button>`
          : `<span>${label}</span>`
      }
      <button type="button" class="icon" data-field="remove" data-key="${e(k)}" aria-label="移除方法，${name}" title="移除方法">${icon('close', 16)}</button>
    </div>`
    })
    .join('')
  return `<div class="method-select" data-scope="${scope}" data-exclude="${e(excluded.join(','))}">
    <div class="ref-title">
      <span>${titles[scope]}${!filtering ? ` <small>${ids.length} / ${limits.methods}</small>` : ''}</span>
      ${canAdd ? `<button type="button" data-field="choose" class="text-link method-picker" aria-expanded="false">${icon(filtering ? 'search' : 'plus', 16)} ${filtering ? (ids.length ? '更换' : '全部方法') : '选方法'}</button>` : ''}
    </div>
    ${tags ? `<div class="selected-methods">${tags}</div>` : filtering ? '<input type="hidden" name="method" value="">' : ''}
    ${
      canAdd
        ? `<div class="method-lookup" hidden>
      <div class="method-query">${icon('search', 16)}<input type="search" maxlength="120" autocomplete="off" aria-label="搜索设计方法" placeholder="搜名称、关键词或环节">
      <button type="button" data-field="cancel" class="subtle">收起</button></div>
      <div class="lookup-list" aria-label="可选方法"></div>
    </div>`
        : ''
    }
  </div>`
}

function refreshList(box) {
  const q = $('.method-query input', box).value.trim().toLowerCase().normalize('NFKC')
  const terms = q.split(/\s+/)
  const fav = new Set(saved('method'))
  const excluded = new Set([...skip(box), ...fieldIds(box)])
  const matching = state.info.methods.filter((m) => {
    if (excluded.has(m.id) || (box.dataset.scope !== 'filter' && m.status !== '在用')) return false
    const text = [m.id, m.name, m.layer, m.post, m.why].join(' ').toLowerCase().normalize('NFKC')
    return terms.every((t) => text.includes(t))
  })
  const priority = (m) => (m.name.includes(q) ? 2 : 0) + Number(fav.has(m.id))
  matching.sort((a, b) => priority(b) - priority(a))
  const list = $('.lookup-list', box)
  list.innerHTML =
    matching
      .map(
        (
          m,
          i,
        ) => `<button type="button" data-field="select" data-key="${e(m.id)}" tabindex="${i === 0 ? 0 : -1}">
    <span>${e(m.name)} ${fav.has(m.id) ? `<small>${icon('heart', 13)} 已收藏</small>` : ''}</span>
    <small>${e(m.layer + ' · ' + m.post)}</small>
  </button>`,
      )
      .join('') || '<p role="status">没有匹配的方法，试试别的关键词。</p>'
  list.scrollTop = 0
}
function toggle(box, open) {
  const lookup = $('.method-lookup', box)
  const button = $('.method-picker', box)
  lookup.hidden = !open
  button.setAttribute('aria-expanded', String(open))
  if (open) {
    const input = $('input', lookup)
    input.value = ''
    refreshList(box)
    input.focus({ preventScroll: true })
    lookup.scrollIntoView({ block: 'nearest' })
  } else button.focus({ preventScroll: true })
}
function change(box, key, add) {
  const ids = fieldIds(box).filter((id) => id !== key)
  if (add) {
    if (box.dataset.scope === 'filter') ids.length = 0
    if (!state.named.has(key) || ids.length >= limits.methods) return
    ids.push(key)
  }
  const next = document.createElement('template')
  next.innerHTML = methodField(ids, box.dataset.scope, skip(box))
  const target = next.content.firstElementChild
  box.replaceWith(target)
  target.dispatchEvent(new CustomEvent('methodchange', { bubbles: true, detail: ids }))
  $('.method-picker,.method-tag .icon', target)?.focus({ preventScroll: true })
  target.scrollIntoView({ block: 'nearest' })
}
document.addEventListener('click', (event) => {
  const btn = event.target.closest('button[data-field]')
  if (!btn || btn.disabled) return
  const box = btn.closest('.method-select')
  const { field, key } = btn.dataset
  if (field === 'choose' || field === 'cancel')
    toggle(box, field === 'choose' && btn.getAttribute('aria-expanded') !== 'true')
  else change(box, key, field === 'select')
})
document.addEventListener('input', (ev) => {
  if (ev.target.matches('.method-query input')) refreshList(ev.target.closest('.method-select'))
})
document.addEventListener('keydown', (ev) => {
  if (ev.isComposing || ev.keyCode === 229) return
  const box = ev.target.closest('.method-lookup')
  if (!box) return
  const options = $$('.lookup-list button', box)
  if (ev.key === 'Escape') {
    ev.preventDefault()
    toggle(box.closest('.method-select'), false)
  } else if (ev.key === 'Enter' && ev.target.matches('input')) {
    ev.preventDefault()
    options[0]?.click()
  } else if (['ArrowUp', 'ArrowDown'].includes(ev.key)) {
    ev.preventDefault()
    const index = options.indexOf(ev.target) + (ev.key === 'ArrowDown' ? 1 : -1)
    if (index < 0) $('input', box).focus()
    else options[index]?.focus()
  }
})
