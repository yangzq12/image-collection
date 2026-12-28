"""仅公开人工安装的三次虚构委托。知识库的交付物是提示词及其所需附件。"""


def files(key, *, photo):
    required = {
        f"{key}{ext}" for ext in (".json", "-log.json", "-records.zip", "-inputs.json", "-1.zip")
    }
    if photo:
        required.update(("product.webp", "product-full.webp"))
    return required


EXAMPLE_FILES = files("case", photo=True)
BOOK_FILES = files("book", photo=False)
PRICE_FILES = files("price", photo=True)
SHOWCASES = {"example": EXAMPLE_FILES, "bookExample": BOOK_FILES, "priceExample": PRICE_FILES}
