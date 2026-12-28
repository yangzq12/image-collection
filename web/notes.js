// 图片上传和个人观察。草稿只保存在当前标签页，不把文件写进浏览器存储。
import { $, api, escape as e, icon, media, options, panelClose, show, state, toast } from './ui.js'
import { methodField } from './methods.js'
import { limits } from './picker.js'

export const wayLabel = {
  巧思: '创意巧思',
  讲解: '信息讲解',
  展示: '产品展示',
  感染: '情绪感染',
  证明: '效果证明',
  素材: '素材',
}
const own = (p) => (p?.canEdit ? p.note : p?.observations?.find((note) => note.mine))
const noteKey = (id) => 'ic.note.' + id
function restoreNote(p) {
  try {
    const work = JSON.parse(sessionStorage.getItem(noteKey(p.id)))
    return work?.kind === (p.canEdit ? 'note' : 'observe') && Array.isArray(work.fields?.methods) ? work : null
  } catch {
    return null
  }
}

function setNote(key, work) {
  try {
    if (work) sessionStorage.setItem(noteKey(key), JSON.stringify(work))
    else sessionStorage.removeItem(noteKey(key))
    return true
  } catch {
    return false
  }
}

function textFields(form) {
  const input = new FormData(form)
  return { ...Object.fromEntries(input), methods: input.getAll('methods').filter(Boolean) }
}

function mergeNote(note, more) {
  // 重复上传只补充本人已有文字。标题和分类沿用原记录，需要时可自行编辑。
  const join = (values, glue) => [...new Set(values.filter(Boolean))].join(glue)
  return {
    ...note,
    insight: join([note.insight, more.insight], '\n'),
    tags: join([note.tags, more.tags], '、'),
    methods: [...new Set([...(note.methods || []), ...more.methods])],
  }
}

function watchNote(p, note, restored) {
  const form = $('#note-form'),
    panel = $('.note-state', form)
  const snapshot = { insight: note.insight || '', tags: note.tags || '', methods: note.methods || [] }
  if (p.canEdit) Object.assign(snapshot, { title: p.title, way: p.way })
  function saveText() {
    const fields = textFields(form)
    const change = Object.keys(snapshot).some((k) => JSON.stringify(snapshot[k]) !== JSON.stringify(fields[k]))
    const safe = setNote(
      p.id,
      change ? { kind: form.dataset.edit, revision: note.revision || 0, fields } : null,
    )
    panel.hidden = !change
    $('small', panel).textContent = safe ? '文字暂存在当前标签页' : '未能暂存，关闭前请保存'
    $('[data-act=cancel-note]', form).textContent = change ? '返回' : '取消'
  }
  form.addEventListener('input', (ev) => {
    if (ev.target.name) saveText()
  })
  form.addEventListener('methodchange', saveText)
  $('button', panel).onclick = () => {
    setNote(p.id, null)
    editNote(p)
  }
  if (restored) saveText()
}

export function noteLabel(p) {
  if (p && restoreNote(p)) return '继续编辑'
  return !p ? '上传图片' : p.canEdit ? '编辑资料' : own(p) ? '编辑观察' : '写观察'
}
export function observations(p) {
  const rows = p.observations || []
  if (!rows.length) return ''
  return `<h3>站内观察</h3>${rows
    .map(
      (row) => `<div class="observation">
    <p>${row.mine ? '<small>我写的</small> ' : ''}${e(row.insight)}</p>
    ${row.tags ? `<small>${e(row.tags)}</small>` : ''}
    </div>`,
    )
    .join('')}`
}

const dropMessage = () =>
  `${icon('upload', 23)}<b>点击、拖入或粘贴图片</b><span>JPG、PNG、WebP · 单张 16 MB 以内</span>`
let file, preview
export function clearUpload() {
  if (preview) URL.revokeObjectURL(preview)
  file = preview = null
}
function chooseFile(next) {
  if (!next || !$('#dropzone')) return
  const label = $('#note-form [name=title]')
  const update = !label.value.trim() || label.value === label.dataset.file
  clearUpload()
  const box = $('#dropzone .drop-inner')
  if (next.size > 16 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(next.type)) {
    box.innerHTML = dropMessage()
    $('#upload-file').value = ''
    if (update) label.value = ''
    toast('请使用 16 MB 以内的 JPG、PNG 或 WebP 图片')
    return
  }
  file = next
  preview = URL.createObjectURL(file)
  box.innerHTML = `<img alt="上传预览" src="${preview}"><span>${e(file.name)} · 点击更换</span>`
  if (update) label.value = label.dataset.file = file.name.replace(/\.[^.]+$/, '').slice(0, 120)
}

export function editNote(p = null, addition = null, conflict = null) {
  clearUpload()
  const originalNote = own(p) || {}
  const work = conflict || (p && restoreNote(p))
  const stale = work && work.revision !== (originalNote.revision || 0)
  const base = work && !stale ? { ...originalNote, ...work.fields } : originalNote
  const note = addition ? mergeNote(base, addition) : base
  const original = !p || p.canEdit
  const extra = !!(note.tags || note.methods?.length)
  const linked = p?.methods?.filter((m) => !note.methods?.includes(m.id)) || []
  const label = noteLabel(p)
  show(
    `<div class="dialog-bar"><h2 id="panel-name">${label}</h2>${panelClose}</div>
    <form id="note-form" class="form-pad" data-edit="${!p ? 'upload' : original ? 'note' : 'observe'}"
      data-image="${e(p?.id)}" data-revision="${originalNote.revision || 0}">
      ${
        !p
          ? `<label id="dropzone"><input type="file" id="upload-file" aria-label="选择本地图片" accept="image/jpeg,image/png,image/webp">
             <span class="drop-inner">${dropMessage()}</span></label>`
          : `<div class="note-source">${media(p)}<b>${e(p.title)}</b></div>`
      }
      ${addition ? '<div class="warning duplicate-note">已收录这张图。新文字已放入草稿，沿用原记录的标题和分类。请核对后保存。</div>' : ''}
      ${stale ? `<details open class="warning stale-note"><summary>其他窗口已更新，以下是未保存的旧草稿</summary><p>${e([work.fields.title, work.fields.insight, work.fields.tags, ...work.fields.methods.map((k) => state.named.get(k)?.name)].filter(Boolean).join('\n'))}</p><button type="button" id="dismiss-note" class="text-link">清除旧草稿</button></details>` : ''}
      ${original ? `<label>图片标题<input name="title" required maxlength="120" value="${e(note.title ?? p?.title)}" placeholder="选图后可修改文件名"></label>` : ''}
      <label>${original ? '观察笔记（可选）' : '发现了什么细节？'}
        <textarea name="insight" maxlength="1500" rows="${original ? 3 : 5}" ${original ? '' : 'required autofocus'}
           placeholder="例如，杯口的蒸汽像倒立的体操运动员，能让人想到活力。">${e(note.insight)}</textarea></label>
      <details class="note-more" ${extra ? 'open' : ''}>
        <summary>${original ? '分类、' : ''}标签和关联方法 ${icon('down', 16)}</summary>
        <div class="form-row">
          ${
            original
              ? `<label>分类<select name="way">${options(
                  state.info.ways.map((w) => [w, wayLabel[w]]),
                  note.way || p?.way || '素材',
                )}</select></label>`
              : ''
          }
          <label>标签<input name="tags" maxlength="200" value="${e(note.tags)}" placeholder="用逗号分隔"></label>
        </div>
        <div>
          ${linked.map((m) => `<span class="fixed-link">${e(m.name)}</span>`).join('')}
          ${methodField(
            note.methods || [],
            'note',
            linked.map((m) => m.id),
          )}</div>
      </details>
      <small>${p ? '保存后站内可见。其他浏览器可以补充自己的观察。' : '图片和笔记会加入内网共享图库。原图不会发给模型或同步到 GitHub。'}</small>
      ${
        !original && note.revision
          ? `<details class="remove-note"><summary>删除我的观察</summary>
        <button type="button" data-act="remove-observation" class="btn plain">确认删除这条观察</button></details>`
          : ''
      }
      ${p ? '<div class="note-state" hidden><small></small><button type="button" class="text-link">放弃修改</button></div>' : ''}
      <footer class="dialog-foot"><button type="button" class="btn plain" data-act="${p ? 'cancel-note' : 'close'}">取消</button>
        <button class="btn accent" type="submit">${p ? '保存' : '添加到图库'}</button></footer>
    </form>`,
    'note-dialog',
  )
  if (p) {
    if (stale)
      $('#dismiss-note').onclick = () => {
        if ($('.note-state').hidden) setNote(p.id, null)
        $('.stale-note').remove()
      }
    watchNote(p, originalNote, !!addition || (!!work && !stale))
    return
  }
  $('#upload-file').onchange = (ev) => chooseFile(ev.target.files[0])
  const drop = $('#dropzone')
  drop.ondragover = (ev) => {
    ev.preventDefault()
    drop.classList.add('drag')
  }
  drop.ondragleave = () => drop.classList.remove('drag')
  drop.ondrop = (ev) => {
    ev.preventDefault()
    drop.classList.remove('drag')
    chooseFile(ev.dataTransfer.files[0])
  }
  $('#note-form').onpaste = (ev) => {
    const next = ev.clipboardData?.files?.[0]
    if (next) {
      ev.preventDefault()
      chooseFile(next)
    }
  }
}
export function oldNote(form) {
  return { revision: Number(form.dataset.revision), fields: textFields(form) }
}

export async function submitNote(form, remove = false) {
  const { edit, image, revision } = form.dataset
  const note = textFields(form)
  if (
    !remove &&
    (note.insight.length > 1500 || note.tags.length > 200 || note.methods.length > limits.methods)
  ) {
    $('.note-more', form).open = true
    throw new Error('请将观察精简到 1500 字、标签 200 字和 3 种方法以内')
  }
  if (edit !== 'upload') {
    const previous = restoreNote({ id: image, canEdit: edit === 'note' })
    const result = await api(edit, { ...note, id: image, revision: Number(revision), remove })
    const current = restoreNote({ id: image, canEdit: edit === 'note' })
    if (JSON.stringify(current) === JSON.stringify(previous)) setNote(image, null)
    return result
  }
  if (!file) throw new Error('请先选择一张图片')
  const data = new FormData()
  data.set('note', JSON.stringify(note))
  data.set('image', file)
  const result = await api('upload', data)
  if (result.duplicate && (note.insight.trim() || note.tags.trim() || note.methods.length))
    result.addition = note
  return result
}
