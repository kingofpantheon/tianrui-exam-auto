# Contributing

欢迎提交 Issue 与 Pull Request。

## 开发前

1. 安装依赖：

   ```bash
   python3 -m pip install -r requirements.txt
   ```

2. 运行基础测试：

   ```bash
   python3 scripts/smoke_test.py
   ```

## 提交规范

- 不要提交 `exam_out/`、截图、会话日志、`bridge.json`、凭据或任何个人信息。
- 若适配了新的 App 版本，请更新 `docs/验证记录.md` 与 `docs/背景情况.md`。
- OCR / 匹配阈值、按钮颜色、坐标算法变更时，请在 PR 中说明验证数据与影响范围。
