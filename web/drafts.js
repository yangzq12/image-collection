// 方案只在用户点保存或分享时写入内网。浏览器中的每份草稿独立保留。
import { read, persist, storageKeys, unique, cut } from './ui.js'

export const fields = ['title', 'topic', 'intro', 'picture', 'line', 'design', 'confirm', 'ratio']
export const entry = (project) => ({ id: project.id, revision: project.revision })
const fromPhoto = '请为素材中的主体设计一张海报'
const fromText = '请根据提供的介绍设计一张海报'
export const implicitRequest = (p) => (p.products.length ? fromPhoto : fromText)
export function displayTopic(topic, subject) {
  if (subject?.trim() && (topic === fromPhoto || topic === fromText))
    return subject.includes('海报') ? subject : subject + ' · 海报'
  return topic
}
export const nameOf = (p) =>
  p.title?.trim() || cut(displayTopic(p.topic?.trim(), p.subject) || p.picture?.trim() || '未命名方案', 32)
export const localId = (key) => /^d-[a-f0-9]{32}$/.test(key)
export const newId = () => 'd-' + unique()
const prefix = 'draft.'
export const blank = () => ({
  ...Object.fromEntries(fields.map((k) => [k, ''])),
  images: [],
  products: [],
  methods: [],
  references: [],
})
export const content = (p) => ({
  ...Object.fromEntries(fields.map((k) => [k, typeof p[k] === 'string' ? p[k] : ''])),
  products: [
    ...new Set(
      Array.isArray(p.products)
        ? p.products.filter((k) => typeof k === 'string' && /^[a-f0-9]{32}$/.test(k))
        : [],
    ),
  ].slice(0, 3),
  images: [...new Set(Array.isArray(p.images) ? p.images.filter((k) => typeof k === 'string') : [])].slice(
    0,
    8,
  ),
  methods: [...new Set(Array.isArray(p.methods) ? p.methods.filter((k) => typeof k === 'string') : [])].slice(
    0,
    3,
  ),
})
export const meaningful = (p) =>
  !!(
    p &&
    (p.id || p.products?.length || p.images?.length || p.methods?.length || fields.some((k) => p[k]?.trim()))
  )
export const readDraft = (key) => {
  const v = read(prefix + key, null)
  return v && typeof v === 'object'
    ? { ...content(v), ...(v.id ? entry(v) : {}), touched: v.touched || 0, edit: v.edit || 'legacy' }
    : null
}
export const version = (key) => readDraft(key)?.edit ?? null

export function writeDraft(key, data) {
  const value = meaningful(data)
    ? { ...content(data), ...(data.id ? entry(data) : {}), touched: Date.now(), edit: unique() }
    : null
  const safe = persist(prefix + key, value)
  return { edit: value?.edit ?? null, safe }
}
// 另一个窗口已编辑时保留两份，清理时也不能删掉对方的修改。
export function forgetDraft(key, edit) {
  if (key && edit && version(key) === edit) persist(prefix + key, null)
}
export function migrateDraft() {
  const old = readDraft('new')
  if (!old) return
  const key = newId()
  const { safe } = writeDraft(key, content(old))
  if (safe) forgetDraft('new', old.edit)
}
// 在方案列表里，还需找回只有本机修改命中关键词、或已无法访问保存版本的草稿。
export function localDrafts(query = '', includeChanges = false) {
  const needle = query.trim().toLowerCase()
  return storageKeys(prefix)
    .map((key) => key.slice(prefix.length))
    .filter((key) => localId(key) || (includeChanges && /^[a-f0-9]{32}$/.test(key)))
    .map((key) => ({ ...readDraft(key), key }))
    .filter(
      (d) =>
        meaningful(d) && (!needle || fields.some((f) => f !== 'ratio' && d[f].toLowerCase().includes(needle))),
    )
    .sort((a, b) => b.touched - a.touched)
}
