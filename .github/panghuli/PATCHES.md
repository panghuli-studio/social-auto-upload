# panghuli 补丁清单

本 fork 只给抖音视频上传打必要补丁，不出镜像、不发 release；使用方按 `dev` 的提交 SHA 或 tag 安装。

- `dev` 起点：上游 `main` 的 `ea11309`（2026-11-27，Merge PR #314）。上游没有可用的 release tag（只有 `v1.0.0-skills.*` 这类技能包标签），所以以提交为基准。
- `main`：只镜像上游 `main`，由 `panghuli-upstream-watch.yml` 每天快进，不手改。
- 版本：`v<pyproject 版本>-panghuli.N`，当前 pyproject 版本 0.1.0。
- 上游仓库没有 GitHub Actions 工作流，无需禁用；以后上游新增的工作流由跟踪 issue 列出，合入前在 Actions 设置里禁用。

## CI 范围

`panghuli-ci.yml` 的 `test` 只跑 `tests/test_douyin_*.py` 和 `tests/test_sau_browser_cli.py`。上游全量测试在起点提交上就有失败（文章渲染需先执行 `sau article setup`、雪球 macOS 路径、Instagram、小红书等），与抖音补丁无关，不进 CI。

起点提交上已失败、CI 里 `--deselect` 的两个抖音测试：

- `test_douyin_declaration.py::test_declaration_failure_closes_browser_resources`：桩对象不完整（`page.wait_for_timeout` 不是 AsyncMock），且上游 `upload()` 失败时不关浏览器。
- `test_douyin_declaration.py::test_legacy_positional_runtime_flags_keep_their_meaning`：测试按位置传参的顺序与 `DouYinVideo.__init__` 不一致。

## 补丁

| 补丁 | 为什么 | 我们的 PR | 上游 | 状态 |
|---|---|---|---|---|
| 抖音不注入 `stealth.min.js`（视频上传、图文上传、cookie 校验、扫码登录 4 处） | patchright 1.58.2 注入 init script 时改写 CSP，拦下抖音上传组件的 `blob:` Worker，上传停在 0%、约 60 秒后失败；只改抖音，不动全局 `set_init_script` | #2 | issue #307、#325；PR #311（照此实现）、#323、#326、#308 | 仅本 fork |
