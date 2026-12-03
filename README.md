# 幕格 · 学校远程答辩双摄画面避录边界复核

杉海学院的答辩分室有正面和侧面固定机位。排练时换镜头容易使旧坐标图失效，坏标定点把观众区误归进画面，单台取景通过不能覆盖另一台。后台保留分室座位许可、每台相机标定、裁画现场见证和审批指令，供模拟答辩的录制负责人领取。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18659/health
docker compose down -v --remove-orphans
```

网关 18659，FastAPI 19659，PostgreSQL 18159。五个服务为 Nginx、FastAPI、worker、PostgreSQL 与 Redis，后者用于 worker 心跳。接口契约见 `/openapi.json`。本机进入 `backend` 安装 requirements，设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID` 后运行 API 与 `python -m core.queue_worker`。示例启用 `SEED_DEMO`。admin、operator、viewer 口令分别为 admin-wangxu-demo、operator-wangxu-demo、viewer-wangxu-demo。操作员登记标靶与现场取景，管理员独立核签，viewer 查许可座区和审批。

1. 12 月 12 日 08:35 核对 `DEF-M02` 案场和标为避录的 `SEAT-X`。
2. 对 `CAM-F` 与 `CAM-S` 分别录入 10 张标靶点，其中一条读数偏差很大。
3. worker 拟合仿射坐标变换，每台保留 9 个内点，交出残差和摘要。
4. 两台取景先现场遮罩见证。正面画面扩展进了避录区，审核拒绝。
5. 现场更换正面标靶为 `CHART-F2`，临时签单重新估计后方可复检。
6. 用两台实际隐私遮罩取景通过，保留至少一个同意发言席，签 `ORD-SIGNED`。

RANSAC 每次从 3 个点拟合二维仿射变换，以两轴残差判内点并用内点重拟合。至少 6 个支持点和非退化相机变换。避录区按现场内点误差膨胀后逐台裁画求面积，不允许重叠；至少一个同意发言席需要 92% 面积覆盖。摄像和答辩示例都是虚构参数。状态、角色、许可记录见迁移 010/030、`domain/plan_book.py`、`domain/instructions.py`。许可证见 LICENSE。

## 双标靶四份拟合与重拍/签发对账

排练复核按“每台相机、同批两张标靶、每份分别拟合”执行：`CAM-F` 与 `CAM-S` 各产生两个成功的 `camera_fits`，签单证据必须能对上四份拟合和两台见证。

- `POST /cameras/{camera}/boards` 分别登记两张标靶，再对每个 board 调用 `POST /boards/{base}/fit`；worker 成功后可从 `GET /jobs/{job_id}` 的 `result.id` 取得拟合编号。
- `POST /recording-plans` 的每个 `ranges[]` 使用 `fit_ids`（也接受 `fits`；旧的单个 `fit` 仍按单拟合兼容）引用该相机的两份拟合。两份拟合必须属于同一相机且来自不同标靶 board。
- `POST /recording-plans/{code}/witnesses` 默认使用方案中该相机的配对；单台重拍时可在同一请求中提交该台两份新 `fit_ids`、相同裁画框和新的 `capture_ref`。事务会原子替换该台配对并 upsert 见证，另一台的配对与见证沿用。
- 收见证和签发都会检查全部选中拟合：每个避录席按 `0.012 + max_inlier_error` 膨胀后与投影裁画求交，任一拟合出现正面积重叠即返回 `409`，失败的见证不会入账。
- 签发时枚举 `CAM-F` 两份拟合与 `CAM-S` 两份拟合的全部 4 种搭配。对每个发言席（如 `SEAT-P`），每种搭配中至少一个拟合的原始席位面积覆盖率达到 `92%`；否则拒绝签发。逐搭配比率、命中相机和最终结论保存在签单 `official_fields.speaker_matrices`。
- `POST /recording-plans/{code}/instruction` 的 `work_order` 是持久幂等键。断线后用同一 `work_order` 重试返回同一条签单（HTTP `200`、`replayed=true`），不会重复出单；并发重试由计划行锁和主键/唯一约束串行化。
- `GET /recording-plans/{code}/instruction` 的 `official_fields` 包含 `fit_ids`（四份）、`fits`（四份摘要）、`witnesses`（两台）、`permitted_views` 和组合矩阵；响应顶层的 `reconciliation` 以及 `GET /recording-plans/{code}`、`GET /recording-plans/{code}/reconciliation` 可直接核对方案当前拟合与见证。
