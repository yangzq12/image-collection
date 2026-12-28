// 一次只导出眼前这稿。公开模板只接收下方逐项选择的文字，绝不序列化整个任务。
import { $, panel, show, icon, panelClose, escape as e, toast } from './ui.js'
import { picture } from './artwork.js'

// 活动详情和价目表按作者的分行阅读，首行作为标题，其余行用正文大小。
export function typesetCopy(value) {
  const [title, ...lines] = value.split(/\r?\n/)
  return e(title) + (lines.length ? `\n<span class="copy-lines">${e(lines.join('\n'))}</span>` : '')
}

// 同一份文案保留在文案岗记录中。排版用一份，带有额外指示的决定仍完整显示。
export function productionSlots(idea) {
  const title = idea['创意']['主要的一句字'].trim()
  return [idea['元素'], idea['表现']].flatMap((layer) =>
    Object.entries(layer)
      .filter(([key, item]) => key !== 'E4' || !title || item['决定'].trim() !== title)
      .map(([, item]) => item),
  )
}

const paragraph = (title, value) =>
  value?.trim() ? `<section><h3>${e(title)}</h3><p>${e(value)}</p></section>` : ''

function proposal({ art, record, job, selected }, idea) {
  const hand = art?.manual || record
  const creative = idea?.['创意']
  const subject = job?.network.intake?.subject || ''
  const title = creative ? creative['主要的一句字'] : hand.line
  const caption = title || subject || (job ? '画面构想' : '手稿提案')
  const direction = job ? '方向 ' + selected : '手稿'
  const dimensions = art?.ready ? art.width + ' × ' + art.height : job?.ratio || hand.ratio
  const notes = idea ? idea['发布前核对'] : hand.confirm
  const method = creative?.['知识编号'] && creative['用的知识']
  const details = idea
    ? (method ? paragraph('设计方法', '「' + method + '」' + (creative['适用判断'] || '')) : '') +
      productionSlots(idea)
        .map((item) => paragraph(item['岗位'], item['决定']))
        .join('')
    : paragraph('构图与表现', hand.design)
  const pick = job?.network.order.find((entry) => entry.no === selected)
  const image = art?.ready ? `<figure><img alt="${e(art.parent ? '修改后的设计图' : '设计图')}"></figure>` : ''
  return `<article class="proposal-paper">
    <header><b>图片提案</b><span>${e(direction)}${art?.parent ? ' · 修改稿' : ''}${dimensions ? '　/　' + e(dimensions) : ''}</span></header>
    <div class="paper-hero${image ? ' with-poster' : ''}${art?.width > art?.height ? ' landscape' : ''}">
      ${image}
      <div>
        ${subject && subject !== caption ? `<strong>${e(subject)}</strong>` : ''}
        <h2>${typesetCopy(caption)}</h2>
        ${paragraph('创意切入点', creative?.['靠的真相'])}
        ${paragraph('画面构想', creative ? creative['画面'] : hand.picture)}
        ${paragraph('画面看点', pick?.interest)}
      </div>
    </div>
    ${details ? `<div class="paper-notes"><h2>制作要点</h2>${details}</div>` : ''}
    ${notes?.trim() ? `<aside>${paragraph('发布前核对', notes)}</aside>` : ''}
  </article>`
}

function asDataURL(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
}

// 单文件仅有静态正文、本站提案样式与当前 PNG。没有脚本、项目链接、字体或外部请求。
function downloadFile(sheet, image) {
  // 在不加载图片的模板文档中嵌入数据，页面本身仍只允许本站或 blob 图像。
  const copy = document.createElement('template').content
  copy.append(copy.ownerDocument.importNode(sheet, true))
  if (image) $('img', copy).src = image
  const css = document.querySelector('link[href="/assets/proposal.css"]').sheet
  const styles = [...css.cssRules].map((r) => r.cssText).join('\n')
  const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>图片提案</title><style>${styles}</style></head><body>${copy.firstElementChild.outerHTML}</body></html>`
  const url = URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = '图片提案.html'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}

function preparePrint() {
  const sheet = $('dialog.proposal-sheet[open] .proposal-paper')
  if (!sheet || $('#print-document')) return
  const waiting = $('.proposal-tools button:disabled', panel)
  const area = waiting ? document.createElement('article') : sheet.cloneNode(true)
  if (waiting) {
    area.className = 'proposal-paper'
    area.textContent = '请等成图载入，或选择只导出文字后重新打印。'
  }
  area.id = 'print-document'
  document.body.append(area)
}
window.addEventListener('beforeprint', preparePrint)
window.addEventListener('afterprint', () => $('#print-document.proposal-paper')?.remove())

export async function previewProposal(model, idea) {
  const token = model.art?.ready && model.art.token
  show(
    `<div class="dialog-bar"><h2 id="panel-name">提案预览</h2>${panelClose}</div>
    <div class="proposal-notice">仅导出下方内容，不附素材照、原始介绍和其他方向。请先核对图中文字与产品细节。</div>
    ${proposal(model, idea)}
    <div class="proposal-tools">
      <span role="status">${token ? '正在载入成图…' : ''}</span>
      <button class="btn plain" type="button" disabled>${icon('download', 16)} 保存网页</button>
      <button class="btn accent" type="button" disabled>${icon('print', 16)} 打印或存 PDF</button>
    </div>`,
    'proposal-sheet',
  )
  const sheet = $('.proposal-paper', panel)
  const [save, print] = panel.querySelectorAll('.proposal-tools button')
  const status = $('.proposal-tools span', panel)
  const controller = new AbortController()
  const previousTitle = document.title
  document.title = '图片提案'
  const timer = setTimeout(() => controller.abort(), 30000)
  let objectUrl, embedded
  const current = () => panel.open && sheet.isConnected
  panel.addEventListener(
    'close',
    () => {
      clearTimeout(timer)
      controller.abort()
      if (document.title === '图片提案') document.title = previousTitle
      if (objectUrl) URL.revokeObjectURL(objectUrl)
      $('#print-document.proposal-paper')?.remove()
      save.onclick = null
      print.onclick = null
    },
    { once: true },
  )
  function enable() {
    clearTimeout(timer)
    save.disabled = print.disabled = false
    status.textContent = '网页可离线打开。存 PDF 时建议关闭页眉和页脚。'
    save.onclick = () => {
      try {
        downloadFile(sheet, embedded)
      } catch {
        toast('保存网页失败，请用打印功能存为 PDF')
      }
    }
    print.onclick = () => {
      preparePrint()
      window.print()
    }
  }
  if (!token) return enable()
  try {
    const r = await fetch(picture(token, true), { redirect: 'error', signal: controller.signal })
    if (!r.ok) throw new Error()
    const blob = await r.blob()
    if (!current()) return
    if (blob.type !== 'image/png') throw new Error()
    const image = $('img', sheet)
    objectUrl = URL.createObjectURL(blob)
    image.src = objectUrl
    const [data] = await Promise.all([asDataURL(blob), image.decode()])
    if (!current()) return
    embedded = data
    enable()
  } catch {
    if (!panel.open || !sheet.isConnected) return
    status.textContent = '成图载入失败。请关闭重试，或'
    const skip = document.createElement('button')
    skip.type = 'button'
    skip.className = 'text-link'
    skip.textContent = '只导出文字'
    skip.onclick = () => {
      $('figure', sheet).remove()
      $('.paper-hero', sheet).classList.remove('with-poster')
      enable()
    }
    status.append(skip)
  }
}
