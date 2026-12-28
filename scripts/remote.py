"""远程按需读取 parquet：只下载用到的列和行组。"""
import io, urllib.request
class Remote(io.RawIOBase):
    def __init__(self, url):
        self.url, self.pos = url, 0
        r = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'image-collector/1.0', 'Range': 'bytes=0-0'}), timeout=30)
        self.size = int(r.headers['Content-Range'].split('/')[-1])
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self, n, how=0): self.pos = [0, self.pos, self.size][how] + n; return self.pos
    def read(self, n=-1):
        n = self.size - self.pos if n < 0 else min(n, self.size - self.pos)
        if n <= 0: return b''
        for left in (2, 1, 0):
            try:
                data = urllib.request.urlopen(urllib.request.Request(self.url, headers={'User-Agent': 'image-collector/1.0', 'Range': f'bytes={self.pos}-{self.pos + n - 1}'}), timeout=60).read(); break
            except Exception:
                if not left: raise
        self.pos += len(data); return data
