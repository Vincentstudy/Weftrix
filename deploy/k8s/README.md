# LiAgent 智能体平台 — Kubernetes 部署指南

本目录包含将平台部署到 Kubernetes 所需的完整清单（YAML）与操作说明。

## 1. 架构与组件

```
┌────────────┐   /api/ (REST + SSE)   ┌────────────┐   dsh 运行时   ┌─────────┐
│  frontend  │ ─────────────────────▶ │  backend   │ ─────────────▶ │  dsh    │
│ nginx :80  │   反向代理(镜像内置)     │ FastAPI:8000│                │ 运行时  │
└────────────┘                        └─────┬──────┘                └─────────┘
                                            │ SQLite / dsh_home / workspace
                                            ▼
                                       PVC /data
```

| 组件 | 镜像 | 端口 | 状态 |
|---|---|---|---|
| backend | `./backend` (python:3.13-slim + uvicorn) | 8000 | 有状态（SQLite 单写者），**只能 1 副本** |
| frontend | `./frontend` (node 构建 → nginx:alpine) | 80 | 无状态，可多副本 |

**关键约束（务必阅读）**

1. **Service 名称必须是 `backend`**。前端镜像内的 nginx 反向代理写死了上游 `http://backend:8000`，K8s 中只有同命名空间下存在名为 `backend` 的 Service 才能解析。前端与后端 Pod 必须在同一命名空间。
2. **backend 保持 1 副本**，数据目录 `/data` 用 PVC（ReadWriteOnce）持久化，Deployment 使用 `Recreate` 策略，避免滚动更新期间双 Pod 写同一个 SQLite。
3. **SSE 流式接口**需要长连接：前端 nginx 镜像内已关闭缓冲、超时 3600s；Ingress 侧还需按 `60-ingress.yaml` 添加注解。
4. **生产必须覆盖** `AIOPS_SECRET_KEY`（JWT 签名密钥）与 `AIOPS_ADMIN_PASSWORD`，默认值是开发用的。

## 2. 前置条件

- Kubernetes ≥ 1.24，`kubectl` 已配置
- 已安装 Ingress Controller（下文以 ingress-nginx 为例；其他 Ingress 只需保证 SSE 长连接超时足够长）
- 集群有可用 StorageClass（供 PVC 动态创建；否则先手动建 PV 并去掉 `storageClassName` 自动绑定）
- 一个镜像仓库（Harbor / ACR / GCR 等）

## 3. 镜像构建与推送

```bash
# 在仓库根目录
docker build -t <registry>/aiops/backend:v1.0.0 ./backend
docker build -t <registry>/aiops/frontend:v1.0.0 ./frontend

docker push <registry>/aiops/backend:v1.0.0
docker push <registry>/aiops/frontend:v1.0.0
```

> 说明：`AIOPS_DSH_RUNTIME_MODE=auto` 下，镜像内未装 `deepseek-harness-sdk` 时会自动回退内置本地运行时。当前镜像已预装 **Node.js 24 + dsh CLI `0.2.2-rc.5` + SDK `0.2.2rc2`**（预发布、测试阶段版本），SDK 运行时开箱可用；如需自定义 dsh 版本或精简镜像，见附录 A。

## 4. 关键环境变量

后端容器通过 `envFrom` 一次性注入 ConfigMap + Secret，键名即环境变量名：

| 变量 | 说明 | 默认值 | 生产建议 |
|---|---|---|---|
| `AIOPS_DATA_DIR` | 数据根目录 | `/data`（镜像内置） | 保持 |
| `AIOPS_DATABASE_URL` | 数据库连接串 | `sqlite:////data/aiops.db` | 单副本用 SQLite；扩缩需求换 PostgreSQL |
| `AIOPS_DSH_HOME` | dsh 运行时 home（patches / profiles） | `/data/dsh_home` | 保持 |
| `AIOPS_WORKSPACE` | 智能体工作区 | `/data/workspace` | 保持 |
| `AIOPS_DSH_RUNTIME_MODE` | `local` / `sdk` / `auto` | `local` | 默认本地运行时（无需 dsh）；需要 dsh 原生能力改 `sdk`，`auto` 表示装了 SDK 就用 |
| `AIOPS_ADMIN_USER` | 初始管理员账号 | `admin` | 可改 |
| `AIOPS_ADMIN_PASSWORD` | 初始管理员密码 | `admin123` | **必须覆盖**（Secret） |
| `AIOPS_SECRET_KEY` | JWT 签名密钥 | 开发密钥 | **必须覆盖**（Secret，`openssl rand -hex 32`） |
| `AIOPS_DSH_PERF` | `1` 开启 dsh 性能日志 | 关 | 排障时临时开 |

## 5. 部署步骤

```bash
# 0) 生成密钥
openssl rand -hex 32          # 替换 20-secret.yaml 中的 AIOPS_SECRET_KEY

# 1) 修改清单中的占位符
#    - 40-backend.yaml / 50-frontend.yaml: image 改为第 3 步推送的地址与 tag
#    - 20-secret.yaml: 填入真实密码与密钥
#    - 30-pvc.yaml:    storage 容量、按需指定 storageClassName
#    - 60-ingress.yaml: host 改为实际域名（如不用域名可删掉 host 行，按路径暴露）

# 2) 部署（kustomize 或 kubectl 二选一）
kubectl apply -k deploy/k8s/
# 或
kubectl apply -f deploy/k8s/

# 3) 观察
kubectl -n aiops get pods -w
kubectl -n aiops get svc,ing
```

文件清单与职责：

| 文件 | 内容 |
|---|---|
| `00-namespace.yaml` | 命名空间 `aiops` |
| `10-configmap.yaml` | 非敏感配置（数据目录、运行时模式、管理员账号） |
| `20-secret.yaml` | 敏感配置（JWT 密钥、管理员密码）——模板占位，部署前必须替换 |
| `30-pvc.yaml` | `/data` 持久卷（SQLite / dsh_home / workspace） |
| `40-backend.yaml` | backend Deployment（1 副本 + Recreate + 探针）与名为 `backend` 的 Service |
| `50-frontend.yaml` | frontend Deployment（2 副本）与 Service |
| `60-ingress.yaml` | Ingress（含 SSE 长连接所需超时/缓冲注解） |
| `kustomization.yaml` | 聚合上述资源，`kubectl apply -k` 用 |

## 6. 验证

```bash
# 1) Pod 全部 Running / Ready
kubectl -n aiops get pods

# 2) 后端健康检查（无需鉴权）
kubectl -n aiops port-forward svc/backend 8000:8000 &
curl -s http://127.0.0.1:8000/api/health
# 期望返回健康状态 JSON

# 3) 前端经 Ingress
curl -sI http://<ingress-ip>/          # 200
curl -sI http://<ingress-ip>/api/health  # 200（前端 nginx 已代理 /api/ 到 backend）

# 4) 浏览器访问 Ingress 域名，admin / <你的密码> 登录，
#    依次检查：聊天(SSE 流式)、/models 模型配置、/mcp、/presets、/traces
```

部署后冒烟（可选，需服务可达）：`python scripts/smoke.py`

## 7. 生产加固建议

- **Secret 管理**：`20-secret.yaml` 只是模板。生产建议用 SealedSecret / ExternalSecret / Vault 注入，避免明文入库。
- **备份**：定期备份 PVC 中的 `/data`（SQLite 用 `sqlite3 /data/aiops.db ".backup ..."` 在线备份；同时保留 `dsh_home/patches` 与 `workspace`）。
- **升级**：`kubectl -n aiops set image deploy/backend backend=<registry>/aiops/backend:<new-tag>`，Recreate 策略会先停旧 Pod 再起新 Pod，期间有秒级不可用，属预期。
- **监控**：
  - 存活/就绪探针已用 `/api/health`；建议另配 `up` 类告警。
  - 关注 PVC 容量（SQLite 与 workspace 会增长）：`kubectl -n aiops get pvc` + volume 使用率指标。
- **日志**：backend 走 stdout（uvicorn），用集群日志采集（fluent-bit 等）按 `app: aiops-backend` label 收集。
- **扩缩**：frontend 可 HPA；**backend 禁止 HPA**（SQLite 单写者）。确有横向扩展需求时，先将 `AIOPS_DATABASE_URL` 切到 PostgreSQL（需确认 `requirements.txt` 含对应驱动），去掉 PVC 单写约束后再扩。
- **TLS**：生产域名建议配 cert-manager 签发证书，在 Ingress 中加 `tls:` 段与 `ingressClassName` 对应控制器要求。

## 8. 常见问题（FAQ）

| 现象 | 原因与处理 |
|---|---|
| 前端页面打开但 API 502，nginx 日志 `host not found in upstream "backend"` | 前端/后端不在同一命名空间，或 Service 不叫 `backend`。保持二者同命名空间、Service 名 `backend`；或按附录 B 挂载自定义 nginx 配置 |
| SSE 流式响应 60s 左右断开 | Ingress 层读超时默认 60s。确认 `60-ingress.yaml` 中 `proxy-read-timeout: "3600"`、`proxy-buffering: "off"` 注解已生效（非 nginx-ingress 控制器需在其上等价配置） |
| 后端日志 `database is locked` | 出现多于 1 个 backend Pod 写同一 SQLite。恢复 `replicas: 1` + `Recreate` 策略，排查是否有人手动 scale 过 |
| 升级/改密钥后老用户 401 | `AIOPS_SECRET_KEY` 变更后旧 JWT 全部失效，属预期，重新登录即可；避免随意改密钥 |
| dsh 日志提示回退本地运行时 | `AIOPS_DSH_RUNTIME_MODE=auto` 且镜像未装 `deepseek-harness-sdk` 时的预期行为；需真实 dsh 运行时按附录 A 构建扩展镜像 |
| PVC 一直 Pending | 集群无匹配 StorageClass。指定 `storageClassName` 或先建静态 PV |
| 首次登录 401 / 密码不对 | 确认 `AIOPS_ADMIN_PASSWORD` Secret 注入成功：`kubectl -n aiops exec deploy/backend -- env | grep AIOPS_ADMIN`（注意勿在生产打印明文，可只看长度） |

## 附录 A：自定义 dsh 版本的扩展镜像（可选）

`auto` 模式未装 SDK 时回退内置本地运行时。官方镜像已内置 Node.js 24、全局 dsh CLI 与 SDK，通常无需自定义；只有需要固定其他 dsh 版本、使用内网 npm 源或裁剪镜像时，才按下例自行扩展：

```dockerfile
# backend/Dockerfile.dsh
FROM python:3.13-slim

# dsh 0.2.2-rc.5 要求 Node.js >= 24.9.0
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_24.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# pip 会安装内置 CLI（0.2.2-rc.2），先移除同名入口再装 npm 版，避免版本被覆盖
RUN rm -f /usr/local/bin/dsh \
    && npm install -g --allow-scripts=@deepseek-ai/dsh-subprocess-local,koffi,node-pty,protobufjs \
        @deepseek-ai/dsh@0.2.2-rc.5 \
    && npm cache clean --force

COPY app ./app
EXPOSE 8000
VOLUME ["/data"]
ENV AIOPS_DATA_DIR=/data \
    AIOPS_DATABASE_URL=sqlite:////data/aiops.db \
    AIOPS_DSH_HOME=/data/dsh_home \
    AIOPS_WORKSPACE=/data/workspace \
    AIOPS_DSH_RUNTIME_MODE=local

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

构建后按第 5 节流程替换 backend 镜像即可；后续需要 dsh 原生能力时把 `AIOPS_DSH_RUNTIME_MODE` 改为 `sdk`（或 `auto`）即可。

## 附录 B：不依赖 Service 名 `backend` 的替代方案（可选）

若命名空间内已有同名 Service、或希望上游可配置，可挂自定义 nginx 配置覆盖镜像内置的：

```yaml
# 自定义配置示例：将 upstream 指向你实际的 Service
apiVersion: v1
kind: ConfigMap
metadata:
  name: frontend-nginx-conf
  namespace: aiops
data:
  default.conf: |
    server {
      listen 80;
      server_name _;
      location / {
        root /usr/share/nginx/html;
        try_files $uri $uri/ /index.html;
      }
      location /api/ {
        proxy_pass http://<your-backend-svc>:8000;
        proxy_set_header Host $host;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 3600s;
      }
    }
```

并在 frontend Deployment 中：

```yaml
volumeMounts:
  - name: nginx-conf
    mountPath: /etc/nginx/conf.d
volumes:
  - name: nginx-conf
    configMap:
      name: frontend-nginx-conf
```

> 注意：ConfigMap 挂载会整体覆盖 `conf.d` 目录，确认目录中无其他需要保留的 server 配置。
