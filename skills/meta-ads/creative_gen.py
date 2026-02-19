#!/usr/bin/env python3
"""
Creative Generation - MiniMax 2.5 图像生成 + 文案生成
"""

import os
import json
import logging
import base64
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict
from pathlib import Path
import requests
from datetime import datetime

logger = logging.getLogger('creative_gen')


@dataclass
class CreativePack:
    """创意包：文案 + 图像"""
    angle_id: str
    angle_name: str
    headline: str
    primary_text: str
    description: str
    call_to_action: str
    image_paths: List[str]
    
    def to_dict(self) -> Dict:
        return asdict(self)


class CreativeGenerator:
    """创意生成器：图像 + 文案"""
    
    DEFAULT_PROMPT_TEMPLATE = """
Product: {product_name}
Category: {category}
Selling Points: {selling_points}
Target Audience: {target_audience}
Tone: {tone}
Angle: {angle}

Generate a compelling Facebook/Instagram ad with:
1. Attention-grabbing headline (max 40 chars)
2. Engaging primary text (max 125 chars for preview)
3. Short description
4. Call-to-action button text
5. Image generation prompt for {platform}

Output in JSON format with keys: headline, primary_text, description, cta, image_prompt
"""
    
    def __init__(
        self,
        tenant_id: str = "default",
        minimax_api_key: Optional[str] = None,
        openai_api_key: Optional[str] = None,
        config_path: Optional[str] = None
    ):
        self.tenant_id = tenant_id
        
        # Load config
        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        else:
            self.config = {}
        
        # API keys
        self.minimax_key = (
            minimax_api_key or 
            os.getenv('MINIMAX_API_KEY') or
            self.config.get('minimax', {}).get('api_key')
        )
        self.openai_key = (
            openai_api_key or
            os.getenv('OPENAI_API_KEY') or
            self.config.get('openai', {}).get('api_key')
        )
        
        self.minimax_base = self.config.get('minimax', {}).get(
            'base_url', 
            'https://api.minimaxi.chat'
        )
        
        # Tenant paths
        tenants_root = self.config.get('tenants', {}).get('root_path', './tenants')
        self.tenant_path = Path(tenants_root) / tenant_id
        self.creative_dir = self.tenant_path / "artifacts" / "creatives"
        self.creative_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"CreativeGenerator initialized for tenant: {tenant_id}")
    
    def generate_from_brief(
        self,
        brief: Dict,
        num_angles: int = 2,
        images_per_angle: int = 2
    ) -> List[CreativePack]:
        """从brief生成完整创意包"""
        logger.info(f"Generating creatives for: {brief.get('product', {}).get('name')}")
        
        # Generate messaging angles
        angles = self._generate_messaging_angles(brief, num_angles)
        
        creatives = []
        for i, angle in enumerate(angles):
            logger.info(f"Generating angle {i+1}/{len(angles)}: {angle['name']}")
            
            # Generate copy
            copy = self._generate_copy(brief, angle)
            
            # Generate images
            image_paths = self._generate_images(
                brief, 
                angle, 
                copy.get('image_prompt', ''),
                images_per_angle
            )
            
            creative = CreativePack(
                angle_id=f"angle_{i+1}",
                angle_name=angle['name'],
                headline=copy.get('headline', ''),
                primary_text=copy.get('primary_text', ''),
                description=copy.get('description', ''),
                call_to_action=copy.get('cta', 'Shop Now'),
                image_paths=image_paths
            )
            creatives.append(creative)
            
            # Save creative
            self._save_creative(creative)
        
        # Generate manifest
        self._generate_manifest(brief, creatives)
        
        return creatives
    
    def _generate_messaging_angles(self, brief: Dict, num_angles: int) -> List[Dict]:
        """生成营销角度"""
        product = brief.get('product', {})
        selling_points = product.get('selling_points', [])
        
        # Default angles if no LLM available
        default_angles = [
            {
                'name': 'Problem-Solution',
                'focus': 'Solve a specific pain point',
                'hook': f"Tired of {product.get('category')} that don't deliver?"
            },
            {
                'name': 'Social Proof',
                'focus': 'What others are saying',
                'hook': f"Join thousands loving {product.get('name')}"
            },
            {
                'name': 'Urgency/Scarcity',
                'focus': 'Limited time offer',
                'hook': "Don't miss out on this exclusive deal"
            },
            {
                'name': 'Value Proposition',
                'focus': 'Best value for money',
                'hook': f"Premium quality at an unbeatable price"
            }
        ]
        
        # Try to use selling points from brief
        if selling_points and len(selling_points) >= num_angles:
            angles = []
            for i in range(num_angles):
                angles.append({
                    'name': f'Angle_{i+1}',
                    'focus': selling_points[i],
                    'hook': f"Discover {selling_points[i]}"
                })
            return angles[:num_angles]
        
        return default_angles[:num_angles]
    
    def _generate_copy(self, brief: Dict, angle: Dict) -> Dict:
        """生成广告文案"""
        product = brief.get('product', {})
        goals = brief.get('goals', {})
        creative = brief.get('creative', {})
        
        # Build prompt
        prompt = self.DEFAULT_PROMPT_TEMPLATE.format(
            product_name=product.get('name', ''),
            category=product.get('category', ''),
            selling_points=', '.join(product.get('selling_points', [])),
            target_audience=', '.join(brief.get('targeting', {}).get('countries', [])),
            tone=creative.get('tone', 'professional'),
            angle=angle['focus'],
            platform='Facebook'
        )
        
        # Try to call LLM if available
        if self.openai_key:
            try:
                return self._call_llm_for_copy(prompt)
            except Exception as e:
                logger.warning(f"LLM call failed: {e}, using template")
        
        # Fallback to template-based generation
        return self._generate_copy_template(product, angle, goals)
    
    def _call_llm_for_copy(self, prompt: str) -> Dict:
        """调用LLM生成文案"""
        response = requests.post(
            'https://api.openai.com/v1/chat/completions',
            headers={
                'Authorization': f'Bearer {self.openai_key}',
                'Content-Type': 'application/json'
            },
            json={
                'model': 'gpt-4',
                'messages': [
                    {'role': 'system', 'content': 'You are an expert Facebook ad copywriter. Output valid JSON only.'},
                    {'role': 'user', 'content': prompt}
                ],
                'temperature': 0.7
            },
            timeout=30
        )
        response.raise_for_status()
        
        content = response.json()['choices'][0]['message']['content']
        return json.loads(content)
    
    def _generate_copy_template(
        self, 
        product: Dict, 
        angle: Dict,
        goals: Dict
    ) -> Dict:
        """模板生成文案（fallback）"""
        price = product.get('price_usd', 0)
        name = product.get('name', 'This Product')
        
        return {
            'headline': f"{name} - Shop Now!"[:40],
            'primary_text': angle['hook'][:125],
            'description': f"Starting at ${price}" if price else "Limited time offer",
            'cta': 'Shop Now' if goals.get('objective') == 'SALES' else 'Learn More',
            'image_prompt': f"Product photo of {name}, professional lighting, e-commerce style, clean background"
        }
    
    def _generate_images(
        self, 
        brief: Dict, 
        angle: Dict,
        prompt: str,
        num_images: int
    ) -> List[str]:
        """生成图像"""
        if not self.minimax_key:
            logger.warning("No MiniMax API key, skipping image generation")
            return []
        
        image_paths = []
        for i in range(num_images):
            try:
                image_path = self._call_minimax(
                    prompt,
                    f"{brief.get('product', {}).get('name', 'product').replace(' ', '_')}_{angle['name']}_{i+1}"
                )
                if image_path:
                    image_paths.append(image_path)
            except Exception as e:
                logger.error(f"Image generation failed: {e}")
        
        return image_paths
    
    def _call_minimax(self, prompt: str, filename: str) -> Optional[str]:
        """调用MiniMax API生成图像"""
        url = f"{self.minimax_base}/v1/image_generation"
        
        headers = {
            'Authorization': f'Bearer {self.minimax_key}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'model': 'minimax-image-01',
            'prompt': prompt,
            'n': 1,
            'size': '1024x1024',
            'quality': 'standard'
        }
        
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        response.raise_for_status()
        
        result = response.json()
        
        if 'data' in result and len(result['data']) > 0:
            # Save image
            image_data = base64.b64decode(result['data'][0]['b64_json'])
            image_path = self.creative_dir / f"{filename}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            
            with open(image_path, 'wb') as f:
                f.write(image_data)
            
            logger.info(f"Image saved: {image_path}")
            return str(image_path)
        
        return None
    
    def _save_creative(self, creative: CreativePack):
        """保存单个创意"""
        filepath = self.creative_dir / f"creative_{creative.angle_id}.json"
        with open(filepath, 'w') as f:
            json.dump(creative.to_dict(), f, indent=2)
    
    def _generate_manifest(self, brief: Dict, creatives: List[CreativePack]):
        """生成创意清单"""
        manifest = {
            'brief_id': brief.get('brief_id'),
            'generated_at': datetime.now().isoformat(),
            'product': brief.get('product', {}).get('name'),
            'total_creatives': len(creatives),
            'total_images': sum(len(c.image_paths) for c in creatives),
            'creatives': [c.to_dict() for c in creatives]
        }
        
        manifest_path = self.creative_dir / 'creative_manifest.json'
        with open(manifest_path, 'w') as f:
            json.dump(manifest, f, indent=2)
        
        logger.info(f"Manifest saved: {manifest_path}")


def main():
    """CLI for creative generation"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Creative Generator CLI')
    parser.add_argument('--tenant', default='default')
    parser.add_argument('--brief-file', required=True)
    parser.add_argument('--angles', type=int, default=2)
    parser.add_argument('--images-per-angle', type=int, default=2)
    parser.add_argument('--config')
    
    args = parser.parse_args()
    
    # Load brief
    with open(args.brief_file, 'r') as f:
        brief = json.load(f)
    
    # Generate
    gen = CreativeGenerator(
        tenant_id=args.tenant,
        config_path=args.config
    )
    
    creatives = gen.generate_from_brief(
        brief,
        num_angles=args.angles,
        images_per_angle=args.images_per_angle
    )
    
    print(f"Generated {len(creatives)} creative angles")
    for c in creatives:
        print(f"\n{c.angle_name}:")
        print(f"  Headline: {c.headline}")
        print(f"  Images: {len(c.image_paths)}")


if __name__ == '__main__':
    main()
