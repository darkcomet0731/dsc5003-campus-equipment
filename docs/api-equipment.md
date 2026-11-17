# 设备接口 v1.0

基础地址示例：`http://127.0.0.1:8000`。可交互文档 `/docs`；完整机器可读合同见本目录 openapi.json。

除了 `/health` 与登录，以下查询也需要 JWT。请求头为 `Authorization: Bearer <access_token>`。编号使用 JSON 整数，时间返回带时区的 ISO 8601。

## 1. 路径、权限和响应

| Method and path | Access | Success response |
|---|---|---|
| GET /equipment-types | Student or administrator | 200 - Paginated equipment types |
| GET /units | Student or administrator | 200 - Paginated equipment units |
| GET /units/{id} | Student or administrator | 200 - Unit details |
| POST /admin/equipment-types | Administrator | 201 - Created type |
| PATCH /admin/equipment-types/{id} | Administrator | 200 - Updated type |
| POST /admin/units | Administrator | 201 - Created unit |
| PATCH /admin/units/{id} | Administrator | 200 - Updated or retired unit |
| POST /admin/units/{id}/maintenance | Administrator | 201 - New maintenance record |
| POST /admin/maintenance/{id}/close | Administrator | 200 - Closed maintenance record |

## 2. 列表参数与返回字段

`GET /equipment-types`：可选 category_id、page（默认 1）、page_size（默认 20，最大 100）。

`GET /units`：可选 type_id、location、status、start_at、end_at、page、page_size。location 为忽略大小写的字面包含匹配；`%`、`_` 不作为调用方通配符。status 为 ACTIVE / MAINTENANCE / RETIRED。

start_at/end_at 必须成对、带时区且 start_at < end_at。带时间参数时只返回 ACTIVE 且区间无 RESERVED/BORROWED 重叠的实物。过去时段可查询；新建预约的“不能在过去”检查由 B 的创建接口执行。

列表统一为：

```json
{"items": [], "total": 0, "page": 1, "page_size": 20}
```

类型对象字段：type_id、category_id、category_name、name、model、description。

实物对象字段：unit_id、type_id、type_name、model、category_id、category_name、asset_code、location、status、has_unreturned_loan。has_unreturned_loan 表示当前有未归还借用；未来时段仍可显示可约，但领取限制由 B 再检查。

## 3. 写入请求示例

下面编号仅举例，应取类型列表或新增响应中的实际编号。

新增类型：

```json
{"category_id":1,"name":"教学相机","model":"CLASS-CAM","description":"课程演示设备"}
```

类型 PATCH 支持 category_id、name、model、description；description 可用 null 清空，其余字段不能为 null，空请求被拒绝。

新增实物：

```json
{"type_id":1,"asset_code":"CLASS-CAM-010","location":"A101","status":"ACTIVE"}
```

实物 PATCH 支持 type_id、asset_code、location；停用使用 `{"status":"RETIRED"}`。不能通过 PATCH 设置 ACTIVE 或 MAINTENANCE。

开始维护请求：

```json
{"reason":"镜头检查"}
```

维护响应字段：maintenance_id、unit_id、operator_id、started_at、ended_at、reason。开始时 ended_at 为 null。结束接口没有请求体，返回同一条记录且 ended_at 有值。

所有写入都拒绝额外字段，例如伪造 operator_id 会得到 422。办理人由登录身份决定。

## 4. 错误合同

```json
{"code":"UNIT_HAS_ACTIVE_RESERVATION","message":"设备仍有尚未结束的预约，请先处理预约"}
```

| HTTP | Common code | Meaning |
|---|---|---|
| 401 | UNAUTHORIZED / INVALID_TOKEN / INVALID_CREDENTIALS | Missing login, invalid token or incorrect credentials |
| 403 | FORBIDDEN | Student attempted an administrator operation |
| 404 | UNIT_NOT_FOUND / TYPE_NOT_FOUND / CATEGORY_NOT_FOUND / MAINTENANCE_NOT_FOUND | Referenced resource does not exist |
| 409 | UNIQUE_CONFLICT | Duplicate asset code or another unique value |
| 409 | UNIT_HAS_ACTIVE_RESERVATION | An unexpired reservation blocks maintenance or retirement |
| 409 | UNIT_HAS_UNRETURNED_LOAN | An outstanding loan blocks maintenance or retirement |
| 409 | ALREADY_IN_MAINTENANCE / MAINTENANCE_ALREADY_CLOSED | Repeated maintenance operation |
| 409 | UNIT_IN_MAINTENANCE / UNIT_RETIRED | Current unit status does not allow this operation |
| 409 | STATE_INCONSISTENT / RETRY_REQUIRED | Inconsistent state or a retryable lock/transaction failure |
| 422 | VALIDATION_ERROR / INVALID_TIME_RANGE / DATA_CONSTRAINT | Invalid input, interval or integrity constraint |
| 503 | DATABASE_UNAVAILABLE | Database connection or execution is unavailable |
| 500 | INTERNAL_ERROR | Unexpected failure; the transaction is rolled back |

VALIDATION_ERROR 可额外返回 errors 列表，含 loc、message、type；不回传输入密码、token 或数据库原始错误。
