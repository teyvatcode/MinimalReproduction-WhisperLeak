# Whisper Leak Minimal Reproduction

这是一个面向初次安全论文复现的教学项目，用于验证论文 *Whisper Leak: A Side-Channel Attack on Large Language Models* 的最基础机制：不同 prompt topic 是否会影响 LLM streaming response 的通信形状，以及 TLS 加密后保留下来的 record size 和 inter-arrival timing metadata 是否具有一定的 topic 可分性。

项目只分析本机主动调用 DeepSeek API 时产生的流量，不观察第三方用户，不绕过认证，不恢复 prompt 或回答明文，也不主张实现了现实环境中的完整被动攻击。

## Project provenance and attribution

This repository is an independent, AI-assisted educational implementation based on the methodology described in [*Whisper Leak: a side-channel attack on Large Language Models*](https://arxiv.org/abs/2511.03675) by Geoff McDonald and Jonathan Bar Or.

- It is not the paper authors' official implementation.
- The first-party source, scripts, and tests in this repository were written from scratch for this minimal reproduction; no code was copied from an official Whisper Leak repository.
- The attack concept and experimental motivation come from the paper and should be credited to its authors.
- DeepSeek is used through its public API. This project is not affiliated with or endorsed by DeepSeek.
- Third-party Python packages remain subject to their own licenses.

The implementation was developed with assistance from OpenAI Codex under human direction and was iteratively tested against the experimenter's own requests and local data.

## 最终状态

项目已经完成两个层次的 minimal principle validation：

1. **SSE application-level experiment**：60 个 prompt 全部成功，用 SSE event size 和客户端 event arrival time 验证 application-level streaming metadata 与 topic 之间可能存在统计相关性。
2. **TLS metadata experiment**：60 个 prompt 各尝试一次，其中 47 条获得完整响应并成功提取真实 TLS application-data record sequence；13 条因代理链路中断或超时被标记为失败，没有进入分类数据集。

当前项目可以称为：

> 一个单模型、双 topic、本机代理前观测点的 Whisper Leak TLS metadata minimal principle reproduction。

它不能称为完整论文复现，也不能证明远程被动观察者能够在 VPN 外层隧道上达到相同效果。

完整指标、失败情况和结论见 [RESULTS.md](RESULTS.md)。

## 实验设计

- LLM/API：DeepSeek `deepseek-v4-flash`
- Topic 0：astronomy
- Topic 1：gardening
- 每类 30 个不同 prompt
- 原始固定划分：每类 20 train、5 validation、5 test
- 每个 prompt 最多保留一次成功样本
- 分类器：Random Forest
- 特征组：size、timing、size + timing、summary
- 指标：Accuracy、Precision、Recall、AUPRC
- 正类：gardening
- 主分类阈值：固定为 0.5

短回答 TLS 配置使用：

- `max_tokens=120`
- 约 60–80 个英文单词
- temperature 1.0
- thinking disabled
- 不保存回答正文

## 数据流

```text
prompt topic
→ DeepSeek streaming response
→ TLS application-data records
→ record-length sequence + inter-arrival-time sequence
→ feature extraction
→ Random Forest
→ held-out prompt topic classification
```

TLS 隐藏了通信内容，但不会自动隐藏每个 encrypted record 的长度、record 到达顺序和到达时间。这些 metadata 可能间接反映回答长度、token batching、生成节奏和传输缓冲行为。

## 两种 metadata 来源

### SSE principle validation

程序通过 HTTP 客户端读取完整 SSE `data:` 行，记录每个 event 的 UTF-8 长度和到达时间。

SSE event size 不是网络 packet size，也不是 TLS record size。因此 SSE 实验只验证 application-level mechanism。

公开副本中的脱敏数据与结果：

```text
data/processed/sse_metadata.jsonl
results/sse/
```

### TLS metadata experiment

原实验通过本机 HTTP proxy 转发请求。公开配置使用一个通用示例端口：

```text
127.0.0.1:8080
```

这个端口只是示例；实际运行前应改成读者自己的代理设置。

实验显式让 DeepSeek 请求经过该 proxy，并在 Wireshark loopback interface 上为每次请求保存独立 pcap。提取器只有在同一 TCP stream 中找到精确的：

```text
CONNECT api.deepseek.com:443
```

或目标 TLS SNI 时才接受该 stream。找不到唯一关联时直接失败，不再使用“时间窗口内最大 HTTPS stream”猜测目标连接。

公开副本中的 TLS 数据与结果：

```text
config_tls_short.json
data/processed/short_tls_metadata.jsonl
results/short_tls/
```

原始 observation、PCAP 和序列化模型未公开。观测点位于本机应用和本地 HTTP proxy 之间：

```text
Python client → local HTTP proxy → VPN/Internet → DeepSeek
```

因此实验分析的是代理前可见的 DeepSeek TLS metadata，而不是 WLAN 上的 VPN 外层隧道。

## TLS 提取规则

- 只分析经过 CONNECT/SNI 唯一确认的目标 TCP stream。
- 只提取 proxy → client 方向的数据。
- 使用 Wireshark 的 `tls.record.length`。
- 使用 TLS 1.3 `tls.record.opaque_type=23` 或对应 application-data type。
- response extraction window 从 response headers 附近开始，避免混入 TLS 握手 records。
- 一个 TCP frame 中的多个 TLS records 分别记为多个事件；它们的 IAT 可以为 0。
- 检测到 retransmission、fast retransmission、spurious retransmission、out-of-order 或 lost segment 时拒绝样本。
- 正式数据只接受 `source=tls_record`；`tcp_payload` fallback 不进入正式分类数据集。

## 防止数据泄漏

- prompt split 在 API 请求前写入 `data/prompts/prompts.csv`。
- 同一个 `prompt_id` 不允许跨 train、validation 和 test。
- 重复 attempt 继承同一个 prompt split。
- 失败 attempt 不进入训练数据。
- sequence padding/truncation 长度只根据 training set 的第 95 百分位确定。
- validation 用于记录辅助 threshold；主结果固定使用 0.5。
- test 不参与模型训练、sequence-length 拟合或 threshold 选择。
- 每条成功 observation 记录 generation config，便于检查整批数据是否使用相同模型和参数。

## 环境

- Windows
- Python 3.11 or 3.12 virtual environment
- Wireshark with `dumpcap` and `tshark`
- `dumpcap.exe`
- `tshark.exe`
- local HTTP proxy; the checked-in `127.0.0.1:8080` value is an example
- a user-selected Wireshark capture interface; loopback is appropriate when observing a local proxy

安装项目环境：

```powershell
.\setup.ps1
```

只运行离线测试：

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q
```

当前测试状态：11 passed。

## 公开副本与隐私处理

此目录是通过白名单生成的公开副本，不是原始实验工作目录。为了避免泄露本机和其他应用的信息，以下内容没有进入仓库：

- `.env` 与真实 API key；
- 全部原始 PCAP/PCAPNG；
- raw/pilot observation 和 traceback；
- 本机绝对路径、原代理/VPN 产品信息与精确采集时间；
- `.venv`、cache、bytecode、egg-info 和 `joblib` 模型。

保留的 SSE/TLS JSONL 是最小字段的脱敏数据，可直接用于离线训练和验证本文结果。

## 复现实验命令

以下命令仅作为项目记录。运行采集命令会调用 DeepSeek API并产生费用。

运行前必须把配置文件中的示例代理端口和 capture interface 改成自己的环境。`data/raw/` 和 `data/pilot/` 默认不会进入 Git。

预检：

```powershell
.\.venv\Scripts\python.exe scripts\02c_tls_preflight.py `
  --config config_tls_short.json
```

TLS 采集：

```powershell
.\.venv\Scripts\python.exe scripts\03_collect_tls.py `
  --config config_tls_short.json `
  --max-attempts 1 `
  --manifest data\manifests\requests.jsonl `
  --output data\raw\short_proxy_tls_observations.jsonl `
  --pcap-dir data\raw\pcaps_short_proxy_tls
```

离线提取：

```powershell
.\.venv\Scripts\python.exe scripts\04_extract_tls.py `
  --config config_tls_short.json `
  --observations data\raw\short_proxy_tls_observations.jsonl `
  --output data\processed\short_tls_metadata.jsonl
```

离线训练：

```powershell
.\.venv\Scripts\python.exe scripts\05_train_evaluate.py `
  --config config_tls_short.json `
  --input data\processed\short_tls_metadata.jsonl `
  --name short_tls
```

已经脱敏的 SSE 数据也可以完全离线训练：

```powershell
.\.venv\Scripts\python.exe scripts\05_train_evaluate.py `
  --input data\processed\sse_metadata.jsonl `
  --name sse
```

## 与论文的主要区别

- 一个 DeepSeek model，而不是 28 个 provider-model。
- 两个平衡 topic，而不是敏感目标 topic 对大量 heterogeneous negative traffic。
- 60 个 prompt 各尝试一次，而不是大规模重复采样。
- Random Forest，而不是 LightGBM、Bi-LSTM 和 BERT 等组合。
- 单次固定 split，没有多个 random trials。
- 不进行 10,000:1 noise-to-target precision 分析。
- 不进行 training-volume 和 temperature ablation。
- 不测试 random padding、token batching 或 message/packet injection mitigation。
- 观测点在本机 HTTP proxy 前，不是远程攻击者视角。

这些差异不妨碍理解最基础的 size-leakage mechanism，但限制了统计可靠性、普适性和现实攻击解释。

## 安全与伦理边界

本项目只处理实验者本人主动发起的 DeepSeek 请求及本机产生的数据。项目不用于监控其他用户、识别第三方通信、绕过授权或恢复加密内容。

## Citation

If this repository is used in research or teaching, cite both this reproduction and the original paper. Machine-readable metadata is provided in [CITATION.cff](CITATION.cff).

Original paper:

> Geoff McDonald and Jonathan Bar Or. “Whisper Leak: a side-channel attack on Large Language Models.” arXiv:2511.03675, 2025. https://doi.org/10.48550/arXiv.2511.03675

## License

The first-party code and documentation in this repository are released under the [MIT License](LICENSE). Third-party dependencies are governed by their respective licenses.
