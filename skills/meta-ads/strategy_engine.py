#!/usr/bin/env python3
"""
Strategy Engine - YAML策略加载、执行与置信度管理
"""

import os
import json
import yaml
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, asdict
from pathlib import Path
from copy import deepcopy

logger = logging.getLogger('strategy_engine')


@dataclass
class StrategyEvaluation:
    """策略评估结果"""
    strategy_id: str
    confidence_before: float
    confidence_after: float
    prediction_error: float
    adherence_rate: float
    recommended_action: str
    reason: str


class StrategyEngine:
    """策略引擎：加载、执行、评估和进化策略"""
    
    def __init__(
        self,
        tenant_id: str = "default",
        strategy_file: Optional[str] = None,
        config_path: Optional[str] = None
    ):
        self.tenant_id = tenant_id
        
        # Load config
        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        else:
            self.config = {}
        
        # Strategy file path
        if strategy_file:
            self.strategy_file = Path(strategy_file)
        else:
            default_path = self.config.get('strategy', {}).get(
                'default_strategy_file', 
                'strategies/meta_ads_strategy.yaml'
            )
            self.strategy_file = Path(default_path)
        
        # Tenant paths
        tenants_root = self.config.get('tenants', {}).get('root_path', './tenants')
        self.tenant_path = Path(tenants_root) / tenant_id
        self._ensure_dirs()
        
        # Load strategy
        self.strategy = self._load_strategy()
        self.performance_history = self._load_performance_history()
        
        logger.info(f"StrategyEngine initialized for tenant: {tenant_id}")
    
    def _ensure_dirs(self):
        """Create necessary directories"""
        dirs = [
            self.tenant_path / "strategies" / "versions",
            self.tenant_path / "memory"
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)
    
    def _load_strategy(self) -> Dict:
        """Load strategy from YAML"""
        if not self.strategy_file.exists():
            logger.warning(f"Strategy file not found: {self.strategy_file}")
            return self._get_default_strategy()
        
        with open(self.strategy_file, 'r') as f:
            return yaml.safe_load(f)
    
    def _get_default_strategy(self) -> Dict:
        """Return minimal default strategy"""
        return {
            'skill_id': 'meta_ads_strategy',
            'version': '1.0.0',
            'confidence': 5.0,
            'strategies': [],
            'tier_definitions': {
                'CORE': {'min_confidence': 7, 'auto_execute': True},
                'EXPERIMENTAL': {'min_confidence': 4, 'auto_execute': False},
                'DEPRECATED': {'max_confidence': 4, 'auto_execute': False}
            }
        }
    
    def _load_performance_history(self) -> List[Dict]:
        """Load strategy performance history"""
        history_file = self.tenant_path / "memory" / "strategy_performance.jsonl"
        if not history_file.exists():
            return []
        
        history = []
        with open(history_file, 'r') as f:
            for line in f:
                if line.strip():
                    history.append(json.loads(line))
        return history
    
    def _save_performance(self, record: Dict):
        """Append performance record"""
        history_file = self.tenant_path / "memory" / "strategy_performance.jsonl"
        with open(history_file, 'a') as f:
            f.write(json.dumps(record) + '\n')
    
    def get_active_strategies(self, tier: Optional[str] = None) -> List[Dict]:
        """Get active strategies, optionally filtered by tier"""
        strategies = self.strategy.get('strategies', [])
        
        if tier:
            strategies = [s for s in strategies if s.get('tier') == tier]
        
        # Filter by confidence
        tier_defs = self.strategy.get('tier_definitions', {})
        active = []
        for s in strategies:
            s_tier = s.get('tier', 'EXPERIMENTAL')
            confidence = s.get('confidence', 5.0)
            
            if s_tier == 'DEPRECATED':
                continue
            elif s_tier == 'CORE' and confidence >= tier_defs.get('CORE', {}).get('min_confidence', 7):
                active.append(s)
            elif s_tier == 'EXPERIMENTAL' and confidence >= tier_defs.get('EXPERIMENTAL', {}).get('min_confidence', 4):
                active.append(s)
        
        return active
    
    def get_strategy_by_id(self, strategy_id: str) -> Optional[Dict]:
        """Get specific strategy by ID"""
        for s in self.strategy.get('strategies', []):
            if s.get('id') == strategy_id:
                return s
        return None
    
    def evaluate_strategy(
        self,
        strategy_id: str,
        actual_outcomes: List[Dict],
        predicted_outcomes: List[Dict]
    ) -> StrategyEvaluation:
        """Evaluate strategy performance and update confidence"""
        strategy = self.get_strategy_by_id(strategy_id)
        if not strategy:
            raise ValueError(f"Strategy not found: {strategy_id}")
        
        # Calculate prediction error (MAPE)
        prediction_errors = []
        for actual, predicted in zip(actual_outcomes, predicted_outcomes):
            actual_roas = actual.get('roas', 0)
            predicted_roas = predicted.get('roas', 0.01)  # avoid div by zero
            if actual_roas > 0:
                error = abs(actual_roas - predicted_roas) / actual_roas
                prediction_errors.append(error)
        
        mape = sum(prediction_errors) / len(prediction_errors) if prediction_errors else 0.5
        
        # Calculate adherence (how often strategy was followed)
        adherence_rate = self._calculate_adherence(strategy_id)
        
        # Update confidence
        old_confidence = strategy.get('confidence', 5.0)
        new_confidence = self._update_confidence(old_confidence, mape, adherence_rate)
        strategy['confidence'] = round(new_confidence, 1)
        
        # Determine action
        if new_confidence >= 7 and old_confidence < 7:
            action = "PROMOTE_TO_CORE"
        elif new_confidence < 4:
            action = "DEPRECATE"
        elif mape > 0.25:
            action = "MODIFY_PARAMETERS"
        else:
            action = "MAINTAIN"
        
        # Save performance record
        record = {
            'timestamp': datetime.now().isoformat(),
            'strategy_id': strategy_id,
            'confidence_before': old_confidence,
            'confidence_after': new_confidence,
            'prediction_error': mape,
            'adherence_rate': adherence_rate,
            'samples': len(actual_outcomes)
        }
        self._save_performance(record)
        
        return StrategyEvaluation(
            strategy_id=strategy_id,
            confidence_before=old_confidence,
            confidence_after=new_confidence,
            prediction_error=mape,
            adherence_rate=adherence_rate,
            recommended_action=action,
            reason=f"MAPE={mape:.2%}, Adherence={adherence_rate:.1%}"
        )
    
    def _update_confidence(
        self,
        current: float,
        prediction_error: float,
        adherence: float
    ) -> float:
        """Update confidence score based on performance"""
        # Low error → increase confidence
        if prediction_error < 0.10:
            delta = 0.5
        elif prediction_error < 0.20:
            delta = 0.2
        elif prediction_error < 0.30:
            delta = 0
        else:
            delta = -0.5
        
        # Low adherence → penalize
        if adherence < 0.5:
            delta -= 0.3
        
        new_confidence = max(0, min(10, current + delta))
        return new_confidence
    
    def _calculate_adherence(self, strategy_id: str) -> float:
        """Calculate how often strategy was followed"""
        # Simplified: look at recent history
        recent = [r for r in self.performance_history 
                  if r.get('strategy_id') == strategy_id
                  and datetime.fromisoformat(r['timestamp']) > datetime.now() - timedelta(days=7)]
        
        if not recent:
            return 1.0
        
        # Count times strategy was actually applied
        applied = sum(1 for r in recent if r.get('was_applied', True))
        return applied / len(recent)
    
    def recommend_actions(self, metrics: Dict) -> List[Dict]:
        """Generate recommendations based on current metrics"""
        recommendations = []
        active_strategies = self.get_active_strategies()
        
        for strategy in active_strategies:
            # Check triggers
            trigger = strategy.get('trigger', '')
            
            # Emergency stop check
            if strategy['id'] == 'emergency_stop_v1':
                for rule in strategy.get('rules', []):
                    condition = rule.get('condition', '')
                    if self._evaluate_condition(condition, metrics):
                        recommendations.append({
                            'strategy_id': strategy['id'],
                            'action': rule.get('action'),
                            'target': metrics.get('entity_id'),
                            'reason': rule.get('reason', 'emergency_stop_triggered'),
                            'priority': strategy.get('priority', 0),
                            'requires_approval': strategy.get('tier') != 'CORE'
                        })
            
            # CBO Rebalance check
            elif strategy['id'] == 'cbo_rebalance_v1':
                if metrics.get('time') == '00:00':  # Daily trigger
                    rec = self._generate_cbo_recommendation(strategy, metrics)
                    if rec:
                        recommendations.append(rec)
            
            # Creative fatigue check
            elif strategy['id'] == 'creative_rotation_v1':
                fatigue = self._detect_creative_fatigue(strategy, metrics)
                if fatigue:
                    recommendations.append(fatigue)
        
        # Sort by priority
        recommendations.sort(key=lambda x: x.get('priority', 0), reverse=True)
        return recommendations
    
    def _evaluate_condition(self, condition: str, metrics: Dict) -> bool:
        """Simple condition evaluator"""
        # Parse conditions like "roas < 0.5 AND spend > $100"
        try:
            # Replace metric names with values
            for key, value in metrics.items():
                if isinstance(value, (int, float)):
                    condition = condition.replace(key, str(value))
            
            # Handle common patterns
            if 'roas' in condition and '< 0.5' in condition:
                return metrics.get('roas', 1.0) < 0.5 and metrics.get('spend', 0) > 100
            if 'frequency' in condition and '> 3.0' in condition:
                return metrics.get('frequency', 0) > 3.0
            
            return False
        except:
            return False
    
    def _generate_cbo_recommendation(self, strategy: Dict, metrics: Dict) -> Optional[Dict]:
        """Generate CBO budget rebalancing recommendation"""
        adsets = metrics.get('adsets', [])
        if len(adsets) < 2:
            return None
        
        # Score each adset
        scores = []
        for adset in adsets:
            roas = adset.get('roas_7d', 0)
            cpp = adset.get('cpp_7d', 0)
            score = roas * 0.6 + (1 / (cpp + 1)) * 0.4
            scores.append((adset['id'], score, roas))
        
        scores.sort(key=lambda x: x[1], reverse=True)
        
        actions = []
        if scores[0][2] > 1.5:  # Top performer
            actions.append({
                'adset_id': scores[0][0],
                'action': 'INCREASE_BUDGET',
                'amount_percent': 15
            })
        
        if scores[-1][2] < 1.0:  # Low performer
            actions.append({
                'adset_id': scores[-1][0],
                'action': 'DECREASE_BUDGET',
                'amount_percent': 30
            })
        
        if actions:
            return {
                'strategy_id': strategy['id'],
                'action': 'CBO_REBALANCE',
                'changes': actions,
                'reason': f'Rebalancing based on ROAS performance',
                'priority': 50,
                'requires_approval': True
            }
        return None
    
    def _detect_creative_fatigue(self, strategy: Dict, metrics: Dict) -> Optional[Dict]:
        """Detect creative fatigue"""
        fatigue_config = strategy.get('fatigue_detection', [])
        
        frequency = metrics.get('frequency', 0)
        ctr_change = metrics.get('ctr_7d_change', 0)
        spend = metrics.get('spend_since_launch', 0)
        
        # Check thresholds
        freq_threshold = next(
            (f['threshold'] for f in fatigue_config if f.get('metric') == 'frequency'),
            2.5
        )
        
        if frequency > freq_threshold and ctr_change < -0.20 and spend > 200:
            return {
                'strategy_id': strategy['id'],
                'action': 'ROTATE_CREATIVE',
                'target': metrics.get('ad_id'),
                'reason': f'Creative fatigue detected: frequency={frequency:.1f}, CTR drop={ctr_change:.1%}',
                'priority': 80,
                'requires_approval': True
            }
        return None
    
    def save_strategy_version(self):
        """Save current strategy as a versioned file"""
        version = self.strategy.get('version', '1.0.0')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        version_file = self.tenant_path / "strategies" / "versions" / f"v{version}_{timestamp}.yaml"
        with open(version_file, 'w') as f:
            yaml.dump(self.strategy, f, default_flow_style=False)
        
        logger.info(f"Strategy saved: {version_file}")
        return str(version_file)
    
    def rollback(self, version: str) -> bool:
        """Rollback to a specific strategy version"""
        version_file = self.tenant_path / "strategies" / "versions" / f"{version}.yaml"
        
        if not version_file.exists():
            logger.error(f"Version not found: {version}")
            return False
        
        with open(version_file, 'r') as f:
            self.strategy = yaml.safe_load(f)
        
        # Save current as backup first
        self.save_strategy_version()
        
        # Update symlink
        current_file = self.tenant_path / "strategies" / "current.yaml"
        if current_file.exists() or current_file.is_symlink():
            current_file.unlink()
        current_file.symlink_to(version_file)
        
        logger.info(f"Rolled back to: {version}")
        return True
    
    def get_status(self) -> Dict:
        """Get strategy system status"""
        strategies = self.strategy.get('strategies', [])
        
        return {
            'version': self.strategy.get('version'),
            'overall_confidence': self.strategy.get('confidence'),
            'active_strategies': len(self.get_active_strategies()),
            'core_strategies': len(self.get_active_strategies('CORE')),
            'experimental_strategies': len(self.get_active_strategies('EXPERIMENTAL')),
            'total_strategies': len(strategies),
            'performance_samples': len(self.performance_history)
        }


def main():
    """CLI for strategy engine"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Strategy Engine CLI')
    parser.add_argument('--tenant', default='default')
    parser.add_argument('--strategy-file')
    parser.add_argument('--config')
    
    subparsers = parser.add_subparsers(dest='command')
    
    # Status command
    subparsers.add_parser('status', help='Show strategy status')
    
    # Recommend command
    recommend_parser = subparsers.add_parser('recommend', help='Generate recommendations')
    recommend_parser.add_argument('--metrics-file', required=True)
    
    # Evaluate command
    eval_parser = subparsers.add_parser('evaluate', help='Evaluate strategy')
    eval_parser.add_argument('--strategy-id', required=True)
    eval_parser.add_argument('--actual-file', required=True)
    eval_parser.add_argument('--predicted-file', required=True)
    
    # Save version command
    subparsers.add_parser('save-version', help='Save current strategy version')
    
    args = parser.parse_args()
    
    engine = StrategyEngine(
        tenant_id=args.tenant,
        strategy_file=args.strategy_file,
        config_path=args.config
    )
    
    if args.command == 'status':
        print(json.dumps(engine.get_status(), indent=2))
    
    elif args.command == 'recommend':
        with open(args.metrics_file, 'r') as f:
            metrics = json.load(f)
        recommendations = engine.recommend_actions(metrics)
        print(json.dumps(recommendations, indent=2))
    
    elif args.command == 'evaluate':
        with open(args.actual_file, 'r') as f:
            actual = json.load(f)
        with open(args.predicted_file, 'r') as f:
            predicted = json.load(f)
        result = engine.evaluate_strategy(args.strategy_id, actual, predicted)
        print(json.dumps(asdict(result), indent=2))
    
    elif args.command == 'save-version':
        path = engine.save_strategy_version()
        print(f"Saved: {path}")


if __name__ == '__main__':
    main()
