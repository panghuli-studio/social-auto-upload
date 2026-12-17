# Language: 中文
import asyncio
import contextlib
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from patchright.async_api import async_playwright

import sau_cli
from uploader.douyin_uploader import main as douyin_main
from uploader.douyin_uploader.main import DouYinVideo

# 本地假页面：模拟抖音发布页的上传卡片。window.steps 是卡片依次显示的文案，
# 每次重新选择文件后按 window.afterReupload 再走一遍。
PAGE = """
<div class="upload-card-x">
  <div class="progress-div">
    <div id="status"></div>
    <input type="file" class="upload-btn-input-x">
  </div>
</div>
<script>
  window.reuploads = 0;
  function play(steps) {
    steps.forEach(([ms, text]) => setTimeout(() => { document.getElementById('status').textContent = text; }, ms));
  }
  document.querySelector('input').addEventListener('change', (event) => {
    window.reuploads += 1;
    event.target.value = '';
    play(window.afterReupload || []);
  });
  window.start = (steps, afterReupload) => { window.afterReupload = afterReupload; play(steps); };
</script>
"""


class DouyinUploadWaitTests(unittest.TestCase):
    def setUp(self):
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        self.video_file = Path(tmp_dir.name) / "demo.mp4"
        self.video_file.write_bytes(b"video")
        for name, value in (
            ("DOUYIN_UPLOAD_STALL_SECONDS", 1.5),
            ("DOUYIN_UPLOAD_POLL_SECONDS", 0.1),
            ("DOUYIN_UPLOAD_MAX_RETRIES", 2),
        ):
            patcher = patch.object(douyin_main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_wait(self, steps, after_reupload=None):
        video = DouYinVideo("标题", str(self.video_file), [], 0, "/tmp/cookie.json")

        async def scenario():
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=True)
                try:
                    page = await browser.new_page()
                    await page.set_content(PAGE)
                    await page.evaluate("([s, r]) => window.start(s, r)", [steps, after_reupload or []], isolated_context=False)
                    error = None
                    started = time.monotonic()
                    try:
                        await video.wait_for_video_upload(page)
                    except Exception as exc:
                        error = exc
                    return error, await page.evaluate("window.reuploads", isolated_context=False), time.monotonic() - started
                finally:
                    await browser.close()

        return asyncio.run(scenario())

    def test_normal_upload_completes(self):
        error, reuploads, _ = self.run_wait(
            [[0, "0% 文件解析中，请稍等..."], [300, "上传中 40%"], [600, "上传中 90%"], [900, "上传成功 重新上传"]]
        )
        self.assertIsNone(error)
        self.assertEqual(reuploads, 0)

    def test_slow_upload_with_moving_progress_is_not_cut_off(self):
        steps = [[i * 400, f"上传中 {i}%"] for i in range(8)] + [[3400, "重新上传"]]
        error, reuploads, elapsed = self.run_wait(steps)
        self.assertIsNone(error)
        self.assertEqual(reuploads, 0)
        self.assertGreater(elapsed, 3)

    def test_failed_line_with_reupload_word_is_not_treated_as_done(self):
        error, reuploads, _ = self.run_wait(
            [[0, "0% 文件解析中，请稍等..."], [300, "上传失败，重新上传"]],
            [[0, "上传中 10%"], [300, "上传成功 重新上传"]],
        )
        self.assertIsNone(error)
        self.assertEqual(reuploads, 1)

    def test_stalled_progress_times_out(self):
        error, reuploads, elapsed = self.run_wait([[0, "0% 文件解析中，请稍等..."]])
        self.assertIsInstance(error, TimeoutError)
        self.assertIn("上传超时", str(error))
        self.assertIn("1.5 秒没有变化", str(error))
        self.assertEqual(reuploads, 0)
        self.assertLess(elapsed, 5)

    def test_retries_exhausted_raises(self):
        error, reuploads, _ = self.run_wait(
            [[0, "0% 文件解析中，请稍等..."], [600, "上传失败，重新上传"]],
            [[0, "0% 文件解析中，请稍等..."], [600, "上传失败，重新上传"]],
        )
        self.assertIsInstance(error, RuntimeError)
        self.assertIn("重传次数用尽", str(error))
        self.assertEqual(reuploads, 2)


class SauEntryExitCodeTests(unittest.TestCase):
    def test_upload_error_exits_non_zero_with_reason_on_stderr(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_file = Path(tmp_dir) / "demo.mp4"
            video_file.write_bytes(b"video")
            stderr = io.StringIO()
            with (
                patch("sau_commands.douyin.upload_video", AsyncMock(side_effect=TimeoutError("抖音视频上传超时"))),
                contextlib.redirect_stderr(stderr),
            ):
                code = sau_cli.main([
                    "douyin", "upload-video", "--account", "main", "--file", str(video_file), "--title", "标题",
                    "--declaration", "内容由AI生成",
                ])
        self.assertEqual(code, 1)
        self.assertIn("抖音视频上传超时", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
