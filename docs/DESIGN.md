# AI Ads Agent - Design Document (Complete)

> **Version**: 0.2.0  
> **Last Updated**: 2026-02-18  
> **Status**: Draft

---

## 1. 产品概述

### 1.1 一句话
一个基于 OpenClaw 的 Meta 电商投放 Agent：**自然语言交互**，自动完成调研→素材与结构生成→创建投放→监控诊断→提出变更→审批后执行→**每日策略复盘与进化**，形成闭环。

### 1.2 架构选型

```
用户（Telegram / CLI / Web）
        ↓ 自然语言
   OpenClaw Agent（reasoning + planning）
        ↓ 调用 skills
┌─────────────────────────────────────────────────────────────┐
│  meta_ads_ops    │ Meta Marketing API                       │
│  creative_gen    │ MiniMax 2.5 出图                         │
│  web_research    │ 内置 web_fetch                           │
│  strategy_engine │ YAML策略库 + 置信度系统 + 每日复盘        │
└─────────────────────────────────────────────────────────────┘
        ↓
   change_plan + approval gate（inline buttons）
        ↓
   执行 + receipt + postmortem + strategy_update
```

### 1.3 核心原则

| 原则 | 说明 |
|------|------|
| **闭环优先** | 必须能从 0 跑到 2 次执行（create + update/pause）|
| **审批优先** | 所有可能花钱/扩大花费的动作默认 require approve |
| **可审计** | 每次写操作必须产出 `change plan` + `approval record` + `receipt` |
| **幂等与可恢复** | 重试不重复创建，失败可定位、可回滚 |
| **自进化** | 策略每日复盘，根据效果自动更新置信度，失效策略自动降级 |

---

## 2. 目标与非目标

### 2.1 MVP 目标（必须）
- 从 Brief 到"首个可投放实验上线" **≤ 60-120 分钟**（首次可放宽）
- 每日自动生成：监控摘要、异常、诊断、可执行变更计划
- 实现最小闭环：**创建 → 监控 → 诊断 → 二次变更执行 → 策略复盘**

### 2.2 业务成功指标（KPI 口径）

| 指标 | 默认口径 | 说明 |
|------|----------|------|
| **目标 CPA** | 7 日归因窗口 | 单次 Purchase 成本上限（由 brief 输入）|
| **目标 ROAS** | 7 日归因窗口 | 最低可接受回报率（若适用）|
| **最小样本量** | 默认 ≥ 50 conversions / ad | 判定"有统计意义"的最小转化数 |
| **判定窗口** | 7 天（可配置 3/7/14）| 收集数据的最短观察期 |
| **置信度要求** | ≥ 80% | 宣布 winner/loser 的统计置信度 |
| **策略置信度** | 0-10 | 每日复盘更新，< 4 自动停用 |

**规则**：
- 未达最小样本量前，诊断结论必须标注 `confidence: low`
- postmortem 必须输出：目标 vs 实际、是否达标、置信度
- 策略置信度 < 4 时，必须停用并人工诊断

### 2.3 非目标（MVP不做）
- 视频生成与视频素材自动投放
- 复杂增量归因（MMM/Geo/holdout）自动化决策
- 多渠道投放（先只做 Meta）
- 强预算护栏（明确先不加；仅做"影响描述"与审批）

---

## 3. 用户与使用场景

### 3.1 用户角色

| 角色 | 职责 | 交互方式 |
|------|------|---------|
| **投放 Owner** | 审批花钱动作、看审计/复盘、策略进化确认 | Telegram / CLI |
| **优化师** | 发起任务、查看建议、提交审批请求 | Telegram / CLI |
| **AI Agent** | 7×24 监控、自动执行低风险操作、每日策略复盘 | 自动运行 |

### 3.2 典型场景

**S1 冷启动**：输入产品 brief → 生成首批素材与结构 → 创建投放  
**S2 日常巡检**：自动拉取 insights → 异常检测 → 诊断 → 出变更计划  
**S3 素材迭代**：根据表现生成下一批图+文案并替换/新增（仍需审批）  
**S4 策略复盘**：每日 8am 自动生成 retrospective → 更新策略置信度 → 提案新策略

---

## 4. 核心系统架构

### 4.1 系统分层

```
┌─────────────────────────────────────────────────────────────────┐
│                      CLIENT INTERFACE                           │
│              (Telegram / CLI / Web)                             │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                   OPENCLAW AGENT LAYER                          │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   Planner   │  │   Skills    │  │   Approval Queue        │  │
│  │             │  │   Router    │  │   (Human-in-the-loop)   │  │
│  │ - Intent    │  │             │  │                         │  │
│  │   parsing   │  │ - Strategy  │  │ - Inline buttons        │  │
│  │ - Task      │  │   Engine    │  │ - CLI confirm           │  │
│  │   dispatch  │  │ - Creative  │  │ - Budget impact         │  │
│  │             │  │   Gen       │  │   review                │  │
│  └─────────────┘  │ - Meta Ops  │  └─────────────────────────┘  │
│                   └─────────────┘                               │
└─────────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
┌───────────────┐    ┌───────────────┐    ┌───────────────────┐
│   STRATEGY    │    │   EXECUTION   │    │   RETROSPECTIVE   │
│    SYSTEM     │    │    ENGINE     │    │     ENGINE        │
│               │    │               │    │                   │
│ ┌───────────┐ │    │ ┌───────────┐ │    │ ┌───────────────┐ │
│ │YAML Rules │ │    │ │Meta API   │ │    │ │Daily Analysis │ │
│ │Tier System│ │    │ │Calls      │ │    │ │Confidence     │ │
│ │Confidence │ │    │ │Idempotency│ │    │ │  Update       │ │
│ └───────────┘ │    │ └───────────┘ │    │ │Strategy       │ │
│               │    │               │    │ │  Evolution    │ │
│ ┌───────────┐ │    │ ┌───────────┐ │    │ └───────────────┘ │
│ │Version    │ │    │ │Dry Run    │ │    │                   │
│ │Control    │ │    │ │Rollback   │ │    │ ┌───────────────┐ │
│ └───────────┘ │    │ └───────────┘ │    │ │New Strategy   │ │
└───────────────┘    └───────────────┘    │ │  Proposal     │ │
                                          │ └───────────────┘ │
                                          └───────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    TENANT MEMORY STORE                          │
│  /tenants/{tenant_id}/                                          │
│    ├── memory/strategy_performance.jsonl  (策略效果记录)         │
│    ├── memory/daily/                      (每日复盘日志)         │
│    ├── memory/retrospective/              (复盘提案)             │
│    ├── campaigns/                         (广告配置)             │
│    └── artifacts/                         (所有产出物)           │
└─────────────────────────────────────────────────────────────────┘
```

### 4.2 组件职责

| 组件 | 职责 | 关键文件 |
|------|------|---------|
| **Strategy Engine** | 加载 YAML 策略、计算推荐、置信度管理 | `strategy_engine.py` |
| **Execution Engine** | 调用 Meta API、执行审批后的动作 | `meta_ads_ops.py` |
| **Retrospective Engine** | 每日分析、置信度更新、策略进化 | `retrospective.py` |
| **Creative Engine** | MiniMax 出图、文案生成 | `creative_gen.py` |
| **Memory Store** | 租户隔离数据、性能历史、版本控制 | File-based (NFS/EFS) |
| **Approval Queue** | 人机协作审批闸门 | Telegram/CLI |

---

## 5. 策略系统（Strategy System）

### 5.1 设计哲学

传统 rule-based 自动化失败原因：
- 平台算法变化（CAPI、iOS 14.5、Advantage+）
- 创意疲劳模式随行业/季节变化
- "最佳实践" 3-6 个月就过时

**解决方案**：自进化策略系统
- 策略编码为结构化 YAML
- 每条策略带置信度分数（0-10）
- 每日复盘自动更新置信度
- 失效策略自动降级，新策略可实验验证

### 5.2 YAML Schema

```yaml
# strategies/meta_ads_strategy.yaml
skill_id: meta_ads_strategy
version: 2.3.1
last_updated: 2026-02-18T08:00:00Z
confidence: 7.2  # 0-10, 每日复盘自动更新

strategies:
  - id: account_structure_v1
    name: "Algorithm-friendly account structure"
    tier: CORE  # CORE | EXPERIMENTAL | DEPRECATED
    trigger: "new_account OR account_reset"
    
    config:
      campaign_objective: PURCHASE
      initial_bidding: LOWEST_COST
      adsets_per_campaign: 4
      ads_per_adset: 4
      
    audience_split:
      lookalike_1: 0.40
      interest_stacking: 0.35
      broad_no_targeting: 0.25
    
    guardrails:
      - "learning_period_conversions: 50"
      - "max_daily_adjustments: 2"
      - "min_impressions_3d: 1000"
    
    validation:
      expected_outcomes:
        - metric: roas
          threshold: "> 1.0"
          window_days: 7
      failure_action: ESCALATE_TO_HUMAN

  - id: emergency_stop_v1
    name: "Hard stop loss"
    tier: CORE
    priority: 999  # 越高越优先执行
    
    rules:
      - condition: "roas < 0.5 AND spend > $100"
        action: PAUSE_CAMPAIGN
        cooldown_hours: 24
        
      - condition: "frequency > 3.0 AND ctr_change_7d < -0.30"
        action: PAUSE_AD
        reason: "creative_fatigue"

  - id: cbo_rebalance_v1
    name: "CBO budget rebalancing"
    tier: CORE
    trigger: "daily_00:00_utc"
    
    logic:
      scoring_weights:
        roas_7d: 0.6
        cpp_7d: 0.4
      
      thresholds:
        top_performer: { increase_budget: 0.15 }
        mid_performer: { maintain: true }
        low_performer: 
          decrease_budget: 0.30
          pause_if_roas_below: 1.0
      
      max_single_adjustment: 0.30

  - id: creative_rotation_v1
    name: "Creative fatigue detection & rotation"
    tier: CORE
    monitor_interval: 3600  # hourly
    
    fatigue_detection:
      - metric: frequency
        threshold: 2.5
      - metric: ctr_7d
        drop_threshold: -0.20
      - metric: spend_since_launch
        min: 200
    
    rotation_logic:
      when_fatigue_detected:
        action: "reduce_budget_50_percent"
        launch_new_creative: true
        
      winner_selection:
        criteria: "roas > 1.5 AND spend > $100"
        action: "promote_to_primary"
        create_variants: 2

  - id: weekend_boost_v0
    name: "Weekend budget boost"
    tier: EXPERIMENTAL  # 实验期策略
    trigger: "friday_00:00_utc"
    
    config:
      budget_increase: 0.20
      days_active: [friday, saturday, sunday]
    
    test_budget_percent: 10  # 仅 10% 预算测试
    auto_promote_threshold: 
      confidence: 6
      successful_weeks: 3

retrospective_config:
  schedule: "0 8 * * *"  # daily 8am UTC
  lookback_days: 7
  min_samples: 30
  
  evaluation_criteria:
    - metric: roas_prediction_error
      threshold: 0.15  # 15% 误差可接受
    - metric: strategy_adherence
      threshold: 0.80  # 80% 遵从率
```

### 5.3 Tier System

| Tier | Confidence | Auto-Execute | Human Review | 说明 |
|------|-----------|--------------|--------------|------|
| **CORE** | ≥ 7 | 是（参数微调）| 重大变更 | 已验证的稳定策略 |
| **EXPERIMENTAL** | 4-6 | 否（仅测试预算）| 所有变更 | 新策略实验期 |
| **DEPRECATED** | < 4 | 否 | 移除决策 | 失效待清理 |

---

## 6. 每日复盘系统（Daily Retrospective）

### 6.1 目的

自动评估策略有效性并推动进化：
- 昨日策略执行效果如何？
- 置信度分数是否需要调整？
- 是否有新策略模式值得实验？

### 6.2 工作流程

```python
async def daily_retrospective(tenant_id: str):
    # 1. 加载数据
    yesterday = await load_metrics(tenant_id, date="yesterday")
    actions = await load_action_log(tenant_id, date="yesterday")
    history = await load_strategy_performance(tenant_id, days=30)
    
    # 2. 评估每条策略
    for strategy in active_strategies:
        outcomes = history.filter(strategy_id=strategy.id)
        
        # 计算预测准确率
        prediction_error = calculate_mape(
            predicted=outcomes.map(lambda o: o.predicted_roas),
            actual=outcomes.map(lambda o: o.actual_roas)
        )
        
        # 更新置信度
        if prediction_error < 0.10:
            strategy.confidence = min(strategy.confidence + 0.5, 10)
        elif prediction_error < 0.25:
            pass  # 无变化
        else:
            strategy.confidence = max(strategy.confidence - 1.0, 0)
        
        # 生成更新建议
        recommendations = generate_recommendations(strategy, prediction_error)
    
    # 3. 检测新涌现模式
    pattern = detect_emergent_patterns(history)
    if pattern.confidence > 0.7:
        recommendations.append({
            "action": "PROPOSE_NEW_STRATEGY",
            "pattern": pattern.description,
            "suggested_yaml": generate_strategy_yaml(pattern)
        })
    
    # 4. 输出 DecisionPacket
    return DecisionPacket(
        type="STRATEGY_UPDATE",
        changes=recommendations,
        requires_approval=any(
            r.action in ["DEPRECATE", "PROMOTE_TO_CORE"] 
            for r in recommendations
        )
    )
```

### 6.3 更新分类

| 更新类型 | 示例 | 审批要求 |
|---------|------|---------|
| **参数微调** | budget_increase: 0.25 → 0.20 | 自动（confidence > 7）|
| **置信度更新** | 7.2 → 7.5 | 自动 |
| **Tier 晋升** | EXPERIMENTAL → CORE | 人工 |
| **Tier 降级** | CORE → EXPERIMENTAL | 人工 |
| **新策略提案** | 添加 "holiday_boost" | 人工 |
| **策略移除** | 删除失效规则 | 人工 |

### 6.4 Retrospective Prompt

```markdown
## Role: Meta Ads Strategy Analyst

## Yesterday's Data
```json
{{yesterday_metrics}}
```

## Actions Taken
```json
{{actions_taken}}
```

## Historical Performance (30 days)
```json
{{strategy_performance}}
```

## Task

1. **因果分析**: 哪些动作导致了昨日结果？
2. **策略验证**: 策略是否按预期工作？
3. **置信度更新**: 哪些策略分数应该调整？
4. **新模式检测**: 是否有未编码的新模式？

## Output Format

```json
{
  "retrospective_summary": "昨日 ROAS 下降主要因为...",
  "strategy_updates": [
    {
      "strategy_id": "cbo_rebalance_v1",
      "action": "MODIFY",
      "change": "Reduce budget increase from 25% to 15%",
      "reason": "High prediction error (28%) over 7 days",
      "new_confidence": 6.5
    }
  ],
  "proposed_strategies": [
    {
      "name": "holiday_boost",
      "pattern": "Black Friday week shows 40% higher CVR",
      "suggested_yaml": "..."
    }
  ],
  "requires_human_review": true
}
```
```

### 6.5 复盘触发方式

| 方式 | 频率 | 触发条件 |
|------|------|---------|
| **定时** | 每日 8am UTC | cron schedule |
| **事件触发** | 异常时 | 单日 ROAS < 0.5 |
| **手动** | 按需 | `/retrospective` 命令 |

---

## 7. 功能需求（FRD）

### FR1: Brief Intake（结构化任务输入）

**输入**：商品/类目、核心卖点、价格/客单价、国家地区、目标、品牌调性、禁投词  
**输出**：`brief_spec.json`（统一结构化 spec）  
**要求**：字段完整率 ≥ 95%，可保存复用

### FR2: Internet Data Collection（市场与创意调研）

**能力**：根据类目/关键词抓取公开网页  
**输出**：
- `research_report.json`（竞品卖点、话术结构、创意参考、合规风险）
- `messaging_angles.json`（可直接用于素材生成）

### FR3: Creative Generation（文案 + 出图）

**模型**：MiniMax 2.5  
**输出标准**：≥ 2 个 angle，每个 angle 2 张图 + 每图 2 套文案  
**输出文件**：
- `creative_pack/copy.json`
- `creative_pack/images/`
- `creative_pack/creative_manifest.json`

### FR4: Campaign Structure & Experiment Plan

MVP 默认策略：**传统结构（1 Campaign / 1 Adset / 2 Ads）**  
原因：更可控、便于变量对照、API 操作清晰  
输出：`experiment_plan.json`

### FR5: Change Plan（执行前计划，必须）

任何写操作前必须生成变更计划，必含字段：
- `summary`: 要做什么
- `why`: 依据
- `risk`: 风险与回滚
- `budget_impact`: **预算影响量化（结构化，必填）**
- `diff`: 创建/修改哪些对象
- `approval_required=true`
- `idempotency_key`: 本次执行唯一键

**Budget Impact 模板**：
```json
{
  "estimated_spend_range": {
    "min_daily_usd": 50,
    "max_daily_usd": 200,
    "duration_days": 7
  },
  "total_exposure_usd": [350, 1400],
  "affected_entities": {
    "campaigns": 1,
    "adsets": 2,
    "ads": 4
  },
  "worst_case": "若全部素材表现差，7 天最大亏损 $1400",
  "rollback_cost": "暂停后剩余预算可回收，无额外费用"
}
```

#### 防篡改机制
- `change_plan.json` 生成后立即计算 `plan_hash`（SHA-256）
- Approval / execute 必须校验 hash 一致
- 不一致则拒绝执行，返回 `E_PLAN_TAMPERED`

### FR6: Approval（CLI 审批闸门）

**形式**：CLI 命令或交互式确认
- `approve <plan_id>` / `reject <plan_id> [reason]`

**必须审批的动作**：
- create campaign/adset/ad
- raise budget / create new budget
- widen targeting / placements
- enable automation rules
- enable any "spend increasing" change

**输出**：`approval_record.json`（含审批人、时间、plan_id、plan_hash、结果）

### FR7: Meta Ads Ops 执行

**能力**：读（账户结构、insights）、写（创建/更新/暂停/启用）  
**要求**：
- 支持 `dry_run=true`
- 幂等：同 `idempotency_key` 重放不重复创建
- 失败重试：指数退避

**幂等键生成**：
```
SHA-256(workspace_id + entity_type + normalized_payload_hash + date_window)
```

**输出**：`receipt.json`（含 request_ids、created_ids、diff_applied、idempotency_hit）

### FR8: Monitoring & Anomaly Detection

**频率**：按小时或按天  
**异常规则（MVP Top 6）**：
1. Spend 上升但 Purchase=0
2. CTR 相比前一窗口下降超过阈值
3. CPM 异常飙升
4. Frequency 过高且 CTR 下滑（疲劳）
5. 广告被拒/受限（policy issue）
6. 学习期状态异常

#### 数据新鲜度
| 数据源 | 典型延迟 | 容忍窗口 | 处理策略 |
|--------|----------|----------|----------|
| Meta Insights (hourly) | 1-4 小时 | 4 小时 | 超时标注 `data_stale: true` |
| Meta Insights (daily) | 24-48 小时 | 48 小时 | 使用 T-2 数据做趋势判断 |

#### Alert 处理链路
```
[Alert 生成] → [路由] → [通知] → [Ack] → [处理] → [关闭/升级]
```

**分级**：
- P0（policy ban）→ 立即通知 Owner
- P1（花钱异常）→ 通知 Operator
- P2（效果下滑）→ 汇总到日报

### FR9: Diagnose & Recommend

基于监控报告输出：
- 根因假设 Top N
- 建议动作库（素材替换/暂停/结构调整等）
- 必须生成新的 change plan（需审批）才能执行

**输出**：`diagnosis.json`、`next_change_plan.json`

### FR10: Postmortem（复盘）

每日/每轮实验输出：
- 做了什么（按 receipts）
- 结果如何（指标变化 + 置信度）
- 学到什么（哪类 angle/图风格更好）
- 下一轮计划（实验矩阵更新）
- **策略效果回顾**（哪些策略置信度变化）

**输出**：`postmortem.md/json`

---

## 8. OpenClaw Skills

### 8.1 技能目录结构

```
skills/
└── meta-ads/
    ├── SKILL.md                    # 技能说明
    ├── strategy_engine.py          # 策略系统核心
    ├── retrospective.py            # 每日复盘
    ├── meta_ads_ops.py             # Meta API 封装
    ├── creative_gen.py             # MiniMax 出图/文案
    ├── web_research.py             # 调研模块
    ├── schemas/
    │   ├── brief_spec.json
    │   ├── change_plan.json
    │   ├── strategy.yaml
    │   └── receipt.json
    ├── strategies/                 # YAML 策略库
    │   ├── meta_ads_strategy.yaml
    │   └── versions/
    ├── config.example.json
    └── requirements.txt
```

### 8.2 `meta_ads_ops` CLI

```bash
# 读操作
meta-ads snapshot --account <id>
meta-ads insights --level ad --since 7d --fields spend,cpm,ctr,purchases

# 写操作（默认 dry_run）
meta-ads create campaign --payload campaign.json --dry-run
meta-ads update <entity_type> <id> --patch patch.json --dry-run
meta-ads pause <entity_type> <id> --reason "CTR below threshold"

# 真正执行（需 --execute flag）
meta-ads create campaign --payload campaign.json --execute --idempotency-key <key>
```

### 8.3 `strategy_engine` CLI

```bash
# 加载策略并生成推荐
strategy-engine recommend --tenant <id> --metrics today.json

# 手动触发复盘
strategy-engine retrospective --tenant <id> --days 7

# 查看策略状态
strategy-engine status --tenant <id>

# 更新策略（需审批后执行）
strategy-engine update --tenant <id> --patch strategy_patch.json

# 回滚策略版本
strategy-engine rollback --tenant <id> --to v2.0.0
```

---

## 9. 交互设计

### 9.1 自然语言示例

**冷启动场景**：
```
用户: 帮我投一个新品，客单价 $49，目标美国，预算 $100/天
Agent: 收到。我来帮你：
       1. 先做个竞品调研
       2. 生成 2 个 angle 的素材
       3. 出一个投放方案给你审批
       开始吗？[开始] [先看看 brief]
```

**日常监控场景**：
```
用户: 看看这周广告效果怎么样
Agent: [拉取 insights] 这周数据：
       - 总花费 $523
       - 3 个 Purchase，CPA $174
       - CTR 1.2%（低于基准 1.5%）
       建议暂停 ad_001（CTR 0.3%），要我出个方案吗？
```

**策略复盘场景**：
```
用户: 看看昨天的策略复盘
Agent: 昨日复盘完成：
       - cbo_rebalance_v1: 置信度 7.2 → 6.5（预测误差 18%）
       - 建议调整：预算增幅从 15% 降到 10%
       - 检测到新模式：周末 CVR 比工作日高 35%
       是否批准这些调整？[批准] [查看详情] [拒绝]
```

### 9.2 快捷命令

- `/approve <plan_id>` - 快速批准
- `/reject <plan_id>` - 快速拒绝
- `/status` - 账户概览
- `/alerts` - 未处理告警
- `/strategies` - 查看策略状态
- `/retrospective` - 手动触发复盘

---

## 10. 数据与日志

### 10.1 审计要求

所有 run 产出目录结构（按时间/uuid）：
```
runs/{run_id}/
├── brief_spec.json
├── research_report.json
├── creative_manifest.json + images/
├── experiment_plan.json
├── change_plan.json (+ plan_hash)
├── approval_record.json
├── receipt.json
├── monitor_report.json
├── alerts.json
├── diagnosis.json
├── postmortem.md
└── strategy/
    ├── strategy_state_before.json
    ├── retrospective_proposal.json
    ├── strategy_state_after.json
    └── CHANGELOG.md
```

**强制**：任何写操作必须能从 artifacts 还原出"为什么改、改了什么、怎么改的、结果如何、策略如何进化"。

### 10.2 租户隔离

```
/tenants/{tenant_id}/
├── memory/
│   ├── strategy_performance.jsonl   # 策略执行历史
│   ├── daily/                        # 每日日志
│   └── retrospective/                # 复盘记录
├── campaigns/                        # 广告配置
├── strategies/
│   ├── current.yaml                  # 当前策略（symlink）
│   └── versions/                     # 历史版本
└── artifacts/                        # 所有 run 产出
```

---

## 11. 版本控制与回滚

### 11.1 策略版本管理

```
skills/meta-ads/strategies/
├── meta_ads_strategy.yaml         # symlink to current
└── versions/
    ├── v1.0.0_2026-01-01.yaml    # initial
    ├── v1.1.0_2026-01-15.yaml    # added weekend_boost
    ├── v2.0.0_2026-02-01.yaml    # major structure change
    └── v2.3.1_2026-02-18.yaml    # current
```

### 11.2 回滚命令

```bash
# 回滚到指定版本
strategy-engine rollback --tenant tenant-001 --to v2.0.0

# 回滚到上一版本
strategy-engine rollback --tenant tenant-001 --previous

# 查看版本历史
strategy-engine history --tenant tenant-001
```

### 11.3 CHANGELOG 格式

```markdown
# Changelog

## [2.3.1] - 2026-02-18
### Changed
- cbo_rebalance_v1: budget increase 25% → 15% (high error rate)
- Confidence: 7.2 → 6.5

### Added
- creative_rotation_v1: fatigue detection at frequency 2.5

### Promoted
- weekend_boost_v0: EXPERIMENTAL → CORE (confidence 6.1 after 3 weeks)
```

---

## 12. 部署架构

### 12.1 GKE + Filestore

详见：`/deployment/gke/openclaw-gateway-k8s.yaml`

核心配置：
- **Filestore NFS**：共享 `/projects/ad-agent/tenants/`
- **Session Affinity**：WebSocket sticky sessions
- **Per-tenant isolation**：独立目录 + SQLite

### 12.2 Filestore 创建

```bash
gcloud filestore instances create ad-agent-tenants \
  --zone=us-central1-a \
  --tier=standard \
  --file-share=name="tenants",capacity=100GB \
  --network=name="default"
```

---

## 13. 商业模式

### 13.1 服务定价

| 套餐 | 月费 | 包含内容 |
|------|------|---------|
| **Starter** | $500 | 策略监控 + 每周报告 |
| **Growth** | $1,200 | 全托管执行 + 每日优化 + 策略复盘 |
| **Scale** | $2,500 | 定制策略 + 7×24 监控 + 专属支持 |

### 13.2 成本结构（Growth 套餐）

| 成本项 | 金额 | 说明 |
|--------|------|------|
| 收入 | $1,200 | /客户/月 |
| 模型成本 | ~$35 | GPT-4/Claude 分层调用 |
| 基础设施 | ~$50 | GKE + Filestore 分摊 |
| **毛利润** | **~$1,115** | **毛利率 93%** |

### 13.3 扩展性

- **2 人团队 + AI**：可服务 10-20 个客户
- **月收入目标**：$12K-24K
- **关键优势**：策略自进化，服务边际成本递减

---

## 14. 安全与风控

### 14.1 Token 安全
- 环境变量或 Secret Manager 存储
- 最小权限原则

### 14.2 默认防护
- 默认 dry_run 可用
- 审批闸门不可绕过
- 速率限制、重试、幂等

### 14.3 Guardrail 阈值

| 指标 | Warning | Critical | 动作 |
|--------|---------|----------|------|
| ROAS | < 1.0 | < 0.5 | 暂停 |
| CPA | > 2x target | > 3x target | 告警/暂停 |
| Frequency | > 2.5 | > 4.0 | 换创意 |
| Daily Spend | > 150% budget | > 200% budget | 告警/暂停 |

---

## 15. 验收标准

### 15.1 必过用例

**用例 1：首次上线闭环（Create）**
1. 输入 brief → 生成 brief_spec
2. 完成调研（含 sources）
3. 生成 creative pack（≥ 2 angles, ≥ 4 图）
4. 生成 experiment_plan
5. 生成 change_plan（approval_required=true）
6. CLI approve
7. 执行创建（create campaign/adset/ad）
8. 生成 receipt（含 Meta request id）

**用例 2：监控与诊断（Monitor + Diagnose）**
1. 拉取 insights
2. 触发至少 2 条异常规则
3. 输出 diagnosis（含"数据不足"合规说明）

**用例 3：二次变更闭环（Update/Pause）**
1. 基于 diagnosis 生成 next_change_plan
2. CLI approve
3. 执行 update 或 pause
4. 输出 receipt

**用例 4：策略复盘（Retrospective）**
1. 运行 3 天积累数据
2. 触发 daily retrospective
3. 更新策略置信度
4. 生成 strategy_update_proposal
5. 人工 review 后应用

### 15.2 量化门槛

- 审计覆盖率：所有写操作均有 `plan + approval + receipt`：**100%**
- 策略复盘：每日自动运行，置信度更新准确：**100%**
- 幂等性：同 `idempotency_key` 重放不重复创建：抽测 **≥ 3 次通过**
- 闭环完成：至少 **2 次写入执行**（create + update/pause）
- 预算影响量化：所有 change_plan 必须含完整 `budget_impact`：**100%**

---

## 16. 里程碑（8 周计划）

### Week 1-2：MVP Core
| Day | 交付物 |
|-----|--------|
| 1-2 | `meta_ads_ops` skill (read): snapshot, insights |
| 3-4 | `meta_ads_ops` skill (write): create/pause + dry_run |
| 5 | 审批流程：change_plan → inline buttons → execute |
| 6-7 | 串联：brief → 调研 → 方案 → 审批 → 执行 |

### Week 3-4：Creative + Monitoring
| Day | 交付物 |
|-----|--------|
| 1-2 | `creative_gen` skill (MiniMax) |
| 3-4 | 监控 + 异常检测（6 条规则）|
| 5-7 | 诊断 → 二次变更 → postmortem |

### Week 5-6：Strategy System
| Day | 交付物 |
|-----|--------|
| 1-3 | `strategy_engine` + YAML 策略库 |
| 4-5 | `retrospective` 引擎 + 置信度系统 |
| 6-7 | 版本控制 + 回滚功能 |

### Week 7-8：Multi-Tenant + Production
| Day | 交付物 |
|-----|--------|
| 1-3 | Per-tenant 隔离 + Filestore |
| 4-5 | GKE 部署 + 监控 |
| 6-7 | 文档 + 验收测试 |

---

## 17. 开放问题

1. **Ground truth attribution**：如何将 ROAS 变化归因到具体策略动作？
2. **Cross-tenant learning**：能否从 tenant A 学习改进 tenant B 的策略（不泄露数据）？
3. **Alert fatigue**：如何避免过多人工 review 请求？
4. **Model cost optimization**：复杂诊断是否应使用 cheaper model？

---

_Last updated: 2026-02-18 by 小森_
