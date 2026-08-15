# Final Results

## 结论摘要

本项目完成了 Whisper Leak 的 minimal principle reproduction，并初步验证了最基础的 TLS size-leakage mechanism：不同 topic 产生的 DeepSeek streaming response 在 TLS 加密后仍保留不同的 record-size 和粗粒度传输统计特征，简单 Random Forest 在训练时未见过的 prompt 上取得了高于测试集随机 AUPRC baseline 的 size-related 分类结果。

实验没有得到稳定的 timing-only signal，也不能证明真实远程被动观察者能够从 VPN 外层隧道完成 topic inference。

## 1. SSE application-level experiment

### Dataset

- 60 successful requests
- 60 unique prompts
- Train: 40
- Validation: 10
- Test: 10
- Test class distribution: 5 astronomy / 5 gardening
- Random AUPRC baseline: 0.5
- Response text was not stored

### Test metrics

| Feature set | Accuracy | Precision | Recall | AUPRC |
|---|---:|---:|---:|---:|
| Size sequence | 0.600 | 0.600 | 0.600 | 0.683 |
| Timing sequence | 0.500 | 0.500 | 0.400 | 0.725 |
| Size + timing | 0.700 | 0.750 | 0.600 | 0.775 |
| Summary features | 0.700 | 0.750 | 0.600 | 0.789 |

Label-permutation sanity-check AUPRC: 0.402.

SSE 结果支持 application-level streaming metadata 可能包含 topic-related signal。但 SSE event 是 HTTP client 完成行解析后观察到的事件，不是网络 packet 或 TLS record，因此这部分不能独立支持 TLS side-channel 结论。

## 2. TLS metadata experiment

### Collection outcome

短回答正式实验对冻结 manifest 中的 60 个 prompt 各尝试一次：

| Status | Count |
|---|---:|
| Successful API response and capture validation | 47 |
| Failed request | 13 |
| Total unique requests attempted | 60 |

13 次失败包括：

- 12 次 `RemoteProtocolError: incomplete chunked read`
- 1 次 `ReadTimeout`

私有原始 pcap 表明，多次 incomplete-read 发生在本地 proxy 连接发送 FIN/RST 后。失败样本没有得到 `capture_validation`，也没有进入 TLS metadata dataset。出于隐私原因，原始 pcap 和失败 observation 不包含在公开副本中。

### Valid TLS dataset

47 条成功样本全部满足：

- HTTP status 200
- model returned `deepseek-v4-flash`
- exact `CONNECT api.deepseek.com:443` stream association
- `mapping_method=http_connect`
- `source=tls_record`
- generation config hash 一致
- `max_tokens=120`
- response text not stored
- size/IAT sequence length matched
- no negative size or IAT
- no `tcp_payload` fallback

实际 split：

| Split | Astronomy | Gardening | Total |
|---|---:|---:|---:|
| Train | 15 | 15 | 30 |
| Validation | 4 | 5 | 9 |
| Test | 5 | 3 | 8 |
| Total | 24 | 23 | 47 |

测试集正类 gardening prevalence 为 3/8，因此 random AUPRC baseline 是 0.375，而不是 0.5。

### TLS sequence statistics

- TLS records per response: min 28, median 45, max 59
- Total observed TLS bytes: min 21,908, median 27,969, max 36,044
- Record-arrival span: min 0.552 s, median 2.454 s, max 5.526 s
- Sequence padding/truncation length fitted on train: 57 records

### Test metrics

主阈值固定为 0.5。

| Feature set | Accuracy | Precision | Recall | AUPRC |
|---|---:|---:|---:|---:|
| Size sequence | 0.625 | 0.500 | 0.667 | 0.681 |
| Timing sequence | 0.375 | 0.250 | 0.333 | 0.347 |
| Size + timing | 0.375 | 0.250 | 0.333 | 0.425 |
| Summary features | 0.500 | 0.333 | 0.333 | 0.700 |

Confusion matrices：

| Feature set | Matrix `[[TN, FP], [FN, TP]]` |
|---|---|
| Size | `[[3, 2], [1, 2]]` |
| Timing | `[[2, 3], [2, 1]]` |
| Size + timing | `[[2, 3], [2, 1]]` |
| Summary | `[[3, 2], [2, 1]]` |

Label-permutation sanity-check AUPRC: 0.554.

结果文件：

```text
results/short_tls/metrics.json
results/short_tls/metrics.csv
results/short_tls/predictions.csv
results/short_tls/pr_curve.png
results/short_tls/confusion_matrix.png
results/short_tls/metadata_distributions.png
```

## 3. Overfitting and uncertainty

加载保存的模型重新评价后，四个模型在 30 条 training samples 上均达到 Accuracy 1.0、AUPRC 1.0，但 validation/test 表现明显下降：

| Feature set | Train Accuracy/AUPRC | Validation Accuracy/AUPRC | Test Accuracy/AUPRC |
|---|---:|---:|---:|
| Size | 1.000 / 1.000 | 0.333 / 0.497 | 0.625 / 0.681 |
| Timing | 1.000 / 1.000 | 0.333 / 0.539 | 0.375 / 0.347 |
| Size + timing | 1.000 / 1.000 | 0.222 / 0.427 | 0.375 / 0.425 |
| Summary | 1.000 / 1.000 | 0.556 / 0.775 | 0.500 / 0.700 |

这表明模型存在明显过拟合。测试集只有 8 条，每一次预测会让 Accuracy 改变 0.125；正类只有 3 条，每一次 gardening 判断会让 Recall 改变约 0.333。单次 label permutation AUPRC 也达到 0.554，说明如此小的测试集很容易因概率排序波动得到看似较高的 AUPRC。

因此所有 TLS metrics 都应被视为 exploratory evidence，而不是稳定的性能估计。

## 4. Dropout and selection bias

原始 split 是平衡的，但网络失败导致最终 test 只剩 5 astronomy 和 3 gardening。两个失败 test prompts 都属于 gardening。

这产生潜在 selection bias：如果连接中断概率与生成停顿、回答长度或 topic 有关，只分析成功 response 可能改变 metadata distribution。私有实验工作目录保留了全部失败 observation 和 pcap，没有通过无限重试或删除错误来隐藏 dropout；公开副本只包含脱敏后的成功 metadata 和失败计数。

由于失败率为 13/60，当前结果不能被解释为无偏的完整 60-prompt evaluation。

## 5. What was reproduced

### Supported

1. 不同 prompt topic 会产生不同的 application-level streaming metadata：**初步支持**。
2. TLS 加密后仍保留 record size、record count 和 arrival timing 等 metadata：**已直接观察**。
3. 真实 TLS record-size metadata 在 held-out prompts 上具有一定分类能力：**初步支持**。
4. 当前信号主要来自 size 和粗粒度 summary features：**与结果一致**。

### Not supported

1. Timing-only metadata 具有稳定 topic signal：**不支持**，AUPRC 0.347 低于 0.375 baseline。
2. Fine-grained sequence pattern 是分类所必需：**不支持**，summary AUPRC 最高。
3. 远程被动观察者能从 VPN 外层 tunnel 实现同样分类：**未测试**。
4. 当前 classifier 具有稳定、实用的攻击能力：**不支持**。
5. 论文中 28 个 provider-model、极端类别不平衡和大规模攻击结论已复现：**未复现**。

## 6. Final interpretation

本项目最稳妥的结论是：

> 在本机应用到本地 HTTP proxy 之间观察到的 DeepSeek TLS traffic 中，TLS record-size 和粗粒度 response-volume metadata 保留了初步的 topic-related signal。使用 prompt-disjoint split 的简单 Random Forest 在 8 个 held-out successful prompts 上得到 size AUPRC 0.681 和 summary AUPRC 0.700，高于 0.375 random baseline；但 timing-only 未显示可靠信号，且小测试集、13 次连接失败和明显过拟合使结论只能作为基础原理验证。

因此，本项目完成了适合个人电脑和初次论文复现的 Whisper Leak minimal principle reproduction，但不是完整攻击复现。

## 7. Public dataset note

公开的 `data/processed/sse_metadata.jsonl` 和 `data/processed/short_tls_metadata.jsonl` 只保留分类所需的 size/IAT sequence、topic、label、split 和少量可派生统计量。绝对路径、采集时间戳、traceback、response hash、system fingerprint 和 pcap 引用已经移除。原始抓包没有公开。
