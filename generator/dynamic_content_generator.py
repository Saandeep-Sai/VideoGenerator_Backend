"""
Dynamic Content Generator for YouTube Shorts
Generates trending topics, titles, and tags using Gemini AI
"""

import logging
import random
import json
import os
import re
from pathlib import Path
from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple, Optional, Set

logger = logging.getLogger(__name__)

class DynamicContentGenerator:
    """Generate trending topics and metadata for YouTube Shorts using Gemini AI"""
    
    def __init__(self, gemini_api_key: str = None, history_file: str = "youtube_shorts_history.json"):
        """
        Initialize content generator with Gemini.
        
        Args:
            gemini_api_key: Gemini API key (optional, loads from env if not provided)
            history_file: Path to topic history JSON file
        """
        self.history_file = Path(history_file)
        from generator.model_config import GEMINI_MODELS
        self.gemini_models = list(GEMINI_MODELS)
        self.current_model_index = 0
        self.current_key_index = 0
        
        # Initialize Gemini clients — load ALL keys
        try:
            from google import genai
            
            self.gemini_api_keys = []
            # Primary key (explicit or env)
            primary = gemini_api_key or os.getenv('GEMINI_API_KEY')
            if primary:
                self.gemini_api_keys.append(primary)
            # Load numbered backup keys
            for i in range(2, 10):
                key = os.getenv(f'GEMINI_API_KEY_{i}')
                if key:
                    self.gemini_api_keys.append(key)
            
            if not self.gemini_api_keys:
                raise ValueError("No GEMINI_API_KEY found in environment")
            
            self.gemini_clients = [genai.Client(api_key=k) for k in self.gemini_api_keys]
            self.gemini_client = self.gemini_clients[0]
            
            logger.info(f"✅ Dynamic Content Generator initialized with {len(self.gemini_clients)} key(s)")
            logger.info(f"📝 Topic Generation Models: {', '.join(self.gemini_models)}")
        except ImportError:
            logger.error("❌ google-genai not installed. Run: pip install google-genai")
            raise
        except Exception as e:
            logger.error(f"❌ Failed to initialize Gemini client: {e}")
            raise
    
    def load_topic_history(self) -> Dict[str, str]:
        """Load topic history from file"""
        if self.history_file.exists():
            try:
                with open(self.history_file, "r") as f:
                    return json.load(f)
            except (json.JSONDecodeError, FileNotFoundError):
                logger.warning("⚠️ Corrupted history file, starting fresh")
                return {}
        return {}
    
    def get_used_topics(self, days: int = 30) -> Set[str]:
        """Get set of topics used in the last N days (normalized for comparison)"""
        history = self.load_topic_history()
        cutoff = datetime.now() - timedelta(days=days)
        
        used_topics = set()
        for topic, last_used_str in history.items():
            try:
                last_used = datetime.fromisoformat(last_used_str)
                if last_used > cutoff:
                    # Normalize topic for comparison (lowercase, strip)
                    used_topics.add(self._normalize_topic(topic))
            except (ValueError, TypeError):
                pass
        
        logger.info(f"📊 Found {len(used_topics)} topics used in last {days} days")
        return used_topics
    
    def _normalize_topic(self, topic: str) -> str:
        """Normalize topic string for comparison"""
        return topic.lower().strip().replace('"', '').replace("'", "")
    
    def _call_gemini_with_rotation(self, prompt: str, temperature: float = 0.7, max_tokens: int = 2048) -> str:
        """Call Gemini with model-first rotation on 503/timeout/404 and key-first on 429/quota.

        Worst case (all live models fail with model-wide errors on the current key):
        switch to the next key and cycle through live models again.
        """
        from google.genai import types
        import time
        from generator.model_config import (
            GEMINI_TIMEOUT_MS,
            classify_gemini_error,
            choose_next_gemini_target,
        )

        num_models = len(self.gemini_models)
        num_keys = len(self.gemini_clients)
        start_model = self.current_model_index % max(num_models, 1)
        attempted = set()
        dead_models = set()
        pass_blocked_models = set()
        last_error = None

        while len(attempted) < num_models * max(num_keys, 1):
            model_name = self.gemini_models[self.current_model_index]
            client = self.gemini_clients[self.current_key_index]
            try:
                try:
                    config = types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=max_tokens,
                        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
                    )
                except (TypeError, AttributeError):
                    config = types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=max_tokens,
                    )
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )

                if response is None or not hasattr(response, 'text') or response.text is None:
                    raise ValueError("Gemini returned None response")

                return response.text.strip()

            except Exception as e:
                last_error = e
                kind = classify_gemini_error(e)
                if kind == "fatal":
                    raise

                key_num = self.current_key_index + 1
                logger.warning(
                    f"⚠️ {model_name} on key {key_num}/{num_keys} [{kind}]: {str(e)[:100]}"
                )
                nxt = choose_next_gemini_target(
                    num_models=num_models,
                    num_keys=num_keys,
                    cur_model=self.current_model_index,
                    cur_key=self.current_key_index,
                    kind=kind,
                    attempted=attempted,
                    dead_models=dead_models,
                    pass_blocked_models=pass_blocked_models,
                    start_model=start_model,
                )
                if nxt is None:
                    break
                next_model, next_key, reset_pass, reason = nxt
                if reset_pass:
                    pass_blocked_models.clear()
                self.current_model_index = next_model
                self.current_key_index = next_key
                logger.info(
                    f"🔄 Rotation ({reason}): → {self.gemini_models[next_model]} "
                    f"(key {next_key + 1}/{num_keys})"
                )
                time.sleep(1 if kind in ("model_wide", "dead_model") else 2)

        raise RuntimeError(f"All models × all keys exhausted for topic generation. Last: {last_error}")
    
    def _is_topic_similar(self, new_topic: str, used_topics: Set[str], threshold: float = 0.7) -> bool:
        """Check if new topic is too similar to any used topic"""
        normalized_new = self._normalize_topic(new_topic)
        
        # Exact match check
        if normalized_new in used_topics:
            return True
        
        # Check for significant word overlap
        new_words = set(normalized_new.split())
        
        for used_topic in used_topics:
            used_words = set(used_topic.split())
            
            # Calculate Jaccard similarity
            if new_words and used_words:
                intersection = len(new_words & used_words)
                union = len(new_words | used_words)
                similarity = intersection / union if union > 0 else 0
                
                if similarity >= threshold:
                    logger.debug(f"🔍 Topic '{new_topic}' too similar to '{used_topic}' (similarity: {similarity:.2f})")
                    return True
        
        return False
    
    def generate_trending_topic(self, used_topics: Optional[Set[str]] = None) -> str:
        """Generate a trending technical topic with high YouTube potential, avoiding repeats"""
        
        # Get used topics if not provided
        if used_topics is None:
            used_topics = self.get_used_topics(days=30)
        
        # Create exclusion list for the prompt
        recent_topics_list = list(used_topics)[:20]  # Limit to 20 for prompt size
        exclusion_text = ""
        if recent_topics_list:
            exclusion_text = f"""
IMPORTANT - DO NOT generate any topic similar to these recently used topics:
{chr(10).join(f'- {t}' for t in recent_topics_list)}

Generate something COMPLETELY DIFFERENT from the above list!
"""
        
        prompt = f"""You are a technical education content researcher.

Generate one original programming or technology topic suitable for a 45-60 second educational video.

The topic must:
- Teach a specific technical concept.
- Have a clear demonstration or explanation.
- Be understandable within the available duration.
- Offer a strong curiosity angle.
- Avoid repeating previously published topics.
- Be technically meaningful, not merely a popular buzzword.
- Be appropriate for the target audience.

Consider:
- Programming language internals.
- AI and machine learning.
- Computer science fundamentals.
- Software architecture.
- Networking.
- Cybersecurity.
- Cloud computing.
- Developer tools.
- Algorithms and data structures.
- Practical engineering misconceptions.

Use supplied trend research if available. Do not fabricate current popularity or trend claims.

Excluded topics:
{exclusion_text}

Return ONLY the topic title."""

        max_attempts = 5
        for attempt in range(max_attempts):
            try:
                # Call Gemini with model rotation
                response = self._call_gemini_with_rotation(prompt, temperature=0.7)
                topic = response.strip().replace('"', '').replace("'", "")
                
                # Check if topic is too similar to used topics
                if not self._is_topic_similar(topic, used_topics):
                    logger.info(f"🎯 Generated unique topic: {topic}")
                    return topic
                else:
                    logger.warning(f"⚠️ Attempt {attempt + 1}: Topic '{topic}' too similar to recent topics, retrying...")
                    
            except Exception as e:
                logger.error(f"❌ Attempt {attempt + 1} failed: {e}")
        
        # Fallback to curated list (excluding used ones)
        logger.warning("⚠️ AI generation failed, using fallback topics")
        return self._get_unique_fallback_topic(used_topics)
    
    def _get_unique_fallback_topic(self, used_topics: Set[str]) -> str:
        """Get a unique fallback topic that hasn't been used"""
        fallback_topics = [
            "What is ChatGPT API and How to Use It",
            "Docker Containers Explained Simply",
            "Python vs JavaScript for Beginners",
            "Git Commands Every Developer Needs",
            "What is Cloud Computing in 2025",
            "How APIs Work in 60 Seconds",
            "React vs Vue.js Comparison",
            "SQL vs NoSQL Databases",
            "What is Machine Learning",
            "Cybersecurity Basics for Developers",
            "Why TypeScript is Taking Over",
            "Redis Cache Explained Simply",
            "GraphQL vs REST API",
            "Microservices Architecture Basics",
            "CI/CD Pipeline Explained",
            "Kubernetes for Beginners",
            "MongoDB vs PostgreSQL",
            "WebSockets Explained Simply",
            "OAuth 2.0 How It Works",
            "Clean Code Principles",
            "SOLID Principles Explained",
            "Design Patterns Every Dev Needs",
            "Async Await in JavaScript",
            "Python Decorators Explained",
            "React Hooks vs Class Components",
            "Next.js vs Create React App",
            "Tailwind CSS Why Developers Love It",
            "VS Code Tips and Tricks",
            "Linux Commands for Developers",
            "How HTTPS Works Simply"
        ]
        
        # Filter out used topics
        available = [t for t in fallback_topics if not self._is_topic_similar(t, used_topics)]
        
        if available:
            topic = random.choice(available)
            logger.info(f"📌 Selected unique fallback topic: {topic}")
            return topic
        else:
            # All fallbacks used, generate a variation
            base_topic = random.choice(fallback_topics)
            variation = f"{base_topic} - {datetime.now().strftime('%B %Y')} Update"
            logger.warning(f"⚠️ All topics used, creating variation: {variation}")
            return variation
    
    def generate_youtube_metadata(self, topic: str, duration: int,
                                    part_number: int = None, total_parts: int = None,
                                    subtitle: str = None) -> Dict[str, str]:
        """Generate optimized YouTube title, description, and tags"""
        
        # Build series context for the prompt
        series_context = ""
        if part_number and part_number > 0:
            series_context = f"""
SERIES INFO (MANDATORY — title MUST reflect this):
- This is Part {part_number} of {total_parts or '?'} in the "{topic}" series.
- Subtitle for this part: "{subtitle or ''}"
- The title MUST include the series tag. Format: "{topic} Part {part_number}" or "Day {part_number}: {subtitle or topic}"
- Do NOT generate a standalone title — this is part of a series!
"""

        prompt = f"""You are a professional educational content copywriter and YouTube Shorts metadata strategist.

Generate metadata for a technical educational video.

TOPIC:
{topic}

DURATION:
{duration}

SERIES CONTEXT:
{series_context}

OBJECTIVE:
Create accurate, searchable, curiosity-driven metadata that accurately represents the actual video.

TITLE:
- Under 100 characters.
- Include #Shorts where appropriate.
- Communicate the actual topic.
- Create curiosity without misleading the viewer.
- Avoid generic titles.
- Do not promise something the video does not demonstrate.

DESCRIPTION:
- 2-4 concise paragraphs or short lines.
- Explain what the viewer will learn.
- Mention Code Tapasya naturally.
- Encourage meaningful comments.
- Use relevant hashtags.
- Avoid exaggerated marketing language.

TAGS:
- Provide 10-15 relevant tags.
- Mix broad and topic-specific terms.
- Avoid unrelated trending keywords.

INSTAGRAM HASHTAGS:
- Provide 10-15 relevant hashtags.
- Prioritize topic relevance over quantity.

Do not invent claims about the video.

Return valid JSON only, no markdown:

{{
  "title": "",
  "description": "",
  "tags": [],
  "hashtags": []
}}"""

        try:
            # Call Gemini with model rotation
            response_text = self._call_gemini_with_rotation(prompt, temperature=0.7)
            content = response_text.strip()
            
            # Parse the response
            metadata = self._parse_metadata_response(content, topic)
            
            # Enforce series tag in title if part_number is set
            if part_number and part_number > 0:
                title = metadata.get('title', '')
                has_part = f"Part {part_number}" in title or f"Day {part_number}" in title or f"part {part_number}" in title.lower()
                if not has_part:
                    # Inject series tag before #Shorts
                    clean_topic = topic.replace('"', '').replace("'", "")
                    if subtitle:
                        metadata['title'] = f"{clean_topic} Part {part_number}: {subtitle} #Shorts"
                    else:
                        metadata['title'] = f"{clean_topic} Part {part_number} #Shorts"
                    # Truncate if needed
                    if len(metadata['title']) > 100:
                        metadata['title'] = f"{clean_topic} Part {part_number} #Shorts"[:100]
            
            logger.info(f"✅ Generated metadata for: {topic}")
            return metadata
            
        except Exception as e:
            logger.error(f"❌ Failed to generate metadata: {e}")
            # Fallback metadata
            return self._generate_fallback_metadata(topic, duration, part_number, total_parts, subtitle)
    
    def _parse_metadata_response(self, content: str, topic: str) -> Dict[str, Any]:
        """Parse Gemini metadata response (JSON primary, legacy TITLE:/DESCRIPTION:/TAGS: fallback)."""
        metadata: Dict[str, Any] = {
            'title': '',
            'description': '',
            'tags': [],
            'hashtags': [],
        }

        # Primary: parse JSON object (stripping optional markdown fences)
        raw = (content or "").strip()
        json_candidate = raw
        if raw.startswith("```"):
            json_candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
        start_obj = json_candidate.find("{")
        end_obj = json_candidate.rfind("}")
        parsed_json = None
        if start_obj != -1 and end_obj > start_obj:
            try:
                parsed = json.loads(json_candidate[start_obj:end_obj + 1])
                if isinstance(parsed, dict):
                    parsed_json = parsed
            except json.JSONDecodeError:
                parsed_json = None

        if parsed_json is not None:
            metadata['title'] = str(parsed_json.get('title') or '').strip()
            metadata['description'] = str(parsed_json.get('description') or '').strip()
            raw_tags = parsed_json.get('tags')
            if isinstance(raw_tags, list):
                metadata['tags'] = [str(t).strip().lstrip('#') for t in raw_tags if str(t).strip()]
            elif isinstance(raw_tags, str):
                metadata['tags'] = [t.strip().lstrip('#') for t in raw_tags.split(',') if t.strip()]
            raw_hashtags = parsed_json.get('hashtags')
            if isinstance(raw_hashtags, list):
                metadata['hashtags'] = [
                    (str(h).strip() if str(h).strip().startswith('#') else f"#{str(h).strip()}")
                    for h in raw_hashtags if str(h).strip()
                ]
            elif isinstance(raw_hashtags, str):
                metadata['hashtags'] = [
                    (h.strip() if h.strip().startswith('#') else f"#{h.strip()}")
                    for h in raw_hashtags.replace(',', ' ').split() if h.strip()
                ]
        else:
            # Fallback: legacy TITLE:/DESCRIPTION:/TAGS: line format
            lines = raw.split('\n')
            current_section = None
            for line in lines:
                line = line.strip()
                if line.startswith('TITLE:'):
                    metadata['title'] = line.replace('TITLE:', '').strip()
                    current_section = 'title'
                elif line.startswith('DESCRIPTION:'):
                    metadata['description'] = line.replace('DESCRIPTION:', '').strip()
                    current_section = 'description'
                elif line.startswith('TAGS:'):
                    tags_str = line.replace('TAGS:', '').strip()
                    metadata['tags'] = [tag.strip() for tag in tags_str.split(',') if tag.strip()]
                    current_section = 'tags'
                elif current_section == 'description' and line and not line.startswith(('TITLE:', 'TAGS:')):
                    metadata['description'] += ' ' + line

        # Validate and clean
        if not metadata['title']:
            metadata['title'] = f"Learn {topic} in 60 Seconds! #Shorts"

        if not metadata['description']:
            metadata['description'] = f"Quick tutorial on {topic}! Perfect for developers on the go. Thanks to Code Tapasya! #Programming #Coding #Tutorial"

        if not metadata['tags']:
            metadata['tags'] = ['programming', 'coding', 'tutorial', 'shorts', 'education', 'tech', 'developer']

        if not metadata['hashtags']:
            metadata['hashtags'] = ['#programming', '#coding', '#tutorial', '#shorts', '#developer']

        # Ensure title is under 100 chars
        if len(metadata['title']) > 100:
            metadata['title'] = metadata['title'][:97] + "..."

        logger.info(f"📋 Parsed metadata - Title: {metadata['title'][:50]}...")
        return metadata
    
    def _generate_fallback_metadata(self, topic: str, duration: int,
                                      part_number: int = None, total_parts: int = None,
                                      subtitle: str = None) -> Dict[str, str]:
        """Generate fallback metadata if Gemini fails"""
        
        # Clean topic for title
        clean_topic = topic.replace('"', '').replace("'", "")
        
        if part_number and part_number > 0:
            # Series-style titles
            title_templates = [
                f"{clean_topic} Part {part_number} 🔥 #Shorts",
                f"Day {part_number}: {subtitle or clean_topic} 💡 #Shorts",
                f"{clean_topic} Part {part_number}: {subtitle or ''} #Shorts",
                f"{clean_topic} — Part {part_number}/{total_parts or '?'} 🚀 #Shorts",
            ]
        else:
            # Standalone titles
            title_templates = [
                f"Wait, THIS is {clean_topic}?! 🤯 #Shorts",
                f"I Learned {clean_topic} in {duration}s! #Shorts",
                f"{clean_topic} Made SO Simple! 💡 #Shorts",
                f"POV: You Finally Get {clean_topic} 😮 #Shorts",
                f"Why Nobody Explained {clean_topic} Like THIS #Shorts"
            ]
        
        import random
        title = random.choice(title_templates)
        if len(title) > 100:
            if part_number:
                title = f"{clean_topic} Part {part_number} #Shorts"[:100]
            else:
                title = f"{clean_topic} Explained! 🔥 #Shorts"
        
        series_note = ""
        if part_number and total_parts:
            series_note = f"\n\n📚 This is Part {part_number}/{total_parts} in the {clean_topic} series!"
        
        description = f"""Okay so I tried to explain {clean_topic} like I'm telling a friend... and honestly? It's way simpler than it sounds! 💡

If this actually made sense to you, drop a 🔥 in the comments!

Wanna learn more cool stuff like this? Hit that subscribe button - we're making coding actually fun here 😄

Huge shoutout to Code Tapasya for the amazing content! 🙌{series_note}

#Programming #Coding #Tutorial #LearnToCode #Developer #TechTips #Shorts"""

        tags = [
            'programming', 'coding', 'tutorial', 'shorts', 'education',
            'tech', 'developer', 'learntocode', 'techtips', 'programming101',
            'codinglife', 'softwareengineering', 'webdevelopment', 'python', 'javascript'
        ]
        
        return {
            'title': title,
            'description': description,
            'tags': tags
        }
    
    def get_high_demand_topics(self, count: int = 5) -> List[str]:
        """Get multiple high-demand topics for batch generation"""
        
        prompt = f"""Generate {count} trending technical topics that would perform extremely well on YouTube Shorts in 2025.

REQUIREMENTS:
- High search volume and demand
- Technical/programming related
- Perfect for 45-60 second explanations
- Trending and relevant in 2025
- Mix of different tech areas

FOCUS ON HIGH-DEMAND AREAS:
- AI/ChatGPT/Machine Learning
- Web Development (React, Next.js, etc.)
- Python programming
- Cloud computing (AWS, Docker)
- Cybersecurity
- Data Science
- Mobile development
- DevOps and automation
- Programming career advice
- Latest tech trends

OUTPUT FORMAT:
1. [Topic 1]
2. [Topic 2]
3. [Topic 3]
etc.

Generate {count} high-demand topics:"""

        try:
            def call_openrouter(client):
                response = client.chat.completions.create(
                    model=self.model_name,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.7,
                    max_tokens=2000,
                )
                return response.choices[0].message.content
            
            response_text = self.key_manager.execute_with_rotation(
                call_openrouter,
                model=self.model_name
            )
            content = response_text.strip()
            
            # Parse numbered list
            topics = []
            for line in content.split('\n'):
                line = line.strip()
                if line and (line[0].isdigit() or line.startswith('-')):
                    # Remove numbering and clean
                    topic = line.split('.', 1)[-1].strip()
                    topic = topic.replace('"', '').replace("'", "")
                    if topic:
                        topics.append(topic)
            
            if len(topics) >= count:
                logger.info(f"✅ Generated {len(topics)} high-demand topics")
                return topics[:count]
            else:
                logger.warning(f"⚠️ Only got {len(topics)} topics, padding with fallbacks")
                return topics + self._get_fallback_topics(count - len(topics))
                
        except Exception as e:
            logger.error(f"❌ Failed to generate high-demand topics: {e}")
            return self._get_fallback_topics(count)
    
    def _get_fallback_topics(self, count: int) -> List[str]:
        """Get fallback high-demand topics"""
        
        fallback_topics = [
            "What is ChatGPT API and How to Use It",
            "Docker vs Kubernetes Explained",
            "Python vs JavaScript for Beginners 2025",
            "How to Get Your First Tech Job",
            "React Hooks Explained Simply",
            "What is Machine Learning in 2025",
            "Git Commands Every Developer Needs",
            "AWS vs Google Cloud vs Azure",
            "Cybersecurity Tips for Developers",
            "What is Next.js and Why Use It",
            "Python Data Science in 60 Seconds",
            "How APIs Work Simply Explained",
            "SQL vs NoSQL Which to Choose",
            "What is DevOps in 2025",
            "Mobile App Development Flutter vs React Native"
        ]
        
        return random.sample(fallback_topics, min(count, len(fallback_topics)))