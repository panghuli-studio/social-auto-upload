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
| 抖音上传等待有上限：先判「上传失败」再判完成；进度停滞 120 秒抛 `TimeoutError`；「上传失败」后最多重新上传 2 次，再失败抛 `RuntimeError` | 原循环无上限，卡住时每约 60 秒重传一次、永不退出；失败卡片「上传失败，重新上传」含完成标志「重新上传」，会被误判为传完 | #3 | issue #307、#325；PR #326（取其中这两处） | 仅本 fork |
| 抖音 `upload-video --fill-only`：填完不点「发布」，stdout 输出 `SAU_FILL_ONLY_READY`，等人在浏览器里发布（退出码 0）或关掉（退出码 1，stderr `fill-only: closed before publish`）；必须 `--headed` | 遇到风控时由人在浏览器里点发布；上游抖音没有只填写模式 | #4 | — | 仅本 fork |
| 抖音 `upload-video --declaration` 改为必填，去掉 `upload()` 里默认选「内容由AI生成」 | 声明必须按实际内容由调用方选择，不能替用户默认；未传时 argparse 报参数错误（退出码 2） | #5 | — | 仅本 fork |

## 上传等待的取值口径（#3）

- `DOUYIN_UPLOAD_STALL_SECONDS = 120`：进度百分比连续这么久不变才判卡住，不设总时长上限。依据（上游报告，非本 fork 实测）：卡住时页面停在 0%，约 60 秒后自己显示「上传失败」（#307、#325，#325 日志每约 61 秒重复一次；#323 为 40 秒以上）；正常上传进度持续前进，测试文件 8–20 秒传完（#325、#326），665MB 约 2 分钟（#308）。取页面自报失败时间的两倍是**推断**：让页面先报失败、走重传，只有页面既不前进也不报失败时才由这里兜底。按整数百分比显示估算（推断），只有总耗时超过约 3.3 小时（100 × 120 秒）的上传才可能被误判。
- `DOUYIN_UPLOAD_MAX_RETRIES = 2`：与 #326 相同。注入脚本导致的失败每次必现，重传无用；偶发网络失败的重传成功率没有数据，取值为**推断**。
- 重算方法：在使用方机器上带 `--debug` 跑真实上传，日志里每次进度变化都有一行「上传进度变化」及时间。取最大文件两次进度变化的最长间隔 G、卡住时页面自报失败的时间 F，停滞上限取 max(2F, 3G)。
