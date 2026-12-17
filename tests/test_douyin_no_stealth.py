# Language: 中文
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from uploader.douyin_uploader import main as douyin_main
from uploader.douyin_uploader.main import DouYinNote, DouYinVideo


class _Stop(Exception):
    pass


def _fake_browser():
    page = MagicMock()
    page.goto = AsyncMock(side_effect=_Stop("stop after context setup"))
    page.url = ""
    context = MagicMock()
    context.add_init_script = AsyncMock()
    context.new_page = AsyncMock(return_value=page)
    context.close = AsyncMock()
    browser = MagicMock()
    browser.new_context = AsyncMock(return_value=context)
    browser.close = AsyncMock()
    playwright = MagicMock()
    playwright.chromium.launch = AsyncMock(return_value=browser)
    return playwright, context


def _fake_async_playwright(playwright):
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=playwright)
    manager.__aexit__ = AsyncMock(return_value=False)
    return MagicMock(return_value=manager)


class DouyinNoStealthTests(unittest.TestCase):
    def test_cookie_auth_does_not_inject_init_script(self):
        playwright, context = _fake_browser()
        with tempfile.TemporaryDirectory() as tmp_dir:
            account_file = Path(tmp_dir) / "douyin.json"
            account_file.write_text("{}", encoding="utf-8")
            with patch.object(douyin_main, "async_playwright", _fake_async_playwright(playwright)):
                self.assertFalse(asyncio.run(douyin_main.cookie_auth(str(account_file))))
        self.assertTrue(context.new_page.await_count)
        context.add_init_script.assert_not_awaited()

    def test_login_does_not_inject_init_script(self):
        playwright, context = _fake_browser()
        with patch.object(douyin_main, "async_playwright", _fake_async_playwright(playwright)):
            result = asyncio.run(douyin_main.douyin_cookie_gen("/tmp/douyin.json", headless=True))
        self.assertFalse(result["success"])
        context.new_page.assert_awaited_once()
        context.add_init_script.assert_not_awaited()

    def test_video_upload_does_not_inject_init_script(self):
        playwright, context = _fake_browser()
        video = DouYinVideo("标题", "/tmp/demo.mp4", [], 0, "/tmp/cookie.json", declaration="内容由AI生成")
        video.validate_upload_args = AsyncMock()
        with self.assertRaises(_Stop):
            asyncio.run(video.upload(playwright))
        context.new_page.assert_awaited_once()
        context.add_init_script.assert_not_awaited()

    def test_note_upload_does_not_inject_init_script(self):
        playwright, context = _fake_browser()
        note = DouYinNote(["/tmp/1.png"], "正文", [], 0, "/tmp/cookie.json", title="标题")
        note.validate_upload_args = AsyncMock()
        with self.assertRaises(_Stop):
            asyncio.run(note.upload(playwright))
        context.new_page.assert_awaited_once()
        context.add_init_script.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
