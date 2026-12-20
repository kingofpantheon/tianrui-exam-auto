# Changelog

## [1.1.3] - 2026-12-20

### Added

- `install.sh` 在安装技能前检测同名旧技能：若已存在，先原样备份到 `~/.dsh/skills-disabled/phone-take-online-exam-<时间戳>/`，并把备份的 `SKILL.md` 中 `name` 改为 `phone-take-online-exam-disabled`，确保备份不会被 DSH 当作活动技能加载；随后再安装全新版本，避免新旧两份并存冲突。

## [1.1.2] - 2026-12-20

### Fixed

- `setup.sh` 改为优先用 `python3 -m zipfile` 解压：部分 `unzip` 会把 UTF-8 中文文件名解成乱码，导致 `题库.json`、`破甲词.md` 不可用。解压后增加中文名完整性自检，缺文件时给出明确提示，不再带病安装。
- `install.sh` 破甲写入增加缺文件保护：`prompts/破甲词.md` 缺失时只告警跳过，继续生成守卫与提示词，不再因 `cat` 失败中断整次安装。

## [1.1.1] - 2026-12-20

### Fixed

- 修正 v1.1.0 误将安装时生成的 `tianrui-开考提示词.txt` 提交进仓库：`render_prompt` 不再写任意当前目录，只写 `$DSH_HOME` 与手机工作区（`/root/workspace`、`$HOME/workspace`）。
- `.gitignore` 增加 `tianrui-开考提示词.txt` / `tianrui-使用说明.txt`，把生成物挡在版本库外。

## [1.1.0] - 2026-12-20

### Added

- `setup.sh` 零路径安装器：自动在对话附件（`~/.dsh/attachments/v1/files`）、下载、工作区里找到最新 zip，解压并调用 `install.sh`。
- `install.sh` 重写：依赖检查、技能安装、破甲落盘（marker 段，可卸载）、生成开考提示词与使用说明，全部一次完成；新增 `--uninstall`。
- 配置会话守卫：安装完成时输出 `[DSHGO-CONFIG-DONE]` 标记并写入 `AGENTS.md` 守卫段；在该配置对话里粘贴开考提示词会被拒绝执行，说明上下文已长、会增加费用，并重新返回提示词与使用说明。
- `version.py` 统一版本号来源；新增 `prompts/开始.md`、`prompts/使用说明.md`、`vendor/` 离线依赖目录说明、`.gitattributes` 锁定 LF。
- README 改为“发 zip → 说一句安装”的小白两步流程，并强调每场考试新建对话。

### Changed

- 开考提示词由安装时按真实技能路径生成（`__EXAM_PY__` 占位替换），不再依赖固定 `/root` 路径。
- `scripts/smoke_test.py` 增加对安装器脚本与关键标记的校验，并读取 `version.py`。

## [1.0.0] - 2026-12-19

### Added

- 完整技能包 `phone-take-online-exam`。
- 349 题内置题库（原始 `.doc`、文本 `.txt`、结构化 `.json`）。
- 本地 OCR 与题库预检索脚本 `ocr_match.py`。
- DSH phone bridge 驱动的自动化脚本 `exam_auto.py`。
- 复核补充题库 `复核补充.json`（模型复核题自动复用）。
- 错题集自动校正：进入错题回顾，读取绿色正确答案并替换题库错误答案。
- 新对话提示词与破甲词备份。
- 背景情况、流程设计、验证记录与 smoke test。

### Fixed

- 兼容“下一题”按钮不同蓝色色值。
- 规避自动跳题后滞后的无障碍文本树元素编号。
- 结果页分数解析先移除元素编号，避免把 `[12]` 当成 12 分。
