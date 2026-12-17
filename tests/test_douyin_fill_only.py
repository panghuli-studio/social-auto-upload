# Language: 中文
import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from patchright.async_api import async_playwright

import sau_cli
from uploader.douyin_uploader.main import DouYinVideo

UPLOAD_PAGE = """
<div class="container-x"><input type="file" accept="video/*" class="upload-btn-input"></div>
<script>
  document.querySelector('input').addEventListener('change', () => {
    location.href = 'https://creator.douyin.com/creator-micro/content/publish?enter_from=publish_page';
  });
</script>
"""

PUBLISH_PAGE = """
<div class="upload-card-x">上传成功 重新上传</div>
<button id="publish" role="button">发布</button>
<script>
  window.publishClicks = 0;
  document.getElementById('publish').addEventListener('click', () => {
    window.publishClicks += 1;
    location.href = 'https://creator.douyin.com/creator-micro/content/manage?enter_from=publish';
  });
</script>
"""

MANAGE_PAGE = "<p>作品管理</p>"


async def _fulfill(route):
    # 所有请求都在本地应答，测试不访问任何外部网站。
    url = route.request.url
    if "/content/upload" in url:
        body = UPLOAD_PAGE
    elif "/content/publish" in url:
        body = PUBLISH_PAGE
    elif "/content/manage" in url:
        body = MANAGE_PAGE
    else:
        body = ""
    await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)


class _LocalPlaywright:
    """把 upload() 自己启动的浏览器换成无头、全部请求走本地假页面的浏览器，并记下页面。"""

    def __init__(self, playwright):
        self.chromium = self
        self._playwright = playwright
        self.browser = None
        self.page = None

    async def launch(self, **_kwargs):
        self.browser = await self._playwright.chromium.launch(headless=True)
        new_context = self.browser.new_context

        async def routed_context(**kwargs):
            context = await new_context(**kwargs)
            await context.route("**/*", _fulfill)
            context.on("page", lambda page: setattr(self, "page", page))
            return context

        self.browser.new_context = routed_context
        return self.browser


class DouyinFillOnlyTests(unittest.TestCase):
    def setUp(self):
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        self.video_file = Path(tmp_dir.name) / "demo.mp4"
        self.video_file.write_bytes(b"video")
        self.account_file = Path(tmp_dir.name) / "douyin_main.json"
        self.account_file.write_text(json.dumps({"cookies": [], "origins": []}), encoding="utf-8")

    def make_video(self):
        video = DouYinVideo(
            "标题", str(self.video_file), [], 0, str(self.account_file),
            declaration="内容由AI生成", fill_only=True, headless=False,
        )
        for name in ("validate_upload_args", "fill_title_and_description", "apply_self_declaration",
                     "apply_collection", "set_thumbnail"):
            setattr(video, name, AsyncMock())
        return video

    def run_fill_only(self, owner_action):
        video = self.make_video()
        stdout = io.StringIO()

        async def scenario():
            async with async_playwright() as playwright:
                local = _LocalPlaywright(playwright)
                try:
                    with contextlib.redirect_stdout(stdout):
                        upload = asyncio.create_task(video.upload(local))
                        for _ in range(300):
                            if "SAU_FILL_ONLY_READY" in stdout.getvalue() or upload.done():
                                break
                            await asyncio.sleep(0.05)
                        self.assertIn("SAU_FILL_ONLY_READY\n", stdout.getvalue())
                        await asyncio.sleep(1)
                        clicks_while_waiting = await local.page.evaluate("window.publishClicks", isolated_context=False)
                        self.assertFalse(upload.done())
                        await owner_action(local)
                        error = None
                        try:
                            await asyncio.wait_for(upload, 10)
                        except Exception as exc:
                            error = exc
                    return clicks_while_waiting, error
                finally:
                    if local.browser.is_connected():
                        await local.browser.close()

        return asyncio.run(scenario()), stdout.getvalue()

    def test_owner_publish_ends_with_success_and_saves_state(self):
        async def owner_publishes(local):
            await local.page.click("#publish")

        self.account_file.write_text(json.dumps({"cookies": [], "origins": [], "marker": 1}), encoding="utf-8")
        (clicks_while_waiting, error), stdout = self.run_fill_only(owner_publishes)
        self.assertEqual(clicks_while_waiting, 0)
        self.assertIsNone(error)
        self.assertIn("SAU_FILL_ONLY_READY", stdout.splitlines())
        self.assertNotIn("marker", json.loads(self.account_file.read_text(encoding="utf-8")))

    def test_closing_page_before_publish_fails(self):
        async def owner_closes(local):
            await local.page.close()

        (clicks_while_waiting, error), _ = self.run_fill_only(owner_closes)
        self.assertEqual(clicks_while_waiting, 0)
        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(str(error), "fill-only: closed before publish")

    def test_closing_browser_before_publish_fails(self):
        async def owner_quits(local):
            await local.browser.close()

        (clicks_while_waiting, error), _ = self.run_fill_only(owner_quits)
        self.assertEqual(clicks_while_waiting, 0)
        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(str(error), "fill-only: closed before publish")


class DouyinFillOnlyCliTests(unittest.TestCase):
    def run_cli(self, *extra, side_effect=None):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_file = Path(tmp_dir) / "demo.mp4"
            video_file.write_bytes(b"video")
            stderr = io.StringIO()
            with (
                patch("sau_commands.douyin.upload_video", AsyncMock(side_effect=side_effect)) as upload_video,
                contextlib.redirect_stderr(stderr),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                code = sau_cli.main([
                    "douyin", "upload-video", "--account", "main", "--file", str(video_file),
                    "--title", "标题", "--declaration", "内容由AI生成", *extra,
                ])
        return code, stderr.getvalue(), upload_video

    def test_fill_only_is_passed_to_uploader(self):
        code, _, upload_video = self.run_cli("--headed", "--fill-only")
        self.assertEqual(code, 0)
        self.assertTrue(upload_video.await_args.args[0].fill_only)
        self.assertFalse(upload_video.await_args.args[0].headless)

    def test_fill_only_requires_headed(self):
        for extra in (("--fill-only",), ("--fill-only", "--headless")):
            code, stderr, upload_video = self.run_cli(*extra)
            self.assertEqual(code, 1)
            self.assertIn("--fill-only requires --headed", stderr)
            upload_video.assert_not_awaited()

    def test_closed_before_publish_exits_non_zero_with_message(self):
        code, stderr, _ = self.run_cli(
            "--headed", "--fill-only", side_effect=RuntimeError("fill-only: closed before publish")
        )
        self.assertEqual(code, 1)
        self.assertIn("fill-only: closed before publish", stderr)


if __name__ == "__main__":
    unittest.main()
