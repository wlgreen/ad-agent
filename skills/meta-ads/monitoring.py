#!/usr/bin/env python3
"""
Monitoring & Anomaly Detection - 监控与异常检测
"""

import os
import json
import logging
from typing import List, Dict, Optional, Callable
from dataclasses import dataclass, asdict
from pathlib import Path
from datetime import datetime, timedelta
from enum import Enum

logger = logging.getLogger('monitoring')


class AlertLevel(Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class Alert:
    """监控告警"""
    alert_id: str
    level: str
    rule_id: str
    entity_type: str
    entity_id: str
    message: str
    metric_value: float
    threshold: float
    timestamp: str
    acknowledged: bool = False
    
    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class MonitorReport:
    """监控报告"""
    timestamp: str
    account_id: str
    period: Dict
    metrics: Dict
    alerts: List[Alert]
    summary: str
    recommended_actions: List[Dict]


class MonitoringEngine:
    """监控引擎：异常检测与告警"""
    
    # Default alert rules
    DEFAULT_RULES = [
        {
            'id': 'spend_no_purchase',
            'name': 'Spend without Purchase',
            'level': 'WARNING',
            'condition': lambda m: m.get('spend', 0) > 50 and m.get('purchases', 0) == 0,
            'message': 'Spending {spend:.2f} with 0 purchases'
        },
        {
            'id': 'ctr_drop',
            'name': 'CTR Significant Drop',
            'level': 'WARNING', 
            'condition': lambda m: m.get('ctr_change_7d', 0) < -0.30,
            'message': 'CTR dropped by {ctr_change_7d:.1%} from previous period'
        },
        {
            'id': 'cpm_spike',
            'name': 'CPM Abnormal Spike',
            'level': 'WARNING',
            'condition': lambda m: m.get('cpm', 0) > m.get('cpm_baseline', 20) * 2,
            'message': 'CPM at {cpm:.2f}, 2x above baseline'
        },
        {
            'id': 'creative_fatigue',
            'name': 'Creative Fatigue',
            'level': 'WARNING',
            'condition': lambda m: m.get('frequency', 0) > 2.5 and m.get('ctr_change_7d', 0) < -0.20,
            'message': 'Frequency {frequency:.1f} with CTR drop'
        },
        {
            'id': 'policy_issue',
            'name': 'Ad Policy Issue',
            'level': 'CRITICAL',
            'condition': lambda m: m.get('adset_status') == 'DISAPPROVED' or m.get('policy_violations'),
            'message': 'Ad disapproved or policy violation detected'
        },
        {
            'id': 'learning_phase_stuck',
            'name': 'Learning Phase Issue',
            'level': 'WARNING',
            'condition': lambda m: m.get('learning_phase') == 'learning_limited' and m.get('spend', 0) > 100,
            'message': 'Adset stuck in learning_limited after ${spend:.2f} spent'
        },
        {
            'id': 'roas_critical',
            'name': 'ROAS Critical',
            'level': 'CRITICAL',
            'condition': lambda m: m.get('roas', 0) < 0.5 and m.get('spend', 0) > 100,
            'message': 'ROAS {roas:.2f} below 0.5 with ${spend:.2f} spent'
        },
        {
            'id': 'budget_pacing_slow',
            'name': 'Slow Budget Pacing',
            'level': 'INFO',
            'condition': lambda m: m.get('spend_rate', 1.0) < 0.3,
            'message': 'Only {spend_rate:.1%} of daily budget spent'
        }
    ]
    
    def __init__(
        self,
        tenant_id: str = "default",
        config_path: Optional[str] = None,
        custom_rules: Optional[List[Dict]] = None
    ):
        self.tenant_id = tenant_id
        
        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        else:
            self.config = {}
        
        tenants_root = self.config.get('tenants', {}).get('root_path', './tenants')
        self.tenant_path = Path(tenants_root) / tenant_id
        self.alerts_dir = self.tenant_path / "artifacts" / "alerts"
        self.alerts_dir.mkdir(parents=True, exist_ok=True)
        
        # Rules
        self.rules = custom_rules or self.DEFAULT_RULES
        
        # Alert callbacks
        self.alert_callbacks: List[Callable] = []
        
        logger.info(f"MonitoringEngine initialized for tenant: {tenant_id}")
    
    def add_alert_callback(self, callback: Callable):
        """添加告警回调函数"""
        self.alert_callbacks.append(callback)
    
    def check_metrics(self, metrics: List[Dict]) -> List[Alert]:
        """检查指标并生成告警"""
        alerts = []
        
        for metric in metrics:
            for rule in self.rules:
                try:
                    if rule['condition'](metric):
                        alert = self._create_alert(rule, metric)
                        alerts.append(alert)
                        
                        # Trigger callbacks
                        for callback in self.alert_callbacks:
                            try:
                                callback(alert)
                            except Exception as e:
                                logger.error(f"Alert callback error: {e}")
                
                except Exception as e:
                    logger.error(f"Rule evaluation error: {e}")
        
        # Save alerts
        self._save_alerts(alerts)
        
        return alerts
    
    def _create_alert(self, rule: Dict, metric: Dict) -> Alert:
        """创建告警对象"""
        message = rule['message']
        
        # Format message with metric values
        try:
            message = message.format(**metric)
        except KeyError:
            pass  # Keep original if formatting fails
        
        return Alert(
            alert_id=f"alert_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{rule['id']}",
            level=rule['level'],
            rule_id=rule['id'],
            entity_type=metric.get('entity_type', 'unknown'),
            entity_id=metric.get('entity_id', 'unknown'),
            message=message,
            metric_value=self._extract_metric_value(rule['id'], metric),
            threshold=self._extract_threshold(rule, metric),
            timestamp=datetime.now().isoformat()
        )
    
    def _extract_metric_value(self, rule_id: str, metric: Dict) -> float:
        """提取告警相关的指标值"""
        mapping = {
            'spend_no_purchase': 'spend',
            'ctr_drop': 'ctr_change_7d',
            'cpm_spike': 'cpm',
            'creative_fatigue': 'frequency',
            'roas_critical': 'roas',
            'budget_pacing_slow': 'spend_rate',
            'learning_phase_stuck': 'spend'
        }
        key = mapping.get(rule_id, 'value')
        return metric.get(key, 0.0)
    
    def _extract_threshold(self, rule: Dict, metric: Dict) -> float:
        """提取阈值"""
        rule_id = rule['id']
        if rule_id == 'spend_no_purchase':
            return 50.0
        elif rule_id == 'ctr_drop':
            return -0.30
        elif rule_id == 'cpm_spike':
            return metric.get('cpm_baseline', 20) * 2
        elif rule_id == 'creative_fatigue':
            return 2.5
        elif rule_id == 'roas_critical':
            return 0.5
        return 0.0
    
    def generate_report(
        self,
        account_id: str,
        metrics: List[Dict],
        since: str = "24h"
    ) -> MonitorReport:
        """生成监控报告"""
        # Check for alerts
        alerts = self.check_metrics(metrics)
        
        # Summarize
        summary = self._generate_summary(metrics, alerts)
        
        # Recommend actions
        actions = self._generate_recommendations(alerts)
        
        report = MonitorReport(
            timestamp=datetime.now().isoformat(),
            account_id=account_id,
            period={'since': since},
            metrics=self._summarize_metrics(metrics),
            alerts=alerts,
            summary=summary,
            recommended_actions=actions
        )
        
        # Save report
        self._save_report(report)
        
        return report
    
    def _generate_summary(self, metrics: List[Dict], alerts: List[Alert]) -> str:
        """生成摘要"""
        parts = []
        
        if not metrics:
            return "No data available"
        
        # Aggregate metrics
        total_spend = sum(m.get('spend', 0) for m in metrics)
        total_purchases = sum(m.get('purchases', 0) for m in metrics)
        avg_roas = sum(m.get('roas', 0) for m in metrics) / len(metrics) if metrics else 0
        
        parts.append(f"Spend: ${total_spend:.2f}")
        parts.append(f"Purchases: {total_purchases}")
        parts.append(f"Avg ROAS: {avg_roas:.2f}")
        
        # Alert summary
        critical = sum(1 for a in alerts if a.level == 'CRITICAL')
        warnings = sum(1 for a in alerts if a.level == 'WARNING')
        
        if critical > 0:
            parts.append(f"⚠️ {critical} Critical")
        if warnings > 0:
            parts.append(f"⚡ {warnings} Warnings")
        
        return ' | '.join(parts)
    
    def _generate_recommendations(self, alerts: List[Alert]) -> List[Dict]:
        """基于告警生成建议"""
        recommendations = []
        
        for alert in alerts:
            if alert.rule_id == 'roas_critical':
                recommendations.append({
                    'priority': 1,
                    'action': 'PAUSE_CAMPAIGN',
                    'target': alert.entity_id,
                    'reason': 'ROAS critically low'
                })
            
            elif alert.rule_id == 'creative_fatigue':
                recommendations.append({
                    'priority': 2,
                    'action': 'ROTATE_CREATIVE',
                    'target': alert.entity_id,
                    'reason': 'Creative fatigue detected'
                })
            
            elif alert.rule_id == 'spend_no_purchase':
                recommendations.append({
                    'priority': 3,
                    'action': 'INVESTIGATE',
                    'target': alert.entity_id,
                    'reason': 'No conversions despite spend'
                })
            
            elif alert.rule_id == 'ctr_drop':
                recommendations.append({
                    'priority': 4,
                    'action': 'REFRESH_COPY',
                    'target': alert.entity_id,
                    'reason': 'CTR declining significantly'
                })
        
        # Sort by priority
        recommendations.sort(key=lambda x: x['priority'])
        return recommendations
    
    def _summarize_metrics(self, metrics: List[Dict]) -> Dict:
        """汇总指标"""
        if not metrics:
            return {}
        
        return {
            'total_entities': len(metrics),
            'total_spend': sum(m.get('spend', 0) for m in metrics),
            'total_impressions': sum(m.get('impressions', 0) for m in metrics),
            'total_clicks': sum(m.get('clicks', 0) for m in metrics),
            'avg_ctr': sum(m.get('ctr', 0) for m in metrics) / len(metrics),
            'avg_cpm': sum(m.get('cpm', 0) for m in metrics) / len(metrics) if any(m.get('cpm') for m in metrics) else 0,
            'active_count': sum(1 for m in metrics if m.get('status') == 'ACTIVE'),
            'paused_count': sum(1 for m in metrics if m.get('status') == 'PAUSED')
        }
    
    def _save_alerts(self, alerts: List[Alert]):
        """保存告警"""
        if not alerts:
            return
        
        filepath = self.alerts_dir / f"alerts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(filepath, 'w') as f:
            json.dump([a.to_dict() for a in alerts], f, indent=2)
        
        logger.info(f"Alerts saved: {filepath}")
    
    def _save_report(self, report: MonitorReport):
        """保存监控报告"""
        filepath = self.alerts_dir / f"monitor_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(filepath, 'w') as f:
            json.dump(asdict(report), f, indent=2)
        
        logger.info(f"Monitor report saved: {filepath}")
    
    def acknowledge_alert(self, alert_id: str) -> bool:
        """确认告警"""
        # Find and update alert
        for alert_file in self.alerts_dir.glob("alerts_*.json"):
            with open(alert_file, 'r') as f:
                alerts = json.load(f)
            
            updated = False
            for alert in alerts:
                if alert['alert_id'] == alert_id:
                    alert['acknowledged'] = True
                    updated = True
                    break
            
            if updated:
                with open(alert_file, 'w') as f:
                    json.dump(alerts, f, indent=2)
                return True
        
        return False
    
    def get_unacknowledged_alerts(self) -> List[Alert]:
        """获取未确认的告警"""
        unack = []
        
        for alert_file in self.alerts_dir.glob("alerts_*.json"):
            with open(alert_file, 'r') as f:
                alerts = json.load(f)
            
            for alert_data in alerts:
                if not alert_data.get('acknowledged', False):
                    unack.append(Alert(**alert_data))
        
        return unack


def main():
    """CLI for monitoring"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Monitoring Engine CLI')
    parser.add_argument('--tenant', default='default')
    parser.add_argument('--metrics-file', required=True)
    parser.add_argument('--account-id', required=True)
    parser.add_argument('--config')
    
    args = parser.parse_args()
    
    with open(args.metrics_file, 'r') as f:
        metrics = json.load(f)
    
    engine = MonitoringEngine(
        tenant_id=args.tenant,
        config_path=args.config
    )
    
    report = engine.generate_report(
        account_id=args.account_id,
        metrics=metrics
    )
    
    print(f"Monitoring Report: {report.timestamp}")
    print(f"Summary: {report.summary}")
    print(f"\nAlerts: {len(report.alerts)}")
    for alert in report.alerts:
        print(f"  [{alert.level}] {alert.rule_id}: {alert.message}")
    
    if report.recommended_actions:
        print(f"\nRecommended Actions: {len(report.recommended_actions)}")
        for action in report.recommended_actions:
            print(f"  - {action['action']} on {action['target']}: {action['reason']}")


if __name__ == '__main__':
    main()
