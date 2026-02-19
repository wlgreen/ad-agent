#!/usr/bin/env python3
"""
Retrospective Engine - 每日策略复盘与进化
"""

import os
import json
import logging
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict
from pathlib import Path
from datetime import datetime, timedelta

logger = logging.getLogger('retrospective')


@dataclass
class StrategyUpdate:
    """策略更新建议"""
    strategy_id: str
    action: str  # MODIFY, DEPRECATE, PROMOTE_TO_CORE, PROPOSE_NEW
    change: str
    reason: str
    new_confidence: float
    old_confidence: float


@dataclass
class NewStrategyProposal:
    """新策略提案"""
    name: str
    pattern_description: str
    suggested_yaml: str
    expected_impact: str


@dataclass
class RetrospectiveResult:
    """复盘结果"""
    date: str
    summary: str
    strategy_updates: List[StrategyUpdate]
    proposed_strategies: List[NewStrategyProposal]
    requires_human_review: bool
    metrics_summary: Dict


class RetrospectiveEngine:
    """复盘引擎：每日分析并进化策略"""
    
    def __init__(
        self,
        tenant_id: str = "default",
        config_path: Optional[str] = None
    ):
        self.tenant_id = tenant_id
        
        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        else:
            self.config = {}
        
        tenants_root = self.config.get('tenants', {}).get('root_path', './tenants')
        self.tenant_path = Path(tenants_root) / tenant_id
        
        # Directories
        self.daily_dir = self.tenant_path / "memory" / "daily"
        self.retro_dir = self.tenant_path / "memory" / "retrospective"
        self.daily_dir.mkdir(parents=True, exist_ok=True)
        self.retro_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"RetrospectiveEngine initialized for tenant: {tenant_id}")
    
    def run_daily_retrospective(
        self,
        date: Optional[str] = None,
        lookback_days: int = 7
    ) -> RetrospectiveResult:
        """运行每日复盘"""
        if date is None:
            date = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        
        logger.info(f"Running retrospective for {date}")
        
        # Load data
        yesterday_metrics = self._load_metrics(date)
        actions = self._load_actions(date)
        history = self._load_history(lookback_days)
        
        # Analyze
        strategy_updates = self._evaluate_strategies(history)
        new_patterns = self._detect_new_patterns(history)
        
        # Generate summary
        summary = self._generate_summary(yesterday_metrics, actions, strategy_updates)
        
        # Check if human review needed
        needs_review = any(
            u.action in ['DEPRECATE', 'PROMOTE_TO_CORE'] 
            for u in strategy_updates
        )
        
        result = RetrospectiveResult(
            date=date,
            summary=summary,
            strategy_updates=strategy_updates,
            proposed_strategies=new_patterns,
            requires_human_review=needs_review,
            metrics_summary=self._summarize_metrics(yesterday_metrics)
        )
        
        # Save
        self._save_retrospective(result)
        
        return result
    
    def _load_metrics(self, date: str) -> Dict:
        """加载指定日期的指标"""
        metrics_file = self.daily_dir / f"metrics_{date}.json"
        if metrics_file.exists():
            with open(metrics_file, 'r') as f:
                return json.load(f)
        return {'date': date, 'data': []}
    
    def _load_actions(self, date: str) -> List[Dict]:
        """加载执行的动作"""
        actions_file = self.daily_dir / f"actions_{date}.json"
        if actions_file.exists():
            with open(actions_file, 'r') as f:
                return json.load(f)
        return []
    
    def _load_history(self, days: int) -> List[Dict]:
        """加载历史表现数据"""
        history = []
        end_date = datetime.now()
        
        for i in range(days):
            date = (end_date - timedelta(days=i)).strftime('%Y-%m-%d')
            metrics = self._load_metrics(date)
            if metrics.get('data'):
                history.append(metrics)
        
        return history
    
    def _evaluate_strategies(self, history: List[Dict]) -> List[StrategyUpdate]:
        """评估策略表现"""
        updates = []
        
        # Group by strategy
        strategy_performance = {}
        for day in history:
            for record in day.get('data', []):
                strategy_id = record.get('strategy_id')
                if strategy_id:
                    if strategy_id not in strategy_performance:
                        strategy_performance[strategy_id] = []
                    strategy_performance[strategy_id].append(record)
        
        # Evaluate each strategy
        for strategy_id, records in strategy_performance.items():
            if len(records) < 3:  # Need minimum samples
                continue
            
            # Calculate metrics
            predicted = [r.get('predicted_roas', 0) for r in records]
            actual = [r.get('actual_roas', 0) for r in records]
            
            # MAPE
            errors = [abs(p - a) / max(a, 0.01) for p, a in zip(predicted, actual)]
            mape = sum(errors) / len(errors)
            
            # Get current confidence
            old_confidence = records[-1].get('confidence', 5.0)
            
            # Update confidence
            if mape < 0.10:
                new_confidence = min(old_confidence + 0.5, 10.0)
                action = "MAINTAIN"
            elif mape < 0.25:
                new_confidence = old_confidence
                action = "MAINTAIN"
            else:
                new_confidence = max(old_confidence - 1.0, 0.0)
                action = "MODIFY"
            
            # Check for promotion/deprecation
            if new_confidence >= 7 and old_confidence < 7:
                action = "PROMOTE_TO_CORE"
            elif new_confidence < 4:
                action = "DEPRECATE"
            
            updates.append(StrategyUpdate(
                strategy_id=strategy_id,
                action=action,
                change=f"Confidence {old_confidence} → {new_confidence}",
                reason=f"MAPE={mape:.1%} over {len(records)} days",
                new_confidence=new_confidence,
                old_confidence=old_confidence
            ))
        
        return updates
    
    def _detect_new_patterns(self, history: List[Dict]) -> List[NewStrategyProposal]:
        """检测新涌现的模式"""
        proposals = []
        
        # Simple pattern detection: weekend performance
        weekend_performance = []
        weekday_performance = []
        
        for day in history:
            date = datetime.fromisoformat(day.get('date', '2026-01-01'))
            is_weekend = date.weekday() >= 5
            
            avg_roas = sum(r.get('actual_roas', 0) for r in day.get('data', [])) / max(len(day.get('data', [])), 1)
            
            if is_weekend:
                weekend_performance.append(avg_roas)
            else:
                weekday_performance.append(avg_roas)
        
        # Detect weekend boost pattern
        if weekend_performance and weekday_performance:
            weekend_avg = sum(weekend_performance) / len(weekend_performance)
            weekday_avg = sum(weekday_performance) / len(weekday_performance)
            
            if weekend_avg > weekday_avg * 1.3:  # 30% better
                proposals.append(NewStrategyProposal(
                    name="weekend_boost_v1",
                    pattern_description=f"Weekend ROAS {weekend_avg/weekday_avg:.0%} higher than weekdays",
                    suggested_yaml="""
  - id: weekend_boost_v1
    name: "Weekend budget boost"
    tier: EXPERIMENTAL
    trigger: "friday_00:00_utc"
    config:
      budget_increase: 0.20
      days_active: [friday, saturday, sunday]
""",
                    expected_impact=f"Potential +{(weekend_avg/weekday_avg-1)*100:.0f}% ROAS on weekends"
                ))
        
        return proposals
    
    def _generate_summary(
        self, 
        metrics: Dict, 
        actions: List[Dict],
        updates: List[StrategyUpdate]
    ) -> str:
        """生成复盘摘要"""
        parts = []
        
        # Performance summary
        data = metrics.get('data', [])
        if data:
            avg_roas = sum(d.get('actual_roas', 0) for d in data) / len(data)
            total_spend = sum(d.get('spend', 0) for d in data)
            parts.append(f"昨日 ROAS: {avg_roas:.2f}, 总花费: ${total_spend:.2f}")
        
        # Actions summary
        if actions:
            parts.append(f"执行动作: {len(actions)} 个")
        
        # Strategy updates
        if updates:
            promo_count = sum(1 for u in updates if u.action == 'PROMOTE_TO_CORE')
            depr_count = sum(1 for u in updates if u.action == 'DEPRECATE')
            parts.append(f"策略更新: {len(updates)} 条 (升级:{promo_count}, 降级:{depr_count})")
        
        return ' | '.join(parts) if parts else "No significant activity"
    
    def _summarize_metrics(self, metrics: Dict) -> Dict:
        """汇总指标"""
        data = metrics.get('data', [])
        if not data:
            return {}
        
        return {
            'total_spend': sum(d.get('spend', 0) for d in data),
            'total_purchases': sum(d.get('purchases', 0) for d in data),
            'avg_roas': sum(d.get('actual_roas', 0) for d in data) / len(data),
            'sample_count': len(data)
        }
    
    def _save_retrospective(self, result: RetrospectiveResult):
        """保存复盘结果"""
        filepath = self.retro_dir / f"retrospective_{result.date}.json"
        with open(filepath, 'w') as f:
            json.dump(asdict(result), f, indent=2)
        
        logger.info(f"Retrospective saved: {filepath}")
        
        # Also generate markdown report
        md_path = self.retro_dir / f"retrospective_{result.date}.md"
        self._generate_markdown_report(result, md_path)
    
    def _generate_markdown_report(self, result: RetrospectiveResult, path: Path):
        """生成Markdown格式的复盘报告"""
        lines = [
            f"# Daily Retrospective - {result.date}",
            "",
            f"## Summary",
            f"{result.summary}",
            "",
            f"## Metrics",
            f"- Total Spend: ${result.metrics_summary.get('total_spend', 0):.2f}",
            f"- Total Purchases: {result.metrics_summary.get('total_purchases', 0)}",
            f"- Avg ROAS: {result.metrics_summary.get('avg_roas', 0):.2f}",
            "",
            f"## Strategy Updates",
        ]
        
        for update in result.strategy_updates:
            lines.extend([
                f"### {update.strategy_id}",
                f"- Action: {update.action}",
                f"- Change: {update.change}",
                f"- Reason: {update.reason}",
                ""
            ])
        
        if result.proposed_strategies:
            lines.extend([
                "## New Strategy Proposals",
                ""
            ])
            for proposal in result.proposed_strategies:
                lines.extend([
                    f"### {proposal.name}",
                    f"- Pattern: {proposal.pattern_description}",
                    f"- Expected Impact: {proposal.expected_impact}",
                    "```yaml",
                    proposal.suggested_yaml,
                    "```",
                    ""
                ])
        
        lines.extend([
            "",
            f"## Human Review Required: {'Yes' if result.requires_human_review else 'No'}"
        ])
        
        with open(path, 'w') as f:
            f.write('\n'.join(lines))
        
        logger.info(f"Markdown report saved: {path}")


def main():
    """CLI for retrospective"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Retrospective Engine CLI')
    parser.add_argument('--tenant', default='default')
    parser.add_argument('--date', help='Date to analyze (YYYY-MM-DD)')
    parser.add_argument('--lookback', type=int, default=7)
    parser.add_argument('--config')
    
    args = parser.parse_args()
    
    engine = RetrospectiveEngine(
        tenant_id=args.tenant,
        config_path=args.config
    )
    
    result = engine.run_daily_retrospective(
        date=args.date,
        lookback_days=args.lookback
    )
    
    print(f"Retrospective Complete: {result.date}")
    print(f"Summary: {result.summary}")
    print(f"\nStrategy Updates: {len(result.strategy_updates)}")
    for u in result.strategy_updates:
        print(f"  - {u.strategy_id}: {u.action} ({u.change})")
    
    if result.proposed_strategies:
        print(f"\nNew Proposals: {len(result.proposed_strategies)}")
        for p in result.proposed_strategies:
            print(f"  - {p.name}: {p.pattern_description}")
    
    if result.requires_human_review:
        print("\n⚠️ Human review required!")


if __name__ == '__main__':
    main()
