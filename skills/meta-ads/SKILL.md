# Meta Ads Skill

Meta Marketing API 封装与 AI 广告投放策略管理。

## 功能特性

- **账户快照 (Snapshot)**: 完整获取账户、Campaign、AdSet、Ad 结构及其状态。
- **数据洞察 (Insights)**: 多层级 (Account, Campaign, AdSet, Ad) 指标查询。
- **变更计划 (Change Plan)**: 所有写操作前必须生成变更计划，包含详细的预算影响量化和风险评估。
- **审批机制**: 涉及花费增加的变更必须经过审批。
- **幂等执行**: 使用 `idempotency_key` 确保重复操作不会导致重复创建。
- **Dry Run**: 全面支持预览模式，验证逻辑而不产生真实调用。
- **自进化策略**: 集成 YAML 策略库，支持置信度管理和每日复盘进化。

## 核心 API

### `meta_ads_ops.py`

#### 读操作
- `get_account_snapshot(account_id)`: 获取账户完整结构。
- `get_insights(account_id, level, since, until, fields)`: 获取性能数据。

#### 写操作
- `create_campaign(...)`: 创建广告系列。
- `create_adset(...)`: 创建广告组。
- `create_ad(...)`: 创建广告。
- `create_creative(...)`: 创建广告创意。
- `update_entity(...)`: 更新实体参数。
- `pause_entity(...)`: 暂停实体。
- `approve_and_execute(change_plan, approver)`: 审批并执行变更计划。

## 使用示例 (CLI)

### 获取账户快照
```bash
python meta_ads_ops.py --access-token YOUR_TOKEN --account-id YOUR_ACCOUNT_ID snapshot
```

### 预览创建 Campaign
```bash
python meta_ads_ops.py --access-token YOUR_TOKEN create campaign --payload campaign.json --dry-run
```

### 审批并执行变更计划
```bash
python meta_ads_ops.py --access-token YOUR_TOKEN approve --plan-file plan_12345.json --approver "Leo" --reason "Approved for testing"
```

## 数据结构

### Change Plan (变更计划)
在执行任何可能影响预算或投放状态的操作前生成。包含 `plan_hash` 确保不可篡改。

### Receipt (执行回执)
执行完成后的完整回执，包含 Meta API 的 Request ID 和创建的实体 ID，用于审计。

## 策略库

策略定义在 `strategies/meta_ads_strategy.yaml` 中，包含：
- **CORE**: 稳定运行的策略。
- **EXPERIMENTAL**: 实验中的策略，默认小流量测试。
- **DEPRECATED**: 已失效待清理的策略。

每日复盘系统会根据实际表现自动更新策略的 `confidence` (置信度)。
