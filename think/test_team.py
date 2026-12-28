"""真实分工、校验和事务。用离线样本替代外部创作与生图。"""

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
import image_api
import jsonschema
import recording
from catalog import Catalog
from platform_server import create_app
from runtime import ACTIVE, Runtime
from storage import pack
from studio import Studio
from team import collect
from test_flow import PHOTO, TOPIC, example
from test_platform import API_HEADERS, sample


class CreativeSpace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.INFO)
        cls.enterClassContext(patch.dict(os.environ, THINK_DISABLE_CODEX="1", THINK_DISABLE_97API="1"))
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
        self.enterContext(patch.object(image_api, "config", return_value="offline-example"))
        self.draw = self.enterContext(patch.object(image_api, "draw", return_value=sample(33)))
        self.review = self.enterContext(
            patch.object(codex_client, "ask", side_effect=AssertionError("禁止校对调用"))
        )

    def post(self, action, data, code=200, browser=None):
        res = (browser or self.a).post("/api/" + action, headers=API_HEADERS, json=data)
        self.assertEqual(res.status_code, code, res.text[:180])
        return res.json()

    def confirmed_input(self, req):
        packet = self.post("render-input", req)
        return {**req, "digest": packet["digest"]}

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
            "imageModel": image_api.MODEL,
            "n": 1,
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
            self.post(
                "paint" if mode == "draft" else "generate",
                self.confirmed_input(req) if mode == "draft" else req,
            )
            job = self.wait(req, "painting" if mode == "draft" else "job")
            self.assertEqual(job["state"], "done", job)
            self.post("save", {**plan, "products": []})
            self.post("discard-material", {"id": key, "confirmed": True}, 409)
            self.assertEqual(self.a.get("/api/material/" + key).status_code, 200)

    def test_questions_are_not_repeated_as_confirmed_facts(self):
        def echo(task):
            answer = example(task)
            if task["id"] == "intake":
                answer["facts"] = ["失物招领", "领取时间？", "领取时间在周末"]
            return answer

        self.reply = echo
        request = self.request(self.plan(intro="失物招领，领取时间在周末"))
        self.post("generate", request)
        done = self.wait(request)
        self.assertEqual(done["state"], "done", done["error"])
        self.assertEqual(done["network"]["intake"]["unknown"], ["领取时间"])
        records = self.post("traces", {"id": request["id"], "source": request["token"]})["calls"]
        for call in [c for c in records if c["role"] == "intake"]:
            self.assertIn("领取时间？", call["response"]["facts"])
            self.assertEqual(call["adjusted"], {"facts": ["失物招领", "领取时间在周末"]})
        for section in (done["network"]["intake"], done["read"]):
            self.assertEqual(section["facts"], ["失物招领", "领取时间在周末"])
        for task, _, _ in self.calls:
            if task["id"] == "concept":
                self.assertIn('"尚未确认":"领取时间"', task["input"])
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
        self.assertEqual(len(trace["calls"]), len(self.calls))
        self.assertTrue(all(c["state"] == "done" for c in trace["calls"]))
        self.assertEqual(
            [t["id"] for t, _, _ in self.calls],
            [
                "intake",
                "read",
                "concept",
                "elements",
                "E1",
                "E3",
                "E4",
                "expression",
                "P6",
                "P1",
                "P2",
                "P3",
                "P4",
                "P5",
                "compose",
            ],
        )
        self.assertEqual(len(trace["story"]["steps"]), 18)
        self.assertIn("用户选择的站内参考", self.calls[2][0]["input"])
        for t, role, photos in self.calls:
            self.assertIn(t["choice"]["agent"]["name"], role)
            self.assertEqual(len(photos), int(t["id"] in ("intake", "concept", "E1", "compose")))
        self.assertEqual(len(done["result"]["ideas"]), 1)
        self.assertNotIn("review", done["result"])
        self.draw.assert_not_called()
        self.post("job", {**req, "action": "status"}, 404, self.b)
        self.post("adopt", {**req, "number": 1}, 404, self.b)
        for changes in ({"products": []}, {"intro": "新介绍"}, {"images": []}):
            p = self.post("save", {**p, **changes})
            self.post("adopt", {**req, "number": 1, "revision": p["revision"]}, 409)

    def test_revision_works_on_one_new_frame_and_keeps_earlier_delivery(self):
        p = self.plan()
        first = self.request(p)
        self.post("generate", first)
        first_job = self.wait(first)
        self.assertEqual(first_job["state"], "done")
        chosen = first_job["result"]["ideas"][0]
        keep = "保留上稿色调，用更轻松的场景"
        base = first["token"]
        revised = self.request(p, previous=base, basedOn=base, number=1, adjustment=keep, n=1)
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

        new = "午后庭院里，铜钥匙挂在小树的枝头，下面是一把藤椅"
        self.reply = lambda task: example(task, picture=new)
        self.post("generate", revised)
        done = self.wait(revised)
        self.assertEqual(done["state"], "done", done["error"])
        self.assertEqual(self.post("generate", revised), done)
        self.post("generate", {**revised, "adjustment": "另一种"}, 409)
        self.assertEqual(done["materials"]["products"], p["products"])
        self.assertEqual(done["materials"]["intro"], p["intro"])
        pic = chosen["创意"]["画面"]
        self.assertEqual(done["materials"]["iteration"]["reference"]["picture"], pic)
        for task, _, _ in self.calls:
            self.assertIn(keep, task["input"])
            self.assertIn(pic, task["input"])
        self.assertEqual(done["network"]["story"]["frame"]["picture"], new)
        self.assertIn(new, done["result"]["ideas"][0]["制作说明"])
        self.assertNotIn(pic, done["result"]["ideas"][0]["制作说明"])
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
        self.assertTrue(
            all('"同题上次采用":{}' in t["input"] for t, _, _ in self.calls if t["id"] == "read")
        )

    def test_exactly_one_retry_for_one_invalid_slot(self):
        def deliver(t):
            answer = example(t)
            if t["id"] == "E1" and "repair_of" not in t:
                answer["design"] = ""
            return answer

        self.reply = deliver
        req = self.request(self.plan())
        self.post("generate", req)
        done = self.wait(req)
        self.assertEqual(done["state"], "done")
        counts = Counter(t["id"] for t, _, _ in self.calls)
        self.assertEqual([k for k, n in counts.items() if n > 1], ["E1"])
        self.assertEqual(counts["E1"], 2)

    def test_valid_correction_preserved_if_next_role_stops(self):
        error = "尚未交付"

        def deliver(t):
            answer = example(t)
            if t["id"] == "E1" and not t.get("repair_of"):
                answer["design"] = ""
            if t["id"] == "E3":
                raise codex_client.ProviderError(error)
            return answer

        self.reply = deliver
        req = self.request(self.plan())
        self.post("generate", req)
        failed = self.wait(req)
        self.assertEqual(failed["state"], "failed")
        self.assertIn("E1", failed["network"]["story"]["frame"])
        self.assertNotIn("E3", failed["network"]["story"]["frame"])
        self.reply = example
        self.post("job", {**req, "action": "retry"})
        done = self.wait(req)
        self.assertEqual(done["state"], "done")
        counts = Counter(t["id"] for t, _, _ in self.calls)
        self.assertEqual({k: v for k, v in counts.items() if v > 1}, {"E1": 2, "E3": 2})
        self.assertEqual(sum(step["role"] == "E1" for step in done["network"]["story"]["steps"]), 1)
        logs = self.post("traces", {"id": req["id"], "source": req["token"]})["calls"]
        self.assertEqual([v["state"] for v in logs if v["role"] == "E1"], ["rejected", "done"])
        self.assertEqual([v["state"] for v in logs if v["role"] == "E3"], ["interrupted", "done"])

    def test_resume_after_interrupted_role_and_no_credentials(self):
        def deliver(t):
            if t["id"] == "E1":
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
        self.assertEqual([k for k, n in counts.items() if n > 1], ["E1"])
        self.assertEqual(counts["E1"], 2)

    def test_drawing_requires_consent_memoizes_and_is_scoped(self):
        p = self.plan(picture="摆在桌面上的钥匙", line="请认领")
        req = self.request(p)
        for wrong in (1, "true", False, None):
            self.post("paint", {**req, "confirmed": wrong}, 400)
        self.post("paint", req, 404, self.b)
        self.draw.assert_not_called()
        self.post("paint", req, 400)
        req = self.confirmed_input(req)
        self.post("paint", req)
        job = self.wait(req, "painting")
        self.assertEqual(job["state"], "done")
        self.assertIsNone(job.get("review"))
        self.assertTrue(job["ready"])
        self.assertEqual(job, self.post("paint", self.confirmed_input(req)))
        self.draw.assert_called_once()
        self.review.assert_not_called()
        self.assertEqual(len(self.draw.call_args.args[1]), 1)
        self.assertNotIn(p["intro"], handoff.prompt(self.draw.call_args.args[0]))
        self.post("paint", {**req, "note": "不同请求"}, 409)
        self.post("paint", self.confirmed_input(self.request(p)), 409)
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
        self.post("paint", self.confirmed_input(request2))
        self.assertTrue(self.wait(request2, "painting")["ready"])
        self.assertIn("把标题放大", handoff.prompt(self.draw.call_args.args[0]))
        self.assertEqual(len(self.draw.call_args.args[1]), 2)
        self.assertEqual(len(self.a.get("/api/plan/" + p["id"]).json()["art"]), 2)
        link = self.post("share", {**p, "publish": True})
        self.assertNotIn(job["token"], self.b.get("/api/share/" + link["key"]).text)

    def test_handwritten_art_keeps_the_right_brief_and_reference(self):
        plan = self.plan(picture="黄底的银色钥匙", line="旧标题", design="竖排")
        req = self.request(plan)
        self.post("paint", self.confirmed_input(req))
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
        self.post("paint", self.confirmed_input(second))
        self.assertEqual(self.wait(second, "painting")["manual"]["line"], "新标题")
        self.assertEqual(len(self.draw.call_args.args[1]), 1)
        # 只更新名称不会让当前手稿失效。
        latest = self.post("save", {**latest, "title": "门店活动"})
        third = self.request(latest, previous=second["token"], parent=second["token"], note="加粗字")
        self.post("paint", self.confirmed_input(third))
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
        req = self.request(record)
        self.post("generate", req)
        self.wait(req)
        self.assertFalse(self.post("progress", wanted)["projects"][0]["painted"])
        req = self.confirmed_input(self.request(record, source=req["token"], number=1))
        self.post("paint", req)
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

        best = 1
        chosen = job["network"]["story"]["frame"]
        summary = card()
        self.assertEqual(summary["quote"]["number"], best)
        self.assertEqual(summary["quote"]["text"], chosen["E4"] or chosen["picture"])
        self.assertEqual(summary["directions"], 1)
        self.assertEqual(summary["finishedImages"], 0)
        changed = self.post("save", {**plan, "topic": "改成一份全新的题目"})
        self.assertIsNone(card()["quote"])
        manual = self.post("save", {**changed, "line": "手稿上的字", "picture": "红色钥匙"})
        self.assertEqual(card()["quote"]["text"], "手稿上的字")
        drawing = self.request(manual)
        self.post("paint", self.confirmed_input(drawing))
        self.assertTrue(self.wait(drawing, "painting")["ready"])
        self.assertIsNone(card()["quote"])
        self.assertEqual(card()["finishedImages"], 1)

    def test_search_returns_only_visible_matching_deliveries_in_this_space(self):
        plan = self.plan()
        req = self.request(plan)
        self.post("generate", req)
        self.assertEqual(self.wait(req)["state"], "done")
        find = {"query": "桌角", "includeIdeas": True}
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
        self.assertEqual(hit["number"], 1)
        self.assertEqual(hit["term"], find["query"])
        self.assertEqual(hit["field"], "画面")
        self.assertNotIn(plan["intro"], pack(row))
        self.assertNotIn("领取时间", pack(row))
        self.assertFalse(self.post("plans", {**find, "offset": 1})["projects"])
        self.post("archive", {**plan, "archived": True})
        self.assertFalse(self.post("plans", find)["projects"])
        self.assertEqual(self.post("plans", {**find, "archived": True})["projects"][0]["ideaMatch"], hit)

    def test_continue_starts_from_last_request_and_does_not_bump_revision(self):
        old = self.plan(picture="桌上的钥匙")
        image = self.request(old)
        self.post("paint", self.confirmed_input(image))
        self.assertTrue(self.wait(image, "painting")["ready"])
        other = self.plan(topic="更晚保存的手稿")

        def recent():
            return self.post("plans", {})["projects"][0]

        self.assertEqual(recent()["id"], other["id"])
        self.post("paint", self.confirmed_input(image))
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
        self.post("paint", self.confirmed_input(next_image))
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
        with patch("finishing.delivery", side_effect=AssertionError("不应重排已交付的稿子")):
            self.assertEqual(self.wait(req)["result"]["ideas"], ideas)
            self.post("paint", self.confirmed_input(draw))
            self.assertTrue(self.wait(draw, "painting")["ready"])
            self.assertIn(first["制作说明"], handoff.prompt(self.draw.call_args.args[0]))
            adopted = self.post("adopt", {**req, "number": 1})
            self.assertEqual(adopted["project"]["picture"], first["创意"]["画面"])
        # 历史会话丢失新版画面轨迹时仍可只读已保存的交付，不虚构步骤。
        old = self.rt.store.session(done["session"])
        old.pop("story")
        self.rt.store.save(old)
        frozen = self.wait(req)
        self.assertEqual(frozen["result"]["ideas"], ideas)
        self.assertIsNone(frozen["network"]["story"])

    def test_first_stage_cannot_implicitly_render_or_adopt(self):
        p = self.plan()
        req = self.request(p)
        for bad in ({"draw": True}, {"draw": 1}, {"n": 2}, {"n": True}, {"n": 3}):
            self.post("generate", {**req, **bad}, 400)
        self.assertEqual(self.calls, [])
        self.post("generate", req)
        done = self.wait(req)
        self.assertEqual(done["state"], "done")
        self.assertEqual(self.post("generate", req), done)
        plan = self.a.get("/api/plan/" + p["id"]).json()
        self.assertEqual(plan["art"], [])
        self.assertNotIn("adoption", plan)
        self.assertFalse(plan["picture"])
        self.assertFalse(done["result"]["ratings"])
        self.draw.assert_not_called()
        self.review.assert_not_called()

    def test_second_stage_needs_current_digest_and_stops_after_one_image(self):
        p = self.plan()
        req = self.request(p)
        self.post("generate", req)
        self.assertEqual(self.wait(req)["state"], "done")
        send = self.request(p, source=req["token"], number=1)
        self.post("paint", send, 400)
        checked = self.confirmed_input(send)
        self.post("paint", {**checked, "digest": "0" * 64}, 409)
        self.post("paint", {**checked, "note": "调整颜色"}, 409)
        self.post("paint", {**checked, "confirmed": False}, 400)
        for model in (None, "codex", "wrong-model"):
            self.post("paint", {**checked, "imageModel": model}, 409)
        self.post("paint", {k: v for k, v in checked.items() if k != "imageModel"}, 409)
        self.draw.assert_not_called()
        self.post("paint", checked)
        result = self.wait(checked, "painting")
        self.assertEqual((result["state"], result["phase"]), ("done", "done"))
        self.assertTrue(result["ready"])
        self.assertIsNone(result.get("review"))
        self.assertEqual(self.post("paint", checked), result)
        self.post("painting", {**checked, "action": "review", "request": secrets.token_hex(16)}, 400)
        self.draw.assert_called_once()
        self.review.assert_not_called()
        self.assertEqual(
            [c["role"] for c in self.post("traces", send)["calls"] if c.get("art")], ["paint"]
        )

    def test_unavailable_image_service_preserves_stage_one_and_downloads(self):
        with patch.object(image_api, "config", side_effect=image_api.ImageError("disabled")):
            status = self.a.get("/api/info").json()
            self.assertTrue(status["codex"])
            self.assertEqual(
                status["imageApi"], {"provider": "97API", "model": image_api.MODEL, "ready": False}
            )
            p = self.plan()
            req = self.request(p)
            self.post("generate", req)
            self.assertTrue(self.wait(req)["result"]["ideas"])
            send = self.request(p, source=req["token"], number=1)
            preview = self.post("render-input", send)
            self.check_file_pack(send, preview)
            self.post("paint", self.confirmed_input(send), 503)
            self.assertEqual(self.a.get("/api/plan/" + p["id"]).json()["art"], [])
            self.draw.assert_not_called()

    def test_manual_image_works_without_codex_and_retains_each_original_format(self):
        with (
            patch.object(codex_client, "health", return_value=(False, "Codex")),
            patch.object(codex_client, "config", side_effect=AssertionError("生图不依赖 Codex 登录")),
        ):
            status = self.a.get("/api/info").json()
            self.assertFalse(status["codex"])
            self.assertTrue(status["imageApi"]["ready"])
            for kind, ext in (("JPEG", "jpg"), ("WEBP", "webp"), ("PNG", "png")):
                file = BytesIO()
                Image.new("RGB", (420, 310), (15, 36, 66)).save(file, kind)
                self.draw.return_value = file.getvalue()
                p = self.plan(picture="一幅静物", products=[])
                req = self.confirmed_input(self.request(p))
                self.post("paint", req)
                art = self.wait(req, "painting")
                self.assertTrue(art["ready"])
                res = self.a.get("/api/art/" + art["token"] + "?download=1")
                self.assertEqual(res.content, file.getvalue())
                self.assertEqual(res.headers["content-type"], "image/" + kind.lower())
                self.assertTrue(res.headers["content-disposition"].endswith("." + ext + '"'))
                query = {"id": p["id"]}
                (call,) = self.post("traces", query)["calls"]
                self.assertEqual(call["kind"], "api97")
                self.assertEqual(call["model"], image_api.MODEL)
                self.assertEqual(call["response"]["sha256"], recording.digest(res.content))
                self.assertNotIn("offline-example", pack(call))
                self.assertIn(image_api.MODEL, self.check_record_pack(query))
        self.assertEqual(self.draw.call_count, 3)
        self.review.assert_not_called()
        self.assertFalse(self.calls)

    def test_invalid_image_not_saved_and_no_followup(self):
        self.draw.return_value = b"not an image"
        p = self.plan(picture="一把钥匙")
        request = self.confirmed_input(self.request(p))
        self.post("paint", request)
        result = self.wait(request, "painting")
        self.assertEqual(result["state"], "failed")
        self.assertFalse(result["ready"])
        self.draw.assert_called_once()
        self.review.assert_not_called()

    def test_same_job_id_never_compares_or_creates_another_solution(self):
        p = self.plan()
        req = self.request(p)
        self.post("generate", req)
        done = self.wait(req)
        count = len(self.calls)
        self.assertEqual(done["network"]["story"], done["result"]["story"])
        self.assertEqual(len(done["result"]["ideas"]), 1)
        self.assertEqual(self.post("generate", req), done)
        self.assertEqual(count, len(self.calls))
        self.assertTrue(
            {"blind", "gate", "rank", "fix", "paint", "proof"}.isdisjoint(
                {t["id"] for t, _, _ in self.calls}
            )
        )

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
        self.post("paint", self.confirmed_input(req))
        self.assertTrue(began.wait(2))
        try:
            self.post("archive", {**p, "archived": True}, 409)
            self.post("paint", self.confirmed_input(self.request(p, previous=req["token"])), 409)
            self.post("painting", {**req, "action": "stop"}, 404, self.b)
            self.assertEqual(self.post("painting", {**req, "action": "stop"})["state"], "stopping")
        finally:
            wait.set()
        final = self.wait(req, "painting")
        self.assertEqual(final["state"], "stopped")
        self.assertIn("可能计费", final["error"])
        self.draw.assert_called_once()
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
        self.assertEqual(job["result"]["trail"][0]["post"], "X")
        self.assertEqual(job["network"]["story"]["assigned"]["concept"]["agent"]["id"], "X")
        self.assertEqual(len(job["network"]["story"]["steps"]), 18)
        self.assertEqual(self.calls[-1][0]["id"], "compose")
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
            answer = example(t, plain=True, copy="literal")
            if t["id"] == "E4":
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
        c = next(entry for entry in calls if entry["role"] == "E4")
        self.assertEqual(c["response"]["line"], sentence)
        self.assertEqual(c["adjusted"], {"line": original})
        self.assertEqual(job["result"]["ideas"][0]["创意"]["主要的一句字"], original)
        packet = self.post("render-input", {**query, "number": 1})
        self.assertEqual(next(v["text"] for v in packet["sections"] if v["key"] == "copy"), original)
        self.assertIn("程序整理后的字段", self.check_record_pack(query))

    def test_complete_roster_matches_task_generator(self):
        info = self.a.get("/api/roles").json()
        self.assertEqual(
            (info["positions"], info["agents"], info["programs"], info["methods"]), (18, 66, 1, 96)
        )
        roles = {r["id"]: r for group in info["groups"] for r in group["roles"]}
        self.assertEqual(len(roles), 19)
        self.assertFalse(set(roles) & {"blind", "rank", "proof", "fix", "gate", "D1", "D2"})
        self.assertEqual(
            [a["id"] for a in roles["concept"]["agents"]], ["D1", "D2", "D3", "D4", "D5", "X"]
        )
        for key, role in roles.items():
            with self.subTest(role=key):
                design = self.a.get("/api/role/" + key).json()
                self.assertEqual(design["role"], role)
                self.assertEqual(
                    len([c for c in design["cards"] if c["status"] == "在用"]), role["count"]
                )
                self.assertNotIn(PHOTO, pack(design))
                self.assertTrue(design["variants"])
                self.assertEqual(
                    [v["id"] for v in design["variants"]], [a["id"] for a in role["agents"]]
                )
                if key != "paint":
                    self.assertGreater(len(design["variants"]), 1)
                if key not in ("paint", "sources"):
                    self.assertEqual(
                        len(design["variants"]), len({pack(v["request"]) for v in design["variants"]})
                    )
                for variant in design["variants"]:
                    if key == "sources":
                        self.assertIn("references", variant["policy"]["tools"])
                        continue
                    self.assertEqual(variant["policy"]["skills"], [])
                    req = variant["request"]
                    self.assertEqual(variant["policy"]["tools"], [])
                    if key == "paint":
                        self.assertEqual(role["kind"], "api97")
                        self.assertEqual(variant["policy"], image_api.policy())
                        self.assertEqual(req["fields"]["model"], "gpt-image-2.6-ext")
                        self.assertEqual(req["contentType"], "application/json")
                        self.assertEqual(variant["editRequest"]["files"][0]["field"], "image[]")
                        self.assertEqual(variant["sizes"], image_api.SIZES)
                        self.assertNotIn("thread/start", req)
                        continue
                    session = req["thread/start"]
                    self.assertEqual(session["modelProvider"], "openai")
                    self.assertTrue(session["ephemeral"])
                    self.assertNotIn("cwd", session)
                    self.assertTrue(
                        session["developerInstructions"].startswith("本次岗位　" + role["name"])
                    )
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
            self.assertEqual(call["mapping"]["selection"]["agent"]["id"], task["choice"]["agent"]["id"])
            self.assertEqual(
                job["network"]["story"]["steps"][call["mapping"]["step"] - 1]["role"], call["role"]
            )
        self.assertEqual(receipt["story"], job["network"]["story"])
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
                self.assertEqual(manifest["request"]["files"][item["index"] - 1]["file"], path)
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
            self.assertEqual(index.count("<main>"), 1)
            self.assertEqual(index.count("</main>"), 1)
            self.assertIn('<nav aria-labelledby="calls">', index)
            positions = {
                s["role"]: n for n, s in enumerate((expected["story"] or {}).get("steps", ()), 1)
            }
            for number, call in enumerate(expected["calls"], 1):
                record = index.split(f'<article id="r{number}">', 1)[1].split("</article>", 1)[0]
                if pos := positions.get(call["role"]):
                    self.assertIn(f'href="#s{pos}"', record)
                else:
                    self.assertNotIn('href="#s', record)
                if call["kind"] == "codex":
                    self.assertIn("执行时的提示词", record)
                    self.assertIn("外部 Skills", record)
                    self.assertIn("实际调用工具", record)
            self.assertNotIn("/home/", index)
            self.assertEqual(
                index.count("<article "), len(expected["calls"]) + int(bool(expected["story"]))
            )
            if expected["story"]:
                self.assertIn("此时的完整画面稿", index)
                self.assertEqual(index.count("此时的完整画面稿"), len(expected["story"]["steps"]))
            paths = set()
            mapping = json.loads(z.read("files.json"))["calls"]
            for call, entry in zip(expected["calls"], mapping, strict=True):
                for item, ref in zip(call["images"], entry["images"], strict=True):
                    self.assertEqual(ref["index"], item["index"])
                    self.assertEqual(
                        ref["file"],
                        call["request"]["files"][item["index"] - 1]["file"]
                        if call["kind"] == "api97"
                        else call["request"]["turn/start"]["input"][item["index"]]["path"],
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
        self.assertEqual(self.draw.call_args.args[0]["request"], p["request"])
        self.assertEqual(self.draw.call_args.args[1], photos)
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
        entries = self.post("traces", body)["calls"][-2:]
        self.assertEqual([e["role"] for e in entries], ["paint", "paint"])
        self.assertEqual(entries[-1]["request"], later["request"])
        self.assertEqual(entries[-1]["response"]["sha256"], recording.digest(sample(33)))
        self.review.assert_not_called()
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
        self.assertEqual([c["role"] for c in calls], ["paint"])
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
        self.draw.side_effect = image_api.ImageError("limit")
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
        self.assertEqual(calls[-1]["issue"], image_api.ISSUES["limit"])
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
            [step["role"] for step in job["network"]["story"]["steps"] if step["status"] == "done"],
        )

    def test_incorrect_attachment_count_requires_repair_and_keeps_all_replies(self):
        def respond(t):
            reply = example(t)
            if t["id"] == "compose" and not t.get("repair_of"):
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
            [(1, False, "invalid"), (2, True, "done")],
        )
        self.assertEqual(results[0]["response"]["references"], [])
        self.assertEqual(len(results[1]["response"]["references"]), 1)
        self.assertIn("references", handoff.prompt(results[1]))
        self.assertNotEqual(results[0]["digest"], results[1]["digest"])

    def test_unverified_dates_do_not_reach_final_pack_and_literal_labels_do(self):
        import finishing

        s = {
            "topic": "给咖啡店做一张价目表",
            "materials": {"intro": "拿铁 19 元\n美式 15 元", "products": []},
            "intake": {"facts": ["拿铁 19 元", "美式 15 元"]},
        }
        s["read"] = {"copy": "literal"}
        self.assertIsNone(finishing.validate_copy(s, "拿铁 19 元\n美式 15 元"))
        for line in (
            "拿铁 15 元",
            "另写日期",
            "价格待确认",
            "门店咖啡",
            "美式 15 元",
            "拿铁 19 元\n美式 15 元\n活动至8月1日",
        ):
            self.assertTrue(finishing.validate_copy(s, line), line)
        s["read"]["copy"] = "write"
        self.assertTrue(finishing.validate_copy(s, "拿铁 15 元"))
        self.assertTrue(finishing.validate_copy(s, "活动至8月1日"))
        s["frame"] = {
            "E4": s["materials"]["intro"],
            "ratio": "3:4",
            "picture": "两行原文",
            "unknown": "日期、地点",
        }
        s["final"] = {"references": []}
        text = finishing.render(finishing.finish(s))
        self.assertIn("拿铁 19 元\n美式 15 元", text)
        self.assertNotIn("日期、地点", text)
