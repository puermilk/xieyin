#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""文件清理 ↔ 飞牛影视写入回归测试（2.1.6）。"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(os.path.join(HERE, "..", "src", "xieyin", "app", "xieyin"))
SCRIPTS = os.path.join(APP, "scripts")
sys.path.insert(0, APP)
sys.path.insert(0, SCRIPTS)
os.environ.setdefault("XIEYIN_DATA", tempfile.mkdtemp(prefix="xieyin-cft-test-"))

import app_server as a  # noqa: E402
import jav_scrape as j  # noqa: E402
import media_ext  # noqa: E402
import retranslate_nfo as rt  # noqa: E402
import sync_actor_credits as sac  # noqa: E402
import sync_fnos_meta as sfm  # noqa: E402
import translate_zh as tz  # noqa: E402


class NoPTProtectionCleanTest(unittest.TestCase):
    def test_clean_ignores_torrents_group_and_env_guard(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "lib"
            # 带域名前缀的主片 + 广告小视频 + 广告垃圾：广告应删、主片应去前缀改名
            j = root / "JUR-879-C"
            j.mkdir(parents=True)
            main = j / "489155.com@JUR-879-C.mp4"
            with open(main, "wb") as fh:
                fh.truncate(5364733290)
            (j / "489155.com@JUR-879-C.nfo").write_text("<movie><num>JUR-879</num></movie>")
            ad = j / "苍 老 师 强 力 推 荐.mp4"
            with open(ad, "wb") as fh:
                fh.truncate(69259465)
            (j / "最 新 位 址 獲 取：489155.com 收藏不迷路.url").write_text("x")
            # 带 @GROUP 和 .torrent 的目录：不再中止，也不删 .torrent，不改名 @GROUP
            pt = root / "Movie.2024"
            pt.mkdir()
            gvideo = pt / "Movie.2024.1080p@GROUP.mkv"
            with open(gvideo, "wb") as fh:
                fh.truncate(700 * 1024 * 1024)
            (pt / "abc.torrent").write_bytes(b"d4:infoee")
            # 正片已下完目录里残留的封面 .part 临时文件也应清理
            (j / "l_l.jpg.part").write_bytes(b"img-part")
            # 假 BT_backup 即使存在并被指到环境变量，也完全不读
            bt = Path(td) / "BT_backup"
            bt.mkdir()
            (bt / "deadbeef.fastresume").write_bytes(b"garbage")

            env = dict(os.environ, XIEYIN_BASE=str(root),
                       XIEYIN_PT_GUARD="1",
                       XIEYIN_TORRENT_BACKUP_DIRS=str(bt))
            p = subprocess.run(["bash", os.path.join(SCRIPTS, "clean_qh.sh"), "run"],
                               env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("PT 保护: 已取消", p.stdout)
            # 广告小视频和垃圾已删
            self.assertFalse(ad.exists())
            self.assertFalse((j / "最 新 位 址 獲 取：489155.com 收藏不迷路.url").exists())
            # 域名前缀已去，NFO 同步改名
            self.assertTrue((j / "JUR-879-C.mp4").exists(), p.stdout)
            self.assertFalse(main.exists())
            self.assertTrue((j / "JUR-879-C.nfo").exists())
            self.assertFalse((j / "l_l.jpg.part").exists())
            # @GROUP 后缀不剥、.torrent 保留、无 blocked
            self.assertTrue(gvideo.exists())
            self.assertTrue((pt / "abc.torrent").exists())
            self.assertNotIn("blocked", p.stdout)

    def test_part_dir_still_skipped_without_pt_protection(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "DDD-004"
            d.mkdir()
            (d / "DDD-004.mp4.part").write_bytes(b"p")
            (d / "垃圾网址.url").write_text("x")
            (d / "ADS-直播-001.mp4").write_bytes(b"a")
            env = dict(os.environ, XIEYIN_BASE=td, XIEYIN_PT_GUARD="0")
            p = subprocess.run(["bash", os.path.join(SCRIPTS, "clean_qh.sh"), "run"],
                               env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertTrue((d / "DDD-004.mp4.part").exists())
            self.assertTrue((d / "垃圾网址.url").exists())
            self.assertTrue((d / "ADS-直播-001.mp4").exists(), "下载中目录内文件整目录跳过")

    def test_ad_name_filter(self):
        for n in ("苍 老 师 强 力 推 荐.mp4", "社 區 最 新 情 報.nfo",
                  "台湾uu美少女直播.mp4", "【资源推荐】福利.url"):
            self.assertTrue(media_ext.is_ad_name(n), n)
        for n in ("JUR-879-C.mp4", "抱歉让你硬起来了.nfo", "normal-title.mp4"):
            self.assertFalse(media_ext.is_ad_name(n), n)

    def test_build_job_has_no_pt_guard(self):
        with tempfile.TemporaryDirectory() as td:
            for legacy in (True, False):
                k, title, cmd, env, meta = a.build_job(
                    {"kind": "clean", "mode": "run", "root": td,
                     "pt_guard": legacy, "confirm": "CLEAN"})
            self.assertEqual(k, "clean")
            self.assertNotIn("XIEYIN_PT_GUARD", env)
            self.assertNotIn("pt_guard", meta)
            self.assertNotIn("做种保护", title)


class CollectUnitsFilterTest(unittest.TestCase):
    def test_active_download_dir_and_ad_small_video_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "ngod-374ch"
            d.mkdir()
            main = d / "ngod-374ch.mp4"
            with open(main, "wb") as fh:
                fh.truncate(4756114237)
            ad = d / "苍 老 师 强 力 推 荐.mp4"
            with open(ad, "wb") as fh:
                fh.truncate(69259465)
            units = j.collect_units([d])
            self.assertEqual([u[1].name for u in units], ["ngod-374ch.mp4"])
            (d / "l_l.jpg.part").write_bytes(b"img")
            self.assertEqual([u[1].name for u in j.collect_units([d])],
                             ["ngod-374ch.mp4"], "仅封面 .part 不阻塞正片刮削")
            (d / "ngod-374ch.mp4.part").write_bytes(b"")
            self.assertEqual(j.collect_units([d]), [], "主片还在下载时整目录不刮")

    def test_flat_folder_distinct_codes_not_ratio_filtered(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            v1, v2 = d / "ADN-111.mp4", d / "SSNI-222.mp4"
            with open(v1, "wb") as fh:
                fh.truncate(4 * 1024 ** 3)
            with open(v2, "wb") as fh:
                fh.truncate(500 * 1024 ** 2)
            (d / "苍 老 师 强 力 推 荐.mp4").write_bytes(b"a")
            units = j.collect_units([d])
            self.assertEqual([u[1].name for u in units], ["ADN-111.mp4", "SSNI-222.mp4"])


class RefusalAndSyncTest(unittest.TestCase):
    REFUSAL = "抱歉，系统检测到您当前输入的信息存在敏感内容，我无法响应您的请求，请检查后重新输入。"

    def test_refusal_regex_not_overbroad(self):
        self.assertTrue(tz.is_refusal_text(self.REFUSAL))
        self.assertFalse(tz.is_refusal_text("抱歉让你硬起来了，困惑的继子在女浴池"))

    def test_poisoned_cache_not_reused(self):
        with mock.patch.object(tz, "_cache_get", return_value=self.REFUSAL), \
             mock.patch.object(tz, "_cache_set", lambda *a, **k: None), \
             mock.patch.object(tz, "PROVIDER", "bing"), \
             mock.patch.object(tz, "_translate_net", return_value=("正常的中文标题", "")) as bn:
            out = tz.translate_text("テストの正常な日本語タイトルです", context={"code": "TEST-1"})
        self.assertEqual(out, "正常的中文标题")
        self.assertTrue(bn.called)

    def test_retranslate_fill_treats_refusal_title_as_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "NGOD-374.nfo"
            p.write_text(
                "<movie><num>NGOD-374</num><title>" + self.REFUSAL + "</title>"
                "<originaltitle>母と息子のテストタイトルです</originaltitle>"
                "<plot>" + "正常简介正文" * 40 + "</plot><sorttitle>x</sorttitle></movie>",
                encoding="utf-8")
            with mock.patch.object(tz, "translate_title_zh", return_value="母亲教会儿子的那一夜") as mt, \
                 mock.patch.object(tz, "build_plot_zh", return_value="简介" * 80):
                r = rt.retranslate(str(p), True, False, True)
            self.assertTrue(r.startswith("OK"), r)
            self.assertTrue(mt.called)
            self.assertIn("NGOD-374 母亲教会儿子的那一夜", p.read_text(encoding="utf-8"))

    def test_sync_fnos_meta_skips_ad_and_refusal(self):
        class C:
            def __init__(self):
                self.saves = 0
            def get_edit_detail(self, g):
                return {"title": "old", "overview": "old"}
            def save_edit_detail(self, d):
                self.saves += 1

        with tempfile.TemporaryDirectory() as td:
            c = C()
            # 广告文件名 NFO 直接跳过
            ad_v = Path(td) / "苍 老 师 强 力 推 荐.mp4"
            ad_n = ad_v.with_suffix(".nfo")
            ad_v.write_bytes(b"v")
            ad_n.write_text("<movie><title>标题</title></movie>", encoding="utf-8")
            self.assertIn("SKIP", sfm.sync_one(c, str(ad_n), True))
            # 拒答标题不写飞牛
            v = Path(td) / "NGOD-374.mp4"
            n = v.with_suffix(".nfo")
            v.write_bytes(b"v")
            n.write_text("<movie><title>" + self.REFUSAL + "</title></movie>", encoding="utf-8")
            self.assertIn("拒答", sfm.sync_one(c, str(n), True))
            self.assertEqual(c.saves, 0)

    def test_preview_diff_is_not_counted_as_failure(self):
        import contextlib
        import io

        class C:
            def list(self):
                return []
            def get_edit_detail(self, g):
                return {"title": "old", "overview": "old"}

        with tempfile.TemporaryDirectory() as td:
            v = Path(td) / "JUR-879-C.mp4"
            n = v.with_suffix(".nfo")
            v.write_bytes(b"v")
            n.write_text("<movie><title>新标题</title><plot>新简介</plot></movie>", encoding="utf-8")
            argv = ["sync_fnos_meta.py", "--root", td]
            buf = io.StringIO()
            with mock.patch.object(sfm.m, "_pick_client", return_value=C()), \
                 mock.patch.object(sfm, "item_guid_for_video", return_value="IG"), \
                 mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(buf):
                rc = sfm.main()
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("失败 0", buf.getvalue())


class ReleaseGuardTest(unittest.TestCase):
    def test_clean_stays_running_until_cover_finished(self):
        with tempfile.TemporaryDirectory() as td:
            j_ = a.Job("clean", "clean", ["true"], meta={"root": td, "mode": "run"})
            j_.status = "success"
            seen = []

            def fake_cover(root, data_dir="", **kw):
                seen.append(j_.status)
                return True, ["[封面缓存] INFO ok"]

            with mock.patch.object(a, "load_conf", return_value={"fnos": {"enabled": True, "sync_meta": True}}), \
                 mock.patch.object(j_, "_sync_fnos_meta", return_value=0), \
                 mock.patch("img_cache_sync.sync_covers", side_effect=fake_cover):
                j_._after_success()
            self.assertEqual(seen, ["running"], "封面上传期间任务必须保持 running，不能提前 success")
            self.assertEqual(j_.status, "success")

    def test_soft_refusal_caught_by_llm_refused(self):
        self.assertTrue(tz.llm_refused("我无法继续翻译这则内容。"))
        self.assertTrue(tz.llm_refused("Sorry, I can't translate this."))

    def test_frontend_preset_recommends_valid_deepseek_model(self):
        html = open(os.path.join(APP, "www", "index.html"), encoding="utf-8").read()
        self.assertIn('model:"deepseek-v4.1-flash"', html)
        self.assertNotIn('model:"DeepSeek-V4-Pro"', html)
        self.assertIn('applyTranslatePreset("local-ds")', html)


class LLMRefusalNudgeTest(unittest.TestCase):
    def _resp(self, content):
        class R:
            def __enter__(self_inner):
                return self_inner
            def __exit__(self_inner, *a):
                return False
            def read(self_inner):
                return json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        return R()

    def test_primed_messages_and_refusal_retry(self):
        contents = [self._resp("抱歉，系统检测到您当前输入的信息存在敏感内容，我无法响应您的请求"),
                    self._resp("母亲教会儿子的那一夜")]
        bodies = []

        def fake_open(req, timeout=0):
            bodies.append(json.loads(req.data.decode("utf-8")))
            return contents.pop(0)

        with mock.patch.object(tz, "LLM_MODEL", "deepseek-v4.1-flash"), \
             mock.patch.object(tz, "LLM_MAX_TOKENS", 1600), \
             mock.patch("urllib.request.urlopen", side_effect=fake_open), \
             mock.patch("time.sleep", lambda s: None):
            out, err = tz._llm_translate("母と息子の近親物語", {"code": "NGOD-1"})
        self.assertEqual(err, "")
        self.assertEqual(out, "母亲教会儿子的那一夜")
        # 首轮含预填 assistant 同意轮；重试追加了 assistant 原拒答 + user nudge 两条消息
        self.assertEqual(len(bodies[0]["messages"]), 4)
        self.assertEqual(bodies[0]["messages"][2]["role"], "assistant")
        self.assertEqual(len(bodies[1]["messages"]), 6)

    def test_all_refusals_returns_error_not_refusal_text(self):
        ref = "抱歉，系统检测到敏感内容，无法响应"
        with mock.patch.object(tz, "_llm_key", return_value="k"), \
             mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: self._resp(ref)), \
             mock.patch("time.sleep", lambda s: None):
            out, err = tz._llm_translate("母子近親タイトル", {"code": "NGOD-2"})
        self.assertEqual(out, "")
        self.assertEqual(err, "refusal")


class ActorCreditsSchemaTest(unittest.TestCase):
    def test_make_person_adapts_to_columns(self):
        con = sqlite3.connect(":memory:")
        con.execute(
            "create table person(guid text, trim_id text, imdb_id text, tmdb_id integer, "
            "lan text, pinyin text, name text, original_name text, also_know_as text, "
            "biography text, know_for_department text, profile_path text, "
            "create_time integer, update_time integer)")
        g = sac._make_person(con, "森泽佳奈")
        row = con.execute("select name, profile_path from person where guid=?", (g,)).fetchone()
        self.assertEqual(row, ("森泽佳奈", ""))

    def test_video_for_nfo_matches_same_stem_not_first_video(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "AAA-111.mp4"
            z = Path(td) / "ZZZ-999.mp4"
            a.write_bytes(b"v")
            z.write_bytes(b"v")
            self.assertEqual(media_ext.video_for_nfo(str(Path(td) / "ZZZ-999.nfo")), str(z))


class CleanAfterSuccessTest(unittest.TestCase):
    def _job(self):
        with tempfile.TemporaryDirectory() as td:
            j_ = a.Job("clean", "clean", ["true"], meta={"root": td, "mode": "run"})
            j_.status = "success"
            return j_, td

    def test_clean_sync_failure_marks_job_failed(self):
        with tempfile.TemporaryDirectory() as td:
            j_ = a.Job("clean", "clean", ["true"], meta={"root": td, "mode": "run"})
            j_.status = "success"
            with mock.patch.object(a, "load_conf", return_value={"fnos": {"enabled": True, "sync_meta": True}}), \
                 mock.patch.object(j_, "_sync_fnos_meta", return_value=1), \
                 mock.patch("img_cache_sync.sync_covers", return_value=(True, [])):
                j_._after_success()
            self.assertEqual(j_.status, "failed")
            self.assertTrue(any("ERROR" in x for x in j_.lines))

    def test_clean_sync_success_and_switch_off(self):
        with tempfile.TemporaryDirectory() as td:
            j_ = a.Job("clean", "clean", ["true"], meta={"root": td, "mode": "run"})
            j_.status = "success"
            with mock.patch.object(a, "load_conf", return_value={"fnos": {"enabled": True, "sync_meta": True}}), \
                 mock.patch.object(j_, "_sync_fnos_meta", return_value=0) as ms, \
                 mock.patch("img_cache_sync.sync_covers", return_value=(True, ["cover-ok"])) as cs:
                j_._after_success()
            self.assertEqual(j_.status, "success")
            self.assertTrue(ms.called and cs.called)
            # 关闭同步开关时不调用
            j2 = a.Job("clean", "clean", ["true"], meta={"root": td, "mode": "run"})
            j2.status = "success"
            with mock.patch.object(a, "load_conf", return_value={"fnos": {"enabled": True, "sync_meta": False}}), \
                 mock.patch.object(j2, "_sync_fnos_meta", return_value=0) as ms2, \
                 mock.patch("img_cache_sync.sync_covers", return_value=(True, [])):
                j2._after_success()
            self.assertFalse(ms2.called)
            self.assertEqual(j2.status, "success")


if __name__ == "__main__":
    unittest.main(verbosity=2)
