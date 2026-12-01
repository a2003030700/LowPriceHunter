"""防 Facebook 風控機制（速率限制偵測、熔斷冷卻、暫停社團靜默與擬人化停頓）單元測試。"""

from __future__ import annotations

import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

# 若測試環境沒有安裝 playwright，提供極簡 stub 以便在純 Python 環境測試 scraper / webui 邏輯
if "playwright" not in sys.modules:
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:  # noqa: BLE001
        pw_mod = types.ModuleType("playwright")
        pw_sync = types.ModuleType("playwright.sync_api")
        pw_sync.BrowserContext = object
        pw_sync.Page = object
        pw_sync.sync_playwright = lambda: None
        pw_mod.sync_api = pw_sync
        sys.modules["playwright"] = pw_mod
        sys.modules["playwright.sync_api"] = pw_sync

from ps5hunter.remote import _DISCORD_BOT_UA
from ps5hunter.scraper import (
    PAUSED_GROUP_COOLDOWN_SECONDS,
    CheckpointError,
    GroupPausedError,
    RateLimitError,
    compute_rate_limit_cooldown,
    detect_block_reason,
    group_delay_seconds,
    is_group_paused_text,
)


class DetectBlockReasonTest(unittest.TestCase):
    def test_real_taiwan_fb_rate_limit_screenshot(self):
        # 2026-11-29 實測截圖原文
        body = "\xa0\n你暫時遭到封鎖\n看來你過度使用了這項功能。你已被暫時停用此功能。\n重新載入頁面"
        kind, marker = detect_block_reason("https://www.facebook.com/groups/12345/", body)
        self.assertEqual(kind, "rate_limit")
        self.assertEqual(marker, "你暫時遭到封鎖")

    def test_english_and_simplified_rate_limit(self):
        for sample in (
            "You're Temporarily Blocked\nIt looks like you were misusing this feature by going too fast.",
            "You’re Temporarily Blocked from using it.",
            "您暂时遭到封锁\n看来你过度使用了这项功能。",
            "你暫時被封鎖",
        ):
            kind, _ = detect_block_reason("https://www.facebook.com/groups/999/", sample)
            self.assertEqual(kind, "rate_limit", msg=sample)

    def test_checkpoint_vs_normal(self):
        kind, marker = detect_block_reason(
            "https://www.facebook.com/checkpoint/1501092823525282/", "請確認身分"
        )
        self.assertEqual(kind, "checkpoint")
        self.assertEqual(marker, "checkpoint")

        kind2, _ = detect_block_reason("https://www.facebook.com/groups/1/", "確認你的身分以繼續")
        self.assertEqual(kind2, "checkpoint")

        kind3, _ = detect_block_reason("https://www.facebook.com/groups/1/", "售 PS5 光碟版主機 9500 台北面交")
        self.assertIsNone(kind3)

    def test_paused_group_detection(self):
        self.assertTrue(is_group_paused_text("此社團已暫停，管理員暫時停用貼文功能"))
        self.assertTrue(is_group_paused_text("This group is paused"))
        self.assertFalse(is_group_paused_text("一般買賣社團貼文"))


class DiscordBotUserAgentTest(unittest.TestCase):
    def test_discord_bot_ua_format(self):
        # Discord API v10 規範：DiscordBot ($url, $versionNumber)
        self.assertTrue(_DISCORD_BOT_UA.startswith("DiscordBot (https://"))
        self.assertIn("LowPriceHunter", _DISCORD_BOT_UA)


class AntiBanHelpersTest(unittest.TestCase):
    def test_exponential_cooldown_bounds(self):
        self.assertEqual(compute_rate_limit_cooldown(60, 1), 60)
        self.assertEqual(compute_rate_limit_cooldown(60, 2), 120)
        self.assertEqual(compute_rate_limit_cooldown(60, 3), 240)
        self.assertEqual(compute_rate_limit_cooldown(60, 4), 360)
        self.assertEqual(compute_rate_limit_cooldown(60, 10), 360)
        # 下限 15 分鐘
        self.assertEqual(compute_rate_limit_cooldown(5, 1), 15)
        self.assertEqual(PAUSED_GROUP_COOLDOWN_SECONDS, 86400)

    def test_group_delay_seconds(self):
        self.assertEqual(group_delay_seconds(0, 0), 0.0)
        self.assertEqual(group_delay_seconds(5, 5), 5.0)
        for _ in range(20):
            v = group_delay_seconds(4, 9)
            self.assertGreaterEqual(v, 4.0)
            self.assertLessEqual(v, 9.0)


class AntiBanCycleTest(unittest.TestCase):
    def _import_webui(self):
        try:
            import ps5hunter.webui as webui
            return webui
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"環境無法載入 webui（例如無 _ssl/_ctypes）：{exc}")

    def test_cycle_aborts_immediately_on_rate_limit_and_checkpoint(self):
        webui = self._import_webui()

        class DummyStore:
            def get_cursor(self, gid):
                return None

            def seen(self, key):
                return False

            def pending(self):
                return []

        class FakeFB:
            def __init__(self, exc_to_raise):
                self.calls = []
                self.exc = exc_to_raise

            def is_logged_in(self):
                return True

            def scrape_group(self, group_name, group_url, **kwargs):
                self.calls.append(group_name)
                raise self.exc

        for exc in (RateLimitError("你暫時遭到封鎖"), CheckpointError("帳號檢查")):
            app = webui.App.__new__(webui.App)
            app.config = {
                "groups": [
                    {"name": "社團A", "url": "https://www.facebook.com/groups/111/"},
                    {"name": "社團B", "url": "https://www.facebook.com/groups/222/"},
                    {"name": "社團C", "url": "https://www.facebook.com/groups/333/"},
                ],
                "rules": [{"name": "PS5", "keywords": ["PS5"], "max_price": 11000}],
                "group_delay_min_seconds": 0,
                "group_delay_max_seconds": 0,
                "shuffle_groups": False,
                "notify_channels": ["discord"],
            }
            app.login = {"status": "idle", "account": ""}
            app.stop_event = threading.Event()
            app.browser_lock = threading.Lock()
            app._paused_groups = {}
            app._stats = {"date": "2026-11-29", "cycles_today": 0, "deals_today": 0, "blocked_today": 0}
            app._digest_date = None
            app.log = lambda msg: None

            fb = FakeFB(exc)
            with self.assertRaises(type(exc)):
                app._cycle(DummyStore(), first_run=False, fb=fb)
            # 關鍵驗證：撞到第一個社團就必須立刻中止，絕不能去開社團 B 和社團 C！
            self.assertEqual(fb.calls, ["社團A"])

    def test_paused_group_silenced_for_24h(self):
        webui = self._import_webui()

        class DummyStore:
            def get_cursor(self, gid):
                return None

            def seen(self, key):
                return False

            def pending(self):
                return []

        class FakeFB:
            def __init__(self):
                self.calls = []

            def is_logged_in(self):
                return True

            def scrape_group(self, group_name, group_url, **kwargs):
                self.calls.append(group_name)
                if group_name == "已暫停社團":
                    raise GroupPausedError("此社團已暫停")
                return []

        app = webui.App.__new__(webui.App)
        app.config = {
            "groups": [
                {"name": "已暫停社團", "url": "https://www.facebook.com/groups/9001/"},
                {"name": "正常社團", "url": "https://www.facebook.com/groups/9002/"},
            ],
            "rules": [{"name": "PS5", "keywords": ["PS5"], "max_price": 11000}],
            "group_delay_min_seconds": 0,
            "group_delay_max_seconds": 0,
            "shuffle_groups": False,
            "notify_channels": ["discord"],
        }
        app.login = {"status": "idle", "account": ""}
        app.stop_event = threading.Event()
        app.browser_lock = threading.Lock()
        app._paused_groups = {}
        app._stats = {"date": "2026-11-29", "cycles_today": 0, "deals_today": 0, "blocked_today": 0}
        app._digest_date = None
        app.log = lambda msg: None

        fb = FakeFB()
        # 第一輪會遇到已暫停社團並記錄 24 小時靜默
        app._cycle(DummyStore(), first_run=False, fb=fb)
        self.assertEqual(fb.calls, ["已暫停社團", "正常社團"])
        self.assertIn("9001", app._paused_groups)
        self.assertGreater(app._paused_groups["9001"], time.monotonic() + 3600)

        # 第二輪不應再去開「已暫停社團」的頁面
        fb.calls.clear()
        app._cycle(DummyStore(), first_run=False, fb=fb)
        self.assertEqual(fb.calls, ["正常社團"])


class CommerceGroupLinkTest(unittest.TestCase):
    def test_extract_group_post_url_formats(self):
        from ps5hunter.scraper import _extract_group_post_url

        self.assertEqual(
            _extract_group_post_url("https://www.facebook.com/groups/12345/permalink/998877/"),
            ("https://www.facebook.com/groups/12345/posts/998877/", "998877"),
        )
        self.assertEqual(
            _extract_group_post_url("https://www.facebook.com/groups/ps5tw/posts/112233/?comment_id=1"),
            ("https://www.facebook.com/groups/ps5tw/posts/112233/", "112233"),
        )
        self.assertEqual(
            _extract_group_post_url("https://www.facebook.com/groups/12345/?sale_post_id=556677"),
            ("https://www.facebook.com/groups/12345/posts/556677/", "556677"),
        )
        self.assertEqual(
            _extract_group_post_url("https://www.facebook.com/?sale_post_id=556677", "99999"),
            ("https://www.facebook.com/groups/99999/posts/556677/", "556677"),
        )
        self.assertEqual(
            _extract_group_post_url("https://www.facebook.com/share/p/1AbCdEf9/"),
            ("https://www.facebook.com/share/p/1AbCdEf9/", None),
        )
        # 絕不回傳 commerce 或 marketplace 連結
        self.assertEqual(
            _extract_group_post_url("https://www.facebook.com/commerce/listing/888888/"),
            (None, None),
        )
        self.assertEqual(
            _extract_group_post_url("https://www.facebook.com/marketplace/item/888888/"),
            (None, None),
        )

    def test_commerce_post_prefers_resolved_group_or_share_link(self):
        from pathlib import Path
        from ps5hunter.scraper import FBScraper

        class DummyPage:
            url = "https://www.facebook.com/groups/12345/"

            def goto(self, *a, **kw):
                pass

            def wait_for_selector(self, *a, **kw):
                pass

            def inner_text(self, *a, **kw):
                return "正常社團"

            def evaluate(self, script, *args):
                if isinstance(script, str) and "listing_title" in script:
                    return [
                        {
                            "id": 0,
                            "text": "雷博安 售 PS5 slim 數位版 10000 台北面交",
                            "author": "雷博安",
                            "image_url": "",
                            "author_comments": [],
                            "listing_title": "PS5 slim",
                            "listing_price": "NT$10,000",
                            "listing_original_price": "",
                            "listing_status": "",
                            "pid": None,
                            "photo_id": None,
                            "commerce": "777666555",
                            "age": "2分鐘",
                        }
                    ]
                return None

            class mouse:
                @staticmethod
                def move(*a, **kw):
                    pass

                @staticmethod
                def wheel(*a, **kw):
                    pass

        fb = FBScraper(Path("."))
        fb.page = DummyPage()
        fb._popups_dismissed = True
        fb._check_blocked = lambda page: None
        fb._dismiss_popups = lambda page: None
        fb._expand_see_more = lambda page, idx, text, expand_keywords=None: text

        # 情況 1：resolve_post_link 成功拿到社團貼文網址
        fb.resolve_post_link = lambda post: "https://www.facebook.com/groups/12345/posts/998877/"
        fb.resolve_share_link = lambda card_id: None
        posts = fb.scrape_group(
            "測試社團",
            "https://www.facebook.com/groups/12345/",
            max_posts=1,
            max_scrolls=1,
            resolve_when_post=lambda p: True,
        )
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0].url, "https://www.facebook.com/groups/12345/posts/998877/")
        self.assertEqual(posts[0].key, "12345_998877")
        self.assertEqual(posts[0].raw_key, "12345_c777666555")

        # 情況 2：resolve_post_link 失敗，改由 resolve_share_link 拿到 /share/p/
        fb.resolve_post_link = lambda post: None
        fb.resolve_share_link = lambda card_id: "https://www.facebook.com/share/p/AbC123/"
        posts2 = fb.scrape_group(
            "測試社團",
            "https://www.facebook.com/groups/12345/",
            max_posts=1,
            max_scrolls=1,
            resolve_when_post=lambda p: True,
        )
        self.assertEqual(posts2[0].url, "https://www.facebook.com/share/p/AbC123/")
        self.assertEqual(posts2[0].key, "12345_sAbC123")
        self.assertEqual(posts2[0].raw_key, "12345_c777666555")

        # 情況 3：兩者都拿不到，最後才退回 /commerce/listing/
        fb.resolve_share_link = lambda card_id: None
        posts3 = fb.scrape_group(
            "測試社團",
            "https://www.facebook.com/groups/12345/",
            max_posts=1,
            max_scrolls=1,
            resolve_when_post=lambda p: True,
        )
        self.assertEqual(posts3[0].url, "https://www.facebook.com/commerce/listing/777666555/")
        self.assertEqual(posts3[0].key, "12345_c777666555")


if __name__ == "__main__":
    unittest.main()
