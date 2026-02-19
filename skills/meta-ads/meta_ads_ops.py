#!/usr/bin/env python3
"""
Meta Ads Operations Skill
A comprehensive wrapper for Meta Marketing API with approval gates, idempotency, and audit trails.
"""

import os
import sys
import json
import hashlib
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Union
from dataclasses import dataclass, asdict
from pathlib import Path
from urllib.parse import urlencode
import uuid

import requests
import yaml
from tenacity import retry, stop_after_attempt, wait_exponential

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('meta_ads_ops')


@dataclass
class BudgetImpact:
    """Budget impact analysis for change plans."""
    estimated_daily_min: float
    estimated_daily_max: float
    duration_days: int
    total_exposure_range: List[float]
    affected_campaigns: int
    affected_adsets: int
    affected_ads: int
    worst_case_scenario: str
    rollback_cost: str
    
    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class ChangePlan:
    """Change plan for any write operation."""
    plan_id: str
    plan_hash: str
    operation_type: str  # create, update, pause, resume, delete
    entity_type: str  # campaign, adset, ad, creative
    summary: str
    reason: str
    risk_assessment: str
    budget_impact: BudgetImpact
    payload: Dict
    idempotency_key: str
    approval_required: bool
    created_at: str
    tenant_id: str
    
    def to_dict(self) -> Dict:
        return {
            'plan_id': self.plan_id,
            'plan_hash': self.plan_hash,
            'operation_type': self.operation_type,
            'entity_type': self.entity_type,
            'summary': self.summary,
            'reason': self.reason,
            'risk_assessment': self.risk_assessment,
            'budget_impact': self.budget_impact.to_dict(),
            'payload': self.payload,
            'idempotency_key': self.idempotency_key,
            'approval_required': self.approval_required,
            'created_at': self.created_at,
            'tenant_id': self.tenant_id
        }


@dataclass
class ApprovalRecord:
    """Approval record for audit trail."""
    plan_id: str
    plan_hash: str
    approver: str
    approved_at: str
    decision: str  # approved, rejected
    reason: Optional[str] = None
    
    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Receipt:
    """Execution receipt for completed operations."""
    receipt_id: str
    plan_id: str
    idempotency_key: str
    idempotency_hit: bool
    status: str  # success, failed, partial
    meta_request_ids: List[str]
    created_ids: Dict[str, str]
    diff_applied: Dict
    executed_at: str
    error_message: Optional[str] = None
    
    def to_dict(self) -> Dict:
        return asdict(self)


class MetaAdsOps:
    """Main class for Meta Ads operations."""
    
    API_BASE = "https://graph.facebook.com"
    
    def __init__(
        self,
        tenant_id: str = "default",
        access_token: Optional[str] = None,
        ad_account_id: Optional[str] = None,
        api_version: str = "v18.0",
        config_path: Optional[str] = None
    ):
        """Initialize MetaAdsOps.
        
        Args:
            tenant_id: Unique tenant identifier
            access_token: Meta Marketing API access token
            ad_account_id: Meta ad account ID (with act_ prefix)
            api_version: Meta API version
            config_path: Path to config JSON file
        """
        self.tenant_id = tenant_id
        self.api_version = api_version
        
        # Load config if provided
        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                config = json.load(f)
                self.config = config
        else:
            self.config = {}
        
        # Get credentials from args, env, or config
        self.access_token = (
            access_token or 
            os.getenv('META_ACCESS_TOKEN') or 
            self.config.get('meta', {}).get('access_token')
        )
        self.ad_account_id = (
            ad_account_id or 
            os.getenv('META_AD_ACCOUNT_ID') or 
            self.config.get('meta', {}).get('ad_account_id')
        )
        
        if not self.access_token:
            raise ValueError("Meta access token required. Set META_ACCESS_TOKEN or pass to constructor.")
        if not self.ad_account_id:
            raise ValueError("Meta ad account ID required. Set META_AD_ACCOUNT_ID or pass to constructor.")
        
        # Ensure act_ prefix
        if not self.ad_account_id.startswith('act_'):
            self.ad_account_id = f"act_{self.ad_account_id}"
        
        # Setup tenant directories
        tenants_root = self.config.get('tenants', {}).get('root_path', './tenants')
        self.tenant_path = Path(tenants_root) / tenant_id
        self._ensure_tenant_dirs()
        
        # Idempotency cache
        self.idempotency_cache_file = self.tenant_path / "memory" / "idempotency_cache.json"
        self._load_idempotency_cache()
        
        logger.info(f"MetaAdsOps initialized for tenant: {tenant_id}")
    
    def _ensure_tenant_dirs(self):
        """Create tenant directory structure."""
        dirs = [
            self.tenant_path / "memory" / "daily",
            self.tenant_path / "memory" / "retrospective",
            self.tenant_path / "campaigns",
            self.tenant_path / "artifacts",
            self.tenant_path / "approvals"
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)
    
    def _load_idempotency_cache(self):
        """Load idempotency cache."""
        if self.idempotency_cache_file.exists():
            with open(self.idempotency_cache_file, 'r') as f:
                self.idempotency_cache = json.load(f)
        else:
            self.idempotency_cache = {}
    
    def _save_idempotency_cache(self):
        """Save idempotency cache."""
        with open(self.idempotency_cache_file, 'w') as f:
            json.dump(self.idempotency_cache, f, indent=2)
    
    def _generate_idempotency_key(self, operation: str, payload: Dict) -> str:
        """Generate idempotency key from operation and payload."""
        payload_str = json.dumps(payload, sort_keys=True)
        date_window = datetime.now().strftime("%Y-%m-%d")
        key_str = f"{self.tenant_id}:{operation}:{payload_str}:{date_window}"
        return hashlib.sha256(key_str.encode()).hexdigest()[:32]
    
    def _check_idempotency(self, key: str) -> Optional[Receipt]:
        """Check if operation was already executed."""
        if key in self.idempotency_cache:
            cached = self.idempotency_cache[key]
            # Check if within window (30 days)
            executed_at = datetime.fromisoformat(cached['executed_at'])
            if datetime.now() - executed_at < timedelta(days=30):
                logger.info(f"Idempotency hit for key: {key}")
                return Receipt(**cached)
        return None
    
    def _calculate_plan_hash(self, plan_dict: Dict) -> str:
        """Calculate SHA-256 hash of plan."""
        plan_str = json.dumps(plan_dict, sort_keys=True)
        return hashlib.sha256(plan_str.encode()).hexdigest()
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _api_call(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict] = None,
        data: Optional[Dict] = None
    ) -> Dict:
        """Make API call to Meta Marketing API with retry logic."""
        url = f"{self.API_BASE}/{self.api_version}/{endpoint}"
        
        params = params or {}
        params['access_token'] = self.access_token
        
        try:
            if method == 'GET':
                response = requests.get(url, params=params, timeout=30)
            elif method == 'POST':
                response = requests.post(url, params=params, json=data, timeout=30)
            elif method == 'DELETE':
                response = requests.delete(url, params=params, timeout=30)
            else:
                raise ValueError(f"Unsupported method: {method}")
            
            response.raise_for_status()
            return response.json()
            
        except requests.exceptions.RequestException as e:
            logger.error(f"API call failed: {e}")
            raise
    
    # ==================== READ OPERATIONS ====================
    
    def snapshot(self, fields: Optional[List[str]] = None) -> Dict:
        """Get complete account structure snapshot.
        
        Args:
            fields: Specific fields to retrieve
            
        Returns:
            Dict with campaigns, adsets, ads structure
        """
        if fields is None:
            fields = ['id', 'name', 'status', 'objective', 'daily_budget', 'lifetime_budget']
        
        logger.info(f"Fetching snapshot for account: {self.ad_account_id}")
        
        # Get campaigns
        campaigns_resp = self._api_call(
            'GET',
            f"{self.ad_account_id}/campaigns",
            {'fields': ','.join(fields), 'limit': 1000}
        )
        campaigns = campaigns_resp.get('data', [])
        
        # Get adsets for each campaign
        for campaign in campaigns:
            adsets_resp = self._api_call(
                'GET',
                f"{campaign['id']}/adsets",
                {'fields': 'id,name,status,daily_budget,targeting', 'limit': 1000}
            )
            campaign['adsets'] = adsets_resp.get('data', [])
            
            # Get ads for each adset
            for adset in campaign['adsets']:
                ads_resp = self._api_call(
                    'GET',
                    f"{adset['id']}/ads",
                    {'fields': 'id,name,status,creative', 'limit': 1000}
                )
                adset['ads'] = ads_resp.get('data', [])
        
        snapshot = {
            'account_id': self.ad_account_id,
            'timestamp': datetime.now().isoformat(),
            'campaigns': campaigns,
            'summary': {
                'total_campaigns': len(campaigns),
                'total_adsets': sum(len(c.get('adsets', [])) for c in campaigns),
                'total_ads': sum(
                    sum(len(a.get('ads', [])) for a in c.get('adsets', []))
                    for c in campaigns
                )
            }
        }
        
        # Save snapshot
        snapshot_file = self.tenant_path / "memory" / f"snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(snapshot_file, 'w') as f:
            json.dump(snapshot, f, indent=2)
        
        logger.info(f"Snapshot saved: {snapshot_file}")
        return snapshot
    
    def insights(
        self,
        level: str = "ad",
        since: str = "7d",
        until: Optional[str] = None,
        fields: Optional[List[str]] = None,
        filters: Optional[List[Dict]] = None
    ) -> Dict:
        """Get performance insights.
        
        Args:
            level: Aggregation level (account, campaign, adset, ad)
            since: Start date (YYYY-MM-DD or relative like '7d')
            until: End date (defaults to today)
            fields: Metrics to retrieve
            filters: Additional filters
            
        Returns:
            Dict with insights data
        """
        if fields is None:
            fields = [
                'spend', 'impressions', 'clicks', 'ctr', 'cpc', 'cpm',
                'purchases', 'cost_per_action_type', 'roas', 'frequency'
            ]
        
        # Parse date range
        if until is None:
            until_date = datetime.now()
        else:
            until_date = datetime.strptime(until, '%Y-%m-%d')
        
        if since.endswith('d'):
            days = int(since[:-1])
            since_date = until_date - timedelta(days=days)
        else:
            since_date = datetime.strptime(since, '%Y-%m-%d')
        
        since_str = since_date.strftime('%Y-%m-%d')
        until_str = until_date.strftime('%Y-%m-%d')
        
        logger.info(f"Fetching insights: level={level}, since={since_str}, until={until_str}")
        
        # Build params
        params = {
            'fields': ','.join(fields),
            'time_range': json.dumps({'since': since_str, 'until': until_str}),
            'level': level,
            'limit': 1000
        }
        
        if filters:
            params['filtering'] = json.dumps(filters)
        
        # Get insights
        resp = self._api_call(
            'GET',
            f"{self.ad_account_id}/insights",
            params
        )
        
        insights = {
            'account_id': self.ad_account_id,
            'level': level,
            'time_range': {'since': since_str, 'until': until_str},
            'timestamp': datetime.now().isoformat(),
            'data': resp.get('data', []),
            'summary': self._summarize_insights(resp.get('data', []))
        }
        
        # Save insights
        insights_file = self.tenant_path / "memory" / f"insights_{level}_{datetime.now().strftime('%Y%m%d')}.json"
        with open(insights_file, 'w') as f:
            json.dump(insights, f, indent=2)
        
        return insights
    
    def _summarize_insights(self, data: List[Dict]) -> Dict:
        """Summarize insights data."""
        if not data:
            return {'count': 0}
        
        summary = {'count': len(data)}
        
        # Sum numeric fields
        numeric_fields = ['spend', 'impressions', 'clicks', 'purchases']
        for field in numeric_fields:
            total = sum(float(d.get(field, 0) or 0) for d in data)
            summary[f'total_{field}'] = round(total, 2)
        
        # Calculate averages
        if summary.get('total_impressions', 0) > 0:
            summary['avg_ctr'] = round(summary.get('total_clicks', 0) / summary['total_impressions'] * 100, 2)
        
        if summary.get('total_clicks', 0) > 0:
            summary['avg_cpc'] = round(summary.get('total_spend', 0) / summary['total_clicks'], 2)
        
        if summary.get('total_purchases', 0) > 0:
            summary['avg_cpa'] = round(summary.get('total_spend', 0) / summary['total_purchases'], 2)
        
        return summary
    
    # ==================== WRITE OPERATIONS (with planning) ====================
    
    def _calculate_budget_impact(
        self,
        operation_type: str,
        entity_type: str,
        payload: Dict,
        existing_entities: Optional[List[Dict]] = None
    ) -> BudgetImpact:
        """Calculate budget impact for a change."""
        daily_min = 0.0
        daily_max = 0.0
        affected_campaigns = 0
        affected_adsets = 0
        affected_ads = 0
        
        if operation_type == 'create':
            if entity_type == 'campaign':
                daily_budget = payload.get('daily_budget', 0)
                if daily_budget:
                    # Meta stores budget in cents
                    daily_min = daily_max = float(daily_budget) / 100
                affected_campaigns = 1
                
            elif entity_type == 'adset':
                daily_budget = payload.get('daily_budget', 0)
                if daily_budget:
                    daily_min = daily_max = float(daily_budget) / 100
                affected_adsets = 1
                
            elif entity_type == 'ad':
                # Ad cost comes from parent adset/campaign
                affected_ads = 1
        
        elif operation_type == 'update':
            # Calculate budget change
            if entity_type == 'adset' and 'daily_budget' in payload:
                new_budget = float(payload['daily_budget']) / 100
                # Would need existing budget for delta calculation
                daily_min = daily_max = new_budget
                affected_adsets = 1
        
        elif operation_type == 'pause':
            # Reduces spend to 0
            worst_case = "Spend stops immediately, no further costs incurred"
        
        duration_days = 7  # Default look-ahead
        total_min = daily_min * duration_days
        total_max = daily_max * duration_days
        
        worst_case = f"若全部素材表现差，{duration_days} 天最大亏损 ${total_max:.2f}"
        
        return BudgetImpact(
            estimated_daily_min=daily_min,
            estimated_daily_max=daily_max,
            duration_days=duration_days,
            total_exposure_range=[total_min, total_max],
            affected_campaigns=affected_campaigns,
            affected_adsets=affected_adsets,
            affected_ads=affected_ads,
            worst_case_scenario=worst_case,
            rollback_cost="暂停后剩余预算可回收，无额外费用"
        )
    
    def _generate_change_plan(
        self,
        operation_type: str,
        entity_type: str,
        summary: str,
        reason: str,
        payload: Dict,
        idempotency_key: str
    ) -> ChangePlan:
        """Generate a change plan."""
        plan_id = f"plan_{uuid.uuid4().hex[:16]}"
        
        budget_impact = self._calculate_budget_impact(
            operation_type, entity_type, payload
        )
        
        # Assess risk
        if operation_type in ['create', 'update'] and budget_impact.total_exposure_range[1] > 1000:
            risk = "HIGH - 预算影响超过 $1000"
        elif operation_type == 'pause':
            risk = "LOW - 仅停止投放，无额外成本"
        else:
            risk = "MEDIUM - 标准预算范围内的操作"
        
        plan = ChangePlan(
            plan_id=plan_id,
            plan_hash="",  # Will be set after dict conversion
            operation_type=operation_type,
            entity_type=entity_type,
            summary=summary,
            reason=reason,
            risk_assessment=risk,
            budget_impact=budget_impact,
            payload=payload,
            idempotency_key=idempotency_key,
            approval_required=True,  # Default to requiring approval
            created_at=datetime.now().isoformat(),
            tenant_id=self.tenant_id
        )
        
        # Calculate hash after creation
        plan_dict = plan.to_dict()
        plan_dict['plan_hash'] = self._calculate_plan_hash(plan_dict)
        plan.plan_hash = plan_dict['plan_hash']
        
        return plan
    
    def _save_change_plan(self, plan: ChangePlan) -> str:
        """Save change plan to file and return file path."""
        plan_file = self.tenant_path / "artifacts" / f"change_plan_{plan.plan_id}.json"
        with open(plan_file, 'w') as f:
            json.dump(plan.to_dict(), f, indent=2)
        return str(plan_file)
    
    def _save_approval(self, approval: ApprovalRecord) -> str:
        """Save approval record."""
        approval_file = self.tenant_path / "approvals" / f"approval_{approval.plan_id}.json"
        with open(approval_file, 'w') as f:
            json.dump(approval.to_dict(), f, indent=2)
        return str(approval_file)
    
    def _save_receipt(self, receipt: Receipt) -> str:
        """Save execution receipt."""
        receipt_file = self.tenant_path / "artifacts" / f"receipt_{receipt.receipt_id}.json"
        with open(receipt_file, 'w') as f:
            json.dump(receipt.to_dict(), f, indent=2)
        return str(receipt_file)
    
    # ==================== CAMPAIGN OPERATIONS ====================
    
    def plan_create_campaign(self, payload: Dict, reason: str = "New campaign creation") -> ChangePlan:
        """Generate change plan for creating a campaign."""
        summary = f"创建 Campaign: {payload.get('name', 'Unnamed')}"
        idempotency_key = self._generate_idempotency_key('create_campaign', payload)
        
        return self._generate_change_plan(
            operation_type='create',
            entity_type='campaign',
            summary=summary,
            reason=reason,
            payload=payload,
            idempotency_key=idempotency_key
        )
    
    def create_campaign(
        self,
        payload: Dict,
        idempotency_key: Optional[str] = None,
        approved: bool = False,
        dry_run: bool = False
    ) -> Receipt:
        """Create a new campaign.
        
        Args:
            payload: Campaign configuration
            idempotency_key: Unique key for idempotency
            approved: Whether operation is approved
            dry_run: If True, simulate without executing
            
        Returns:
            Receipt for the operation
        """
        if not idempotency_key:
            idempotency_key = self._generate_idempotency_key('create_campaign', payload)
        
        # Check idempotency
        existing = self._check_idempotency(idempotency_key)
        if existing:
            return existing
        
        if not approved:
            raise PermissionError("Campaign creation requires approval. Generate change plan first.")
        
        if dry_run:
            logger.info(f"[DRY RUN] Would create campaign: {payload.get('name')}")
            return Receipt(
                receipt_id=f"dry_{uuid.uuid4().hex[:16]}",
                plan_id="dry_run",
                idempotency_key=idempotency_key,
                idempotency_hit=False,
                status="dry_run",
                meta_request_ids=[],
                created_ids={'campaign': 'dry_run_id'},
                diff_applied=payload,
                executed_at=datetime.now().isoformat()
            )
        
        logger.info(f"Creating campaign: {payload.get('name')}")
        
        # Add account ID to payload
        payload['access_token'] = self.access_token
        
        # Create campaign
        resp = self._api_call(
            'POST',
            f"{self.ad_account_id}/campaigns",
            data=payload
        )
        
        receipt = Receipt(
            receipt_id=f"rcpt_{uuid.uuid4().hex[:16]}",
            plan_id=payload.get('plan_id', 'unknown'),
            idempotency_key=idempotency_key,
            idempotency_hit=False,
            status="success" if 'id' in resp else "failed",
            meta_request_ids=[resp.get('id', 'unknown')],
            created_ids={'campaign': resp.get('id')},
            diff_applied=payload,
            executed_at=datetime.now().isoformat(),
            error_message=resp.get('error', {}).get('message') if 'error' in resp else None
        )
        
        # Save receipt and update cache
        self._save_receipt(receipt)
        self.idempotency_cache[idempotency_key] = receipt.to_dict()
        self._save_idempotency_cache()
        
        logger.info(f"Campaign created: {resp.get('id')}")
        return receipt
    
    # ==================== ADSET OPERATIONS ====================
    
    def plan_create_adset(self, campaign_id: str, payload: Dict, reason: str = "New adset creation") -> ChangePlan:
        """Generate change plan for creating an ad set."""
        summary = f"创建 AdSet: {payload.get('name', 'Unnamed')} (Campaign: {campaign_id})"
        payload['campaign_id'] = campaign_id
        idempotency_key = self._generate_idempotency_key('create_adset', payload)
        
        return self._generate_change_plan(
            operation_type='create',
            entity_type='adset',
            summary=summary,
            reason=reason,
            payload=payload,
            idempotency_key=idempotency_key
        )
    
    def create_adset(
        self,
        payload: Dict,
        idempotency_key: Optional[str] = None,
        approved: bool = False,
        dry_run: bool = False
    ) -> Receipt:
        """Create a new ad set."""
        if not idempotency_key:
            idempotency_key = self._generate_idempotency_key('create_adset', payload)
        
        existing = self._check_idempotency(idempotency_key)
        if existing:
            return existing
        
        if not approved:
            raise PermissionError("AdSet creation requires approval.")
        
        if dry_run:
            return Receipt(
                receipt_id=f"dry_{uuid.uuid4().hex[:16]}",
                plan_id="dry_run",
                idempotency_key=idempotency_key,
                idempotency_hit=False,
                status="dry_run",
                meta_request_ids=[],
                created_ids={'adset': 'dry_run_id'},
                diff_applied=payload,
                executed_at=datetime.now().isoformat()
            )
        
        logger.info(f"Creating adset: {payload.get('name')}")
        
        resp = self._api_call(
            'POST',
            f"{self.ad_account_id}/adsets",
            data=payload
        )
        
        receipt = Receipt(
            receipt_id=f"rcpt_{uuid.uuid4().hex[:16]}",
            plan_id=payload.get('plan_id', 'unknown'),
            idempotency_key=idempotency_key,
            idempotency_hit=False,
            status="success" if 'id' in resp else "failed",
            meta_request_ids=[resp.get('id', 'unknown')],
            created_ids={'adset': resp.get('id')},
            diff_applied=payload,
            executed_at=datetime.now().isoformat(),
            error_message=resp.get('error', {}).get('message') if 'error' in resp else None
        )
        
        self._save_receipt(receipt)
        self.idempotency_cache[idempotency_key] = receipt.to_dict()
        self._save_idempotency_cache()
        
        return receipt
    
    # ==================== AD OPERATIONS ====================
    
    def plan_create_ad(self, adset_id: str, payload: Dict, reason: str = "New ad creation") -> ChangePlan:
        """Generate change plan for creating an ad."""
        summary = f"创建 Ad: {payload.get('name', 'Unnamed')} (AdSet: {adset_id})"
        payload['adset_id'] = adset_id
        idempotency_key = self._generate_idempotency_key('create_ad', payload)
        
        return self._generate_change_plan(
            operation_type='create',
            entity_type='ad',
            summary=summary,
            reason=reason,
            payload=payload,
            idempotency_key=idempotency_key
        )
    
    def create_ad(
        self,
        payload: Dict,
        idempotency_key: Optional[str] = None,
        approved: bool = False,
        dry_run: bool = False
    ) -> Receipt:
        """Create a new ad."""
        if not idempotency_key:
            idempotency_key = self._generate_idempotency_key('create_ad', payload)
        
        existing = self._check_idempotency(idempotency_key)
        if existing:
            return existing
        
        if not approved:
            raise PermissionError("Ad creation requires approval.")
        
        if dry_run:
            return Receipt(
                receipt_id=f"dry_{uuid.uuid4().hex[:16]}",
                plan_id="dry_run",
                idempotency_key=idempotency_key,
                idempotency_hit=False,
                status="dry_run",
                meta_request_ids=[],
                created_ids={'ad': 'dry_run_id'},
                diff_applied=payload,
                executed_at=datetime.now().isoformat()
            )
        
        logger.info(f"Creating ad: {payload.get('name')}")
        
        resp = self._api_call(
            'POST',
            f"{self.ad_account_id}/ads",
            data=payload
        )
        
        receipt = Receipt(
            receipt_id=f"rcpt_{uuid.uuid4().hex[:16]}",
            plan_id=payload.get('plan_id', 'unknown'),
            idempotency_key=idempotency_key,
            idempotency_hit=False,
            status="success" if 'id' in resp else "failed",
            meta_request_ids=[resp.get('id', 'unknown')],
            created_ids={'ad': resp.get('id')},
            diff_applied=payload,
            executed_at=datetime.now().isoformat(),
            error_message=resp.get('error', {}).get('message') if 'error' in resp else None
        )
        
        self._save_receipt(receipt)
        self.idempotency_cache[idempotency_key] = receipt.to_dict()
        self._save_idempotency_cache()
        
        return receipt
    
    # ==================== UPDATE & PAUSE OPERATIONS ====================
    
    def plan_pause(self, entity_type: str, entity_id: str, reason: str) -> ChangePlan:
        """Generate change plan for pausing an entity."""
        summary = f"暂停 {entity_type.upper()}: {entity_id}"
        payload = {
            'entity_type': entity_type,
            'entity_id': entity_id,
            'status': 'PAUSED'
        }
        idempotency_key = self._generate_idempotency_key(f'pause_{entity_type}', payload)
        
        return self._generate_change_plan(
            operation_type='pause',
            entity_type=entity_type,
            summary=summary,
            reason=reason,
            payload=payload,
            idempotency_key=idempotency_key
        )
    
    def pause(
        self,
        entity_type: str,
        entity_id: str,
        reason: str = "",
        idempotency_key: Optional[str] = None,
        approved: bool = False,
        dry_run: bool = False
    ) -> Receipt:
        """Pause an entity (campaign, adset, or ad)."""
        if not idempotency_key:
            payload = {'entity_type': entity_type, 'entity_id': entity_id}
            idempotency_key = self._generate_idempotency_key(f'pause_{entity_type}', payload)
        
        existing = self._check_idempotency(idempotency_key)
        if existing:
            return existing
        
        if not approved:
            raise PermissionError("Pause operation requires approval.")
        
        if dry_run:
            return Receipt(
                receipt_id=f"dry_{uuid.uuid4().hex[:16]}",
                plan_id="dry_run",
                idempotency_key=idempotency_key,
                idempotency_hit=False,
                status="dry_run",
                meta_request_ids=[],
                created_ids={},
                diff_applied={'status': 'PAUSED'},
                executed_at=datetime.now().isoformat()
            )
        
        logger.info(f"Pausing {entity_type}: {entity_id}")
        
        resp = self._api_call(
            'POST',
            entity_id,
            data={'status': 'PAUSED'}
        )
        
        receipt = Receipt(
            receipt_id=f"rcpt_{uuid.uuid4().hex[:16]}",
            plan_id="unknown",
            idempotency_key=idempotency_key,
            idempotency_hit=False,
            status="success" if 'success' in resp else "failed",
            meta_request_ids=[entity_id],
            created_ids={},
            diff_applied={'status': 'PAUSED', 'reason': reason},
            executed_at=datetime.now().isoformat(),
            error_message=resp.get('error', {}).get('message') if 'error' in resp else None
        )
        
        self._save_receipt(receipt)
        self.idempotency_cache[idempotency_key] = receipt.to_dict()
        self._save_idempotency_cache()
        
        return receipt
    
    def plan_update(self, entity_type: str, entity_id: str, changes: Dict, reason: str) -> ChangePlan:
        """Generate change plan for updating an entity."""
        summary = f"更新 {entity_type.upper()}: {entity_id}"
        payload = {
            'entity_type': entity_type,
            'entity_id': entity_id,
            'changes': changes
        }
        idempotency_key = self._generate_idempotency_key(f'update_{entity_type}', payload)
        
        return self._generate_change_plan(
            operation_type='update',
            entity_type=entity_type,
            summary=summary,
            reason=reason,
            payload=payload,
            idempotency_key=idempotency_key
        )
    
    def update(
        self,
        entity_type: str,
        entity_id: str,
        changes: Dict,
        reason: str = "",
        idempotency_key: Optional[str] = None,
        approved: bool = False,
        dry_run: bool = False
    ) -> Receipt:
        """Update an entity."""
        if not idempotency_key:
            payload = {'entity_type': entity_type, 'entity_id': entity_id, 'changes': changes}
            idempotency_key = self._generate_idempotency_key(f'update_{entity_type}', payload)
        
        existing = self._check_idempotency(idempotency_key)
        if existing:
            return existing
        
        if not approved:
            raise PermissionError("Update operation requires approval.")
        
        if dry_run:
            return Receipt(
                receipt_id=f"dry_{uuid.uuid4().hex[:16]}",
                plan_id="dry_run",
                idempotency_key=idempotency_key,
                idempotency_hit=False,
                status="dry_run",
                meta_request_ids=[],
                created_ids={},
                diff_applied=changes,
                executed_at=datetime.now().isoformat()
            )
        
        logger.info(f"Updating {entity_type}: {entity_id}")
        
        resp = self._api_call(
            'POST',
            entity_id,
            data=changes
        )
        
        receipt = Receipt(
            receipt_id=f"rcpt_{uuid.uuid4().hex[:16]}",
            plan_id="unknown",
            idempotency_key=idempotency_key,
            idempotency_hit=False,
            status="success" if 'success' in resp else "failed",
            meta_request_ids=[entity_id],
            created_ids={},
            diff_applied=changes,
            executed_at=datetime.now().isoformat(),
            error_message=resp.get('error', {}).get('message') if 'error' in resp else None
        )
        
        self._save_receipt(receipt)
        self.idempotency_cache[idempotency_key] = receipt.to_dict()
        self._save_idempotency_cache()
        
        return receipt


# ==================== CLI INTERFACE ====================

def main():
    """CLI entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Meta Ads Operations CLI')
    parser.add_argument('--tenant', default='default', help='Tenant ID')
    parser.add_argument('--config', help='Config file path')
    
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Snapshot command
    snapshot_parser = subparsers.add_parser('snapshot', help='Get account snapshot')
    snapshot_parser.add_argument('--account', help='Ad account ID')
    
    # Insights command
    insights_parser = subparsers.add_parser('insights', help='Get insights')
    insights_parser.add_argument('--level', default='ad', choices=['account', 'campaign', 'adset', 'ad'])
    insights_parser.add_argument('--since', default='7d', help='Start date or relative time')
    insights_parser.add_argument('--fields', default='spend,impressions,clicks', help='Comma-separated fields')
    
    # Create command
    create_parser = subparsers.add_parser('create', help='Create entity')
    create_parser.add_argument('entity', choices=['campaign', 'adset', 'ad'])
    create_parser.add_argument('--file', '-f', required=True, help='JSON payload file')
    create_parser.add_argument('--dry-run', action='store_true', help='Dry run mode')
    create_parser.add_argument('--execute', action='store_true', help='Execute (requires approval)')
    create_parser.add_argument('--idempotency-key', help='Idempotency key')
    
    # Pause command
    pause_parser = subparsers.add_parser('pause', help='Pause entity')
    pause_parser.add_argument('entity', choices=['campaign', 'adset', 'ad'])
    pause_parser.add_argument('id', help='Entity ID')
    pause_parser.add_argument('--reason', default='', help='Reason for pause')
    pause_parser.add_argument('--dry-run', action='store_true')
    pause_parser.add_argument('--execute', action='store_true')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    # Initialize
    ops = MetaAdsOps(tenant_id=args.tenant, config_path=args.config)
    
    if args.command == 'snapshot':
        snapshot = ops.snapshot()
        print(json.dumps(snapshot['summary'], indent=2))
    
    elif args.command == 'insights':
        fields = args.fields.split(',')
        insights = ops.insights(level=args.level, since=args.since, fields=fields)
        print(json.dumps(insights['summary'], indent=2))
    
    elif args.command == 'create':
        with open(args.file, 'r') as f:
            payload = json.load(f)
        
        if args.entity == 'campaign':
            if not args.execute:
                plan = ops.plan_create_campaign(payload)
                ops._save_change_plan(plan)
                print(f"Change Plan Generated:")
                print(f"  Plan ID: {plan.plan_id}")
                print(f"  Summary: {plan.summary}")
                print(f"  Budget Impact: ${plan.budget_impact.total_exposure_range[0]:.2f} - ${plan.budget_impact.total_exposure_range[1]:.2f}")
                print(f"  Plan Hash: {plan.plan_hash}")
                print(f"\nApprove with: --execute --idempotency-key {plan.idempotency_key}")
            else:
                receipt = ops.create_campaign(
                    payload,
                    idempotency_key=args.idempotency_key,
                    approved=True,
                    dry_run=args.dry_run
                )
                print(f"Receipt: {json.dumps(receipt.to_dict(), indent=2)}")
    
    elif args.command == 'pause':
        if not args.execute:
            plan = ops.plan_pause(args.entity, args.id, args.reason)
            ops._save_change_plan(plan)
            print(f"Change Plan Generated:")
            print(f"  Plan ID: {plan.plan_id}")
            print(f"  Summary: {plan.summary}")
            print(f"  Risk: {plan.risk_assessment}")
            print(f"\nApprove with: --execute --idempotency-key {plan.idempotency_key}")
        else:
            receipt = ops.pause(
                args.entity,
                args.id,
                args.reason,
                idempotency_key=args.idempotency_key,
                approved=True,
                dry_run=args.dry_run
            )
            print(f"Receipt: {json.dumps(receipt.to_dict(), indent=2)}")


if __name__ == '__main__':
    main()
