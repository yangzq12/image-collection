"""真实分工、校验和事务，Codex 只用手写交付样本替代。"""

import hashlib
import json
import logging
import os
import secrets
import sys
import tempfile
import time
import unittest
import zipfile
from collections import Counter
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

from PIL import Image
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
sys.path.insert(0, str(Path(__file__).parent))
import codex_client
import handoff
import jsonschema
import recording
from catalog import Catalog
from platform_server import create_app
from runtime import ACTIVE, Runtime
from storage import pack
from studio import Studio
from team import collect
from test_flow import TOPIC, fixture
from test_platform import API_HEADERS, sample

REVIEW = {"kept": ["颜色一致"], "concerns": ["请对照原始标签"], "copy": "认领", "next": "核对文案"}
PHOTO = "绝不能当作公共图库图片"


def example(task, *, needs=("E1", "E3", "P1"), plain=False):
    key = task["id"]
    if key == "intake":
        return {
            "subject": "钥匙",
            "facts": ["失物招领"],
            "direction": "把钥匙作为识别标记",
            "visible": [] if "附图数量　0" in task["input"] else [PHOTO],
            "unknown": ["领取时间"],
            "search": ["钥匙", "认领"],
        }
    if task["stage"] == "统稿":
        n = int(task["input"].split("本稿原始附件数量　")[1].splitlines()[0])
        return dict(
            ratio=task["schema"]["properties"]["ratio"]["enum"][0],
            **({"additional": []} if "additional" in task["schema"]["properties"] else {}),
            medium="静物摄影海报。",
            subject="一把铜色钥匙，表面能见到磨损的痕迹。",
            layout="钥匙偏右，左侧留出文字区。",
            view="从桌面上方俯拍，焦点落在齿口。",
            setting="浅色桌面，背景干净。",
            light="左侧柔光，金属边缘明亮。",
            typography="文案左对齐，用深色粗体字。",
            avoid="不要画多余的钥匙。",
            references=["根据图中可见外观还原轮廓。"] * n,
        )
    if task["stage"] == "创意":
        return fixture([{**task, "id": "idea"}], needs=needs)["idea"]
    return fixture([task], plain=plain)[key]


class CreativeSpace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.INFO)
        cls.enterClassContext(patch.dict(os.environ, THINK_DISABLE_CODEX="1"))
        cls.enterClassContext(patch.object(codex_client, "config", return_value="never-run"))
        cls.enterClassContext(patch.object(codex_client, "health", return_value=(True, "test-fixture")))
        cls.enterClassContext(
            patch.object(codex_client, "connect", side_effect=AssertionError("禁止调用真实客户端"))
        )
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.rt = Runtime(cls.root / "test.sqlite3")
        cls.addClassCleanup(cls.rt.close)
        cls.lib = Catalog(cls.rt, root=cls.root)
        cls.studio = Studio(cls.lib)

    def setUp(self):
        self.a = self.enterContext(TestClient(create_app(self.studio)))
        self.b = self.enterContext(TestClient(create_app(self.studio)))
        self.a.get("/api/info")
        self.b.get("/api/info")
        self.calls = []
        self.reply = example

        def deliver(task, name, check, photos):
            check()
            self.calls.append((task, name, photos))
            return self.reply(task)

        self.enterContext(patch("worklog.perform", side_effect=deliver))
        self.draw = self.enterContext(patch.object(codex_client, "draw", return_value=sample(33)))
        self.review = self.enterContext(patch.object(codex_client, "ask", return_value=REVIEW))

    def post(self, action, data, code=200, browser=None):
        res = (browser or self.a).post("/api/" + action, headers=API_HEADERS, json=data)
        self.assertEqual(res.status_code, code, res.text[:180])
        return res.json()

    def upload(self, browser=None, raw=None, code=200):
        res = (browser or self.a).post(
            "/api/material",
            headers=API_HEADERS,
            files={"image": ("原名.png", raw or sample(), "image/png")},
        )
        self.assertEqual(res.status_code, code, res.text[:160])
        return res.json().get("id")

    def plan(self, browser=None, **kw):
        data = {
            "topic": TOPIC,
            "intro": "个人说明，不能出现在分享里",
            "ratio": "3:4",
            "products": [self.upload(browser)],
            **kw,
        }
        return self.post("save", data, browser=browser)

    @staticmethod
    def request(record, **more):
        return {
            "id": record["id"],
            "revision": record["revision"],
            "token": secrets.token_hex(16),
            "confirmed": True,
            "n": 2,
            **more,
        }

    def wait(self, req, api="job", browser=None):
        until = time.monotonic() + 6
        while time.monotonic() < until:
            info = self.post(api, {**req, "action": "status"}, browser=browser)
            if info["state"] not in ACTIVE:
                return info
            time.sleep(0.01)
        self.fail("任务未结束")

    def test_topic_before_scene_and_empty_evidence(self):
        checks = [
            ("冷萃咖啡", ["瓶装冷萃咖啡", "琥珀色玻璃瓶", "米色背景静物"], "咖啡"),
            ("雨伞", ["折叠雨伞", "雨中通勤", "背包"], "雨伞"),
            ("牙膏", ["牙膏", "家庭", "深蓝背景"], "牙膏"),
            ("柠檬茶", ["柠檬茶", "气泡", "透明瓶"], "柠檬茶"),
        ]
        for topic, terms, expected in checks:
            result = collect(self.lib, {"subject": topic, "search": terms}, [])
            cards = result["sources"]
            self.assertIn(expected, cards[0]["title"])
            self.assertEqual(len(cards), len({p["id"] for p in cards}))
            self.assertGreaterEqual(3, len(cards))
            self.assertTrue(all(p["matched"] and not p["selected"] for p in cards))
        missing = collect(self.lib, {"subject": "未知", "search": ["皖隙霖褘", "咣禤", "僖墢"]}, [])
        self.assertEqual(missing["sources"], [])

    def test_subject_before_event_action_and_audience(self):
        checks = [
            (
                "一块布的旅行 旧衣改造帆布包开放日",
                ["帆布包改造", "手缝贴袋", "蓝格子衬衫口袋"],
                "帆布腰包",
            ),
            ("旧书交换会", ["旧书交换活动", "双手递书", "书墙"], "一摞书"),
            ("果汁新品上市", ["橙汁新品上市", "橙子横切", "水花"], "橙汁"),
            ("旧玩具捐赠", ["儿童玩具捐赠", "毛绒熊", "纸箱"], "玩具"),
            ("单车维修开放日", ["自行车维修活动", "车轮", "扳手"], "修自行车"),
            ("公园夜跑活动", ["夜跑宣传", "跑步路线", "反光背心"], "跑步"),
        ]
        for subject, words, expected in checks:
            with self.subTest(subject=subject):
                rows = collect(self.lib, {"subject": subject, "search": words}, [])["sources"]
                self.assertIn(expected, rows[0]["title"])
                for row in rows:
                    evidence = row["title"]
                    if row["link"] == "画面":
                        evidence += " " + row.get("excerpt", "")
                    for term in row["matched"]:
                        self.assertIn(term, evidence)
        for words in (["咣禤新品上市", "招募活动"], ["海报设计", "产品特写", "新品发布"]):
            self.assertFalse(collect(self.lib, {"subject": "咣禤", "search": words}, [])["sources"])

    def test_product_files_never_public(self):
        count = len(self.lib.rows)
        key = self.upload()
        self.assertEqual(self.upload(), key)
        self.assertNotEqual(self.upload(self.b), key)
        self.assertEqual(len(self.lib.rows), count)
        self.upload(raw=b"invalid", code=400)
        route = "/api/material/" + key
        self.assertEqual(self.b.get(route).status_code, 404)
        self.assertEqual(self.b.get(route + "?full=1").status_code, 404)
        r = self.a.get(route + "?full=1")
        self.assertIn("no-store", r.headers["cache-control"])
        self.assertNotIn(b"metadata-test", r.content)
        with Image.open(BytesIO(r.content)) as picture:
            self.assertEqual(picture.size, (384, 864))
            self.assertFalse(picture.getexif())
        missing = self.post("save", {"topic": "新海报", "products": [key]}, 404, self.b)
        self.assertEqual(missing["code"], "material_missing")
        self.assertNotIn(key, missing["error"])
        self.post("save", {"topic": "数量", "products": [key] * 4}, 400)
        self.post("save", {"topic": "资料", "intro": "长" * 6001}, 400)
        p = self.plan()
        self.assertEqual(p["products"], [key])
        self.assertEqual(self.post("plans", {"query": "个人说明"})["projects"][0]["id"], p["id"])
        share = self.post("share", {**p, "publish": True})
        data = self.b.get("/api/share/" + share["key"]).json()
        for sensitive in ["intro", "products", "art", "runs", "个人说明", key]:
            self.assertNotIn(sensitive, pack(data))

    def test_reuse_only_my_photos_and_discard_unused(self):
        self.assertFalse(self.a.get("/api/info").json()["hasMaterials"])
        key = self.upload()
        self.assertTrue(self.a.get("/api/info").json()["hasMaterials"])
        self.assertFalse(self.b.get("/api/info").json()["hasMaterials"])
        self.assertEqual(self.post("materials", {}, browser=self.b)["pictures"], [])
        self.post("materials", {"offset": True}, 400)
        listing = self.post("materials", {})
        self.assertEqual(len(listing["pictures"]), 1)
        photo = listing["pictures"][0]
        self.assertEqual(photo["id"], key)
        self.assertFalse(photo["used"])
        self.assertEqual(set(photo), {"id", "width", "height", "created", "used"})
        drop = {"id": key, "confirmed": True}
        self.post("discard-material", drop, 404, self.b)
        self.post("discard-material", {"id": key}, 400)
        p = self.plan(products=[key])
        self.assertTrue(self.post("materials", {})["pictures"][0]["used"])
        self.post("discard-material", drop, 409)
        self.post("save", {**p, "products": []})
        self.assertTrue(self.post("discard-material", drop)["removed"])
        self.assertFalse(self.a.get("/api/info").json()["hasMaterials"])
        self.assertEqual(self.a.get("/api/material/" + key).status_code, 404)
        self.post("discard-material", drop, 404)
        self.assertNotEqual(self.upload(), key)
        self.assertEqual(self.calls, [])

    def test_photos_needed_by_history_survive_new_brief(self):
        for mode in ("draft", "job"):
            key = self.upload(raw=sample(78 if mode == "draft" else 96))
            plan = self.plan(products=[key], picture="先拍钥匙")
            req = self.request(plan)
            self.post("paint" if mode == "draft" else "generate", req)
            job = self.wait(req, "painting" if mode == "draft" else "job")
            self.assertEqual(job["state"], "done", job)
            self.post("save", {**plan, "products": []})
            self.post("discard-material", {"id": key, "confirmed": True}, 409)
            self.assertEqual(self.a.get("/api/material/" + key).status_code, 200)

    def test_questions_are_not_repeated_as_confirmed_facts(self):
        def echo(task):
            answer = example(task)
            if task["id"] in ("intake", "read"):
                answer["facts"] = ["失物招领", "领取时间？", "领取时间在周末"]
            return answer

        self.reply = echo
        request = self.request(self.plan(intro="失物招领，领取时间在周末"))
        self.post("generate", request)
        done = self.wait(request)
        self.assertEqual(done["state"], "done", done["error"])
        self.assertEqual(done["network"]["intake"]["unknown"], ["领取时间"])
        records = self.post("traces", {"id": request["id"], "source": request["token"]})["calls"]
        for call in [c for c in records if c["role"] in ("intake", "read")]:
            self.assertIn("领取时间？", call["response"]["facts"])
            self.assertEqual(call["adjusted"], {"facts": ["失物招领", "领取时间在周末"]})
        for section in (done["network"]["intake"], done["read"]):
            self.assertEqual(section["facts"], ["失物招领", "领取时间在周末"])
        for task, _, _ in self.calls:
            if task["stage"] == "创意":
                self.assertIn("未知，不得自行编造　领取时间", task["input"])
                self.assertNotIn("领取时间？", task["input"])

    def test_independent_roles_and_real_retrieval(self):
        pic = next(iter(self.lib.featured))
        p = self.plan(images=[pic])
        req = self.request(p)
        self.post("generate", {**req, "confirmed": False}, 400)
        self.post("generate", req)
        done = self.wait(req)
        self.assertEqual(done["state"], "done", done["error"])
        self.assertEqual(self.post("generate", req), done)
        trace = done["network"]
        self.assertEqual(trace["sources"][0]["id"], pic)
        self.assertTrue(trace["sources"][0]["selected"])
        self.assertTrue(all(k in self.lib.methods for k in trace["suggested"]))
        self.assertEqual(len(trace["paths"]), 2)
        self.assertEqual(len(trace["calls"]), len(self.calls))
        self.assertTrue(all(c["state"] == "done" for c in trace["calls"]))
        self.assertEqual(
            Counter(t["stage"] for t, _, _ in self.calls),
            Counter(
                {
                    "资料": 1,
                    "审题": 1,
                    "创意": 2,
                    "盲读": 2,
                    "核对": 1,
                    "元素": 4,
                    "表现": 2,
                    "优选": 1,
                    "统稿": 2,
                }
            ),
        )
        for t, role, photos in self.calls:
            self.assertTrue(role)
            self.assertEqual(len(photos), int(t["stage"] in ("资料", "统稿")))
            if t["stage"] == "盲读":
                self.assertEqual(set(json.loads(t["input"])), {"画面", "图上文字"})
                for private in (PHOTO, TOPIC, p["intro"], "3:4", pic):
                    self.assertNotIn(private, t["input"])
            if t["stage"] in ("创意", "元素", "表现"):
                self.assertEqual(t["input"].count("【岗位 "), 1)
        self.post("job", {**req, "action": "status"}, 404, self.b)
        self.post("adopt", {**req, "number": 1}, 404, self.b)
        for changes in ({"products": []}, {"intro": "新介绍"}, {"images": []}):
            p = self.post("save", {**p, **changes})
            self.post("adopt", {**req, "number": 1, "revision": p["revision"]}, 409)

    def test_new_directions_keep_originals_history_and_reader_independence(self):
        p = self.plan()
        first = self.request(p)
        self.post("generate", first)
        first_job = self.wait(first)
        self.assertEqual(first_job["state"], "done")
        chosen = next(i for i in first_job["result"]["ideas"] if i["编号"].endswith("-2"))
        keep = "保留上稿色调，用更轻松的场景"
        base = first["token"]
        revised = self.request(p, previous=base, basedOn=base, number=2, adjustment=keep, n=1)
        self.post("generate", {**revised, "confirmed": False}, 400)
        self.post("generate", {**revised, "number": 3}, 400)
        self.post("generate", {**revised, "previous": None}, 409)
        self.post("generate", {**revised, "adjustment": "新" * 401}, 400)
        self.post("generate", {**revised, "basedOn": secrets.token_hex(16)}, 404)
        self.post("generate", {k: v for k, v in revised.items() if k != "basedOn"}, 400)
        self.post("generate", revised, 404, self.b)
        other = self.plan()
        self.post("generate", {**revised, "id": other["id"], "previous": None}, 404)
        self.calls.clear()

        def change(task):
            ans = example(task)
            if task["stage"] == "创意":
                ans["ideas"][0]["picture"] = "午后庭院里，铜钥匙挂在小树的枝头，下面是一把藤椅"
            return ans

        self.reply = change
        self.post("generate", revised)
        done = self.wait(revised)
        self.assertEqual(done["state"], "done", done["error"])
        self.assertEqual(self.post("generate", revised), done)
        self.post("generate", {**revised, "adjustment": "另一种"}, 409)
        self.assertEqual(done["materials"]["products"], p["products"])
        self.assertEqual(done["materials"]["intro"], p["intro"])
        pic = chosen["创意"]["画面"]
        self.assertEqual(done["materials"]["iteration"]["reference"]["picture"], pic)
        for task, _, photos in self.calls:
            if task["stage"] == "盲读":
                self.assertNotIn(keep, task["input"])
                self.assertNotIn(pic, task["input"])
                self.assertFalse(photos)
            else:
                self.assertIn(keep, task["input"], task["stage"])
                self.assertIn(pic, task["input"], task["stage"])
            if task["stage"] == "创意":
                self.assertIn("旧稿只用于避重", task["input"])
        self.assertIn(keep, done["result"]["ideas"][0]["制作说明"])
        self.assertEqual(self.wait(first), first_job)
        plan = self.a.get("/api/plan/" + p["id"]).json()
        self.assertEqual([r["adjustment"] for r in plan["runs"]], [keep, None])
        self.assertEqual(plan["picture"], p["picture"])
        self.assertTrue(all(r["matches"] for r in plan["runs"]))
        self.draw.assert_not_called()
        current = self.post("save", {**p, "intro": "修改了资料"})
        self.post(
            "generate",
            {
                **revised,
                "previous": revised["token"],
                "token": secrets.token_hex(16),
                "revision": current["revision"],
            },
            409,
        )

    def test_identical_topic_different_spaces_no_past_or_private_material(self):
        for visitor in (self.a, self.b):
            p = self.plan(visitor, products=[], intro="")
            req = self.request(p, n=1)
            self.post("generate", req, browser=visitor)
            done = self.wait(req, browser=visitor)
            self.assertEqual(done["state"], "done")
            self.assertEqual(len(done["result"]["ideas"]), 1)
            self.assertEqual(done["network"]["intake"]["visible"], [])
        self.assertFalse(any("旧稿只用于避重" in t["input"] for t, _, _ in self.calls))

    def test_exactly_one_retry_for_one_invalid_slot(self):
        def deliver(t):
            answer = example(t)
            if t["id"] == "E-1-E1" and "请按原格式重交" not in t["input"]:
                answer["slots"][0]["design"] = ""
            return answer

        self.reply = deliver
        req = self.request(self.plan())
        self.post("generate", req)
        done = self.wait(req)
        self.assertEqual(done["state"], "done")
        counts = Counter(t["id"] for t, _, _ in self.calls)
        self.assertEqual([k for k, n in counts.items() if n > 1], ["E-1-E1"])
        self.assertEqual(counts["E-1-E1"], 2)

    def test_recover_valid_correction_when_peer_disconnects_or_fails(self):
        for failure in ("disconnect", "invalid"):
            with self.subTest(failure=failure):
                self.calls.clear()

                def deliver(t, fail=failure):
                    answer = example(t)
                    if t["id"] not in {"E-1-E1", "E-2-E1"}:
                        return answer
                    if "请按原格式重交" not in t["input"]:
                        answer["slots"][0]["design"] = ""
                    elif t["id"] == "E-1-E1":
                        answer["slots"][0]["design"] = "修正后保留钥匙轮廓"
                    elif fail == "disconnect":
                        raise codex_client.ProviderError(codex_client.INTERRUPTED)
                    else:
                        answer["slots"][0]["design"] = ""
                    return answer

                self.reply = deliver
                req = self.request(self.plan(topic=TOPIC + failure))
                self.post("generate", req)
                paused = self.wait(req)
                self.assertEqual(paused["state"], "failed")
                self.assertEqual(paused["stage"], "元素")
                self.reply = example
                self.post("job", {**req, "action": "retry"})
                done = self.wait(req)
                self.assertEqual(done["state"], "done", done["error"])
                counts = Counter(t["id"] for t, _, _ in self.calls)
                self.assertEqual(counts["E-1-E1"], 2)
                self.assertEqual(counts["E-2-E1"], 3)
                self.assertIn("修正后保留钥匙轮廓", pack(done["result"]["ideas"]))
                self.assertEqual([k for k, n in counts.items() if n > 1 and not k.endswith("-E1")], [])

    def test_resume_after_interrupted_role_and_no_credentials(self):
        def deliver(t):
            if t["id"] == "E-2-E1":
                raise codex_client.ProviderError(codex_client.NO_LOGIN)
            return example(t)

        self.reply = deliver
        req = self.request(self.plan())
        self.post("generate", req)
        paused = self.wait(req)
        self.assertEqual(paused["state"], "failed")
        self.assertIn("ChatGPT", paused["error"])
        self.assertIn("interrupted", [r["state"] for r in paused["network"]["calls"]])
        self.reply = example
        self.post("job", {**req, "action": "retry", "confirmed": 0}, 400)
        self.post("job", {**req, "action": "retry"})
        done = self.wait(req)
        self.assertEqual(done["state"], "done")
        counts = Counter(t["id"] for t, _, _ in self.calls)
        self.assertEqual([k for k, n in counts.items() if n > 1], ["E-2-E1"])
        self.assertEqual(counts["E-2-E1"], 2)

    def test_drawing_requires_consent_memoizes_and_is_scoped(self):
        p = self.plan(picture="摆在桌面上的钥匙", line="请认领")
        req = self.request(p)
        for wrong in (1, "true", False, None):
            self.post("paint", {**req, "confirmed": wrong}, 400)
        self.post("paint", req, 404, self.b)
        self.draw.assert_not_called()
        self.post("paint", req)
        job = self.wait(req, "painting")
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["review"], REVIEW)
        self.assertTrue(job["ready"])
        self.assertEqual(job, self.post("paint", req))
        self.draw.assert_called_once()
        self.review.assert_called_once()
        self.assertEqual(len(self.draw.call_args.args[1]), 1)
        self.assertEqual(len(self.review.call_args.kwargs["photos"]), 2)
        self.assertNotIn(p["intro"], self.draw.call_args.args[0])
        self.post("paint", {**req, "note": "不同请求"}, 409)
        self.post("paint", self.request(p), 409)
        self.post("painting", {**req, "action": "status"}, 404, self.b)
        route = "/api/art/" + req["token"]
        self.assertEqual(self.b.get(route + "?full=1").status_code, 404)
        self.assertEqual(self.b.get(route + "?download=1").status_code, 404)
        image = self.a.get(route + "?download=1")
        self.assertEqual(image.content, sample(33))
        self.assertIn("no-store", image.headers["cache-control"])
        self.assertIn("attachment", image.headers["content-disposition"])
        self.assertEqual(self.a.get(route).headers["content-type"], "image/webp")
        self.assertEqual(self.post("plans", {})["projects"][0]["art"], job["token"])
        another = self.plan(picture="另一稿")
        self.post("paint", self.request(another, parent=job["token"]), 400)
        request2 = self.request(p, parent=job["token"], previous=job["token"], note="把标题放大")
        self.post("paint", request2)
        self.assertTrue(self.wait(request2, "painting")["ready"])
        self.assertIn("把标题放大", self.draw.call_args.args[0])
        self.assertEqual(len(self.draw.call_args.args[1]), 2)
        self.assertEqual(len(self.a.get("/api/plan/" + p["id"]).json()["art"]), 2)
        link = self.post("share", {**p, "publish": True})
        self.assertNotIn(job["token"], self.b.get("/api/share/" + link["key"]).text)

    def test_handwritten_art_keeps_the_right_brief_and_reference(self):
        plan = self.plan(picture="黄底的银色钥匙", line="旧标题", design="竖排")
        req = self.request(plan)
        self.post("paint", req)
        self.wait(req, "painting")
        latest = self.post("save", {**plan, "line": "新标题", "products": []})
        self.assertNotIn("intro", latest["art"][0]["manual"])
        self.assertEqual(latest["art"][0]["manual"]["products"], plan["products"])
        self.assertEqual(latest["art"][0]["manual"]["line"], "旧标题")
        self.post("paint", self.request(latest, parent=req["token"], previous=req["token"]), 409)
        latest = self.post("save", {**latest, "products": plan["products"]})
        self.post("paint", self.request(latest, parent=req["token"], previous=req["token"]), 409)
        self.draw.assert_called_once()
        second = self.request(latest, previous=req["token"])
        self.post("paint", second)
        self.assertEqual(self.wait(second, "painting")["manual"]["line"], "新标题")
        self.assertEqual(len(self.draw.call_args.args[1]), 1)
        # 只更新名称不会让当前手稿失效。
        latest = self.post("save", {**latest, "title": "门店活动"})
        third = self.request(latest, previous=second["token"], parent=second["token"], note="加粗字")
        self.post("paint", third)
        self.assertTrue(self.wait(third, "painting")["ready"])

    def test_list_compares_intro_exactly_without_copying_it_for_every_run(self):
        plan = self.plan(intro="美式  16 元")
        req = self.request(plan)
        self.post("generate", req)
        self.wait(req)
        current = self.a.get("/api/plan/" + plan["id"]).json()
        run = current["runs"][0]
        self.assertTrue(run["matches"])
        self.assertFalse({"intro", "original", "products", "images"}.intersection(run))
        changed = self.post("save", {**plan, "intro": "美式 16 元"})
        self.assertFalse(changed["runs"][0]["matches"])
        self.post("paint", self.request(changed, source=req["token"], number=1), 409)
        self.draw.assert_not_called()

    def test_find_a_photograph_by_the_recognized_subject(self):
        record = self.plan(topic="请为素材中的主体设计一张海报")
        req = self.request(record)
        self.post("generate", req)
        self.wait(req)

        def find(browser=None):
            return self.post("plans", {"query": "钥匙"}, browser=browser)["projects"]

        self.assertEqual(find()[0]["subject"], "钥匙")
        self.assertEqual(find()[0]["topic"], record["topic"])
        self.assertEqual(find(self.b), [])
        self.post("save", {**record, "products": [], "intro": "换成了另一种商品"})
        self.assertEqual(find(), [])

    def test_progress_is_private_and_never_resends_the_brief(self):
        record = self.plan(picture="钥匙")
        rival = self.plan(self.b, topic="另一个浏览器的方案")
        wanted = {"ids": [record["id"], rival["id"], record["id"]]}
        before = self.post("progress", wanted)["projects"]
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0]["id"], record["id"])
        self.assertEqual(self.post("progress", wanted, browser=self.b)["projects"][0]["id"], rival["id"])
        self.assertEqual(self.post("progress", {"ids": [record["id"]]}, browser=self.b)["projects"], [])
        for ids in [None, record["id"], [record["id"]] * 25, ["123"]]:
            self.post("progress", {"ids": ids}, 400)
        req = self.request(record, draw=True)
        self.post("generate", req)
        self.wait(req)
        self.wait(req, "painting")
        after = self.post("progress", wanted)["projects"][0]
        self.assertEqual(after["state"], "done")
        self.assertTrue(after["painted"])
        self.assertEqual(after["art"], req["token"])
        self.assertEqual(after["paintPhase"], "done")
        self.assertFalse(
            {
                "topic",
                "intro",
                "products",
                "picture",
                "methods",
                "review",
                "source",
                "error",
            }.intersection(after)
        )
        self.draw.assert_called_once()
        self.assertEqual(self.post("plans", {})["projects"][0]["art"], req["token"])

    def test_card_carries_the_right_excerpt_only_without_a_cover(self):
        plan = self.plan(products=[])
        req = self.request(plan)
        self.post("generate", req)
        job = self.wait(req)

        def card():
            return self.post("plans", {})["projects"][0]

        best = job["network"]["order"][0]["no"]
        chosen = next(p for p in job["network"]["paths"] if p["no"] == best)["idea"]
        summary = card()
        self.assertEqual(summary["quote"]["number"], best)
        self.assertEqual(summary["quote"]["text"], chosen["line"] or chosen["picture"])
        self.assertEqual(summary["directions"], 2)
        self.assertEqual(summary["finishedImages"], 0)
        changed = self.post("save", {**plan, "topic": "改成一份全新的题目"})
        self.assertIsNone(card()["quote"])
        manual = self.post("save", {**changed, "line": "手稿上的字", "picture": "红色钥匙"})
        self.assertEqual(card()["quote"]["text"], "手稿上的字")
        drawing = self.request(manual)
        self.post("paint", drawing)
        self.assertTrue(self.wait(drawing, "painting")["ready"])
        self.assertIsNone(card()["quote"])
        self.assertEqual(card()["finishedImages"], 1)

    def test_search_returns_only_visible_matching_deliveries_in_this_space(self):
        plan = self.plan()
        req = self.request(plan)
        self.post("generate", req)
        self.assertEqual(self.wait(req)["state"], "done")
        find = {"query": "街边店铺", "includeIdeas": True}
        self.assertFalse(self.post("plans", {**find, "includeIdeas": False})["projects"])
        self.post("plans", {**find, "includeIdeas": 1}, 400)
        self.assertFalse(self.post("plans", find, browser=self.b)["projects"])
        self.assertFalse(self.post("plans", {**find, "query": PHOTO})["projects"])
        self.assertFalse(self.post("plans", {**find, "query": "读者看到钥匙"})["projects"])
        self.assertNotIn("ideaMatch", self.post("plans", {})["projects"][0])
        row = self.post("plans", find)["projects"][0]
        self.assertEqual(row["id"], plan["id"])
        hit = row["ideaMatch"]
        self.assertEqual(hit["token"], req["token"])
        self.assertEqual(hit["number"], 2)
        self.assertEqual(hit["term"], find["query"])
        self.assertEqual(hit["field"], "画面")
        self.assertNotIn(plan["intro"], pack(row))
        self.assertNotIn("帆布袋", pack(row))
        self.assertFalse(self.post("plans", {**find, "offset": 1})["projects"])
        self.post("archive", {**plan, "archived": True})
        self.assertFalse(self.post("plans", find)["projects"])
        self.assertEqual(self.post("plans", {**find, "archived": True})["projects"][0]["ideaMatch"], hit)

    def test_continue_starts_from_last_request_and_does_not_bump_revision(self):
        old = self.plan(picture="桌上的钥匙")
        image = self.request(old)
        self.post("paint", image)
        self.assertTrue(self.wait(image, "painting")["ready"])
        other = self.plan(topic="更晚保存的手稿")

        def recent():
            return self.post("plans", {})["projects"][0]

        self.assertEqual(recent()["id"], other["id"])
        self.post("paint", image)
        self.assertEqual(recent()["id"], other["id"])

        # 早先有图的旧方案换个思路，交稿和已有图片的时间甚至可以相同。
        req = self.request(old)
        self.post("generate", req)
        done = self.wait(req)
        self.rt.store.rows(
            "UPDATE illustrations SET created=? WHERE token=?", (done["created"], image["token"])
        )
        top = recent()
        self.assertEqual(top["id"], old["id"])
        self.assertFalse(top["painted"])
        self.assertEqual(top["art"], image["token"])
        get = "/api/plan/" + old["id"]
        view = self.a.get(get).json()
        self.assertEqual(view["latestTask"], {"token": req["token"], "painting": False})
        self.assertEqual(view["updated"], old["updated"])
        self.assertEqual(view["revision"], old["revision"])
        next_image = self.request(old, source=req["token"], number=1, previous=image["token"])
        self.post("paint", next_image)
        self.assertTrue(self.wait(next_image, "painting")["ready"])
        self.post("generate", req)
        self.assertTrue(recent()["painted"])
        self.assertEqual(
            self.a.get(get).json()["latestTask"], {"token": next_image["token"], "painting": True}
        )
        self.assertEqual(self.b.get(get).status_code, 404)
        self.rt.store.rows("DELETE FROM project_activity WHERE project=?", (old["id"],))
        self.assertTrue(self.post("progress", {"ids": [old["id"]]})["projects"][0]["painted"])
        self.assertIsNone(self.a.get(get).json()["latestTask"])

    def test_delivered_instructions_survive_template_changes(self):
        plan = self.plan()
        req = self.request(plan)
        self.post("generate", req)
        done = self.wait(req)
        ideas = done["result"]["ideas"]
        first = next(i for i in ideas if i["编号"].endswith("-1"))
        draw = self.request(plan, source=req["token"], number=1)
        with patch("flow.rendering", side_effect=AssertionError("不应重排已交付的稿子")):
            self.assertEqual(self.wait(req)["result"]["ideas"], ideas)
            self.post("paint", draw)
            self.assertTrue(self.wait(draw, "painting")["ready"])
            self.assertIn(first["制作说明"], self.draw.call_args.args[0])
            adopted = self.post("adopt", {**req, "number": 1})
            self.assertEqual(adopted["project"]["picture"], first["创意"]["画面"])
        # 旧记录没有快照时仍能打开，反馈和检查各自更新。
        old = self.rt.store.session(done["session"])
        self.assertEqual(old.pop("delivery"), ideas)
        self.rt.store.save(old)
        self.assertEqual(self.wait(req)["result"]["ideas"], ideas)

    def test_recommended_drawing_once_and_no_implicit_adoption(self):
        p = self.plan()
        req = self.request(p, draw=True)
        self.post("generate", {**req, "draw": 1}, 400)
        self.post("generate", req)
        done = self.wait(req)
        self.assertEqual(done["state"], "done")
        self.assertTrue(done["draw"])
        image = self.wait(req, "painting")
        self.assertTrue(image["ready"])
        self.assertEqual(image["number"], done["network"]["order"][0]["no"])
        self.assertEqual(done, self.post("generate", req))
        self.draw.assert_called_once()
        self.post("generate", {**req, "draw": False}, 409)
        self.assertNotIn("adoption", self.a.get("/api/plan/" + p["id"]).json())
        self.post("paint", self.request(p, source=req["token"], number=3), 400)

    def test_keep_completed_png_if_review_fails(self):
        req = self.request(self.plan(picture="钥匙"))
        self.review.side_effect = codex_client.ProviderError(codex_client.LIMIT)
        self.post("paint", req)
        info = self.wait(req, "painting")
        self.assertEqual(info["state"], "done")
        self.assertIn("校对未完成", info["error"])
        self.assertTrue(info["ready"])
        self.assertIsNone(info["review"])

    def test_retry_only_proof_never_redraws_or_repeats_request(self):
        p = self.plan(picture="钥匙")
        req = self.request(p)
        self.review.side_effect = codex_client.ProviderError(codex_client.INTERRUPTED)
        self.post("paint", req)
        before = self.wait(req, "painting")
        self.assertTrue(before["ready"])
        original = self.a.get("/api/art/" + req["token"] + "?full=1").content
        first = self.review.call_args
        retry = {**req, "action": "review", "request": secrets.token_hex(16)}
        self.post("painting", retry, 404, self.b)
        self.post("painting", {**retry, "confirmed": 1}, 400)
        self.post("painting", {**retry, "revision": 777}, 409)
        self.post("painting", {**retry, "request": "x"}, 400)
        self.review.assert_called_once()
        self.post("painting", retry)
        again = self.wait(req, "painting")
        self.assertEqual(again["review"], None)
        self.assertEqual(self.post("painting", retry), again)
        self.assertEqual(self.review.call_count, 2)
        self.review.side_effect = None
        req2 = {**retry, "request": secrets.token_hex(16)}
        self.post("painting", req2)
        finished = self.wait(req, "painting")
        self.assertEqual(finished["review"], REVIEW)
        self.assertEqual(self.post("painting", req2), finished)
        self.assertEqual(self.post("painting", {**req2, "request": secrets.token_hex(16)}), finished)
        self.assertEqual(self.review.call_count, 3)
        self.assertEqual(first.args, self.review.call_args.args)
        self.assertEqual(first.kwargs["photos"], self.review.call_args.kwargs["photos"])
        self.assertEqual(self.a.get("/api/art/" + req["token"] + "?full=1").content, original)
        self.assertEqual(len(self.a.get("/api/plan/" + p["id"]).json()["art"]), 1)
        self.draw.assert_called_once()

    def test_cancel_proof_while_queued_keeps_image(self):
        p = self.plan(picture="一串钥匙")
        req = self.request(p)
        self.review.side_effect = codex_client.ProviderError(codex_client.LIMIT)
        self.post("paint", req)
        self.wait(req, "painting")
        newer = self.request(p, previous=req["token"])
        self.post("paint", newer)
        self.wait(newer, "painting")
        allow = Event()
        hold = self.rt.illustrations.pool.submit(allow.wait, 6)
        try:
            self.post("painting", {**req, "action": "review", "request": secrets.token_hex(16)})
            self.assertEqual(
                self.post("progress", {"ids": [p["id"]]})["projects"][0]["paintPhase"], "reviewing"
            )
            stopped = self.post("painting", {**req, "action": "stop"})
            self.assertTrue(stopped["ready"])
            self.assertEqual(stopped["state"], "done")
            self.assertIn("校对未完成", stopped["error"])
        finally:
            allow.set()
            hold.result()
        self.assertEqual(self.review.call_count, 2)
        self.assertEqual(self.draw.call_count, 2)

    def test_stop_prevents_extra_calls_and_blocks_archive(self):
        wait = Event()
        began = Event()

        def draw(source, inputs, check, event):
            event("drawing")
            began.set()
            wait.wait(5)
            check()

        self.draw.side_effect = draw
        p = self.plan(picture="橙色招牌")
        req = self.request(p)
        self.post("paint", req)
        self.assertTrue(began.wait(2))
        try:
            self.post("archive", {**p, "archived": True}, 409)
            self.post("paint", self.request(p, previous=req["token"]), 409)
            self.post("painting", {**req, "action": "stop"}, 404, self.b)
            self.assertEqual(self.post("painting", {**req, "action": "stop"})["state"], "stopping")
        finally:
            wait.set()
        self.assertEqual(self.wait(req, "painting")["state"], "stopped")
        self.review.assert_not_called()
        self.assertEqual(self.a.get("/api/art/" + req["token"]).status_code, 404)
        self.assertTrue(self.post("archive", {**p, "archived": True})["archived"])

    def test_direct_information_route(self):
        self.reply = lambda t: example(t, plain=True)
        p = self.plan(products=[], topic="列出领钥匙的步骤")
        req = self.request(p, n=1)
        self.post("generate", req)
        job = self.wait(req)
        self.assertEqual(job["state"], "done")
        self.assertTrue(job["read"]["plain"])
        self.assertEqual(
            [t["stage"] for t, _, _ in self.calls],
            ["资料", "审题", "信息", "盲读", "核对", "表现", "优选", "统稿"],
        )
        self.assertEqual([t["post"] for t, _, _ in self.calls if "post" in t], ["E5", "P1"])
        self.draw.assert_not_called()

    def test_direct_format_keeps_user_lines_and_logs_what_changed(self):
        from team import original_lines

        original = "NIVO 冷萃咖啡\n单瓶 18 元"
        sentence = "NIVO 冷萃咖啡，单瓶 18 元。"
        self.assertEqual(original_lines(original, sentence), original)
        for different in ("NIVO 冷萃咖啡", "单瓶 18 元，NIVO 冷萃咖啡。", "NIVO 冷萃咖啡，单瓶 81 元。"):
            self.assertEqual(original_lines(original, different), different)
        self.assertEqual(original_lines("1\n800 元", "1,800 元"), "1,800 元")

        def respond(t):
            answer = example(t, plain=True)
            if t["id"].startswith("I-"):
                answer["line"] = sentence
            return answer

        self.reply = respond
        p = self.plan(products=[], topic="给冷萃咖啡做张价签", intro=original)
        req = self.request(p, n=1)
        self.post("generate", req)
        job = self.wait(req)
        self.assertEqual(job["state"], "done", job.get("error"))
        query = {"id": p["id"], "source": req["token"]}
        calls = self.post("traces", query)["calls"]
        c = next(entry for entry in calls if entry["role"] == "E5")
        self.assertEqual(c["response"]["line"], sentence)
        self.assertEqual(c["adjusted"], {"line": original})
        self.assertEqual(job["result"]["ideas"][0]["创意"]["主要的一句字"], original)
        packet = self.post("render-input", {**query, "number": 1})
        self.assertEqual(next(v["text"] for v in packet["sections"] if v["key"] == "copy"), original)
        self.assertIn("程序整理后的字段", self.check_record_pack(query))

    def test_complete_roster_matches_task_generator(self):
        info = self.a.get("/api/roles").json()
        self.assertEqual((info["agents"], info["programs"], info["links"]), (25, 1, 81))
        roles = {r["id"]: r for group in info["groups"] for r in group["roles"]}
        self.assertEqual(len(roles), 26)
        for key, role in roles.items():
            with self.subTest(role=key):
                design = self.a.get("/api/role/" + key).json()
                self.assertEqual(design["role"], role)
                self.assertEqual(
                    len([c for c in design["cards"] if c["status"] == "在用"]), role["count"]
                )
                self.assertNotIn(PHOTO, pack(design))
                self.assertTrue(design["variants"])
                for example in design["variants"]:
                    if key == "sources":
                        self.assertIn("references", example["policy"]["tools"])
                        continue
                    self.assertEqual(example["policy"]["skills"], [])
                    req = example["request"]
                    session = req["thread/start"]
                    self.assertEqual(session["modelProvider"], "openai")
                    self.assertTrue(session["ephemeral"])
                    self.assertNotIn("cwd", session)
                    if key == "paint":
                        self.assertEqual(example["policy"]["tools"], ["image_generation"])
                        self.assertNotIn("outputSchema", req["turn/start"])
                    else:
                        self.assertTrue(
                            session["developerInstructions"].startswith("本次岗位　" + role["name"])
                        )
                        self.assertEqual(example["policy"]["tools"], [])
                        jsonschema.Draft202012Validator.check_schema(req["turn/start"]["outputSchema"])
        self.assertEqual(self.a.get("/api/role/unknown").status_code, 404)
        self.assertEqual(self.calls, [])
        self.draw.assert_not_called()

    def test_dispatches_match_each_actual_role_and_its_original_inputs(self):
        plan = self.plan()
        req = self.request(plan)
        self.post("generate", req)
        job = self.wait(req)
        self.assertEqual(job["state"], "done")
        query = {"id": plan["id"], "source": req["token"]}
        self.post("traces", query, 404, self.b)
        self.post("traces", {**query, "id": self.plan()["id"]}, 404)
        receipt = self.post("traces", query)
        calls = receipt["calls"]
        self.assertEqual(len(calls), len(self.calls) + 1)
        self.assertEqual(calls[1]["role"], "sources")
        self.assertEqual(calls[1]["response"]["sources"], job["network"]["sources"])
        for task, title, photos in self.calls:
            call = next(r for r in calls if r["task"] == task["id"])
            self.assertEqual(call["title"], title)
            self.assertEqual(
                call["request"],
                codex_client.request_fields(
                    title, task["rules"], task["input"], task["schema"], len(photos)
                ),
            )
            self.assertEqual(call["response"], example(task))
            self.assertEqual(
                [f["sha256"] for f in call["images"]], [recording.digest(p) for p in photos]
            )
            self.assertEqual(call["state"], "done")
            self.assertNotIn("threadId", pack(call))
            self.assertNotIn("/home/", pack(call))
            self.assertEqual(call["digest"], recording.fingerprint(call["request"], call["images"]))
        rank = next(c for c in calls if c["role"] == "rank")
        self.assertEqual(set(rank["mapping"]["letters"].values()), {1, 2})
        self.assertEqual(
            [rank["mapping"]["letters"][r["letter"]] for r in rank["response"]["order"]],
            [r["no"] for r in job["network"]["order"]],
        )
        # 老任务没有覆盖率的数据，不可用现在的模板推算。
        self.rt.store.rows("DELETE FROM dispatches WHERE owner=? AND task='intake'", (job["session"],))
        legacy = self.post("traces", query)["calls"][0]
        self.assertEqual(legacy["kind"], "legacy")
        self.assertIsNone(legacy["request"])
        self.assertEqual(legacy["response"], calls[0]["response"])

    def check_file_pack(self, body, packet):
        response = self.a.post(
            "/api/render-files", headers=API_HEADERS, json={**body, "digest": packet["digest"]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertIn("application/zip", response.headers["content-type"])
        with zipfile.ZipFile(BytesIO(response.content)) as z:
            self.assertIsNone(z.testzip())
            manifest = json.loads(z.read("request.json"))
            self.assertEqual(z.read("prompt.txt").decode(), handoff.prompt(packet))
            self.assertEqual(manifest["request"], packet["request"])
            self.assertEqual(len(z.namelist()), len(packet["images"]) + 2)
            self.assertNotIn(body["id"], pack(manifest))
            result = []
            for item in manifest["images"]:
                self.assertNotIn("key", item)
                path = item["file"]
                self.assertEqual(manifest["request"]["turn/start"]["input"][item["index"]]["path"], path)
                result.append(z.read(path))
                self.assertEqual(hashlib.sha256(result[-1]).hexdigest(), item["sha256"])
            return result

    def check_record_pack(self, body):
        self.post("record-files", body, 404, self.b)
        response = self.a.post("/api/record-files", json=body, headers=API_HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(response.headers["content-length"]), len(response.content))
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertEqual(response.headers["content-type"], "application/zip")
        expected = self.post("traces", body)
        with zipfile.ZipFile(BytesIO(response.content)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(json.loads(z.read("records.json")), expected)
            index = z.read("index.html").decode()
            self.assertNotIn("<script", index)
            self.assertNotIn("/home/", index)
            self.assertEqual(index.count("<article "), len(expected["calls"]))
            paths = set()
            mapping = json.loads(z.read("files.json"))["calls"]
            for call, entry in zip(expected["calls"], mapping, strict=True):
                for item, ref in zip(call["images"], entry["images"], strict=True):
                    self.assertEqual(ref["index"], item["index"])
                    self.assertEqual(
                        ref["file"], call["request"]["turn/start"]["input"][item["index"]]["path"]
                    )
                    paths.add(ref["path"])
                    self.assertEqual(recording.digest(z.read(ref["path"])), item["sha256"])
                if call["role"] == "paint" and call["response"]:
                    paths.add(entry["output"])
                    self.assertEqual(
                        recording.digest(z.read(entry["output"])), call["response"]["sha256"]
                    )
            self.assertEqual(set(z.namelist()), paths | {"index.html", "records.json", "files.json"})
            for file in paths:
                self.assertIn(file, index)
            return index

    def test_offline_records_export_only_current_session_and_escaped_text(self):
        p = self.plan(topic='给咖啡做海报 <script>alert("x")</script>')
        query = {"id": p["id"]}
        self.post("record-files", query, 404)
        req = self.request(p)
        self.post("generate", req)
        self.wait(req)
        query["source"] = req["token"]
        page = self.check_record_pack(query)
        self.assertIn("&lt;script&gt;", page)
        self.post("record-files", {**query, "id": self.plan()["id"]}, 404)
        with patch("materials.image", return_value=sample(99)):
            self.post("record-files", query, 409)

    def test_same_multimodal_input_for_preview_file_client_and_revisions(self):
        keys = [self.upload(raw=sample(num)) for num in (33, 66, 99)]
        plan = self.plan(products=keys)
        req = self.request(plan, n=1)
        self.post("generate", req)
        result = self.wait(req)
        self.assertEqual(result["state"], "done")
        body = self.request(plan, source=req["token"], number=1, note="瓶盖保留橘色")
        p = self.post("render-input", body)
        self.draw.assert_not_called()
        idea = result["result"]["ideas"][0]
        self.assertEqual([x["key"] for x in p["images"]], keys)
        self.assertEqual(p["ratio"], plan["ratio"])
        self.assertIn(idea["制作说明"], handoff.prompt(p))
        self.assertIn(body["note"], handoff.prompt(p))
        self.assertEqual(
            handoff.prompt(p), "\n\n".join("【" + r["title"] + "】\n" + r["text"] for r in p["sections"])
        )
        photos = self.check_file_pack(body, p)
        self.assertEqual(
            photos, [self.a.get("/api/material/" + key + "?full=1").content for key in keys]
        )
        for endpoint in ("render-input", "render-files", "paint"):
            self.post(endpoint, body, 404, self.b)
            self.post(endpoint, {**body, "note": "换了要求", "digest": p["digest"]}, 409)
        self.draw.assert_not_called()
        self.post(
            "paint",
            {**body, "digest": p["digest"], "instructions": "不可信的自定义输入", "products": []},
        )
        pic = self.wait(body, "painting")
        self.assertEqual(pic["digest"], p["digest"])
        self.assertEqual(self.draw.call_args.args, (handoff.prompt(p), photos))
        q = {"id": plan["id"], "art": pic["token"]}
        self.assertEqual(self.post("render-input", q)["request"], p["request"])
        self.post("render-files", q, 404, self.b)
        rev = self.request(
            plan,
            parent=pic["token"],
            previous=pic["token"],
            source=req["token"],
            number=1,
            note="标题放大",
        )
        later = self.post("render-input", rev)
        self.assertEqual([i["kind"] for i in later["images"]], ["product"] * 3 + ["parent"])
        route = "/api/attachment/" + pic["token"]
        self.assertEqual(self.b.get(route).status_code, 404)
        self.assertEqual(self.a.get(route + "?position=3").status_code, 400)
        self.assertEqual(self.check_file_pack(rev, later), [*photos, self.a.get(route).content])
        self.post("paint", {**rev, "digest": later["digest"]})
        other = self.wait(rev, "painting")
        self.assertTrue(other["ready"])
        entries = self.post("traces", body)["calls"][-4:]
        self.assertEqual([e["role"] for e in entries], ["paint", "proof", "paint", "proof"])
        self.assertEqual(entries[2]["request"], later["request"])
        self.assertEqual(entries[2]["response"]["sha256"], recording.digest(sample(33)))
        proof = entries[-1]
        self.assertEqual(proof["response"], REVIEW)
        self.assertEqual(
            [e["sha256"] for e in proof["images"]],
            [recording.digest(img) for img in self.review.call_args.kwargs["photos"]],
        )
        changed = self.post("save", {**plan, "products": [], "intro": "新资料"})
        self.assertEqual(self.check_file_pack(q, p), photos)
        self.assertEqual(self.post("render-input", body)["digest"], p["digest"])
        self.post("paint", {**body, "revision": changed["revision"]}, 409)
        self.check_record_pack(body)

    def test_only_explicit_gallery_choices_become_files_and_are_archived(self):
        keys = list(self.lib.featured)[:2]
        p = self.plan(images=keys, picture="以实物为主，不保留背景。")
        body = self.request(p)
        self.assertFalse(self.post("render-input", body)["available"])
        for key in keys:
            self.enterContext(patch.dict(self.lib.rows[key], hasImage=True))
        pending = self.post("render-input", body)
        self.assertEqual([a["id"] for a in pending["available"]], keys)
        self.assertEqual(len(pending["images"]), 1)
        a, b = ({"id": k, "use": m} for k, m in zip(keys, ("texture", "palette"), strict=True))
        for guides in (
            [a, a],
            [b, {"id": "../etc", "use": "layout"}],
            None,
            [{**a, "use": "custom"}],
            [a, b, b],
        ):
            self.post("render-input", {**body, "guides": guides}, 400)
        body["guides"] = [b, a]
        f = self.root / "style.png"
        f.write_bytes(sample(77))
        with patch.object(self.lib, "file", return_value=f):
            saved = self.post("render-input", body)
            self.assertEqual([a["key"] for a in saved["images"]], [*p["products"], keys[1], keys[0]])
            self.assertEqual([a["label"] for a in saved["images"]], ["主体参考", "配色参考", "质感参考"])
            self.post("paint", {**body, "digest": pending["digest"]}, 409)
            files = self.check_file_pack(body, saved)
            for index in (1, 2):
                ref = saved["images"][index]
                route = "/media/" + ref["key"] + "?reference="
                self.assertEqual(self.a.get(route + ref["sha256"]).content, files[index])
                self.assertEqual(self.a.get(route + "wrong").status_code, 400)
                self.assertEqual(self.a.get(route + "0" * 64).status_code, 409)
            f.write_bytes(sample(118))
            self.post("paint", {**body, "digest": saved["digest"]}, 409)
            f.write_bytes(sample(77))
            self.post("paint", {**body, "digest": saved["digest"]})
            job = self.wait(body, "painting")
            self.assertTrue(job["ready"])
            self.assertEqual(self.draw.call_args.args[1], files)
        # 修改或卸载图库仍能按照原稿包取图，且不暴露给其他浏览器。
        f.unlink()
        self.assertEqual(files, self.check_file_pack({"art": job["token"], "id": p["id"]}, saved))
        for index in (1, 2):
            path = f"/api/attachment/{job['token']}?position={index}"
            self.assertEqual(self.a.get(path).content, files[index])
            self.assertEqual(self.b.get(path).status_code, 404)
        calls = self.post("traces", {"id": p["id"]})["calls"]
        self.assertEqual([c["role"] for c in calls], ["paint", "proof"])
        self.post("traces", {"id": p["id"]}, 404, self.b)
        self.check_record_pack({"id": p["id"]})
        # 底图所用图库照片已经移除，修改版仍可沿用归档副本，且不自动发送未选图片。
        new = self.request(p, parent=job["token"], previous=job["token"], note="保留底图结构")
        show = self.post("render-input", new)
        self.assertEqual([entry["saved"]["use"] for entry in show["available"]], ["palette", "texture"])
        self.assertEqual([item["kind"] for item in show["images"]], ["product", "parent"])
        self.post("render-input", {**new, "retry": job["token"]}, 400)
        self.post("render-input", new, 404, self.b)
        current = {**new, "guides": [{**a, "use": "layout"}]}
        modified = self.post("render-input", current)
        self.assertEqual(modified["images"][1]["sha256"], saved["images"][2]["sha256"])
        self.assertEqual(modified["images"][1]["label"], "构图参考")
        self.assertEqual(self.check_file_pack(current, modified)[1], files[2])
        self.draw.side_effect = codex_client.ProviderError(codex_client.LIMIT)
        self.post("paint", {**current, "digest": modified["digest"]})
        failed = self.wait(current, "painting")
        self.assertEqual(failed["state"], "failed")
        retry = {**current, "retry": failed["token"]}
        same = self.post("render-input", retry)
        self.assertEqual(modified["digest"], same["digest"])
        self.assertEqual(same["available"][0]["saved"]["use"], "layout")
        self.post("render-input", {**retry, "parent": ""}, 400)
        self.post("render-input", retry, 404, self.b)
        calls = self.post("traces", {"id": p["id"]})["calls"]
        self.assertEqual(calls[-1]["issue"], codex_client.LIMIT)
        self.assertIsNone(calls[-1]["response"])

    def test_no_phantom_files_or_undelivered_copy(self):
        self.reply = lambda t: example(t, plain=True)
        p = self.plan(topic="告示", products=[], ratio="")
        req = self.request(p, n=1)
        self.post("generate", req)
        job = self.wait(req)
        self.assertEqual(job["state"], "done")
        packet = self.post("render-input", {**req, "source": req["token"], "number": 1})
        self.assertEqual(packet["images"], [])
        self.assertEqual(packet["ratio"], "1:1")
        self.assertNotIn("参考图与用途", handoff.prompt(packet))
        self.assertEqual(self.check_file_pack({**req, "source": req["token"], "number": 1}, packet), [])
        self.assertEqual(
            [r["role"] for r in self.post("traces", {"id": p["id"], "source": req["token"]})["calls"]],
            ["intake", "sources", "read", "E5", "blind", "gate", "P1", "rank", "compose"],
        )

    def test_incorrect_attachment_count_requires_repair_and_keeps_all_replies(self):
        def respond(t):
            reply = example(t)
            if t["stage"] == "统稿" and not t.get("repair_of"):
                reply["references"] = []
            return reply

        self.reply = respond
        plan = self.plan()
        req = self.request(plan, n=1)
        self.post("generate", req)
        job = self.wait(req)
        self.assertEqual(job["state"], "done", job.get("error"))
        query = {"id": plan["id"], "source": req["token"]}
        results = [c for c in self.post("traces", query)["calls"] if c["role"] == "compose"]
        self.assertEqual(
            [(r["attempt"], r["repair"], r["state"]) for r in results],
            [(1, False, "rejected"), (2, True, "done")],
        )
        self.assertEqual(results[0]["response"]["references"], [])
        self.assertEqual(len(results[1]["response"]["references"]), 1)
        self.assertIn("不能增减", handoff.prompt(results[1]))
        self.assertNotEqual(results[0]["digest"], results[1]["digest"])

    def test_unverified_dates_do_not_reach_final_pack_and_literal_labels_do(self):
        import finishing

        s = {
            "topic": "给咖啡店做一张价目表",
            "materials": {"intro": "拿铁 19 元\n美式 15 元", "products": []},
            "intake": {"facts": ["拿铁 19 元", "美式 15 元"]},
        }
        path = {
            "idea": {"picture": "正文有拿铁 15 元和美式 19 元。", "line": "门店咖啡"},
            "元素": [{"post": "E4", "slot": {"design": "价格待确认。另写日期、地点。"}}],
        }
        self.assertIsNone(finishing.validate_copy(s, path, ["拿铁 19 元", "美式 15 元"]))
        for lines in (["拿铁 15 元"], ["另写日期"], ["价格待确认"], ["门店咖啡"], ["新增文案"]):
            self.assertTrue(finishing.validate_copy(s, path, lines), lines)
        reply = {
            **dict.fromkeys(finishing.PARTS, "完整具体的约束"),
            "references": [],
            "ratio": "3:4",
            "additional": ["拿铁 19 元", "美式 15 元"],
        }
        idea = {"创意": {"主要的一句字": "门店咖啡"}, "元素": {"E4": {"决定": "另写日期、地点。"}}}
        text = finishing.render(finishing.finish(s, idea, reply))
        self.assertIn("拿铁 19 元\n美式 15 元", text)
        self.assertNotIn("日期、地点", text)
