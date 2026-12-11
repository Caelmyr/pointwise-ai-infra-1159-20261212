# TickWire 推理探针回放台

TickWire 把推理加速卡采集带中的探针交给离线回放设备。工单保留原始拍号。录入、下发、执行和设备观察可以逐步重放。

## Python 3.11

在项目根目录运行。程序只用标准库。每次运行示例可选用独立工作目录。

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
WORK=$(mktemp -d)
python3 -m tickwire --state "$WORK" demo
python3 -m tickwire --state "$WORK" verify
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 -m tickwire bench --iterations 10
python3 -m tickwire fuzz --iterations 10 --seed 11
```

`demo` 在新目录完成两条连续拍探针，设备实际在拍 0、1 回报。`bench` 测端到端录入和关闭吞吐。`fuzz` 按固定种子把损坏段接到正确帧前，核对原始带隔断后的恢复。一键复跑分段采集、两种卡策略、重连和回归测试：

```sh
bash scripts/acceptance.sh
```

## 跨拍工单

采集器可在任意字节处切分。下面把 `fixtures/actions.json` 的 `cut-1` 到 `cut-3` 分三次送入（每次都是独立进程，模拟中途重启），再与 `fixtures/sparse-feed.json` 整带读回比对；两条工单摘要一致。脚本 `scripts/acceptance.sh` 复跑完整链路。

```sh
WORK=$(mktemp -d)
python3 -m tickwire --state "$WORK" feed --json "$(python3 -c 'import json;print(json.dumps(json.load(open("fixtures/actions.json"))["cut-1"]))')"
python3 -m tickwire --state "$WORK" feed --json "$(python3 -c 'import json;print(json.dumps(json.load(open("fixtures/actions.json"))["cut-2"]))')"
python3 -m tickwire --state "$WORK" feed --json "$(python3 -c 'import json;print(json.dumps(json.load(open("fixtures/actions.json"))["cut-3"]))')"
python3 -m tickwire --state "$WORK" close --json '{"tape":"trace"}'
python3 -m tickwire --state "$WORK" order --json '{"tape":"trace","job":"display"}'
python3 -m tickwire --state "$WORK" order-view --json '{"job":"display"}'
```

`order-view` 保留每个可信探针的向量、原始绝对拍（0 和 3）和传输带范围 `[0,13)`、`[13,25)`；首样本向量 `0007` 的有效零字节不会被省掉。

### 默认交付策略与装载成本

`run-plan` 是只读预览（不产生设备效果），回报下一窗指令、投影和整单的 `load_cost`；`load`/`pulse` 的真实回执才代表执行。

- **`legacy`（默认，适用任何卡，包括 `skip=false` 的老卡）**：单拍指令，空拍逐条 `idle`，每窗最多三指令。本工单目标拍 0、3 的实际成本是 **2 次装载、4 条指令**，两个样本分别在原拍 0、3 执行。
- **`skip-compressed`（仅 `skip=true` 的卡）**：空拍用 `skip` 压缩，本工单 **1 次装载、3 条指令**（`sample(0)`、`skip(2)`、`sample(3)`）。

不满足硬件条件或设备实钟已越过未确认目标拍时，`load`/`pulse` 返回可读错误，`run-view` 置为 `halted-missed-target`，不会补发后续样本。

```sh
# 老卡：多次装载完成
python3 -m tickwire --state "$WORK" commission --json '{"card":"card-a","slots":3,"clock":0,"skip":false}'
python3 -m tickwire --state "$WORK" run-plan --json '{"card":"card-a","job":"display"}'
python3 -m tickwire --state "$WORK" load --json '{"card":"card-a","job":"display"}'
python3 -m tickwire --state "$WORK" pulse --json '{"card":"card-a","job":"display","maximum":3,"receipt":"first"}'
python3 -m tickwire --state "$WORK" load --json '{"card":"card-a","job":"display"}'
python3 -m tickwire --state "$WORK" pulse --json '{"card":"card-a","job":"display","maximum":3,"receipt":"second"}'
python3 -m tickwire --state "$WORK" card-view --json '{"card":"card-a"}'
python3 -m tickwire --state "$WORK" run-reconcile --json '{"card":"card-a","job":"display"}'
```

### 断线重连与错过目标

`run-rejoin` 接收 `job`、`card`、设备可信 `clock`：较大时钟表示断线期间空转，未执行的旧装载尾段作废（`invalidated_tail`），已确认样本和旧 `pulse` 回执仍可原样读回且不会二次触发。空转越过未确认目标拍时停机并拒绝后续样本。

```sh
# 只执行第一条指令，报告设备空转到实钟 2，再继续回放（第二次采样仍在拍 3）
python3 -m tickwire --state "$WORK" run-rejoin --json '{"card":"card-a","job":"display","clock":2}'
# 另一份工单状态报告实钟 4：目标拍 3 已错过，停止发后续样本
python3 -m tickwire --state "$WORK" run-rejoin --json '{"card":"card-a","job":"display","clock":4}'
```

## HTTP

```sh
python3 -m tickwire --state "$WORK" serve --port 23580
curl -s http://127.0.0.1:23580/healthz
curl -s http://127.0.0.1:23580/routes
curl -s -H 'Content-Type: application/json' -d '{"card":"card-a"}' \
  http://127.0.0.1:23580/v1/card-view
```

CLI 动作名对应 `POST /v1/<action>`（含 `run-plan`、`run-rejoin`），两入口读取同一工作目录时共用请求回执。`serve --port 0` 打印分配的端口。接口与加速卡约束见 [SPEC](docs/SPEC.md)，模块关系见 [DESIGN](docs/DESIGN.md)。

## 可选容器启动

```sh
docker compose up --build -d
docker compose exec -T app python3 -m tickwire --state /state demo
docker compose down
```
