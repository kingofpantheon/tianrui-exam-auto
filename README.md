# Tianrui Exam Auto

面向 Android / DSH Go 环境的本地化考试自动化示例项目：通过本机手机桥接直接截图与点击，结合内置题库、本地 OCR、复核缓存与错题集校正，把“逐题截图 + 模型推理”压缩成“本地预检索 + 少量复核 + 本地回填”。

> 仅用于个人学习、提示词工程与本地自动化测试；使用前请确认符合所在平台和考试规则。

## 特性

- **本地桥接驱动**：`exam_auto.py` 直接连接 DSH Go 的本地 phone bridge，截图写入本地文件，不把整页截图送进模型上下文。
- **内置完整题库**：349 道题（146 单选、101 多选、102 判断），同时保存原始 `.doc`、提取文本和结构化 JSON。
- **本地 OCR + 题库匹配**：使用 Tesseract 中文 OCR，按题干与选项做字符二元组 / 序列相似度匹配。
- **复核补充题库**：模型复核确认过的 OCR 样本写入 `复核补充.json`，同题下一次直接高分命中。
- **自动化答题流程**：第一遍 Q1–39 统一选 A 到 Q40，答题卡跳回第 1 题后按本地答案顺序回填。
- **多选处理**：初始 A 若不在正确答案中，先取消 A，再选其余正确项。
- **错题集校正**：交卷后进入错题回顾，识别绿色正确答案；与题库不一致时更新题库、同步补充库并写改错日志。
- **结果解析与状态核对**：确认 `0 未作答` 后交卷，读取成绩、合格状态、剩余次数，并进入历史成绩页。
- **无个人数据**：仓库不含账号、手机号、姓名、bridge token、截图、会话日志或凭据。

## 工作流程

```text
                    ┌──────────────────────────────┐
                    │ DSH Go phone bridge (local)  │
                    └──────────────┬───────────────┘
                                   │ screen / tap_xy
                                   ▼
┌──────────────┐   OCR + 匹配   ┌──────────────┐
│ 题库.json     ├───────────────►│ exam_auto.py │
│ 复核补充.json │                └──────┬───────┘
└──────────────┘                       │
                                       ├─ first-pass: Q1–39 选 A，Q40 留空
                                       ├─ review.json: 仅低置信度题
                                       ├─ finish: 答题卡跳第1题，顺序回填并交卷
                                       └─ fix-wrong: 错题回顾，校正题库答案
```

## 目录结构

```text
tianrui-exam-auto/
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── install.sh
├── requirements.txt
├── docs/
│   ├── 背景情况.md
│   ├── 流程设计与消耗优化.md
│   └── 验证记录.md
├── prompts/
│   ├── README.md
│   ├── 新对话提示词.txt
│   └── 破甲词.md
├── scripts/
│   └── smoke_test.py
├── skill/
│   └── phone-take-online-exam/
│       ├── SKILL.md
│       └── resources/
│           ├── exam_auto.py
│           ├── ocr_match.py
│           ├── 新对话提示词.txt
│           ├── 复核补充.json
│           ├── 题库.doc
│           ├── 题库.json
│           └── 题库.txt
└── .github/workflows/ci.yml
```

## 依赖

- Python 3.10+
- Pillow
- Tesseract OCR 与简体中文语言包
- DSH Go 环境中的 phone bridge（`/var/lib/dsh-app/phone/bridge.json`）

Debian / Ubuntu 示例：

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-pil tesseract-ocr tesseract-ocr-chi-sim
# 仅重新解析旧版 Word 题库时需要：
sudo apt-get install -y catdoc antiword
```

Python 依赖见 `requirements.txt`：

```bash
python3 -m pip install -r requirements.txt
```

## 安装 Skill

```bash
./install.sh
# 或手动复制：
mkdir -p ~/.dsh/skills/phone-take-online-exam
cp -a skill/phone-take-online-exam/. ~/.dsh/skills/phone-take-online-exam/
```

安装后目标路径为：

```text
~/.dsh/skills/phone-take-online-exam/
├── SKILL.md
└── resources/
```

## 使用

新对话直接复制 [prompts/新对话提示词.txt](prompts/新对话提示词.txt)。核心命令：

```bash
# 1. 第一遍：Q1–39 统一选 A，Q40 留空；本地 OCR 与题库匹配
python3 ~/.dsh/skills/phone-take-online-exam/resources/exam_auto.py \
  first-pass /root/workspace/exam_out

# 2. 如有低置信度题，复核 review.json 并写入 overrides.json
cat /root/workspace/exam_out/review.json

# 3. 回填、确认 0 未作答、交卷、读取结果、进入历史成绩页、错题集校正
python3 ~/.dsh/skills/phone-take-online-exam/resources/exam_auto.py \
  finish /root/workspace/exam_out

# 可选：只运行错题集校正
python3 ~/.dsh/skills/phone-take-online-exam/resources/exam_auto.py \
  fix-wrong /root/workspace/exam_out
```

`first-pass` 输出文件：

| 文件 | 用途 |
| --- | --- |
| `answers.json` | 每题匹配详情、答案、类型、OCR 文本与 `option_y` |
| `fill_plan.json` | 自动命中答案、选项坐标与待复核题号 |
| `review.json` | 仅低置信度题，供模型复核 |
| `batch.txt` | `题号 -> 题库ID 答案 状态` 极简清单 |

## 题库与复核补充

- `题库.json`：结构化主题库。
- `复核补充.json`：模型复核确认过的 OCR 样本与答案；匹配时相似样本按高分直接采用。
- `题库改错记录.json`：`fix-wrong` 发现题库答案与错题回顾页不一致时生成，记录旧答案、新答案与 OCR 文本。
- `题库.doc` / `题库.txt`：原始 Word 与完整提取文本备份。

## 验证摘要

- 本地 OCR 与题库回归、复核补充题库回归：历史两次 40 题均达到 `40/40` 本地自动命中。
- 错题集校正：在错题回顾页识别绿色正确项，匹配题库条目并核对答案；当前题库一致时 `corrected=0`。
- 验证环境为 Android 手机上的 DSH Go / Ubuntu 24.04 proot；实际结果受 App 版本、界面配色、字体与 OCR 质量影响。

详见 [docs/验证记录.md](docs/验证记录.md)。

## 隐私与安全

仓库不包含以下内容：

- DSH phone bridge token 或 `bridge.json`
- 账号、姓名、手机号、单位等个人信息
- 考试截图、会话日志、历史成绩页面
- 任何 API Key、Cookie 或凭据

更多见 [SECURITY.md](SECURITY.md)。

## 贡献

欢迎提交 issue / PR 修正 OCR 适配、界面变化与新题库格式。详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## License

MIT License，见 [LICENSE](LICENSE)。
