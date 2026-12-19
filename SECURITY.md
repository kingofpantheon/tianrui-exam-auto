# Security Policy

## 不提交的内容

请勿向仓库提交以下内容：

- DSH phone bridge 的 `bridge.json`、token 或其他本地桥接凭据；
- Cookie、API Key、账号密码、验证码；
- 姓名、手机号、单位、身份证号等个人信息；
- 考试截图、历史成绩页面、会话日志（`session.v4.jsonl.zstd`）；
- 运行时生成的 `exam_out/`、截图与结果文件。

`.gitignore` 已忽略常见运行产物与凭据文件。提交前建议运行：

```bash
git status --short
python3 scripts/smoke_test.py
```

## 报告问题

如发现仓库误含个人信息或凭据，请通过仓库 Issue 或私下渠道联系维护者，不要直接公开粘贴敏感内容。
