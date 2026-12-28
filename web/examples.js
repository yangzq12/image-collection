// 只列出已经安装了完整提示词、真实派工记录和相关附件的演示。
const samples = [
  {
    key: 'case',
    installed: 'example',
    hash: '#example',
    name: '咖啡海报',
    title: '一张商品照怎样变成提示词',
    label: '实物特征',
    head: 'NIVO 冷萃咖啡',
    lines: [
      ['主体', '琥珀色瓶身，橙色旋盖'],
      ['构图', '上方两行字，单瓶居中'],
      ['光影', '柔光照亮瓶肩的细泡'],
    ],
  },
  {
    key: 'book',
    installed: 'bookExample',
    hash: '#example/book',
    name: '旧书交换会',
    title: '一句活动需求怎样变成提示词',
    label: '情境叙事',
    head: '周末旧书交换会',
    lines: [
      ['动作', '一边递书，一边接书'],
      ['场景', '红毯上的交换仪式'],
      ['色彩', '冷暗背景衬出淡金暖光'],
    ],
  },
  {
    key: 'price',
    installed: 'priceExample',
    hash: '#example/price',
    name: '咖啡价签',
    title: '如何保留商品照与指定价格',
    label: '直接呈现',
    head: '门店价签',
    lines: [
      ['品名', 'NIVO 冷萃咖啡'],
      ['价格', '单瓶 18 元'],
      ['版式', '两行原文，清楚对应'],
    ],
  },
]
export const examplesFor = (info) => samples.filter((s) => info[s.installed])
