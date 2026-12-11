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

`demo` 在新目录完成两条连续拍探针，设备实际在拍 0、1 回报。`bench` 测端到端录入和关闭吞吐。`fuzz` 按固定种子把损坏段接到正确帧前，核对原始带隔断后的恢复。

## 跨拍工单

```sh
WORK=$(mktemp -d)
python3 -m tickwire --state "$WORK" feed --file fixtures/sparse-feed.json
python3 -m tickwire --state "$WORK" close --json '{"tape":"trace"}'
python3 -m tickwire --state "$WORK" order --json '{"tape":"trace","job":"display"}'
python3 -m tickwire --state "$WORK" order-view --json '{"job":"display"}'
python3 -m tickwire --state "$WORK" commission --json '{"card":"card-a","slots":3,"clock":0,"skip":false}'
python3 -m tickwire --state "$WORK" load --json '{"card":"card-a","job":"display"}'
python3 -m tickwire --state "$WORK" pulse --json '{"card":"card-a","job":"display","maximum":3,"receipt":"next"}'
python3 -m tickwire --state "$WORK" card-view --json '{"card":"card-a"}'
python3 -m tickwire --state "$WORK" run-reconcile --json '{"card":"card-a","job":"display"}'
```

## HTTP

```sh
python3 -m tickwire --state "$WORK" serve --port 23580
curl -s http://127.0.0.1:23580/healthz
curl -s http://127.0.0.1:23580/routes
curl -s -H 'Content-Type: application/json' -d '{"card":"card-a"}' \
  http://127.0.0.1:23580/v1/card-view
```

CLI 动作名对应 `POST /v1/<action>`，两入口读取同一工作目录时共用请求回执。`serve --port 0` 打印分配的端口。接口与加速卡约束见 [SPEC](docs/SPEC.md)，模块关系见 [DESIGN](docs/DESIGN.md)。

## 可选容器启动

```sh
docker compose up --build -d
docker compose exec -T app python3 -m tickwire --state /state demo
docker compose down
```
