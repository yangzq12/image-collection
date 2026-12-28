"""离线演示公开文件白名单，站点与本机备份共用。"""

# 只公开人工安装的虚构产品演示。不能用这个入口读取会话、项目或任意本机文件。
EXAMPLE_FILES = {
    "case.json",
    "case-log.json",
    "case-records.zip",
    "case-inputs.json",
    "case-1.zip",
    "case-2.zip",
    "case-revision.zip",
    "poster-sent.webp",
    "revision-sent.webp",
    "product.webp",
    "product-full.webp",
    "poster.webp",
    "poster.png",
    "revision.webp",
    "revision.png",
}
BOOK_FILES = {
    "book.json",
    "book.webp",
    "book.png",
    "book-log.json",
    "book-records.zip",
    "book-inputs.json",
    "book-1.zip",
    "book-2.zip",
    "book-sent.webp",
}

# 价签示例包含最初统稿、附加质感参考后的送稿、带上底图的修改稿。原始商品照与咖啡示例共用。
PRICE_FILES = {
    "product.webp",
    "product-full.webp",
    "price.json",
    "price-log.json",
    "price-records.zip",
    "price-inputs.json",
    "price-1.zip",
    "price-poster.zip",
    "price-revision.zip",
    "price-texture.webp",
    "price.webp",
    "price.png",
    "price-sent.webp",
    "price-edit.webp",
    "price-edit.png",
    "price-edit-sent.webp",
}

SHOWCASES = {"example": EXAMPLE_FILES, "bookExample": BOOK_FILES, "priceExample": PRICE_FILES}
