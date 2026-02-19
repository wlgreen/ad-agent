# AI Ads Agent 🤖📈

An intelligent Meta (Facebook/Instagram) advertising agent built on OpenClaw, featuring strategy evolution, automated campaign management, and human-in-the-loop approval.

## 🎯 Features

- **End-to-End Campaign Management**: From brief to execution with full audit trail
- **Strategy Engine**: YAML-based strategies with confidence scoring (0-10) and auto-evolution
- **Creative Generation**: MiniMax 2.5 image generation + LLM-powered copywriting
- **Market Research**: Competitor analysis and messaging angle extraction
- **Monitoring & Alerting**: 8 built-in rules for anomaly detection
- **Daily Retrospective**: Automated performance analysis and strategy updates
- **Multi-Tenant**: Isolated data storage per user/organization
- **Approval Gate**: All spending operations require human approval

## 🏗️ Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Telegram   │────▶│  OpenClaw   │────▶│  Ad Agent   │
│    Bot      │     │   Gateway   │     │  Server     │
└─────────────┘     └─────────────┘     └──────┬──────┘
                                                │
       ┌──────────┬──────────┬──────────┬──────┴──────┐
       ▼          ▼          ▼          ▼             ▼
┌──────────┐ ┌────────┐ ┌──────────┐ ┌────────┐ ┌──────────┐
│Meta Ads  │ │Strategy│ │Creative  │ │Web     │ │Retrospect│
│Ops       │ │Engine  │ │Generator │ │Research│ │ive       │
└──────────┘ └────────┘ └──────────┘ └────────┘ └──────────┘
       │                                            │
       ▼                                            ▼
┌─────────────────────────────────┐    ┌─────────────────────┐
│  Meta Marketing API             │    │  Strategy Evolution │
│  (Campaigns/AdSets/Ads)         │    │  (Confidence Update)│
└─────────────────────────────────┘    └─────────────────────┘
```

## 📦 Modules

| Module | Description | Lines |
|--------|-------------|-------|
| `meta_ads_ops.py` | Meta Marketing API wrapper with idempotency & retry | ~950 |
| `strategy_engine.py` | YAML strategy loading, evaluation & evolution | ~480 |
| `creative_gen.py` | MiniMax 2.5 image + LLM copy generation | ~340 |
| `web_research.py` | Competitor analysis & market insights | ~300 |
| `retrospective.py` | Daily automated performance review | ~360 |
| `monitoring.py` | Anomaly detection with 8 alert rules | ~400 |
| `orchestrator.py` | Workflow orchestrator & OpenClaw integration | ~380 |

## 🚀 Quick Start

### Prerequisites

- Python 3.8+
- OpenClaw Gateway
- Meta Marketing API Access Token
- (Optional) MiniMax API Key for image generation

### Installation

```bash
# Clone repository
git clone https://github.com/yourusername/ad-agent.git
cd ad-agent

# Install dependencies
pip install -r skills/meta-ads/requirements.txt

# Copy and configure
cp skills/meta-ads/config.example.json config.json
# Edit config.json with your API tokens
```

### Configuration

Set environment variables:
```bash
export META_ACCESS_TOKEN="your_meta_token"
export META_AD_ACCOUNT_ID="act_123456789"
export MINIMAX_API_KEY="your_minimax_key"  # Optional
```

Or edit `config.json`:
```json
{
  "meta": {
    "access_token": "your_token",
    "ad_account_id": "act_123456789"
  }
}
```

### Usage

**Command Line:**
```bash
# Cold start campaign
python skills/meta-ads/orchestrator.py cold-start --brief-file brief.json

# Daily monitoring check
python skills/meta-ads/orchestrator.py daily-check

# Run retrospective
python skills/meta-ads/orchestrator.py retrospective
```

**Python API:**
```python
from skills.meta-ads.orchestrator import AdAgentOrchestrator

orchestrator = AdAgentOrchestrator(tenant_id='user-001')
result = orchestrator.cold_start(brief, dry_run=True)
```

**OpenClaw Integration:**
```python
# In OpenClaw session
from orchestrator import AdAgentOrchestrator
orch = AdAgentOrchestrator(tenant_id='telegram-user-id')
result = orch.cold_start(brief)
```

## 📋 Workflows

### 1. Cold Start (New Campaign)

```
Brief Input → Market Research → Creative Generation → 
Experiment Plan → Change Plan → Approval → Execution
```

### 2. Daily Monitoring

```
Snapshot → Insights → Anomaly Detection → 
Diagnosis → Recommended Actions → (Optional) Pause/Update
```

### 3. Strategy Retrospective

```
Daily at 8am → Performance Analysis → Confidence Update →
Strategy Evolution Proposal → Human Review → Apply
```

## 🛡️ Safety Features

- **Approval Gate**: All spending operations require explicit approval
- **Budget Impact Analysis**: Every change plan includes full budget exposure calculation
- **Idempotency**: SHA-256 keys prevent duplicate operations (30-day cache)
- **Dry Run Mode**: Test operations without actual execution
- **Audit Trail**: Complete chain: `change_plan` → `approval` → `receipt`
- **Tiered Strategies**: CORE (auto) / EXPERIMENTAL (test budget) / DEPRECATED

## 📊 Acceptance Test Results

| Test Case | Description | Status |
|-----------|-------------|--------|
| TC-1 | Cold Start (Create) | ✅ 8/8 steps |
| TC-2 | Monitoring & Diagnosis | ✅ 3/3 steps |
| TC-3 | Update/Pause Workflow | ✅ 4/4 steps |
| TC-4 | Strategy Retrospective | ✅ 5/5 steps |

**Quantitative Criteria:**
- ✅ Idempotency: Implemented
- ✅ Audit Trail: 100% coverage
- ✅ Budget Impact: Quantified in all plans
- ✅ Closed Loop: Create + Update/Pause verified

## 📁 Project Structure

```
ad-agent/
├── config.json                 # Main configuration
├── IMPLEMENTATION_REPORT.md    # Detailed implementation status
├── docs/
│   ├── DESIGN.md              # Architecture design document
│   ├── WRAP_OPENCLAW.md       # OpenClaw integration guide
│   └── TELEGRAM_USAGE.md      # Telegram bot usage
├── skills/
│   └── meta-ads/
│       ├── SKILL.md           # Skill documentation
│       ├── meta_ads_ops.py    # Core operations module
│       ├── strategy_engine.py # Strategy management
│       ├── creative_gen.py    # Creative generation
│       ├── web_research.py    # Market research
│       ├── retrospective.py   # Daily retrospective
│       ├── monitoring.py      # Anomaly detection
│       ├── orchestrator.py    # Workflow orchestrator
│       ├── acceptance_tests.py # Test suite
│       ├── config.example.json # Configuration template
│       ├── requirements.txt    # Dependencies
│       ├── schemas/           # JSON schemas
│       │   ├── brief_spec.json
│       │   ├── change_plan.json
│       │   ├── receipt.json
│       │   └── approval_record.json
│       └── strategies/        # YAML strategy library
│           └── meta_ads_strategy.yaml
└── tenants/                   # Multi-tenant data
    └── {tenant_id}/
        ├── artifacts/         # Run outputs
        ├── campaigns/         # Campaign configs
        ├── memory/            # Performance history
        └── approvals/         # Approval records
```

## 🔧 OpenClaw Integration

### Setup as OpenClaw Skill

```bash
# Link to OpenClaw skills directory
ln -s /path/to/ad-agent/skills/meta-ads \
  /usr/local/lib/node_modules/openclaw/skills/meta-ads
```

### Telegram Bot Configuration

```json
{
  "channels": {
    "telegram": {
      "enabled": true,
      "botToken": "YOUR_BOT_TOKEN",
      "groups": {
        "-123456789": {
          "requireMention": false
        }
      }
    }
  }
}
```

## 📝 Strategy YAML Format

```yaml
skill_id: meta_ads_strategy
version: 2.3.1
confidence: 7.2

strategies:
  - id: emergency_stop_v1
    name: "Hard stop loss"
    tier: CORE
    priority: 999
    rules:
      - condition: "roas < 0.5 AND spend > $100"
        action: PAUSE_CAMPAIGN
        
  - id: cbo_rebalance_v1
    name: "CBO budget rebalancing"
    tier: CORE
    trigger: "daily_00:00_utc"
    logic:
      scoring_weights:
        roas_7d: 0.6
        cpp_7d: 0.4
```

## 🧪 Testing

```bash
# Run acceptance tests
cd skills/meta-ads
python acceptance_tests.py

# Test individual modules
python -c "from meta_ads_ops import MetaAdsOps; print('OK')"
python -c "from orchestrator import AdAgentOrchestrator; print('OK')"
```

## 📈 Roadmap

- [ ] Video generation integration
- [ ] Multi-channel support (Google Ads, TikTok)
- [ ] Advanced attribution modeling
- [ ] ML-based predictive optimization
- [ ] Real-time bidding integration

## 🤝 Contributing

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📄 License

MIT License - see LICENSE file for details

## 🙏 Acknowledgments

- OpenClaw for the agent framework
- Meta Marketing API
- MiniMax for image generation
- OpenAI for LLM capabilities

---

**Status**: MVP Complete ✅ | **Version**: 0.2.0 | **Last Updated**: 2026-02-19
