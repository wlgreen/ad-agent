#!/usr/bin/env python3
"""
Ad Agent Orchestrator - 主编排器，整合所有模块完成闭环
"""

import os
import json
import logging
from typing import Dict, List, Optional
from pathlib import Path
from datetime import datetime

from meta_ads_ops import MetaAdsOps, ChangePlan
from strategy_engine import StrategyEngine
from creative_gen import CreativeGenerator
from web_research import WebResearcher
from retrospective import RetrospectiveEngine
from monitoring import MonitoringEngine

logger = logging.getLogger('ad_agent')


class AdAgentOrchestrator:
    """广告Agent主编排器"""
    
    def __init__(
        self,
        tenant_id: str = "default",
        config_path: str = "config.json"
    ):
        self.tenant_id = tenant_id
        self.config_path = config_path
        
        # Load config
        if os.path.exists(config_path):
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        else:
            self.config = {}
        
        # Initialize modules
        self.meta_ops = MetaAdsOps(
            tenant_id=tenant_id,
            config_path=config_path
        )
        self.strategy = StrategyEngine(
            tenant_id=tenant_id,
            config_path=config_path
        )
        self.creative = CreativeGenerator(
            tenant_id=tenant_id,
            config_path=config_path
        )
        self.research = WebResearcher(
            tenant_id=tenant_id,
            config_path=config_path
        )
        self.retrospective = RetrospectiveEngine(
            tenant_id=tenant_id,
            config_path=config_path
        )
        self.monitor = MonitoringEngine(
            tenant_id=tenant_id,
            config_path=config_path
        )
        
        # Tenant paths
        tenants_root = self.config.get('tenants', {}).get('root_path', './tenants')
        self.tenant_path = Path(tenants_root) / tenant_id
        self.runs_dir = self.tenant_path / "artifacts" / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"AdAgentOrchestrator initialized for tenant: {tenant_id}")
    
    # ==================== SCENARIO 1: 冷启动 (Cold Start) ====================
    
    def cold_start(self, brief: Dict, dry_run: bool = True) -> Dict:
        """
        冷启动流程：从brief到首个实验上线
        
        Flow:
        1. Research → 2. Creative → 3. Plan → 4. Approve → 5. Execute
        """
        run_id = f"cold_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        logger.info(f"Starting cold start: {run_id}")
        
        results = {
            'run_id': run_id,
            'brief': brief,
            'steps': []
        }
        
        # Step 1: Research
        logger.info("Step 1: Market Research")
        research_report = self.research.research_from_brief(brief)
        results['steps'].append({
            'step': 'research',
            'status': 'completed',
            'competitors_found': len(research_report.competitors),
            'angles_generated': len(research_report.messaging_angles)
        })
        
        # Step 2: Creative Generation
        logger.info("Step 2: Creative Generation")
        creatives = self.creative.generate_from_brief(brief, num_angles=2, images_per_angle=2)
        results['steps'].append({
            'step': 'creative',
            'status': 'completed',
            'angles': len(creatives),
            'total_images': sum(len(c.image_paths) for c in creatives)
        })
        
        # Step 3: Generate Experiment Plan
        logger.info("Step 3: Generate Experiment Plan")
        experiment_plan = self._generate_experiment_plan(brief, creatives)
        results['steps'].append({
            'step': 'experiment_plan',
            'status': 'completed',
            'plan': experiment_plan
        })
        
        # Step 4: Generate Change Plans
        logger.info("Step 4: Generate Change Plans")
        change_plans = self._generate_change_plans(experiment_plan)
        results['steps'].append({
            'step': 'change_plans',
            'status': 'pending_approval',
            'plans': [{'plan_id': p.plan_id, 'budget_impact': p.budget_impact.to_dict()} for p in change_plans]
        })
        
        if dry_run:
            results['mode'] = 'dry_run'
            results['status'] = 'pending_approval'
            logger.info("Cold start (dry run) complete - awaiting approval")
            self._save_run_results(run_id, results)
            return results
        
        # Step 5: Execute (if approved and not dry run)
        logger.info("Step 5: Execute Campaign Creation")
        receipts = self._execute_change_plans(change_plans)
        results['steps'].append({
            'step': 'execution',
            'status': 'completed',
            'receipts': [r.to_dict() for r in receipts]
        })
        
        results['status'] = 'completed'
        self._save_run_results(run_id, results)
        
        logger.info(f"Cold start complete: {run_id}")
        return results
    
    def _generate_experiment_plan(self, brief: Dict, creatives: List) -> Dict:
        """生成实验计划"""
        goals = brief.get('goals', {})
        targeting = brief.get('targeting', {})
        
        return {
            'objective': goals.get('objective', 'PURCHASE'),
            'budget': {
                'daily': goals.get('daily_budget_usd', 100),
                'total': goals.get('total_budget_usd', 700)
            },
            'targeting': targeting,
            'structure': {
                'campaigns': 1,
                'adsets_per_campaign': 2,  # A/B test audiences
                'ads_per_adset': 2  # Creative variants
            },
            'creatives': [c.to_dict() for c in creatives],
            'duration_days': goals.get('duration_days', 7),
            'success_criteria': {
                'min_roas': goals.get('target_roas', 1.0),
                'max_cpa': goals.get('target_cpa', 50)
            }
        }
    
    def _generate_change_plans(self, experiment_plan: Dict) -> List[ChangePlan]:
        """生成变更计划"""
        plans = []
        
        # Campaign plan
        campaign_payload = {
            'name': f"Campaign_{datetime.now().strftime('%Y%m%d')}",
            'objective': experiment_plan['objective'],
            'status': 'PAUSED',
            'special_ad_categories': []
        }
        plans.append(self.meta_ops.plan_create_campaign(
            campaign_payload,
            reason="Initial campaign for cold start experiment"
        ))
        
        # AdSet plans
        for i in range(experiment_plan['structure']['adsets_per_campaign']):
            adset_payload = {
                'name': f"AdSet_{i+1}",
                'daily_budget': experiment_plan['budget']['daily'] * 100,  # cents
                'targeting': experiment_plan['targeting'],
                'billing_event': 'IMPRESSIONS',
                'optimization_goal': 'OFFSITE_CONVERSIONS'
            }
            plans.append(self.meta_ops.plan_create_adset(
                'CAMPAIGN_ID_PLACEHOLDER',
                adset_payload,
                reason=f"AdSet {i+1} for A/B testing"
            ))
        
        return plans
    
    def _execute_change_plans(self, plans: List[ChangePlan]) -> List:
        """执行变更计划"""
        receipts = []
        
        for plan in plans:
            if plan.entity_type == 'campaign':
                receipt = self.meta_ops.create_campaign(
                    plan.payload,
                    idempotency_key=plan.idempotency_key,
                    approved=True
                )
                receipts.append(receipt)
            
            elif plan.entity_type == 'adset':
                # Update campaign_id in payload if needed
                receipt = self.meta_ops.create_adset(
                    plan.payload,
                    idempotency_key=plan.idempotency_key,
                    approved=True
                )
                receipts.append(receipt)
        
        return receipts
    
    # ==================== SCENARIO 2: 日常巡检 (Daily Monitoring) ====================
    
    def daily_check(self) -> Dict:
        """
        日常巡检：拉取数据 → 异常检测 → 诊断 → 建议
        """
        logger.info("Starting daily check")
        
        results = {
            'timestamp': datetime.now().isoformat(),
            'steps': []
        }
        
        # Step 1: Get snapshot and insights
        snapshot = self.meta_ops.snapshot()
        insights = self.meta_ops.insights(level='ad', since='1d')
        results['steps'].append({
            'step': 'data_collection',
            'campaigns': snapshot['summary']['total_campaigns'],
            'ads': snapshot['summary']['total_ads']
        })
        
        # Step 2: Check for anomalies
        metrics = insights.get('data', [])
        alerts = self.monitor.check_metrics(metrics)
        results['steps'].append({
            'step': 'anomaly_detection',
            'alerts': len(alerts),
            'critical': sum(1 for a in alerts if a.level == 'CRITICAL'),
            'warnings': sum(1 for a in alerts if a.level == 'WARNING')
        })
        
        # Step 3: Get strategy recommendations
        strategy_recs = self.strategy.recommend_actions({
            'time': '12:00',
            'adsets': metrics,
            'alerts': [a.to_dict() for a in alerts]
        })
        results['steps'].append({
            'step': 'strategy_recommendations',
            'recommendations': len(strategy_recs)
        })
        
        # Step 4: Generate next change plan if needed
        if alerts or strategy_recs:
            next_plan = self._generate_diagnosis_plan(alerts, strategy_recs)
            results['next_action'] = next_plan
        
        logger.info("Daily check complete")
        return results
    
    def _generate_diagnosis_plan(self, alerts: List, recommendations: List) -> Dict:
        """基于告警和策略建议生成诊断计划"""
        actions = []
        
        # Prioritize critical alerts
        for alert in alerts:
            if alert.level == 'CRITICAL':
                actions.append({
                    'type': 'pause',
                    'target': alert.entity_id,
                    'reason': alert.message,
                    'urgency': 'immediate'
                })
        
        # Add strategy recommendations
        for rec in recommendations:
            actions.append({
                'type': rec.get('action'),
                'target': rec.get('target'),
                'reason': rec.get('reason'),
                'urgency': 'normal'
            })
        
        return {
            'requires_approval': True,
            'actions': actions,
            'estimated_impact': 'Budget reduction or reallocation'
        }
    
    # ==================== SCENARIO 3: 策略复盘 (Retrospective) ====================
    
    def run_retrospective(self, date: Optional[str] = None) -> Dict:
        """
        运行策略复盘
        """
        logger.info(f"Running retrospective for {date or 'yesterday'}")
        
        result = self.retrospective.run_daily_retrospective(date=date)
        
        # Apply strategy updates if auto-approved
        for update in result.strategy_updates:
            if update.action == 'MODIFY' and update.new_confidence >= 5:
                # Auto-apply parameter changes
                logger.info(f"Auto-applying: {update.strategy_id}")
        
        return {
            'date': result.date,
            'summary': result.summary,
            'updates': [{
                'strategy_id': u.strategy_id,
                'action': u.action,
                'confidence_change': f"{u.old_confidence} → {u.new_confidence}"
            } for u in result.strategy_updates],
            'requires_review': result.requires_human_review
        }
    
    # ==================== UTILITIES ====================
    
    def _save_run_results(self, run_id: str, results: Dict):
        """保存运行结果"""
        run_file = self.runs_dir / f"run_{run_id}.json"
        with open(run_file, 'w') as f:
            json.dump(results, f, indent=2)
        
        logger.info(f"Run results saved: {run_file}")
    
    def get_status(self) -> Dict:
        """获取Agent状态"""
        return {
            'tenant_id': self.tenant_id,
            'strategy_status': self.strategy.get_status(),
            'unacknowledged_alerts': len(self.monitor.get_unacknowledged_alerts())
        }


def main():
    """CLI for Ad Agent Orchestrator"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Ad Agent Orchestrator')
    parser.add_argument('--tenant', default='default')
    parser.add_argument('--config', default='config.json')
    
    subparsers = parser.add_subparsers(dest='command')
    
    # Cold start
    cold_parser = subparsers.add_parser('cold-start', help='Cold start campaign')
    cold_parser.add_argument('--brief-file', required=True)
    cold_parser.add_argument('--execute', action='store_true', help='Execute (default is dry-run)')
    
    # Daily check
    subparsers.add_parser('daily-check', help='Run daily monitoring check')
    
    # Retrospective
    retro_parser = subparsers.add_parser('retrospective', help='Run retrospective')
    retro_parser.add_argument('--date', help='Date (YYYY-MM-DD)')
    
    # Status
    subparsers.add_parser('status', help='Get agent status')
    
    args = parser.parse_args()
    
    orchestrator = AdAgentOrchestrator(
        tenant_id=args.tenant,
        config_path=args.config
    )
    
    if args.command == 'cold-start':
        with open(args.brief_file, 'r') as f:
            brief = json.load(f)
        
        results = orchestrator.cold_start(brief, dry_run=not args.execute)
        print(json.dumps(results, indent=2))
    
    elif args.command == 'daily-check':
        results = orchestrator.daily_check()
        print(json.dumps(results, indent=2))
    
    elif args.command == 'retrospective':
        results = orchestrator.run_retrospective(args.date)
        print(json.dumps(results, indent=2))
    
    elif args.command == 'status':
        status = orchestrator.get_status()
        print(json.dumps(status, indent=2))
    
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
