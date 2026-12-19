# Changelog

All notable changes to **SAIG #28 · 蜂鸟施工验收** are documented in this file.

## [v1.2.0] - 2026-12-19
### Added
- **明暗主题切换**：新增浅色 / 深色主题一键切换按钮与 `localStorage` 偏好持久化，适配电脑端与手机端并严守页面 CSP 策略。
- **README 模型来源与引用链接**：补全研发阶段与运行阶段全部 AI 模型及核心开源组件的官方来源链接。

## [v1.1.1] - 2026-12-19
### Added
- 正式上线公网 HTTPS 二级域名 `https://site.wcy0926lzy.com`（支持手机端 `/m` 与电脑端 `/` 角色隔离及 HTTPS 真机扫码）。
- 同步补齐 Linux 云端中文字体（WenQuanYi / Noto CJK）与无 `/usr/bin/trash` 时的安全隔离回收目录兼容。

## [v1.1.0] - 2026-12-19
### Added & Improved
- **角色端严格隔离与大屏实时联动**（`9cd2d8b`）：施工师傅手机端（`/m`）仅展示打卡上传，负责人电脑端（`/`、`/admin`、`/privacy`）隐藏打卡入口并支持 3 秒自动刷新。
- **文档与版本管理规范化**：升级 `README.md`（目录树导航、核心截图嵌入与 AI 协作模型分工占比），新增 `CHANGELOG.md`，补齐 `v1.1.0` SemVer 标签与最新 Release 交付包。

## [v1.0.0] - 2026-12-18
### Added
- 初始完整交付版（`3c039d7`）：无缝衔接 `#26` 双场地数据、纯本地 35ms 视觉差异引擎 v1.2、手机 2–3 步极速打卡、5 表 Excel/PDF/微信汇报导出、保密中心 `PURGE` 销毁红线、163/163 单测全绿与独立黑盒严审 100/100 满分。
