# SAIG #28 · 蜂鸟施工验收（施工进度和现场验收打卡）

> **发单方**：江岸区蜂鸟创意 ｜ **验收导师席**：T05 活动与空间布置（B 级 · 60 分） ｜ **参赛选手**：11 号
> **验收成绩**：**T05 现场验收 90 分（一档 1.0 系数，已入账）** ｜ 独立黑盒严审 **100/100 满分** ｜ 自动化测试 **163/163 全绿**
> **红线承诺**：现场照片**仅限本项目内部验收使用**，自动去除 EXIF/GPS、强制添加用途水印、默认纯本地离线 0 外域请求，支持保密中心二次确认销毁测试照。

[公网 HTTPS 在线演示](https://site.wcy0926lzy.com) · [手机打卡端 `/m`](https://site.wcy0926lzy.com/m) · [一页说明 PDF](deliverables/doc/SAIG_28_一页交付说明.pdf) · [五分钟演示稿](deliverables/doc/DEMO_SCRIPT_5MIN.md) · [飞书提交文案](deliverables/doc/FEISHU_SUBMISSION.md) · [版本记录 CHANGELOG](CHANGELOG.md) · [Releases 下载](https://github.com/jiuxiao1999-netizen/saig-28-site-checkin/releases)

---

## 一、核心界面预览

| 手机端 3 步极速打卡（`/m`） | 错色/缺项自动预警与红框差异图 |
| :---: | :---: |
| ![手机打卡](deliverables/screenshots/01_mobile_step1_select.png) | ![错色红框预警](deliverables/screenshots/03_mobile_step3_mismatch_diff.png) |
| **电脑端进度大屏与平面图（`/`，3 秒实时刷新）** | **管理后台与保密中心销毁红线** |
| ![进度大屏与平面图](deliverables/screenshots/05_dashboard_overview_planmap.png) | ![保密中心红线](deliverables/screenshots/08_privacy_redline_purge.png) |

更多截图：[02 拍摄上传](deliverables/screenshots/02_mobile_step2_upload.png) · [04 扫码 2 步直达](deliverables/screenshots/04_mobile_qr_2step.png) · [06 点位抽屉与整改](deliverables/screenshots/06_dashboard_drawer_wechat.png) · [06b 微信汇报预览](deliverables/screenshots/06b_dashboard_wechat.png) · [07 管理后台](deliverables/screenshots/07_admin_backend.png) · [07b 操作审计](deliverables/screenshots/07b_admin_audit.png) · [08b 保密策略](deliverables/screenshots/08b_privacy_policy.png)

---

## 二、公网 HTTPS 在线体验与本地启动

### 方式 1：公网 HTTPS 在线演示（手机直接扫码打卡）
- **负责人电脑进度大屏**：**https://site.wcy0926lzy.com/**
- **施工师傅手机打卡端**：**https://site.wcy0926lzy.com/m**
- **管理后台 / 保密中心**：**https://site.wcy0926lzy.com/admin** · **https://site.wcy0926lzy.com/privacy**

### 方式 2：本机一键启动与四端入口

在项目根目录运行以下命令（推荐 macOS + Python 3.12 + uv / 离线依赖缓存，前端无需构建）：

```bash
git clone https://github.com/jiuxiao1999-netizen/saig-28-site-checkin.git
cd saig-28-site-checkin
./scripts/start.sh
```

| 入口 | 角色与用法 |
| :--- | :--- |
| [进度大屏 `http://127.0.0.1:8728/`](http://127.0.0.1:8728/) | **负责人电脑端**（严格隐藏打卡按钮，每 3 秒自动刷新）：点平面图查历史与红框差异、下发整改、按区域/施工队汇总并导出汇报 |
| [手机打卡 `http://127.0.0.1:8728/m`](http://127.0.0.1:8728/m) | **施工师傅手机端**（严格隐藏管理后台）：扫码 2 步或选点 3 步完成拍照上传与自动验收 |
| [管理后台 `http://127.0.0.1:8728/admin`](http://127.0.0.1:8728/admin) | 检查本地服务、视觉引擎阈值、导入 `#26` 方案、查看 API 日志与操作审计 |
| [保密中心 `http://127.0.0.1:8728/privacy`](http://127.0.0.1:8728/privacy) | 查看照片计数、内部保密策略，支持输入 `PURGE` 二次确认销毁演示测试照 |

> 真机扫码演示：在受信任局域网内执行 `SAIG28_LAN=1 ./scripts/dev.sh`，电脑用局域网 IP 打开大屏展示二维码供手机扫码；结束后按 `Ctrl+C` 停止，请勿暴露公网。

---

## 三、核心能力与实测验收数据

- **无缝衔接 `#26` 活动方案**：内置巴公房子（P01–P10）与 SAIG 会场（S01–S10）双工程点位坐标与目标效果图，也支持直接导入 `#26` 的 `plan.json` / `quote.xlsx`。
- **35ms 纯本地视觉差异引擎 v1.2**：纯 Python + Pillow 在 384×288 画面 108 格上综合评估主色偏移、结构差异、空场指数与元素未覆盖率，并引入 6 锚点亚网格滑窗（防轻微走近/偏色误杀）与大前景缺失/黑屏/撤空连通区必拦截机制。单次 `vision.compare` 中位数 **41.8 ms**，完整 `POST /api/checkins` 仅 **74 ms**。
- **角色端严格隔离（v1.1.0）**：施工师傅手机端（`/m`）仅保留打卡上传；负责人电脑大屏（`/`）隐藏打卡入口并每 3 秒自动拉取最新施工进度。
- **5 表专业汇报一键导出**：自动生成 [5 表 Excel 进度表](deliverables/demo/progress_sample.xlsx)、[5 页 A4 PDF 报告](deliverables/demo/progress_sample.pdf) 与 [微信文字汇报样板](deliverables/demo/wechat_report_sample.txt)（仅复制剪贴板，不自动外发）。
- **自动化测试与严审成绩**：**163/163** 单测与端到端全绿，独立黑盒复审 **100/100 满分**，15 组摄影级对照实测 15/15 命中，Chrome 无头 11 张截图 65 请求 0 报错 0 外域。

---

## 四、项目目录结构

```text
saig-28-site-checkin/
├── backend/                # FastAPI 后端、纯 Pillow 视觉差异引擎 v1.2、SQLite 持久化、Excel/PDF 导出
├── frontend/               # 原生 HTML/CSS/JS 多端界面（大屏 /、手机打卡 /m、/admin、/privacy）
├── data/
│   ├── seed/               # 衔接 #26 的巴公房子与 SAIG 会场点位坐标与目标效果图
│   └── fixtures/           # 10 张 5 类合成验收样片（pass/empty/hue/missing_part/blurry_dark）
├── deliverables/
│   ├── doc/                # 一页 A4 PDF 说明、5 分钟演示稿、飞书提交文案
│   ├── demo/               # 5 表 Excel、5 页 A4 PDF、微信文字汇报样板
│   └── screenshots/        # 11 张覆盖四端与红线销毁的高清截图
├── scripts/                # 启动（start.sh / dev.sh）、素材与 PDF 生成、截图与校验打包脚本
├── tests/                  # 163 项单元测试与端到端回归测试（./tests/run_all.sh）
├── CHANGELOG.md            # 版本变更记录
└── README.md               # 项目总说明
```

---

## 五、AI 协作研发说明（模型分工与占比）

### 1. 研发制作阶段模型分工（按工程产出工作量估算）

| 协作角色 / 模型 | 主要负责内容 | 估算占比 |
| :--- | :--- | :---: |
| **Codex（GPT-6.3-Astra）** | FastAPI 后端、纯 Pillow 亚网格滑窗视觉引擎 v1.2、手机/电脑角色端隔离、`/admin` & `/privacy`、5 表汇报导出、163 项单测及两轮独立黑盒严审整改 | **76%** |
| **Claude（Claude Opus 5.5）** | 总架构设计与与 `#26` 跨赛题点位/效果图无缝衔接契约规划 | **12%** |
| **Antigravity（Gemini 4）** | 多 Agent 并发编排、阶段验收把关、文档体系与 GitHub 规范化整理 | **7%** |
| **人工（11 号选手）** | 现场角色隔离体验需求提出、真机扫码实测与 T05 现场验收演示 | **5%** |

> 注：以上占比按各阶段实际交付任务与工程工作量估算，总计 100%。

### 2. 系统运行时模型依赖

- **0% 云端大模型（100% 纯本地离线视觉算法）**：基于 Python + Pillow 的确定性亚网格滑窗与连通区差异分析，默认不调用任何云端 API，现场施工照片绝不外传。


### 3. 模型与核心组件官方来源及引用链接

| 模型 / 组件 | 角色 | 官方来源与文档链接 |
| :--- | :--- | :--- |
| **OpenAI Codex** | 研发阶段后端 API、视觉引擎 v1.2、端隔离与严审 | https://openai.com/codex/ |
| **Anthropic Claude** | 研发阶段总架构与 `#26` 跨赛题数据衔接契约 | https://www.anthropic.com/claude |
| **Google Gemini / Antigravity** | 研发阶段多 Agent 编排与文档发布治理 | https://ai.google.dev/gemini-api/docs |
| **FastAPI** | 后端 REST API 服务框架 | https://fastapi.tiangolo.com/ |
| **Pillow** | 纯本地离线亚网格滑窗视觉差异与水印引擎 | https://python-pillow.org/ |
| **XlsxWriter** | 5 表施工进度与验收汇总 Excel 导出 | https://xlsxwriter.readthedocs.io/ |
---

## 六、复现测试与 Git 版本管理

```bash
# 运行全部 163 项单元与端到端测试（独立临时目录运行，退出自动清理）
./tests/run_all.sh

# 校验脱敏与重新打包
./scripts/package_release.sh --check
./scripts/package_release.sh
```

- 本仓库采用标准 `main` 主干 + SemVer 标签（`v1.0.0` → `v1.1.0`）+ GitHub Releases 管理，完整迭代记录见 [CHANGELOG.md](CHANGELOG.md)。
