#!/usr/bin/env python3
"""
Web Research - 竞品调研与市场分析
"""

import os
import json
import logging
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict
from pathlib import Path
from datetime import datetime
import re

# Try to import web_fetch from OpenClaw
try:
    from web_fetch import fetch_and_extract
    HAS_WEB_FETCH = True
except ImportError:
    HAS_WEB_FETCH = False
    logger = logging.getLogger('web_research')
    logger.warning("web_fetch not available, using mock data")

logger = logging.getLogger('web_research')


@dataclass
class CompetitorAd:
    """竞品广告分析"""
    platform: str
    advertiser: str
    headline: str
    body_text: str
    visual_description: str
    cta: str
    angle: str
    strengths: List[str]


@dataclass  
class ResearchReport:
    """调研报告"""
    query: str
    timestamp: str
    competitors: List[Dict]
    messaging_angles: List[Dict]
    market_insights: Dict
    risks: List[str]
    sources: List[str]


class WebResearcher:
    """网络调研器"""
    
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
        self.research_dir = self.tenant_path / "artifacts" / "research"
        self.research_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"WebResearcher initialized for tenant: {tenant_id}")
    
    def research_from_brief(self, brief: Dict) -> ResearchReport:
        """基于brief进行全面调研"""
        product = brief.get('product', {})
        category = product.get('category', '')
        
        logger.info(f"Researching category: {category}")
        
        # Build search queries
        queries = [
            f"{product.get('name', '')} facebook ads examples",
            f"{category} advertising best practices 2026",
            f"{category} competitors marketing strategy"
        ]
        
        # Mock research results (in production, use web_search + web_fetch)
        competitors = self._analyze_competitors(category)
        angles = self._extract_messaging_angles(product, competitors)
        insights = self._generate_market_insights(category, product)
        risks = self._identify_risks(brief)
        
        report = ResearchReport(
            query=category,
            timestamp=datetime.now().isoformat(),
            competitors=competitors,
            messaging_angles=angles,
            market_insights=insights,
            risks=risks,
            sources=[]
        )
        
        self._save_report(report)
        return report
    
    def _analyze_competitors(self, category: str) -> List[Dict]:
        """分析竞品"""
        # In production: scrape Facebook Ad Library, similarweb, etc.
        # For now: return category-specific templates
        
        templates = {
            'electronics': [
                {
                    'name': 'TechBrand Pro',
                    'angle': 'Premium Quality',
                    'headline_pattern': 'The Ultimate {product} Experience',
                    'visual_style': 'Clean product shots with lifestyle context',
                    'strengths': ['Strong brand recognition', 'Quality-focused messaging']
                },
                {
                    'name': 'BudgetTech',
                    'angle': 'Value for Money',
                    'headline_pattern': 'Save {percent}% on {product}',
                    'visual_style': 'Price comparison graphics',
                    'strengths': ['Clear value proposition', 'Urgency tactics']
                }
            ],
            'fashion': [
                {
                    'name': 'StyleCo',
                    'angle': 'Trend-Setting',
                    'headline_pattern': 'This Season\'s Must-Have',
                    'visual_style': 'Lifestyle photography with models',
                    'strengths': ['Aspirational imagery', 'Social proof focus']
                }
            ],
            'default': [
                {
                    'name': 'Market Leader',
                    'angle': 'Trust & Authority',
                    'headline_pattern': '#1 Rated {product}',
                    'visual_style': 'Professional, trustworthy',
                    'strengths': ['Authority positioning', 'Review focus']
                }
            ]
        }
        
        return templates.get(category, templates['default'])
    
    def _extract_messaging_angles(
        self, 
        product: Dict, 
        competitors: List[Dict]
    ) -> List[Dict]:
        """提取可复用的营销角度"""
        selling_points = product.get('selling_points', [])
        
        angles = []
        
        # Based on selling points
        for i, point in enumerate(selling_points[:3]):
            angles.append({
                'id': f'angle_{i+1}',
                'name': f'{point} Focus',
                'hook_template': f'Discover the {point} difference',
                'emotional_trigger': 'Aspiration' if i == 0 else 'Trust',
                'best_for': 'Cold audience' if i == 0 else 'Retargeting'
            })
        
        # Based on competitors
        for comp in competitors[:2]:
            angles.append({
                'id': f'comp_angle_{comp["name"]}',
                'name': f'Counter-{comp["angle"]}',
                'hook_template': f'Why pay more for {product.get("category")}?',
                'emotional_trigger': 'Value',
                'best_for': 'Price-conscious buyers'
            })
        
        return angles
    
    def _generate_market_insights(self, category: str, product: Dict) -> Dict:
        """生成市场洞察"""
        price = product.get('price_usd', 0)
        
        return {
            'category': category,
            'price_positioning': self._analyze_price_position(price, category),
            'seasonality': self._get_seasonality(category),
            'audience_insights': {
                'primary_demographic': '25-45, urban, middle-income',
                'purchase_motivators': ['Quality', 'Convenience', 'Value'],
                'objections': ['Price', 'Trust', 'Need validation']
            },
            'competitive_landscape': {
                'market_maturity': 'Mature' if category in ['electronics', 'fashion'] else 'Growing',
                'barrier_to_entry': 'Medium',
                'differentiation_opportunity': product.get('selling_points', ['Innovation'])[0]
            }
        }
    
    def _analyze_price_position(self, price: float, category: str) -> str:
        """分析价格定位"""
        category_averages = {
            'electronics': 150,
            'fashion': 75,
            'home': 120,
            'default': 100
        }
        
        avg = category_averages.get(category, category_averages['default'])
        
        if price > avg * 1.5:
            return 'Premium'
        elif price < avg * 0.7:
            return 'Budget'
        return 'Mid-market'
    
    def _get_seasonality(self, category: str) -> Dict:
        """获取季节性信息"""
        seasonal_patterns = {
            'electronics': {
                'peak_months': [11, 12, 1],  # Holiday, CES
                'low_months': [2, 3],
                'events': ['Black Friday', 'Holiday', 'Back to School']
            },
            'fashion': {
                'peak_months': [3, 4, 9, 10],  # Season changes
                'low_months': [1, 6],
                'events': ['Spring Fashion', 'Fall Fashion']
            },
            'default': {
                'peak_months': [11, 12],
                'low_months': [1, 2],
                'events': ['Holiday Season']
            }
        }
        
        return seasonal_patterns.get(category, seasonal_patterns['default'])
    
    def _identify_risks(self, brief: Dict) -> List[str]:
        """识别合规和市场风险"""
        risks = []
        product = brief.get('product', {})
        compliance = brief.get('compliance', {})
        
        # Check for special ad categories
        if compliance.get('special_ad_categories'):
            risks.append(f"Special ad category restrictions: {compliance['special_ad_categories']}")
        
        # Check for pricing claims
        if product.get('price_usd', 0) == 0:
            risks.append("No price specified - may affect ad approval")
        
        # Check for restricted content
        forbidden = brief.get('creative', {}).get('forbidden_words', [])
        if forbidden:
            risks.append(f"Avoid terms: {', '.join(forbidden)}")
        
        # Platform-specific risks
        risks.append("Ensure all claims are substantiated")
        risks.append("Check image text ratio < 20%")
        
        return risks
    
    def _save_report(self, report: ResearchReport):
        """保存调研报告"""
        filepath = self.research_dir / f"research_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(filepath, 'w') as f:
            json.dump(asdict(report), f, indent=2)
        
        logger.info(f"Research report saved: {filepath}")
    
    def generate_messaging_json(self, report: ResearchReport, brief: Dict) -> str:
        """生成可直接用于创意生成的messaging_angles.json"""
        messaging = {
            'brief_id': brief.get('brief_id'),
            'generated_from_research': report.timestamp,
            'angles': report.messaging_angles,
            'competitor_insights': [
                {
                    'competitor': c['name'],
                    'angle': c['angle'],
                    'to_beat': c['strengths']
                }
                for c in report.competitors
            ]
        }
        
        filepath = self.research_dir / 'messaging_angles.json'
        with open(filepath, 'w') as f:
            json.dump(messaging, f, indent=2)
        
        return str(filepath)


def main():
    """CLI for web research"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Web Research CLI')
    parser.add_argument('--tenant', default='default')
    parser.add_argument('--brief-file', required=True)
    parser.add_argument('--config')
    
    args = parser.parse_args()
    
    with open(args.brief_file, 'r') as f:
        brief = json.load(f)
    
    researcher = WebResearcher(
        tenant_id=args.tenant,
        config_path=args.config
    )
    
    report = researcher.research_from_brief(brief)
    
    print(f"Research Report Generated")
    print(f"  Competitors analyzed: {len(report.competitors)}")
    print(f"  Messaging angles: {len(report.messaging_angles)}")
    print(f"  Risks identified: {len(report.risks)}")
    
    # Generate messaging JSON
    messaging_path = researcher.generate_messaging_json(report, brief)
    print(f"\nMessaging JSON: {messaging_path}")


if __name__ == '__main__':
    main()
