# 闪岸影室·外拍闪光包试闪同批异常

灯光领班接收通道复测与整包留仓清单。

闪岸影室 6 人灯光组每天按箱领用可更换闪光功率包。器材员把充能至同一档位的复测读数交给值班灯光师，再按包和通道分派检查。

- 单项充电时长合规时，电压下降、回电时间和光量仍可能组合异常。
- 出库要区分偶发单通道和同包多通道同时异常。

**上游** 恒档试闪读数与已确认健康的标定记录

**下游** 灯光领班接收通道复测与整包留仓清单。

## 业务接口

| 模块 | 接口 |
|---|---|
| 闪光读数批 | `GET /api/datasets` 查询，`POST /api/datasets` 按内容哈希登记 CSV |
| 扩散异常实算 | `POST /api/runs` 提交异步计算，`GET /api/runs/{id}` 读取状态、结果和指标 |
| 通道分异常分 | `GET /api/domain/flash-dispatch/{run_id}` 提供下游结构化数据，`GET /api/runs/{id}/csv` 导出明细 |
| 领包留仓交接 | `POST /api/runs/{id}/review` 复核签发，`GET /api/runs/{id}/handoff.csv` 导出已签发项目 |
| 审计 | `GET /api/audit` 读取导入、计算、签发、退回记录 |

## 模型与输入

**参考近邻图随机游走密度与独立分位校准**

只用健康建模记录估计稳健尺度、带宽和对称近邻图。每条独立校准或待发读数以高斯权重接入参考图，初始接入权和经过两步随机游走后的邻域密度共同形成异常分。待发读数互不改变图或阈值。以独立健康批分位数校准，通道异常只指示复查优先级。

| CSV 字段 | 含义 | 格式 |
|---|---|---|
| `sample_id` | 记录编号 | text |
| `split` | 用途 | 建图 / 校准 / 待发 |
| `pack` | 标定或出库包号 | text |
| `channel` | 通道 | text |
| `recycle` | 回电时间秒 | 0.1–6 |
| `drop` | 瞬时压降 V | 0–35 |
| `output` | 相对光量 % | 15–160 |
| `pulse` | 闪光脉宽 μs | 30–3000 |

运行参数 `quantile` 默认 0.95，范围 0.8–0.99。异常分超过独立校准分位的通道需复试。

数据不足或输入口径不成立时，任务返回 `failed` 及诊断信息。演示使用固定种子；可用数据版本 SHA-256、运行参数与依赖版本复现。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:19533/healthz
```

API `http://127.0.0.1:19533`，OpenAPI 入口 `/docs`，数据库端口 `18033`（loopback）。
网关、FastAPI、计算 worker、MySQL 8、Redis 均由 Compose 管理。SQLAlchemy 负责持久化，scikit-learn/NumPy 与 SciPy 用于计算。

默认演示账号的邮箱为 `analyst@demo.local`、`reviewer@demo.local` 和 `viewer@demo.local`，统一密码 `Yangfan-demo-2026`。

| 角色 | 权限 |
|---|---|
| 分析员 `analyst` | 导入 CSV、提交计算、读取结果与导出 |
| 复核员 `reviewer` | 检查业务结果、签发或退回复核 |
| 观察员 `viewer` | 读取数据、计算、交接与审计 |

```bash
curl -fsS http://127.0.0.1:19533/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"analyst@demo.local","password":"Yangfan-demo-2026"}'
```

携带返回的 `token`，以 `Authorization: Bearer <token>` 访问业务接口。

## 演示班次

种子数据 `闪岸影室_flash-dispatch_2026-11-29.csv` 的文件可从数据版本接口导出。

1. 导入 闪岸影室_flash-dispatch_2026-11-29.csv，核对参考、校准和待发包号。
2. 运行扩散实算，比较正常通道与同包异常通道。
3. 将指定通道签发给灯光师复试并查看整包条件。

## 维护

- 在容器内重播 seed，执行 `docker compose exec -T backend python -m scripts.seed_demo`。同内容只登记一次。
- 本地开发可安装 `backend/requirements.txt`，进入 `backend/` 后为 API 与 worker 设置相同的数据库和 Redis 连接，再分别运行 `uvicorn src.main:app` 和 `python -m src.worker`。
- `backend/src/business` 存放数据生成、核心算法和业务交接，`models/routes/services` 管理存储、认证、任务和复核，`scripts/seed_demo.py` 与 `migrations` 负责初始化。
- `BACKEND_PORT`、`DB_PORT` 控制本机端口，`SEED_DEMO` 控制启动演示数据，`DB_PASSWORD` 和 `JWT_SECRET` 配置连接与签名。部署时使用独立签名密钥及数据库密码，并关闭演示数据。
- `Role`、`Stage`、`Decision` 位于 `src/constants/workflow.py`，用于 JWT、运行响应和复核接口。
- 停止本项目用 `docker compose down`，保留数据库与计算产物命名卷。

本项目采用 MIT 许可，详见 LICENSE。
