"""用临时数据验证网站、图库和创作。写手使用固定的手填答案。"""

import json
import logging
import os
import shutil
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

from PIL import Image
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_client
from catalog import MAX_FILE, Catalog, image_files
from platform_server import MAX_BODY, UPLOAD_LIMIT, create_app
from review import report
from runtime import Busy, Runtime
from search_text import normalize
from showcase_files import PRICE_FILES
from studio import Studio
from test_flow import fixture

API_HEADERS = {"X-Image-Library": "1"}


def sample(red=26):
    raw = BytesIO()
    im = Image.new("RGBA", (864, 384), (red, 82, 204, 80))
    exif = Image.Exif()
    exif[0x112] = 6
    exif[0x10F] = "metadata-test"
    im.save(raw, "PNG", exif=exif)
    return raw.getvalue()


class Application(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.INFO)
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.file = cls.root / "test.sqlite3"
        cls.rt = Runtime(cls.file, writer=fixture)
        cls.addClassCleanup(cls.rt.close)
        cls.lib = Catalog(cls.rt, root=cls.root)
        cls.pic = next(iter(cls.lib.featured))
        cls.lib.prompt_path.parent.mkdir(parents=True, exist_ok=True)
        cls.lib.prompt_path.write_text(json.dumps({cls.pic: "privatepromptfixturez831"}))
        cls.studio = Studio(cls.lib)
        cls.client = cls.enterClassContext(TestClient(create_app(cls.studio)))
        cls.enterClassContext(patch.dict(os.environ, THINK_DISABLE_CODEX="1"))
        cls.enterClassContext(
            patch.object(codex_client, "connect", side_effect=AssertionError("不能调用外部接口"))
        )

    def post(self, path, body, expected=200):
        r = self.client.post("/api/" + path, json=body, headers=API_HEADERS)
        self.assertEqual(r.status_code, expected, r.text[:160])
        return r.json()

    def get(self, path, expected=200):
        r = self.client.get(path, headers=API_HEADERS, follow_redirects=False)
        self.assertEqual(r.status_code, expected, path)
        return r

    def test_sample_media_are_only_available_in_complete_installed_examples(self):
        folder = self.root / "data/think/showcase"
        folder.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, folder)
        self.assertFalse(self.get("/api/info").json()["priceExample"])
        for name in PRICE_FILES:
            (folder / name).write_bytes(name.encode())
        info = self.get("/api/info").json()
        self.assertTrue(info["priceExample"])
        self.assertFalse(info["example"])
        self.assertFalse(info["bookExample"])
        for name in PRICE_FILES:
            self.assertEqual(self.get("/api/example/" + name).content, name.encode())
        (folder / "unrelated.png").write_bytes(b"not public")
        self.get("/api/example/unrelated.png", 404)
        (folder / "price-inputs.json").unlink()
        self.get("/api/example/price-inputs.json", 404)
        self.get("/api/example/product.webp", 404)
        (folder / "price-inputs.json").symlink_to(folder / "unrelated.png")
        self.assertFalse(self.get("/api/info").json()["priceExample"])
        self.get("/api/example/price.json", 404)

    def test_browser_without_cookies_can_preview_but_cannot_lose_ownership(self):
        headers = {**API_HEADERS, "X-Image-Browser": "1"}
        body = {"topic": "一张蓝色海报"}
        with TestClient(create_app(self.studio)) as user:
            for action in ["save", "upload", "observe", "generate", "learn", "share"]:
                res = user.post("/api/" + action, headers=headers, json=body)
                self.assertEqual(res.status_code, 403)
                self.assertIn("Cookie", res.text)
            self.assertEqual(user.post("/api/preview", headers=headers, json=body).status_code, 200)
            self.assertEqual(user.post("/api/save", headers=headers, json=body).status_code, 200)

    def test_separate_browsers_and_read_only_sharing(self):
        self.get("/api/info")
        with TestClient(create_app(self.studio)) as visitor:
            res = visitor.get("/api/info")
            self.assertIn("HttpOnly", res.headers["set-cookie"])
            self.assertNotEqual(visitor.cookies.get("ic_space"), self.client.cookies.get("ic_space"))
            plan = self.post(
                "save", {"title": "单独保存", "topic": "一张公园长椅", "images": [self.pic]}
            )
            key = plan["id"]
            self.assertEqual(visitor.get("/api/plan/" + key).status_code, 404)
            self.assertEqual(
                visitor.post("/api/plans", headers=API_HEADERS, json={}).json()["projects"], []
            )
            for api in ["save", "preview", "archive", "share", "generate", "job", "adopt"]:
                body = dict(
                    plan,
                    publish=True,
                    token="f" * 32,
                    number=1,
                    confirmed=True,
                    action="status",
                    archived=True,
                )
                self.assertEqual(
                    visitor.post("/api/" + api, json=body, headers=API_HEADERS).status_code, 404, api
                )
            link = self.post("share", dict(plan, publish=True))
            self.assertNotEqual(key, link["key"])
            mine = self.post("plans", {"query": "单独保存"})
            self.assertTrue(mine["open"])
            self.assertEqual(mine["projects"][0]["shared"], plan["revision"])
            other = visitor.post("/api/plans", headers=API_HEADERS, json={}).json()
            self.assertEqual((other["open"], other["archived"]), (0, 0))
            path = "/api/share/" + link["key"]
            shared = visitor.get(path).json()
            for private in ["id", "revision", "adoption", "runs", "share", "space", "archived"]:
                self.assertNotIn(private, shared)
            self.assertEqual(shared["references"][0]["id"], self.pic)
            self.assertEqual(shared["topic"], plan["topic"])
            edited = self.post("save", dict(plan, topic="修改后还没分享"))
            self.assertEqual(visitor.get(path).json()["topic"], plan["topic"])
            self.post("share", dict(plan, publish=True), 409)
            self.post("share", dict(edited, publish=True))
            self.assertEqual(visitor.get(path).json()["topic"], edited["topic"])
            self.post("share", dict(edited, publish=False))
            self.assertEqual(visitor.get(path).status_code, 404)
            new_link = self.post("share", dict(edited, publish=True))
            self.assertNotEqual(link["key"], new_link["key"])
            self.post("share", dict(edited, publish=False, previous=link["key"]), 409)
            self.post("archive", dict(edited, archived=True, shared=None), 409)
            self.assertEqual(visitor.get("/api/share/" + new_link["key"]).status_code, 200)
            self.post("archive", dict(edited, archived=True, shared=edited["revision"]))
            self.assertEqual(visitor.get("/api/share/" + new_link["key"]).status_code, 404)
            self.assertNotIn("space", edited)

    def test_open_access_and_isolation(self):
        for url in ("/", "/assets/app.js", "/api/info", "/api/prompt/" + self.pic):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("www-authenticate", r.headers)
        self.assertEqual(self.client.get("/.git/config").status_code, 404)
        home = self.get("/")
        self.assertIn("frame-ancestors 'none'", home.headers["content-security-policy"])
        self.assertIn("/assets/app.js", home.text)
        self.assertEqual(self.get("/api/info").headers["cache-control"], "no-store")
        for path in (
            "/assets/app.js",
            "/assets/app.css",
            "/assets/studio.js",
            "/assets/ui.js",
            "/assets/delivery.js",
        ):
            self.assertTrue(self.get(path).content)
        for path in ("/think", "/think/"):
            self.assertEqual(self.get(path, 303).headers["location"], "/#create")
        for path in ("/library", "/library/", "/upload"):
            self.assertEqual(self.get(path, 303).headers["location"], "/#home")
        for path in (
            "/.env",
            "/data/password.txt",
            "/assets/platform_server.py",
            "/media/unknown/ffffffff",
            "/api/think/recent",
            "/api/library",
            "/api/find",
            "/api/record",
            "/think/old",
            "/study-assets/a.jpg",
        ):
            self.assertIn(self.client.get(path, headers=API_HEADERS).status_code, (404, 405))
        self.get("/mcp", 403)
        self.get("/api/plan/!invalid", 400)
        self.get("/api/plan/" + "c" * 32, 404)

    def test_initial_gallery_uses_regular_search(self):
        self.assertNotIn("firstPage", self.get("/api/info").json())
        start = self.get("/api/info?start=1").json()
        self.assertEqual(start["firstPage"], self.post("search", {}))
        self.assertNotIn("restore_prompt", json.dumps(start))

    def test_origin_body_and_fields(self):
        for extra in (
            {"Origin": "null"},
            {"Origin": "https://foreign.example"},
            {"Sec-Fetch-Site": "same-site"},
            {"X-Image-Library": ""},
            {"Origin": "https://testserver/other"},
        ):
            r = self.client.post(
                "/api/save", json={"topic": "拒绝写入"}, headers={**API_HEADERS, **extra}
            )
            self.assertEqual(r.status_code, 403)
        self.assertEqual(
            self.client.post("/api/not-present", headers=API_HEADERS, json={}).status_code, 404
        )
        self.assertEqual(self.client.post("/api/upload", headers=API_HEADERS, json={}).status_code, 415)
        self.assertEqual(
            self.client.post("/api/search", headers=API_HEADERS, content=b"not json").status_code, 415
        )
        for path, size in (("save", MAX_BODY), ("upload", UPLOAD_LIMIT)):
            over = self.client.post(
                "/api/" + path, headers={**API_HEADERS, "content-length": str(size + 1)}, content=b"{}"
            )
            self.assertEqual(over.status_code, 413)
        for data in (
            b"{",
            b"[]",
            b'{"query":"\xff"}',
            b'{"query":"\\ud800"}',
            b"[" * 1200 + b"]" * 1200,
        ):
            r = self.client.post(
                "/api/search", headers={**API_HEADERS, "content-type": "application/json"}, content=data
            )
            self.assertEqual(r.status_code, 400)
        for body in (
            {"limit": True},
            {"way": False},
            {"offset": -1},
            {"method": [1]},
            {"shape": "none"},
            {"source": ["jd"]},
            {"order": {}},
            {"favorite": "xx"},
            {"unrecognized": 0},
        ):
            self.post("search", body, 400)
        for body in (
            {"topic": "  "},
            {"topic": "x", "images": ["../../etc/abc"]},
            {"topic": "x", "methods": ["invalid"]},
            {"topic": True},
            {"topic": "x", "ratio": "5:6"},
            {"topic": "x", "methods": ["a"] * 4},
        ):
            self.post("save", body, 400)
        self.post("plans", {"archived": 0}, 400)
        self.post("methods", {"query": []}, 400)

    def test_catalog_integrity_and_private_prompt(self):
        info = self.get("/api/info").json()
        self.assertFalse(info["codex"])
        self.assertGreaterEqual(info["pictures"], 2127)
        self.assertEqual(len(info["methods"]), 96)
        self.assertEqual(len(self.lib.net.posts), 16)
        self.assertTrue(all(p["owns"] and p["job"] for p in info["posts"]))
        self.assertTrue(all("how" not in p for p in info["posts"]))
        self.assertEqual(len(self.lib.net.links), 81)
        self.assertEqual(set(self.lib.net.conditions.index), set(self.lib.methods))
        self.assertEqual(len(self.lib.references), 1313)
        for k, v in self.lib.methods.items():
            self.assertTrue(v["examples"])
            for ref in v["examples"] + v["additional"]:
                self.assertIn(k, self.lib.references[ref["pic"]])
            self.assertGreater(self.lib.method(k)["count"], 0)
            self.assertEqual(self.lib.method(k)["count"], self.lib.search(query=k)["total"])
        self.get("/media/" + self.pic, 404)
        pic = self.get("/api/photo/" + self.pic)
        self.assertNotIn("privatepromptfixturez831", pic.text)
        self.assertTrue(pic.json()["hasPrompt"])
        self.assertEqual(
            self.get("/api/prompt/" + self.pic).json()["prompt"], "privatepromptfixturez831"
        )
        self.assertEqual(self.post("search", {"query": "privatepromptfixturez831"})["total"], 0)
        self.get("/api/prompt/missing/x", 404)

    def test_case_priority_and_related_images(self):
        for key, method in self.lib.methods.items():
            examples = [ref["pic"] for ref in method["examples"]]
            cases = self.lib.method(key)["cases"]
            self.assertEqual([row["id"] for row in cases[: len(examples)]], examples[:8])
        target = self.lib.method("C02")["examples"][0]
        photo = self.lib.detail(target["pic"])
        evidence = {m["id"]: m["evidence"] for m in photo["methods"]}
        self.assertEqual(evidence["C02"], target["see"])
        similar = photo["similar"]
        self.assertNotIn(photo["id"], [p["id"] for p in similar])
        self.assertEqual(len({p["title"] for p in [photo, *similar]}), 6)

    def test_filters_and_order(self):
        full = self.post("search", {"limit": 50})["pictures"]
        self.assertEqual([r["id"] for r in full[:20]], list(self.lib.featured)[:20])
        page = self.post("search", {"limit": 25, "offset": 25})["pictures"]
        self.assertEqual(page, full[25:])
        a = self.post("search", {"order": "shuffle", "seed": 2686})
        self.assertEqual(a, self.post("search", {"order": "shuffle", "seed": 2686}))
        self.assertNotEqual(a, self.post("search", {"order": "shuffle", "seed": 2687}))
        self.assertEqual(self.post("search", {"favorite": []})["total"], 0)
        self.assertEqual(self.post("search", {"favorite": [self.pic]})["total"], 1)
        self.assertEqual(self.post("search", {"query": self.pic})["pictures"][0]["id"], self.pic)
        self.assertEqual(self.post("methods", {"query": "P1-scan"})["methods"][0]["id"], "P1-scan")
        for row in self.post("search", {"source": "jd", "way": "展示"})["pictures"]:
            self.assertEqual((row["source"], row["way"]), ("jd", "展示"))

    def test_method_relevance_and_negative_constraints(self):
        for query, code in (
            ("用蒸汽表现活力，想做咖啡海报", "C09"),
            ("每个月电费能省多少钱", "C46"),
            ("海报里需要把促销优惠和活动条款说清楚", "C50"),
            ("给孩子介绍一把能装很多东西的旅行箱", "C44"),
            ("画面采用冷光和暖光的反差", "P4-contrast"),
        ):
            with self.subTest(query=query):
                results = self.post("search", {"query": query, "limit": 11, "related": True})
                ids = [m["id"] for m in results["methods"]]
                self.assertIn(code, ids[:3])
                self.assertEqual(len(set(ids)), len(ids))
        results = self.post("search", {"query": "安全海报，不要出现优惠和价格", "related": True})
        self.assertNotIn("C50", [m["id"] for m in results["methods"]])
        for item in results["pictures"]:
            self.assertFalse(any(t in self.lib.docs[item["id"]] for t in ["优惠", "价格"]))
        self.post("search", {"related": 1}, 400)

    def test_exclusions_also_work_without_a_subject(self):
        query = "不要出现价格和优惠、价格。"
        page = self.post("search", {"query": query, "related": True})
        self.assertEqual(page["excluded"], ["价格", "优惠"])
        self.assertTrue(page["filterOnly"])
        long = "abcdefghijklmnopqrst0123456789和" + "9" * 24
        wide = self.post("search", {"query": "不要出现" + long})
        self.assertTrue(wide["filterOnly"])
        self.assertEqual(wide["excluded"], long.split("和"))
        self.assertEqual(page["methods"], [])
        self.assertGreater(page["total"], 0)
        self.assertLess(page["total"], self.post("search", {})["total"])
        for picture in page["pictures"]:
            self.assertFalse(any(word in self.lib.docs[picture["id"]] for word in page["excluded"]))
            self.assertFalse(picture["matched"])
        keys = [item["id"] for item in reversed(page["pictures"][:4])]
        rows = self.post("search", {"query": query, "favorite": keys})
        self.assertEqual([item["id"] for item in rows["pictures"]], keys)
        methods = self.post("methods", {"query": query})
        self.assertTrue(methods["methods"])
        self.assertEqual(methods["excluded"], page["excluded"])
        self.assertNotIn("C50", [m["id"] for m in methods["methods"]])
        self.assertNotIn("excluded", self.post("search", {"query": "不要酒驾"}))

    def test_natural_briefs_show_evidence(self):
        for query, subject, signal in (
            ("给年轻人做一张轻盈跑鞋海报", "跑鞋", "轻"),
            ("做一张饮料海报，想突出冰凉感", "饮料", "冰"),
            ("耳机通话清晰，受众是年轻人", "耳机", "通话"),
            ("清洁牙渍的牙膏广告", "牙膏", "牙渍"),
            ("冰箱自动除霜", "冰箱", "除霜"),
            ("让骑行眼镜的视野更宽广", "眼镜", "视野"),
            ("聚会喝啤酒", "啤酒", "聚会"),
        ):
            with self.subTest(query=query):
                results = self.post("search", {"query": query})["pictures"]
                self.assertTrue(results)
                record = self.lib.docs[results[0]["id"]]
                self.assertIn(subject, record)
                self.assertIn(signal, record)
                for picture in results:
                    material = self.lib.docs[picture["id"]]
                    self.assertTrue(all(t in material for t in picture["matched"]))
                    if "excerpt" in picture:
                        self.assertIn(normalize(picture["excerpt"].lstrip("…")), material)
        self.assertTrue(self.lib.search(query="年轻人")["pictures"])
        self.assertFalse(self.lib.search(query="做一张海报")["pictures"])
        self.assertFalse(self.lib.search(query="zxyzqaql8734")["pictures"])

    def test_image_validation(self):
        for raw in (b"", b"invalid", b"<svg/>", b"x" * (MAX_FILE + 1)):
            with self.assertRaises(ValueError):
                image_files(raw)
        with patch("catalog.MAX_PIXELS", 10), self.assertRaises(ValueError):
            image_files(sample())
        for content, width in zip(image_files(sample()), (864, 640), strict=True):
            self.assertNotIn(b"metadata-test", content)
            with Image.open(BytesIO(content)) as im:
                self.assertEqual(im.format, "WEBP")
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.height, width)
                self.assertFalse(im.getexif())

    def test_upload_rollback(self):
        folder = self.lib.upload_dir
        before_rows = self.lib.db.first("SELECT count(*) FROM uploads")[0]
        before = set(folder.glob("*"))
        with self.assertRaises(ValueError):
            self.lib.write_note({"title": "无效版本", "revision": 3}, sample(150) + b"x")
        link = os.link

        def create_once(src, dst):
            if not str(dst).endswith(".small.webp"):
                raise OSError("测试写入中断")
            link(src, dst)

        with patch("catalog.os.link", side_effect=create_once), self.assertRaises(OSError):
            self.lib.write_note({"title": "rolledbackfixture03xx"}, sample(150) + b"x")
        self.assertEqual(set(folder.glob("*")), before)
        self.assertEqual(self.lib.db.first("SELECT count(*) FROM uploads")[0], before_rows)
        self.assertFalse(
            self.lib.db.first("SELECT 1 FROM notes WHERE instr(content,?)", ("rolledbackfixture03xx",))
        )
        self.assertFalse(self.lib.search(query="rolledbackfixture03xx")["pictures"])

    def test_upload_edit_retrieve(self):
        data = {"title": "透明轮廓", "methods": ["C02"], "insight": "特殊词组甲乙丙丁"}

        def upload(raw):
            return self.client.post(
                "/api/upload",
                headers=API_HEADERS,
                files={"image": ("../../sample.png", raw, "image/png")},
                data={"note": json.dumps(data)},
            )

        self.assertEqual(upload(b"not a PNG").status_code, 400)
        r = upload(sample())
        self.assertEqual(r.status_code, 200)
        pid = r.json()["id"]
        self.assertTrue(pid.startswith("upload/"))
        self.assertTrue(upload(sample()).json()["duplicate"])
        self.assertTrue(upload(sample() + b"new metadata").json()["duplicate"])
        self.assertTrue(self.get("/api/photo/" + pid).json()["canEdit"])
        with TestClient(create_app(self.studio)) as visitor:
            visitor.get("/api/info")
            self.assertFalse(visitor.get("/api/photo/" + pid).json()["canEdit"])
            changed = dict(data, id=pid, revision=1, title="越权改名")
            self.assertEqual(
                visitor.post("/api/note", headers=API_HEADERS, json=changed).status_code, 409
            )
        for suffix in ("", "?full=1"):
            self.assertEqual(self.get("/media/" + pid + suffix).headers["content-type"], "image/webp")
        q = {"query": "特殊词组甲乙丙丁", "method": "C02", "source": "upload", "shape": "portrait"}
        self.assertEqual(self.post("search", q)["pictures"][0]["id"], pid)
        self.assertIn("C02", [r["id"] for r in self.post("methods", {"query": q["query"]})["methods"]])
        self.assertIn(pid, [r["id"] for r in self.get("/api/method/C02").json()["cases"]])
        edit = {**data, "title": "新的名字丙戊", "id": pid, "revision": 1, "methods": ["C05"]}
        self.assertEqual(self.post("note", edit)["revision"], 2)
        self.post("note", edit, 409)
        self.assertEqual(self.post("search", q)["total"], 0)
        self.assertEqual(self.get("/api/photo/" + pid).json()["title"], "新的名字丙戊")
        self.assertFalse(self.get("/api/photo/" + pid).json()["hasPrompt"])

    def test_my_records_and_favorite_order(self):
        keys = list(self.lib.featured)[:4]
        order = [keys[3], keys[0], keys[2]]
        self.assertEqual([v["id"] for v in self.post("search", {"favorite": order})["pictures"]], order)
        methods = ["C09", "C02"]
        self.assertEqual(
            [v["id"] for v in self.post("methods", {"favorite": methods})["methods"]], methods
        )
        for url in ["search", "methods"]:
            for data in ({"mine": "true"}, {"contributor": "local"}, {"space": "local"}):
                self.post(url, data, 400)
        with TestClient(create_app(self.studio)) as visitor:
            self.assertEqual(visitor.get("/api/info").json()["mine"], {"pictures": 0, "methods": 0})

            def own():
                return visitor.post("/api/search", json={"mine": True}, headers=API_HEADERS).json()[
                    "pictures"
                ]

            self.assertEqual(own(), [])
            item = self.lib.write_note({"title": "只标识上传者"}, sample(195), space="another")
            visitor.post(
                "/api/observe", headers=API_HEADERS, json={"id": item["id"], "insight": "两个杯子叠放"}
            )
            self.assertEqual(visitor.get("/api/info").json()["mine"]["pictures"], 1)
            self.assertEqual([v["id"] for v in own()], [item["id"]])
            self.assertNotIn(
                item["id"], [v["id"] for v in self.post("search", {"mine": True})["pictures"]]
            )
            visitor.post(
                "/api/observe",
                headers=API_HEADERS,
                json={"id": item["id"], "revision": 1, "remove": True},
            )
            self.assertEqual(own(), [])
            self.assertEqual(self.lib.search(contributor="another")["pictures"][0]["id"], item["id"])

    def test_independent_observations(self):
        pid = self.pic
        self.get("/api/info")
        data = {"id": pid, "insight": "画面见证芒果屋顶", "tags": "云岚青甲", "methods": ["C02"]}
        second = {"id": pid, "insight": "第二条证据屋顶乙"}
        with TestClient(create_app(self.studio)) as visitor:
            visitor.get("/api/info")
            self.post("note", dict(data, title="替代原标题"), 409)
            self.post("observe", data)
            self.post("observe", data, 409)
            self.assertEqual(
                visitor.post(
                    "/api/observe", headers=API_HEADERS, json=dict(data, revision=1)
                ).status_code,
                409,
            )
            self.assertEqual(
                visitor.post("/api/observe", headers=API_HEADERS, json=second).status_code, 200
            )
            result = self.get("/api/photo/" + pid).json()
            self.assertEqual(len(result["observations"]), 2)
            self.assertEqual(
                [v["insight"] for v in result["observations"] if v["mine"]], [data["insight"]]
            )
            self.assertNotIn("space", json.dumps(result["observations"]))
            self.assertEqual(self.post("search", {"query": "云岚青甲"})["pictures"][0]["id"], pid)
            self.assertIn(
                "C02", [r["id"] for r in self.post("methods", {"query": "云岚青甲"})["methods"]]
            )
            self.post("observe", dict(id=pid, remove=True, revision=1))
            self.assertFalse(self.post("search", {"query": "云岚青甲"})["pictures"])
            self.assertEqual(
                self.get("/api/photo/" + pid).json()["observations"][0]["insight"], second["insight"]
            )
            self.assertEqual(self.post("observe", data)["revision"], 3)
            self.post("observe", dict(data, revision=1), 409)
            self.post("observe", dict(id=pid, remove=True, revision=3))
            visitor.post("/api/observe", headers=API_HEADERS, json=dict(id=pid, revision=1, remove=True))

    def test_story_commit_and_gallery_refresh_share_one_lock(self):
        # 回看画面和保存岗位的结果可能同时刷新目录。先拿到数据库锁时，
        # 另一个线程不能先占住目录锁再等待前者释放数据库。
        def can_reserve_catalog():
            if not self.lib.lock.acquire(blocking=False):
                return False
            self.lib.lock.release()
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            with self.rt.store.transaction():
                self.assertFalse(pool.submit(can_reserve_catalog).result(timeout=3))
                reader = pool.submit(self.lib.summary)
                self.assertIn("pictures", self.lib.search(query="钥匙"))
            self.assertTrue(reader.result(timeout=5))
            for _ in range(2):
                writing = pool.submit(self.rt.start, "钥匙认领海报", wait=True)
                reading = pool.submit(self.lib.search, query="钥匙")
                self.assertIn("pictures", reading.result(timeout=5))
                r = writing.result(timeout=10)
                self.assertEqual(r["state"], "done")
                self.assertEqual(r["result"]["story"]["steps"][1]["role"], "sources")

    def test_two_clients_deduplicate_and_refresh(self):
        with closing(Runtime(self.file, writer=fixture)) as rt:
            other = Catalog(rt, root=self.root)
            data = {"title": "并发合入", "way": "证明"}
            with ThreadPoolExecutor(max_workers=2) as pool:
                writes = [
                    pool.submit(c.write_note, data, sample(225) + b"unique") for c in (self.lib, other)
                ]
            result = [w.result() for w in writes]
            self.assertEqual(sum(v["duplicate"] for v in result), 1)
            pid = result[0]["id"]
            self.assertEqual(result[1]["id"], pid)
            self.assertEqual(other.detail(pid)["title"], "并发合入")
            self.lib.write_note({**data, "id": pid, "revision": 1, "title": "来自另一个窗口"})
            self.assertEqual(other.detail(pid)["title"], "来自另一个窗口")
            with self.assertRaises(Busy):
                other.write_note({**data, "id": pid, "revision": 1})

    def test_edit_preview_and_archive(self):
        fields = {
            "topic": "竖版早餐海报",
            "title": "前台测试",
            "line": "取餐不用等",
            "methods": ["C02", "C02"],
            "images": [self.pic],
            "ratio": "16:9",
        }
        brief = self.post("preview", fields)
        self.assertFalse(brief["complete"])
        self.assertIn("#photo/" + self.pic, brief["prompt"])
        self.assertIn("#method/C02", brief["prompt"])
        self.assertNotIn(self.pic, brief["instructions"])
        self.assertIn("取餐不用等", brief["instructions"])
        self.assertTrue(brief["prompt"].startswith(fields["title"]))
        p = self.post("save", fields)
        self.assertEqual(self.post("save", p)["revision"], p["revision"])
        self.assertEqual(p["methods"], ["C02"])
        self.assertEqual(p["references"][0]["id"], self.pic)
        self.assertEqual(p, self.get("/api/plan/" + p["id"]).json())
        edited = {
            **p,
            "picture": "赶路的人接过纸袋",
            "design": "主标题「取餐不用等」，右侧印 10 元。",
            "line": "路过就拿",
        }
        preview = self.post("preview", edited)
        self.assertTrue(preview["complete"])
        self.assertIn("路过就拿", preview["prompt"])
        self.assertTrue(
            {"标题改动后再看这里", "再核对画幅", "对照原始资料"}
            <= {n["title"] for n in preview["notes"]}
        )
        saved = self.post("save", edited)
        self.post("save", p, 409)
        archived = self.post("archive", {**saved, "archived": True})
        self.post("save", archived, 409)
        for flag, count in ((False, 0), (True, 1)):
            self.assertEqual(
                len(self.post("plans", {"archived": flag, "query": fields["title"]})["projects"]), count
            )
        self.assertFalse(self.post("archive", {**archived, "archived": False})["archived"])

    def wait_job(self, request):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            row = self.post("job", {**request, "action": "status"})
            if row["state"] in ("failed", "done", "stopped"):
                return row
            time.sleep(0.01)
        self.fail("测试任务没有按时结束")

    def test_generation_and_selection(self):
        p = self.post("save", {"topic": "认领钥匙海报", "images": [self.pic], "methods": ["C02"]})
        request = {"id": p["id"], "revision": 1, "token": "f" * 32}
        for v in (True, 1, "yes", None):
            bad = {**request, "confirmed": v}
            if v is True:
                bad["n"] = 0
            self.post("generate", bad, 400)
        with patch.object(self.rt, "writer", None):
            self.post("generate", {**request, "confirmed": True}, 503)
        self.assertFalse(self.get("/api/plan/" + p["id"]).json()["runs"])
        self.post("generate", {**request, "confirmed": True})
        done = self.wait_job(request)
        self.assertEqual(done["state"], "done", done["error"])
        self.assertEqual(done["result"]["focus"], ["C02"])
        self.assertEqual(done, self.post("generate", {**request, "confirmed": True}))
        self.post("generate", {**request, "token": "e" * 32, "confirmed": True}, 409)
        self.post("generate", {**request, "n": 2, "confirmed": True}, 400)
        other = self.post("save", {"topic": "另一个项目"})
        self.post("job", {**request, "id": other["id"], "action": "status"}, 404)
        self.post("generate", {**request, "confirmed": True, "id": other["id"]}, 409)
        self.assertEqual(len(self.get("/api/plan/" + p["id"]).json()["runs"]), 1)
        previous = ""
        for n in (1, 0):
            decision = self.post("adopt", {**request, "number": n})
            project = decision["project"]
            self.assertEqual(len(decision["choice"]["ratings"]), int(bool(n)))
            self.assertEqual(project["images"], p["images"])
            self.assertEqual(project["methods"], p["methods"])
            if n:
                self.assertNotEqual(project["picture"], previous)
                self.assertEqual(project["adoption"]["number"], n)
            else:
                self.assertNotIn("adoption", project)
                self.assertEqual(project["picture"], previous)
            previous = project["picture"]
            request["revision"] = project["revision"]
        self.assertEqual(report(self.lib.net, "verify")["votes"], 0)

    def test_brief_changes_preserve_previous_writing(self):
        p = self.post("save", {"topic": "找钥匙活动", "ratio": "3:4", "methods": ["C02"]})
        request = {"id": p["id"], "revision": p["revision"], "token": "7" * 32}
        self.post("generate", {**request, "confirmed": True})
        done = self.wait_job(request)
        self.assertEqual(done["ratio"], "3:4")
        self.assertEqual(done["result"]["topic"], p["topic"])
        self.assertTrue(
            all(
                i["制图"]["ratio"] == "3:4" and "【构图与空间】" in i["制作说明"]
                for i in done["result"]["ideas"]
            )
        )
        p = self.post("adopt", {**request, "number": 1})["project"]
        self.assertEqual(p["runs"][0]["focus"], ["C02"])
        self.assertEqual(p["runs"][0]["ratio"], "3:4")
        for values in [{"ratio": "1:1"}, {"ratio": "3:4", "methods": []}]:
            p = self.post("save", {**p, **values})
            request["revision"] = p["revision"]
            self.post("adopt", {**request, "number": 2}, 409)
        other = self.post("adopt", {**request, "number": 0})["project"]
        self.assertNotIn("adoption", other)
        self.assertEqual(other["picture"], p["picture"])
        self.assertEqual(other["methods"], [])

    def test_stopped_job_can_retry(self):
        p = self.post("save", {"topic": "失物招领活动"})
        request = {"id": p["id"], "revision": 1, "token": "b" * 32}
        started = Event()
        resume = Event()

        def wait(tasks):
            started.set()
            resume.wait(3)
            return fixture(tasks)

        with patch.object(self.rt, "writer", wait):
            self.post("generate", {**request, "confirmed": True})
            try:
                self.assertTrue(started.wait(3))
                self.post("archive", {**p, "archived": True}, 409)
                self.post(
                    "generate",
                    {**request, "token": "c" * 32, "confirmed": True, "previous": request["token"]},
                    409,
                )
                self.assertEqual(self.post("job", {**request, "action": "stop"})["state"], "stopping")
            finally:
                resume.set()
            self.assertEqual(self.wait_job(request)["state"], "stopped")
        self.post("job", {**request, "action": "retry"}, 400)
        for values in [{"ratio": "2:3"}, {"ratio": "", "methods": ["C02"]}]:
            p = self.post("save", {**p, **values})
            self.post(
                "job", {**request, "revision": p["revision"], "action": "retry", "confirmed": True}, 409
            )
        p = self.post("save", {**p, "methods": []})
        request["revision"] = p["revision"]
        self.post("job", {**request, "action": "retry", "confirmed": True})
        self.assertEqual(self.wait_job(request)["state"], "done")
        modified = self.post("save", {**p, "topic": "完全不同的需求"})
        self.post("adopt", {**request, "revision": modified["revision"], "number": 1}, 409)


if __name__ == "__main__":
    unittest.main()
