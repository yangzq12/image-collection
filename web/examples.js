// 示例是本机安装的公开虚构委托。只允许从已安装的目录中选取。
const samples = [
  {
    key: 'case',
    installed: 'example',
    hash: '#example',
    name: '咖啡海报',
    title: '从产品照到咖啡海报',
    label: '把瓶标变成店门',
    cover: 'poster',
  },
  {
    key: 'book',
    installed: 'bookExample',
    hash: '#example/book',
    name: '旧书交换会',
    title: '从一句话到招募海报',
    label: '让旧书选读者',
    cover: 'book',
  },
  {
    key: 'price',
    installed: 'priceExample',
    hash: '#example/price',
    name: '咖啡价签',
    title: '从品名和单价到价签海报',
    label: '保留商品，调整价签',
    cover: 'price-edit',
  },
]
export const examplesFor = (info) => samples.filter((s) => info[s.installed])
export const sampleImage = (key) => ['poster', 'revision', 'book', 'price', 'price-edit'].includes(key)
export const sampleTexture = '/api/example/price-texture.webp'
