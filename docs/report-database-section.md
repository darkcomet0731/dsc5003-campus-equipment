# 数据库设计章节草稿：供合并到小组报告

本节是 A 的技术内容草稿，已与交付代码核对。合并时按小组报告的章节编号、最终图号和参考文献格式调整；姓名、专业和贡献按实际填写。

## 数据模型

系统以设备实物为预约对象，划分 users、categories、equipment_types、equipment_units、reservations、loans 和 maintenance_records 七个实体。设备类型描述型号；实物用唯一资产编号区分。预约记录计划时间，借还记录保存实际领取、归还及办理人，因此一笔预约最多对应一条实际借还记录。

类别到类型、类型到实物、用户到预约、实物到预约和维护历史均是一对多关系，父实体可以暂时没有子记录。每条预约必须有借用人和实物。loans 必须有所属预约和领取办理人，归还办理人在未归还时为空。概念 ER 与关系模式见 er-diagram.drawio 和 er-diagram.pdf，字段详情见 data-dictionary.md。

## 规范化与函数依赖

在当前业务假设下，主要函数依赖包括：type_id 决定类型名称、型号与分类；unit_id 决定所属类型、资产编号、地点与实物状态；reservation_id 决定借用人、实物、预约区间与预约状态。用户邮箱、分类名称和资产编号具有唯一约束，loans.reservation_id 同样唯一。

各字段保存单一值，当前候选键均为单字段。预约表不重复保存设备型号、类型名称或用户邮箱，借还表也不重复保存可由 reservation_id 找到的实物和用户。在 db-design.md 所列函数依赖假设下，设计以 3NF 为目标。

预约状态与实际借还记录之间存在业务语义关联。规范化分析不能替代这项跨表一致性设计，因此领取、归还时必须在同一事务中同步更新状态与记录。

## 完整性与事务

数据库通过主键、九个外键、四个显式唯一约束、NOT NULL 和 CHECK 保证引用有效、关键标识不重复，以及开始/结束、领取/归还的时间顺序。归还时间与归还办理人必须同时为空或同时有值。历史引用使用 RESTRICT 保留，不提供直接删除历史数据的设备接口。

预约重叠、同实物最多一笔未归还借用、权限和状态流转属于跨记录或业务规则。A/B 已约定采用 READ COMMITTED，在同一事务中先锁定 equipment_units 行，再另发查询重新读取状态和冲突。A 的维护开始/结束和停用已按此规则实现；B 的最终预约与借还业务仍需按约定接入。

SQLAlchemy 服务不自行 commit，而由请求层统一管理事务。错误导致回滚，提交阶段失败也在 HTTP 成功响应发出前处理。设备查询使用参数绑定，并共用左闭右开时间区间的重叠谓词。

## 查询与索引

系统提供设备筛选、时段可用性、用户预约借用历史等代表性查询。初始化基线保留七个主键索引与四个唯一约束索引。候选查询索引包括用户编号与预约时间、实物编号与有效预约时间、实物类型，以及未结束维护的实物编号。

本次补充了一组 10,000 笔预约、100 台实物的独立预验证。每种配置预热 5 次、正式执行 30 次，保存原始 CSV、六份 EXPLAIN (ANALYZE, BUFFERS) JSON 计划、SQL 参数、结果摘要及写入探测。索引前后查询结果摘要相同。

具体实测值和字段顺序分析见 index-precheck.md。预验证观察到可用性、个人历史查询使用候选索引；月度统计未使用这些索引，也未观察到改善。新增索引增加了空间占用和插入开销。上述结果是单机、单组合成数据的设计验证，最终保留项及小/中/大三档实验应与 D 联合确认后写入最终评估章节。

## 验证与当前边界

复核时在原生 PostgreSQL 18.6 上通过 62 项测试，包括数据库直接拒绝非法数据、全部管理员写入接口的学生权限拒绝、真实账号登录、时间边界、独立会话行锁等待、锁后重查、并发维护开始/结束以及异常回滚。另在空库初始化后用独立 Uvicorn 进程跑通真实 HTTP 维护流程。原始记录见 results/pytest-audit.xml 和 http-smoke.json。

B/C/D 的完整系统联调、D 的最终性能实验、最终报告合并与录屏不在本次独立验收完成范围内。贡献和 AI 辅助使用按实际及课程政策披露，不将本草稿视为已经提交的最终报告。

参考技术资料：[PostgreSQL 约束](https://www.postgresql.org/docs/current/ddl-constraints.html)、[行锁](https://www.postgresql.org/docs/current/explicit-locking.html)、[执行计划](https://www.postgresql.org/docs/current/using-explain.html)、[SQLAlchemy 会话](https://docs.sqlalchemy.org/en/21/orm/session_basics.html)、[FastAPI 依赖作用域](https://fastapi.tiangolo.com/advanced/advanced-dependencies/)。
