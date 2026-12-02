# 会员空间平台 · 员工账号与会所归属身份模型（S2-IAM-003）

本仓库实现会员空间平台「身份、角色与数据范围」阶段的员工身份底座：三张核心表
（`users` / `user_sites` / `user_identities`）与其 Alembic 迁移、一个可单元测试的
用户状态机、手机号字段级保护（本地 Fernet 桩 + HMAC-SHA256 指纹）以及一层薄的
FastAPI 管理接口。数据库为 PostgreSQL 16。

仓库同时保存取证日志：`docs/checks/*.log` 全部由 `scripts/collect_evidence.py`
在真实数据库上跑出来后落盘，不是手写的。

## 1. 目录

```
app/
  config.py        环境变量加载，缺密钥即启动失败
  crypto.py        Fernet 加密桩、HMAC-SHA256 指纹、KeyProvider 协议
  enums.py         UserStatus / IdentityProvider / ActorRole
  errors.py        带机器码与 HTTP 状态的领域异常
  models.py        SQLAlchemy 2.0 模型（含命名约定与部分唯一索引）
  state_machine.py 纯函数状态机，无数据库依赖
  services.py      开户、主会所、第三方身份绑定、状态流转
  api.py           FastAPI 应用工厂与路由
  db.py            Engine / Session 工厂
alembic/           迁移环境与 0001 基线迁移
tests/             pytest 用例（pure 与 db 两组）
scripts/           取证脚本（证据日志生成器、AC4 探针、状态矩阵、库结构报告）
docs/checks/       实际运行产生的证据日志
```

## 2. 数据模型

通用审计字段（三张表都有）：`id UUID`、`created_at`、`created_by`、`updated_at`、
`deleted_at`（软删除）。业务表统一带 `org_id` 与 `site_id`：`org_id` 是租户边界，
`users.site_id` 是当前主会所的冗余锚点（可空，主会所变化时由服务同步），会所历史仍以
`user_sites` 中未退出、未删除的行为准。

`updated_at` 由数据库触发器 `trg_<table>_updated_at` 调 `set_updated_at()` 刷新
（`clock_timestamp()`），纯 SQL 更新也不会留下过期时间；ORM 的 `onupdate` 作为第二道。

### 2.1 users

| 列 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| id | UUID | 主键，默认 gen_random_uuid() |
| org_id | UUID | 必填，所属组织 |
| site_id | UUID | 可空；当前主会所锚点，与 `user_sites` 的在册主会所同步 |
| login_name | varchar(32) | 必填；`^[a-z0-9_]{4,32}$`；**集团内唯一（全表唯一）** |
| display_name | varchar(120) | 必填 |
| mobile_encrypted | text | 必填；Fernet 密文 |
| mobile_key_version | integer | 必填；>= 1，记录加密所用数据密钥版本 |
| mobile_hash | varchar(64) | 必填；HMAC-SHA256 十六进制；**(org_id, mobile_hash) 唯一**，租户内查重与查找，不跨租户反查 |
| email_encrypted | text | 可空 |
| password_hash | varchar(255) | 可空（纯扫码登录的员工没有密码） |
| password_changed_at | timestamptz | 可空 |
| must_change_password | boolean | 必填，默认 false |
| totp_enabled | boolean | 必填，默认 false |
| status | varchar(16) | invited / active / locked / disabled，CHECK 约束 |
| last_login_at | timestamptz | 可空 |
| token_version | integer | 必填，默认 0；>= 0；吊销会话用 |

索引：`uq_users_login_name`（唯一，集团级）、`uq_users_org_mobile_hash`
`(org_id, mobile_hash)`（唯一，租户内）、`ix_users_site_id`、`ix_users_org_status (org_id, status)`。

### 2.2 user_sites

| 列 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| org_id | UUID | 必填 |
| user_id | UUID | 必填，外键 users.id |
| site_id | UUID | 必填 |
| is_primary | boolean | 必填，默认 false |
| joined_at | timestamptz | 必填，默认 now() |
| left_at | timestamptz | 可空；非空表示已退出该会所 |

约束：

- `uq_user_sites_primary_active`：`UNIQUE (user_id) WHERE is_primary AND left_at IS NULL AND deleted_at IS NULL`
  —— 同一员工最多一条在册主会所，数据库层直接挡住第二条。
- `uq_user_sites_active_membership`：`UNIQUE (user_id, site_id) WHERE left_at IS NULL AND deleted_at IS NULL`
  —— 同一员工不能重复在册同一会所；退出后可重新加入（历史行保留）。
- `ck_user_sites_primary_requires_membership`：`(NOT is_primary) OR (left_at IS NULL)`
  —— 主会所不能是已退出状态。

`assign_primary_site()` 成功后同步写 `users.site_id`；`leave_site()` 关闭主会所时
清空该锚点，保证冗余值与主会所一致。

「恰好一个主会所」的完整语义：数据库保证「至多一个在册主会所」；服务层
`assign_primary_site()` 先查后插并在并发下依靠上面的唯一索引兜底；员工重新启用时
`transition_user()` 会校验在册主会所存在，否则抛 `user.primary_site_required`。
因此一个 `active` 员工不可能没有主会所。

### 2.3 user_identities

| 列 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| org_id | UUID | 必填 |
| user_id | UUID | 必填，外键 users.id |
| provider | varchar(16) | wecom / feishu，CHECK 约束 |
| corp_id | varchar(64) | 必填，企业主体标识 |
| external_user_id | varchar(128) | 必填，第三方侧用户标识 |
| bound_at | timestamptz | 必填，默认 now() |

约束：`uq_user_identities_external (provider, corp_id, external_user_id)` 唯一；
`ix_user_identities_user_id` 便于按员工反查。

## 3. 状态机

`app/state_machine.py` 是纯函数实现，`resolve_transition(source, target,
actor_role=..., reason=...) -> Transition`，不依赖 SQLAlchemy，测试无需数据库。

| 起点 | 终点 | 审计动作 | 额外守卫 | token_version |
| --- | --- | --- | --- | --- |
| invited | active | user.activate | 无 | 不变 |
| active | locked | user.lock | 无 | +1 |
| locked | active | user.unlock | 无 | +1 |
| active | disabled | user.disable | 无 | +1 |
| locked | disabled | user.disable | 无 | +1 |
| disabled | active | user.reactivate | 仅 system_admin，且 reason 非空 | +1 |

其余全部组合（含自环、invited → locked、invited → disabled、disabled → locked、
disabled → invited、任意回到 invited）都会抛 `InvalidTransition`（机器码
`user.invalid_transition`，异常里带 source / target）。非管理员执行
disabled → active 抛 `TransitionForbidden`（`user.transition_forbidden`）；
缺原因或原因只有空白抛 `ReasonRequired`（`user.reason_required`）。

所有会改变登录态允许范围的流转都把 `token_version` +1，使已签发的会话立即失效；
invited → active 是首次激活，没有既有会话，因此不递增。

## 4. 手机号保护与 KMS 对接点

- 明文只存在于内存：写库前由 `MobileCipher.seal()` 加密成 Fernet 密文写入
  `mobile_encrypted`，同时写入 `mobile_key_version`。
- 查重与查找走 `mobile_hash = HMAC-SHA256(IAM_MOBILE_HASH_KEY, 规范化号码)`，
  十六进制、`(org_id, mobile_hash)` 唯一索引；同一租户内重复登记被拒绝，不同租户
  互不可见。规范化只去掉空格与连字符，要求 6–20 位数字。
- 当前 `EnvKeyProvider` 从 `IAM_MOBILE_KEY` 读单个数据密钥，明文密钥只在进程环境里。
  切换 KMS 的对接点是 `KeyProvider.key_for(version)`：实现一个新 Provider，从
  KMS 取数据密钥并本地缓存，按 `mobile_key_version` 解密历史数据；`MobileCipher`、
  模型和迁移都不需要改。轮换密钥时新版本号写进 `mobile_key_version`，旧版本仍需
  可解，因此 Provider 必须支持按版本取密钥。

## 5. 环境变量

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| DATABASE_URL | 是 | PostgreSQL 16 连接串，SQLAlchemy + psycopg 3 格式 |
| IAM_MOBILE_KEY | 是 | urlsafe base64 的 32 字节 Fernet 密钥 |
| IAM_MOBILE_KEY_VERSION | 否 | 数据密钥版本，默认 1，必须 >= 1 |
| IAM_MOBILE_HASH_KEY | 是 | HMAC-SHA256 密钥，至少 16 字节 |

密钥只从进程环境读取，仓库里没有任何密钥或连接串默认值。

## 6. 运行与测试

依赖：Python 3.11+、PostgreSQL 16。安装依赖：

```
python -m pip install -r requirements.txt
```

生成一把本地调试用的 Fernet 密钥（输出只留在当前终端）：

```
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

设置环境变量（PowerShell 示例，值按实际替换）：

```
$env:DATABASE_URL = "postgresql+psycopg://<user>:<password>@<host>:<port>/<database>"
$env:IAM_MOBILE_KEY = "<生成的密钥>"
$env:IAM_MOBILE_KEY_VERSION = "1"
$env:IAM_MOBILE_HASH_KEY = "<长度足够的随机串>"
```

建表与回滚：

```
python -m alembic upgrade head
python -m alembic check
python -m alembic downgrade base
```

跑测试（`db` 组需要上面的 DATABASE_URL；会话级 fixture 会先 downgrade base 再
upgrade head，确保用例跑在迁移出来的结构上）：

```
python -m pytest -q
python -m pytest -q -m "not db"
```

启动接口：

```
python -m uvicorn app.main:app --host <bind-address> --port 8000
```

接口：

- `GET /healthz`
- `POST /v1/users/{user_id}/transitions`，请求体 `{"target": "...", "reason": "..."}`，
  头 `X-Actor-Role`（self / org_admin / system_admin）
- `GET /v1/users/{user_id}/sites`

## 7. 取证日志

`docs/checks/` 下的日志全部由下面这条命令在真实数据库上生成（脚本自己逐个执行命令、
捕获输出并脱敏路径与连接串，任何一条非 0 退出都会让脚本失败）：

```
python scripts/collect_evidence.py
```

| 文件 | 内容 |
| --- | --- |
| alembic-upgrade.log | upgrade head 的完整输出与退出码 |
| alembic-check.log | alembic check 无漂移的输出 |
| alembic-downgrade.log | downgrade base 的完整输出 |
| alembic-upgrade-again.log | 回滚后再次 upgrade head |
| pytest-full.log | 全量用例（含数据库组）的汇总行 |
| pytest-offline.log | 纯函数子集（不依赖数据库） |
| ac4-probe.log | 写入后按列、按行 JSON、全表扫描找明文手机的结论 |
| transition-matrix.log | 16 个状态组合与两处守卫的逐条结果 |
| schema-report.log | 数据库自报的索引与约束定义 |

## 8. 测试覆盖

| 文件 | 组 | 覆盖点 |
| --- | --- | --- |
| test_login_name_format.py | pure | 登录名正则的边界与非法字符 |
| test_state_machine.py | pure | 合法流转、非法流转、管理员与原因守卫、动作与版本号 |
| test_crypto.py | pure | 加密往返、密钥版本、HMAC 一致性、号码规范化 |
| test_config.py | pure | 缺密钥即失败、版本号校验 |
| test_models_db.py | db | 列默认值、CHECK 约束、登录名集团级唯一、手机号租户内唯一、updated_at 触发器 |
| test_user_sites_db.py | db | 第二个主会所被服务层与数据库双双拒绝、退出后可替换、site_id 锚点同步 |
| test_user_identities_db.py | db | 三元组唯一、跨 provider 允许、provider 取值 |
| test_mobile_storage_db.py | db | 明文不出现在行内、行 JSON 与全表扫描 |
| test_api_db.py | db | 健康检查、流转成功与三类错误映射、会所列表 |

## 9. 与其他工单的对接点（本单用桩）

- 组织与会所主数据不在本单范围：`org_id` / `site_id` 由上游组织服务与会所服务提供，
  本单只落外键值，不做跨表约束。
- 登录与扫码在网关完成：本单只维护 `password_hash`、`token_version` 与
  `user_identities`；网关在每次请求校验 token 里的版本号与库中一致。
- 审计消费方按 `audit_action` 常量（user.activate / user.lock / user.unlock /
  user.disable / user.reactivate）落审计流水。
- 员工邀请、组织管理员审批属于后续工单，本单提供状态机与服务函数作为其底座。

## 10. 数据与保密

所有示例与测试数据均为虚构；仓库中不含任何真实个人信息、企业名称或生产凭据。
实现未引入任何向境外发送数据的第三方 SDK；加密只使用本地密码学库。
