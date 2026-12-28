"""推送检查关注 Git 实际内容，覆盖扩展名伪装和本机资料。"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_source import verify


class SourceTest(unittest.TestCase):
    def test_plain_sources(self):
        verify("README.md", "按需求查看文字资料".encode())
        verify(".env.example", b"API97_EXPERT_KEY=\nAPI97_IMAGE_KEY=\n")
        verify("data/observe/library.json", b'{"sample":{"core":"illustration"}}')

    def test_block_media_and_private_inputs(self):
        for name, body in [
            ("x.PnG", b"sample"),
            ("PHOTO.JPG", b""),
            ("old.zip", b""),
            ("a.md", b"\xff\xd8"),
            ("x.txt", b"data:image/png;base64," + b"Q" * 80),
            ("sample.json", b"metadata\0binary"),
            ("gallery.txt", b"v" * 600),
            ("x.json", b"version https://git-lfs.github.com/spec/v1"),
            (".env", b""),
            (".env.example", b"API97_IMAGE_KEY=example"),
            ("snippet.sh", b"  export API97_IMAGE_KEY = value"),
            ("notes.md", b"sk-" + b"a" * 30),
            ("data/think/cache/a.json", b"{}"),
            ("data/observe/library.json", b'{"a":{"restore_prompt":"raw"}}'),
            ("data/observe/restore-prompts.json", b"{}"),
            ("data/password.txt", b""),
            ("data/collection/note.json", b"{}"),
            ("data/marks.json", b"{}"),
            ("data/think/dev/plan.txt", b""),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(name, body)
