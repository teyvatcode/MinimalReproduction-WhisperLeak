# Data format

一条成功的metadata记录是一个JSON对象：

```json
{
  "request_id": "astro_001_r01",
  "prompt_id": "astro_001",
  "topic": "astronomy",
  "label": 0,
  "split": "train",
  "source": "sse_event",
  "status": "ok",
  "sizes": [231, 218, 225],
  "iats_s": [0.0, 0.041, 0.052]
}
```

字段说明：

- `request_id`：一次具体API请求；
- `prompt_id`：产生该请求的唯一prompt；
- `split`：由prompt预先决定的数据集归属；
- `source`：`sse_event`、`tls_record`、`tcp_payload`或`synthetic`；
- `sizes[i]`：第i个观测事件的字节长度；
- `iats_s[i]`：该事件与前一个事件的时间差，首项固定为0；
- `status`：失败请求记录为`error`，训练时不会静默混入。

SSE、TLS record和TCP payload是三个不同的观测层，不能把它们的size数值直接互换解释。
