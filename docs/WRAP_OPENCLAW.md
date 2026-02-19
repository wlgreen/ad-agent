# Wrap OpenClaw - 架构集成指南

> **Version**: 1.0.0  
> **Purpose**: 如何将 Ad Agent 作为 Skill 集成到 OpenClaw 中

---

## 核心原则

**不要 Fork OpenClaw Core** —— 使用 Wrapper 模式，通过 OpenClaw 的 Skills 系统和 MCP (Model Context Protocol) 来扩展业务逻辑。

---

## 架构选择

### ❌ 错误方式：Fork OpenClaw

```
你修改了 OpenClaw 核心代码
        ↓
OpenClaw 发布新版本
        ↓
你的修改与新版本冲突
        ↓
痛苦的合并，可能破坏功能
```

### ✅ 正确方式：Wrapper Pattern

```
OpenClaw Core (不变)
        ↓
   Skills 系统
        ↓
  meta-ads skill  ← 你的业务逻辑
        ↓
   MCP Server  ← 外部工具调用
        ↓
Meta Marketing API
```

---

## 集成方式

### 方式一：作为 OpenClaw Skill (推荐)

将 `meta-ads` 目录复制到 OpenClaw 的 skills 目录：

```bash
# OpenClaw 通常安装在
cp -r /Users/leo/clawd/ad-agent/skills/meta-ads \
      /usr/local/lib/node_modules/openclaw/skills/

# 或者使用软链接
ln -s /Users/leo/clawd/ad-agent/skills/meta-ads \
      /usr/local/lib/node_modules/openclaw/skills/meta-ads
```

**Skill 结构要求：**

```
skills/meta-ads/
├── SKILL.md              # ← 必须：技能说明文档
├── meta_ads_ops.py       # ← CLI 入口
├── config.example.json   # ← 配置模板
└── ...
```

**SKILL.md 格式：**

```markdown
# Meta Ads Operations Skill

## Installation
pip install -r requirements.txt

## Configuration
Copy config.example.json to config.json

## Usage
### Read Operations
python meta_ads_ops.py snapshot

### Write Operations  
python meta_ads_ops.py create campaign --file campaign.json --dry-run
```

---

### 方式二：作为 MCP Server

MCP (Model Context Protocol) 允许 OpenClaw 通过标准化接口调用外部工具。

**1. 创建 MCP Server 包装器**

```python
# mcp_server.py
from mcp.server import Server
from meta_ads_ops import MetaAdsOps

app = Server("meta-ads")

@app.tool()
def snapshot(access_token: str, account_id: str) -> dict:
    """Get Meta Ads account snapshot"""
    ops = MetaAdsOps(access_token=access_token, ad_account_id=account_id)
    return ops.snapshot()

@app.tool()
def plan_create_campaign(payload: dict) -> dict:
    """Generate change plan for campaign creation"""
    ops = MetaAdsOps()
    plan = ops.plan_create_campaign(payload)
    return plan.to_dict()

if __name__ == "__main__":
    app.run()
```

**2. 配置 OpenClaw 连接 MCP Server**

在 OpenClaw 配置中添加 MCP server：

```json
{
  "mcpServers": {
    "meta-ads": {
      "command": "python",
      "args": ["/Users/leo/clawd/ad-agent/skills/meta-ads/mcp_server.py"],
      "env": {
        "META_ACCESS_TOKEN": "${META_ACCESS_TOKEN}"
      }
    }
  }
}
```

**3. OpenClaw Agent 调用**

OpenClaw Agent 会自动发现 MCP tools：

```python
# Agent 会自动知道可以调用这些工具
snapshot_data = await mcp.meta_ads.snapshot(
    access_token="...",
    account_id="act_123456"
)
```

---

### 方式三：HTTP API 服务

将 Ad Agent 包装为 REST API，OpenClaw 通过 HTTP 调用。

**FastAPI 示例：**

```python
# api_server.py
from fastapi import FastAPI
from pydantic import BaseModel
from meta_ads_ops import MetaAdsOps, ChangePlan

app = FastAPI(title="Meta Ads Agent API")

class BriefRequest(BaseModel):
    product_name: str
    category: str
    budget: float

@app.post("/campaign/plan")
def create_plan(request: BriefRequest):
    """Create campaign plan from brief"""
    ops = MetaAdsOps()
    
    brief = {
        "product": {"name": request.product_name, "category": request.category},
        "goals": {"daily_budget_usd": request.budget}
    }
    
    plan = ops.plan_create_campaign({
        "name": f"Campaign_{request.product_name}",
        "objective": "PURCHASE"
    })
    
    return {
        "plan_id": plan.plan_id,
        "plan_hash": plan.plan_hash,
        "budget_impact": plan.budget_impact.to_dict()
    }

@app.post("/campaign/execute")
def execute_plan(plan_id: str, approved: bool = False):
    """Execute approved plan"""
    # Load plan and execute
    pass

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

**OpenClaw 配置：**

```json
{
  "tools": {
    "meta-ads-api": {
      "type": "http",
      "baseUrl": "http://localhost:8000",
      "headers": {
        "Authorization": "Bearer ${API_KEY}"
      }
    }
  }
}
```

---

## OpenClaw Agent 集成

### 在 OpenClaw 中使用 Ad Agent

**方法 1：通过 Shell Tool**

```python
# OpenClaw Agent 可以直接调用
result = await shell.run(
    "python /Users/leo/clawd/ad-agent/skills/meta-ads/orchestrator.py "
    "cold-start --brief-file /tmp/brief.json"
)
```

**方法 2：通过 Python Tool**

```python
# 如果 OpenClaw 支持 Python execution
import sys
sys.path.insert(0, '/Users/leo/clawd/ad-agent/skills/meta-ads')

from orchestrator import AdAgentOrchestrator

orchestrator = AdAgentOrchestrator(tenant_id="tenant-001")
result = orchestrator.cold_start(brief, dry_run=True)
```

**方法 3：自定义 Tool**

在 OpenClaw 中注册自定义 tool：

```python
# ~/.openclaw/tools/meta_ads_tool.py
from typing import Dict
import subprocess
import json

def meta_ads_cold_start(brief_json: str) -> Dict:
    """
    Create a new Meta Ads campaign from brief.
    
    Args:
        brief_json: JSON string containing product info, targeting, and goals
    
    Returns:
        Dict with plan_id, budget_impact, and approval requirements
    """
    # Save brief to temp file
    with open('/tmp/brief.json', 'w') as f:
        f.write(brief_json)
    
    # Run orchestrator
    result = subprocess.run(
        ['python3', '/Users/leo/clawd/ad-agent/skills/meta-ads/orchestrator.py',
         'cold-start', '--brief-file', '/tmp/brief.json'],
        capture_output=True,
        text=True
    )
    
    return json.loads(result.stdout)

# Register with OpenClaw
TOOLS = [meta_ads_cold_start]
```

---

## 多租户支持

### OpenClaw 中的多租户映射

```python
# 在 OpenClaw 会话中识别用户
user_id = session.user_id  # e.g., "leo"

# 映射到 Ad Agent tenant
tenant_id = f"openclaw-user-{user_id}"

# 初始化
orchestrator = AdAgentOrchestrator(tenant_id=tenant_id)
```

### 租户隔离目录

```
tenants/
├── openclaw-user-leo/       # Leo's data
├── openclaw-user-alice/     # Alice's data
└── openclaw-org-acme/       # Organization account
    ├── memory/
    ├── campaigns/
    └── artifacts/
```

---

## 审批流程集成

### OpenClaw Inline Buttons 示例

```python
# 当需要审批时，生成 Telegram/Discord buttons
async def request_approval(plan: ChangePlan):
    buttons = [
        {"text": "✅ Approve", "callback_data": f"approve:{plan.plan_id}"},
        {"text": "❌ Reject", "callback_data": f"reject:{plan.plan_id}"}
    ]
    
    message = f"""
📝 Campaign Change Plan

{plan.summary}

💰 Budget Impact: ${plan.budget_impact.total_exposure_range[0]:.0f} - ${plan.budget_impact.total_exposure_range[1]:.0f}
⚠️ Risk: {plan.risk_assessment}

Approve this change?
    """
    
    await chat.send_message(message, buttons=buttons)

# 处理回调
async def handle_approval_callback(callback_data: str):
    action, plan_id = callback_data.split(":")
    
    if action == "approve":
        # Execute the plan
        receipt = orchestrator.execute_plan(plan_id)
        await chat.send_message(f"✅ Executed: {receipt.receipt_id}")
```

---

## Cron 集成

### OpenClaw Cron 配置

```yaml
# cron.yaml for OpenClaw Gateway
cron:
  - name: "ad-agent-daily-check"
    schedule: "0 9 * * *"  # 9 AM daily
    command: |
      python /Users/leo/clawd/ad-agent/skills/meta-ads/orchestrator.py 
        daily-check --tenant {{user_id}}
    notify_on: "alerts_found"
  
  - name: "ad-agent-retrospective"
    schedule: "0 8 * * *"  # 8 AM daily
    command: |
      python /Users/leo/clawd/ad-agent/skills/meta-ads/orchestrator.py 
        retrospective --tenant {{user_id}}
    notify_on: "always"
```

---

## 配置传递

### 从 OpenClaw 传递配置到 Ad Agent

**环境变量方式：**

```bash
# OpenClaw 启动时注入
export META_ACCESS_TOKEN="user_specific_token"
export META_AD_ACCOUNT_ID="act_user_123"
```

**配置文件方式：**

```python
# OpenClaw 生成临时配置
config = {
    "meta": {
        "access_token": user.meta_token,
        "ad_account_id": user.ad_account_id
    },
    "tenants": {
        "root_path": f"./tenants/{user.id}"
    }
}

config_path = f"/tmp/ad_agent_config_{user.id}.json"
with open(config_path, 'w') as f:
    json.dump(config, f)

# 传递给 Ad Agent
result = subprocess.run(
    ['python3', 'orchestrator.py', '--config', config_path, ...]
)
```

---

## 最佳实践

### 1. 保持 OpenClaw Core 纯净

- 不要修改 OpenClaw 源码
- 通过 Skills / MCP / HTTP API 扩展
- 业务逻辑放在 Ad Agent 中

### 2. 状态管理

- Ad Agent 管理自己的状态（tenants/目录）
- OpenClaw 只负责调用和传递上下文
- 使用 tenant_id 隔离用户数据

### 3. 错误处理

```python
try:
    result = orchestrator.cold_start(brief)
except PermissionError as e:
    # 需要审批
    await request_approval(e.plan)
except ValueError as e:
    # 参数错误
    await chat.send_message(f"❌ Error: {e}")
```

### 4. 日志和监控

- Ad Agent 自己写日志到 tenants/{tenant}/logs/
- OpenClaw 捕获 stdout/stderr
- 关键事件发送给 OpenClaw 的监控系统

---

## 快速开始

### 1. 复制 Skill 到 OpenClaw

```bash
SKILL_DIR="/Users/leo/clawd/ad-agent/skills/meta-ads"
OPENCLAW_SKILLS="/usr/local/lib/node_modules/openclaw/skills"

ln -s $SKILL_DIR $OPENCLAW_SKILLS/meta-ads
```

### 2. 配置环境变量

```bash
export META_ACCESS_TOKEN="your_token"
export META_AD_ACCOUNT_ID="act_123456"
```

### 3. 测试

```bash
# 直接测试
python /Users/leo/clawd/ad-agent/skills/meta-ads/meta_ads_ops.py snapshot

# 或通过 OpenClaw
openclaw tool meta-ads snapshot
```

---

## 总结

| 集成方式 | 复杂度 | 适用场景 |
|----------|--------|----------|
| **Skill** | 低 | 单机/开发环境 |
| **MCP Server** | 中 | 生产环境，多工具协作 |
| **HTTP API** | 中 | 微服务架构，多语言支持 |
| **Shell** | 低 | 快速原型，简单任务 |

**推荐路径：**
1. 开发阶段：直接使用 Skill
2. 生产阶段：MCP Server 或 HTTP API
3. 与 OpenClaw 集成：通过 Tools 或 MCP

---

**核心原则再强调：**

> **Wrapper, not Fork**  
> 你的业务逻辑在 Ad Agent 中，OpenClaw 负责编排和交互。
