# vendor/（可选：离线依赖）

手机上的 Ubuntu（proot）经常缺 apt 源或没网，`install.sh` 会优先用这里的离线包。

## 放什么
- `vendor/*.deb`：`python3-pil`、`tesseract-ocr`、`tesseract-ocr-chi-sim` 等离线 deb。
- `vendor/tessdata/chi_sim.traineddata`：中文 OCR 语言包（可选，单独补）。

## 怎么准备（在能上网的同架构机器上）
```bash
# 例：Ubuntu 24.04 arm64
apt-get download python3-pil tesseract-ocr tesseract-ocr-chi-sim
mv *.deb vendor/
```

没有 `vendor/` 内容也能装，`install.sh` 会退回 `apt-get` 联网安装；都没有时只提示，不中断。
本目录为空不影响正常安装。
