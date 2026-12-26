#!/usr/bin/env python3
"""
Standalone YouTube Shorts Auto-Generator & Uploader
Runs independently on E2.Micro #2 - NO external dependencies
Generates videos locally, uploads to YouTube automatically

Schedule: 4x daily (configurable via UPLOAD_TIMES env var)
Default Times (IST → UTC):
  - 9:00 AM IST  = 03:30 UTC
  - 12:00 PM IST = 06:30 UTC
  - 3:00 PM IST  = 09:30 UTC
  - 6:00 PM IST  = 12:30 UTC

Topics: Rotates through 100+ programming topics (no repeats within 30 days)
"""

import os
import sys
import json
import asyncio
import logging
import gc
# Removed: import schedule, time (using systemd timer now)
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List, Tuple

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Import local modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from generator.video_generator.optimized_video_generator import OptimizedVideoGenerationPipeline, VideoGenerationConfig
from generator.oracle_storage import OracleStorageClient
from generator.dynamic_content_generator import DynamicContentGenerator
from youtube_upload import upload_short_with_metadata
from instagram_upload import upload_reel_to_instagram
from generator.firebase_utils import create_scheduled_job, update_scheduled_job_status
from resource_monitor import resource_monitor
from weekly_planner import (
    get_next_planned_video, mark_slot_completed, mark_slot_failed,
    is_plan_active, load_weekly_plan,
)
from dotenv import load_dotenv

# Load environment
load_dotenv(override=True)

# Import smart topic selector (analytics-driven topic selection)
try:
    from analytics.smart_topic_selector import SmartTopicSelector, get_smart_topic
    SMART_TOPICS_ENABLED = True
    logger.info("✅ Analytics-driven smart topic selection enabled")
except ImportError:
    SMART_TOPICS_ENABLED = False
    get_smart_topic = None
    logger.info("ℹ️ Smart topic selection not available (analytics module not ready)")

# Get configuration - Load ALL OpenRouter API keys for rotation
OPENROUTER_API_KEYS = []
for key_name in ["OPENROUTER_API_KEY"] + [f"OPENROUTER_API_KEY_{i}" for i in range(2, 10)]:
    key_value = os.getenv(key_name)
    if key_value:
        OPENROUTER_API_KEYS.append(key_value.strip().strip('"'))
        logger.info(f"✓ Loaded {key_name}")

# Default: 4 uploads per day at 9AM, 12PM, 3PM, 6PM IST (converted to UTC)
UPLOAD_TIMES = os.getenv("UPLOAD_TIMES", "03:30,06:30,09:30,12:30").split(",")
AI_TOPIC_GENERATION = os.getenv("AI_TOPIC_GENERATION", "true").lower() == "true"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip().strip('"')
if GROQ_API_KEY:
    logger.info("✓ Loaded GROQ_API_KEY")
else:
    logger.warning("⚠️ GROQ_API_KEY not set — corrections will fall back to Gemini/OpenRouter")

if not OPENROUTER_API_KEYS:
    logger.error("❌ Missing OPENROUTER_API_KEY! Set it in .env file for all AI operations (topic selection and video generation)")
    sys.exit(1)

OPENROUTER_API_KEY = OPENROUTER_API_KEYS[0]  # Primary key for backward compatibility
logger.info(f"✅ Loaded {len(OPENROUTER_API_KEYS)} OpenRouter API key(s) for rotation")

logger.info("=" * 70)
logger.info("🎬 STANDALONE YOUTUBE SHORTS GENERATOR & UPLOADER")
logger.info("=" * 70)
logger.info(f"📅 Upload times (UTC): {', '.join(UPLOAD_TIMES)}")
logger.info(f"📅 That's 9AM, 12PM, 3PM, 6PM IST")
logger.info("=" * 70)

# Topics database - 100+ unique topics
PROGRAMMING_TOPICS = [
    # Core Programming
    "Object-Oriented Programming", "Design Patterns in Python", "Async/Await Programming",
    "Data Structures and Algorithms", "Functional Programming", "Clean Code Practices",
    "Code Refactoring Techniques", "Debugging Techniques", "Memory Management",
    "Recursion and Dynamic Programming", "Big O Notation", "Sorting Algorithms",
    
    # Web Development
    "REST API Development", "GraphQL Basics", "WebSocket Programming",
    "Frontend Frameworks Comparison", "React Hooks Deep Dive", "Vue.js Essentials",
    "Angular Components", "Node.js Best Practices", "Express.js Middleware",
    "JavaScript ES6+ Features", "TypeScript Benefits", "CSS Grid vs Flexbox",
    
    # Database & Backend
    "Database Design Principles", "SQL Query Optimization", "NoSQL vs SQL",
    "MongoDB Aggregation", "Redis Caching", "Database Indexing",
    "ACID Properties", "Database Normalization", "Stored Procedures",
    
    # DevOps & Cloud
    "Docker and Containerization", "Kubernetes Orchestration", "CI/CD Pipelines",
    "Cloud Computing with AWS", "Azure Services Overview", "Google Cloud Platform",
    "Infrastructure as Code", "Terraform Basics", "Ansible Automation",
    "Jenkins Pipeline", "GitHub Actions", "Monitoring and Logging",
    
    # Architecture & Design
    "Microservices Architecture", "Monolith vs Microservices", "Event-Driven Architecture",
    "Distributed Systems", "Load Balancing", "API Gateway Design",
    "Caching Strategies", "Message Queues", "Service Mesh",
    "Domain-Driven Design", "CQRS Pattern", "Event Sourcing",
    
    # Security
    "Security Best Practices", "Authentication and Authorization", "OAuth 2.0 Explained",
    "JWT Tokens", "SQL Injection Prevention", "XSS Protection",
    "HTTPS and SSL", "API Security", "Password Hashing",
    "Two-Factor Authentication", "Penetration Testing", "Secure Coding",
    
    # AI & Machine Learning
    "Machine Learning Fundamentals", "Neural Networks Basics", "Deep Learning Introduction",
    "Natural Language Processing", "Computer Vision", "Reinforcement Learning",
    "TensorFlow vs PyTorch", "Data Preprocessing", "Model Training",
    "Overfitting and Underfitting", "Feature Engineering", "AI Ethics",
    
    # Mobile Development
    "React Native Development", "Flutter vs React Native", "iOS Swift Programming",
    "Android Kotlin Development", "Mobile App Architecture", "Push Notifications",
    "Mobile Security", "App Store Optimization", "Cross-Platform Development",
    
    # Testing & Quality
    "Test-Driven Development", "Unit Testing Best Practices", "Integration Testing",
    "End-to-End Testing", "Test Automation", "Code Coverage",
    "Performance Testing", "Load Testing", "Selenium WebDriver",
    
    # Tools & Productivity
    "Git and Version Control", "Git Branching Strategies", "Code Review Process",
    "IDE Tips and Tricks", "VS Code Extensions", "Command Line Mastery",
    "Regex Patterns", "Package Managers", "Build Tools",
    
    # Performance & Optimization
    "Performance Optimization", "Code Profiling", "Memory Leaks Detection",
    "Database Performance Tuning", "Web Performance", "CDN Implementation",
    "Lazy Loading", "Image Optimization", "Minification and Compression",
]

class StandaloneYouTubeShortsGenerator:
    """Generates and uploads YouTube Shorts completely independently"""
    
    def __init__(self):
        """Initialize pipeline and storage"""
        logger.info("🚀 Initializing generator...")
        
        # Configure pipeline for shorts
        self.config = VideoGenerationConfig(
            openrouter_api_key=OPENROUTER_API_KEY,
            groq_api_key=GROQ_API_KEY,
            use_groq_for_correction=bool(GROQ_API_KEY),
            aspect_ratio="9:16",  # YouTube Shorts format
            video_type="short",  # Enable friendly voice and tone
            use_quality_pipeline=True  # Enable spec-based generation for engaging HEAD/TAIL structure
        )
        self.pipeline = OptimizedVideoGenerationPipeline(self.config)
        self.oracle_storage = OracleStorageClient()
        
        # Initialize dynamic content generator with absolute path to history file
        script_dir = Path(__file__).parent
        history_file = str(script_dir / "youtube_shorts_history.json")
        
        if AI_TOPIC_GENERATION:
            # Use Gemini API for topic generation
            gemini_api_key = os.getenv('GEMINI_API_KEY')
            if not gemini_api_key:
                logger.warning("⚠️ GEMINI_API_KEY not found, disabling AI topic generation")
                self.dynamic_content = None
            else:
                self.dynamic_content = DynamicContentGenerator(
                    gemini_api_key=gemini_api_key, 
                    history_file=history_file
                )
                logger.info(f"🤖 AI dynamic content generation enabled with Gemini")
                logger.info(f"📂 Using history file: {history_file}")
        else:
            self.dynamic_content = None
            logger.info("📝 Using predefined topics only")
        
        logger.info("✅ Generator initialized")
    
    def load_topic_history(self) -> dict:
        """Load topic generation history"""
        # Use absolute path relative to script location
        script_dir = Path(__file__).parent
        history_file = script_dir / "youtube_shorts_history.json"
        
        logger.info(f"📂 Loading history from: {history_file}")
        
        if history_file.exists():
            try:
                with open(history_file, "r") as f:
                    data = json.load(f)
                logger.info(f"✅ Loaded {len(data)} topics from history")
                return data
            except (json.JSONDecodeError, FileNotFoundError) as e:
                logger.warning(f"⚠️ Corrupted history file: {e}, starting fresh")
                return {}
        else:
            logger.info(f"ℹ️ History file not found, will create new one")
        return {}
    
    def save_topic_history(self, history: dict):
        """Save topic generation history"""
        # Use absolute path relative to script location
        script_dir = Path(__file__).parent
        history_file = script_dir / "youtube_shorts_history.json"
        
        try:
            with open(history_file, "w") as f:
                json.dump(history, f, indent=2)
            logger.info(f"✅ History saved to {history_file}")
            logger.info(f"📊 Total topics tracked: {len(history)}")
        except Exception as e:
            logger.error(f"❌ Failed to save history to {history_file}: {e}")
            logger.error(f"💡 Check file permissions: ls -la {history_file}")
    
    def get_used_topics_set(self) -> set:
        """Get set of recently used topics (normalized for comparison)"""
        history = self.load_topic_history()
        thirty_days_ago = datetime.now() - timedelta(days=30)
        
        used_topics = set()
        for topic, last_used_str in history.items():
            try:
                last_used = datetime.fromisoformat(last_used_str)
                if last_used > thirty_days_ago:
                    used_topics.add(topic.lower().strip())
            except (ValueError, TypeError):
                pass
        return used_topics
    
    def generate_ai_topic(self) -> Optional[str]:
        """Generate a fresh programming topic using dynamic content generator."""
        if not self.dynamic_content:
            return None
            
        try:
            # Pass used topics to avoid repeats
            used_topics = self.get_used_topics_set()
            ai_topic = self.dynamic_content.generate_trending_topic(used_topics=used_topics)
            
            # Double-check the topic isn't too similar to recent ones
            if ai_topic.lower().strip() in used_topics:
                logger.warning(f"⚠️ AI generated duplicate topic: {ai_topic}, retrying...")
                ai_topic = self.dynamic_content.generate_trending_topic(used_topics=used_topics)
            
            logger.info(f"🤖 AI generated unique topic: {ai_topic}")
            return ai_topic
        except Exception as e:
            logger.error(f"❌ AI topic generation failed: {e}")
            return None
    
    def get_next_topic(self) -> str:
        """Get next topic with priority: Weekly Plan → Smart Analytics → AI → Predefined."""
        
        # Priority 0: Weekly plan (structured series)
        if is_plan_active():
            planned = get_next_planned_video()
            if planned:
                # Store the full planned context for later use
                self._current_planned_video = planned
                topic = planned['topic']
                part = planned['part_number']
                total = planned['total_parts']
                logger.info(f"📚 Weekly plan topic: {topic} — Part {part}/{total}")
                return topic
            else:
                logger.info("✅ All planned slots for today are done!")
                self._current_planned_video = None
                return None  # Signal: nothing to generate
        else:
            self._current_planned_video = None
        
        # Priority 1: Smart topic selection based on viewership analytics
        if SMART_TOPICS_ENABLED and get_smart_topic:
            try:
                smart_topic = get_smart_topic()
                if smart_topic:
                    logger.info(f"📊 Analytics-driven topic: {smart_topic}")
                    return smart_topic
            except Exception as e:
                logger.warning(f"⚠️ Smart topic selection failed: {e}")
        
        # Priority 2: AI generation (if enabled)
        if AI_TOPIC_GENERATION and self.dynamic_content:
            ai_topic = self.generate_ai_topic()
            if ai_topic:
                return ai_topic
            logger.warning("⚠️ AI topic generation failed, using predefined topics")
        
        # Fallback to predefined topics with rotation
        history = self.load_topic_history()
        today = datetime.now()
        thirty_days_ago = today - timedelta(days=30)
        
        # Filter out recently used topics
        recent_topics = set()
        for topic, last_used_str in history.items():
            try:
                last_used = datetime.fromisoformat(last_used_str)
                if last_used > thirty_days_ago:
                    recent_topics.add(topic)
            except ValueError:
                logger.warning(f"⚠️ Invalid date format for topic: {topic}")
        
        # Find next topic in rotation order
        if history:
            # Get last used topic and find next in sequence
            last_topic = max(history.items(), key=lambda x: x[1])[0]
            try:
                last_index = PROGRAMMING_TOPICS.index(last_topic)
                # Start from next topic in sequence
                for i in range(len(PROGRAMMING_TOPICS)):
                    next_index = (last_index + 1 + i) % len(PROGRAMMING_TOPICS)
                    next_topic = PROGRAMMING_TOPICS[next_index]
                    if next_topic not in recent_topics:
                        logger.info(f"📋 Selected topic: {next_topic} (continuing rotation from {last_topic})")
                        return next_topic
            except ValueError:
                # Last topic not in current list, start from beginning
                pass
        
        # Fallback: find first available topic
        for topic in PROGRAMMING_TOPICS:
            if topic not in recent_topics:
                logger.info(f"📋 Selected topic: {topic} (first available)")
                return topic
        
        # If all topics used recently, start fresh cycle
        logger.warning("⚠️ All topics used in last 30 days, starting fresh cycle")
        return PROGRAMMING_TOPICS[0]
    
    def mark_topic_used(self, topic: str):
        """Mark topic as used and log statistics"""
        logger.info(f"📝 Marking topic as used: {topic}")
        
        history = self.load_topic_history()
        timestamp = datetime.now().isoformat()
        history[topic] = timestamp
        
        logger.info(f"📅 Timestamp: {timestamp}")
        
        self.save_topic_history(history)
        
        # Log topic statistics
        total_topics = len(PROGRAMMING_TOPICS)
        used_topics = len(history)
        recent_topics = len([t for t, date_str in history.items() 
                           if datetime.fromisoformat(date_str) > datetime.now() - timedelta(days=30)])
        
        logger.info(f"✅ Topic successfully marked as used: {topic}")
        logger.info(f"📊 Topic Stats: {used_topics} total used, {recent_topics} recent (30d), {total_topics} available")
    
    async def generate_video(self, topic: str, duration: int = 60) -> Optional[str]:
        """Generate video locally with resource monitoring for E2.Micro."""
        try:
            # Check system resources before starting
            resource_monitor.log_system_status()
            overloaded, reason = resource_monitor.is_system_overloaded()
            
            if overloaded:
                logger.warning(f"⚠️ System overloaded before generation: {reason}")
                if not resource_monitor.wait_for_resources(max_wait=180):
                    logger.error("❌ System resources unavailable - aborting generation")
                    return None
            
            logger.info(f"🎬 Generating video locally...")
            logger.info(f"   Topic: {topic}")
            logger.info(f"   Duration: {duration}s")
            logger.info(f"   Format: 9:16 (YouTube Shorts)")
            
            # Set memory optimization before video generation
            os.environ["MALLOC_TRIM_THRESHOLD_"] = "65536"
            
            # Generate video using local pipeline
            final_video_path = await self.pipeline.generate_video_full_parallel(
                topic, 
                duration
            )
            
            # Cleanup after generation
            gc.collect()
            resource_monitor.cleanup_memory()
            
            logger.info(f"✅ Video generated: {final_video_path}")
            return final_video_path
            
        except Exception as e:
            logger.error(f"❌ Video generation failed: {e}")
            # Cleanup on failure
            resource_monitor.cleanup_memory()
            return None
    
    def upload_to_youtube(self, video_path: str, topic: str, duration: int, planned_video: dict = None) -> Optional[str]:
        """Upload video to YouTube with dynamic metadata (series-aware titles)"""
        try:
            logger.info(f"📤 Uploading to YouTube...")
            
            # Build series-aware title — part number always visible
            if planned_video and planned_video.get('total_parts', 0) > 0:
                part_n = planned_video['part_number']
                total = planned_video['total_parts']
                subtitle = planned_video.get('subtitle', '')

                if total > 1:
                    # Multi-part series: "Topic (Part 1/4): Subtitle #Shorts"
                    title = f"{topic} (Part {part_n}/{total}): {subtitle} #Shorts"
                    if len(title) > 100:
                        # Fallback: shorter version still keeps part number
                        title = f"{topic} - Part {part_n}/{total} #Shorts"
                else:
                    # Single-part (standalone from plan) — use AI title
                    try:
                        metadata = self.dynamic_content.generate_youtube_metadata(topic, duration) if self.dynamic_content else {}
                        title = metadata.get('title', f"{topic} Explained! 🔥 #Shorts")
                    except Exception:
                        title = f"{topic} Explained! 🔥 #Shorts"
            elif self.dynamic_content:
                try:
                    metadata = self.dynamic_content.generate_youtube_metadata(topic, duration)
                    title = metadata['title']
                except Exception:
                    title = f"Wait, THIS is {topic}?! 🤯 #Shorts"
            else:
                title = f"{topic} Explained! 🔥 #Shorts"
            
            if len(title) > 100:
                title = title[:97] + "..."
            
            # Generate dynamic metadata (description + tags) if available
            if self.dynamic_content:
                try:
                    _pn = planned_video.get('part_number') if planned_video else None
                    _tp = planned_video.get('total_parts') if planned_video else None
                    _sub = planned_video.get('subtitle') if planned_video else None
                    metadata = self.dynamic_content.generate_youtube_metadata(
                        topic, duration,
                        part_number=_pn, total_parts=_tp, subtitle=_sub
                    )
                    title = metadata['title']
                    description = metadata['description']
                    tags = metadata['tags']
                    logger.info(f"📈 Using dynamic metadata - Title: {title[:50]}...")
                except Exception as e:
                    logger.warning(f"⚠️ Dynamic metadata failed: {e}, using fallback")
                    # Friendly fallback metadata
                    title = f"Wait, THIS is {topic}?! 🤯 #Shorts"
                    if len(title) > 100:
                        title = f"{topic} Made Simple! 💡 #Shorts"
                    description = f"""Okay so I tried to explain {topic} like I'm telling a friend... and it's actually way simpler than it sounds! 💡

If this made sense to you, drop a 🔥 in the comments!

Hit subscribe if you want more bite-sized coding tips - we're making this stuff actually fun! 😄

Huge shoutout to Code Tapasya for the amazing content! 🙌

#Programming #Coding #Tutorial #LearnToCode #Developer #TechTips"""
                    tags = ['Programming', 'Coding', 'Tutorial', 'Shorts', 'Education']
            else:
                # Friendly static metadata
                title = f"I Learned {topic} in {duration}s! #Shorts"
                if len(title) > 100:
                    title = f"{topic} Explained! 🔥 #Shorts"
                description = f"""Ever wonder how {topic} actually works? I got you! 💡

This quick breakdown makes it SO much easier to understand. No boring lectures, just the good stuff!

Drop a comment if this helped you out! 🙌

Thanks to Code Tapasya for making coding fun!

#Programming #Coding #Tutorial #LearnToCode #Developer #TechTips"""
                tags = ['Programming', 'Coding', 'Tutorial', 'Shorts', 'Education']
            
            response = upload_short_with_metadata(video_path, title, description, tags)
            video_id = response.get('id')
            
            if video_id:
                youtube_url = f"https://youtube.com/watch?v={video_id}"
                logger.info(f"✅ YouTube upload successful!")
                logger.info(f"📺 Video ID: {video_id}")
                logger.info(f"🔗 URL: {youtube_url}")
                return video_id
            else:
                logger.error("❌ No video ID returned from YouTube")
                return None
                
        except Exception as e:
            logger.error(f"❌ YouTube upload failed: {e}")
            return None
    
    def upload_to_oracle(self, video_path: str, job_id: str) -> Optional[str]:
        """Upload video to Oracle Object Storage"""
        try:
            logger.info(f"📤 Uploading to Oracle Object Storage...")
            video_url = self.oracle_storage.upload_video(video_path, job_id)
            logger.info(f"✅ Oracle upload successful: {video_url}")
            return video_url
        except Exception as e:
            logger.error(f"❌ Oracle upload failed: {e}")
            return None
    
    async def generate_and_upload_short(self) -> Tuple[bool, Optional[str]]:
        """Full workflow: generate locally → upload to YouTube + Oracle → Firebase"""
        try:
            logger.info("=" * 70)
            logger.info("🎯 Starting YouTube Short generation & upload")
            logger.info("=" * 70)
            
            # Allow manual override (e.g. GitHub Actions workflow_dispatch test on Sunday)
            force_topic = os.getenv("FORCE_TOPIC", "").strip()
            if force_topic:
                topic = force_topic
                self._current_planned_video = None
                planned = None
                logger.info(f"🧪 FORCE_TOPIC override active — bypassing Sunday/plan check: {topic}")
            else:
                # Get next topic
                topic = self.get_next_topic()
                if topic is None:
                    logger.info("✅ No pending videos — all slots done for today!")
                    return True, None  # Success, but nothing to do
                # Get planned video context (if from weekly plan)
                planned = getattr(self, '_current_planned_video', None)
            duration = 60
            
            # Mark topic as used IMMEDIATELY to prevent repeats if pipeline fails
            self.mark_topic_used(topic)
            
            # Log topic source
            if planned:
                topic_source = f"📚 Series: Part {planned['part_number']}/{planned['total_parts']}"
            elif AI_TOPIC_GENERATION and self.dynamic_content:
                topic_source = "🤖 AI Generated"
            else:
                topic_source = "📝 Predefined"
            
            logger.info(f"📋 Topic: {topic} ({topic_source})")
            if planned:
                logger.info(f"   Subtitle: {planned.get('subtitle', '')}")
                logger.info(f"   Outline: {planned.get('outline', '')[:80]}...")
            logger.info(f"⏱️ Duration: {duration}s")
            logger.info(f"📅 Time: {datetime.now().isoformat()}")
            logger.info("=" * 70)
            
            # Create Firebase job record in SEPARATE collection (won't be picked up by workers)
            job_id = create_scheduled_job(topic, duration, "9:16", "short")
            logger.info(f"📝 Scheduled job created in 'scheduled-videos' collection: {job_id}")
            logger.info(f"🔒 This job won't be picked up by workers (different collection)")
            
            # Step 1: Generate video locally (with timeout - max 45 minutes)
            logger.info("🎬 Step 1: Generating video locally...")
            logger.info("⚠️ NOTE: This may take 8-20 minutes on E2.Micro (1 vCPU, 720x1280)")
            logger.info("🔄 Generating narration → scripts → rendering → final assembly...")
            
            # Pass series context to the pipeline if from weekly plan
            if planned:
                self.pipeline._series_context = planned
            else:
                self.pipeline._series_context = None
            
            try:
                video_path = await asyncio.wait_for(
                    self.generate_video(topic, duration),
                    timeout=2700  # 45 minutes timeout
                )
            except asyncio.TimeoutError:
                logger.error("❌ Video generation timed out (>45 minutes). E2.Micro may be too slow.")
                logger.error("💡 Consider upgrading instance type or reducing video duration")
                raise RuntimeError("Video generation timeout")
            if not video_path:
                if planned:
                    mark_slot_failed(planned['topic_id'], planned['part_number'], 'generation_failed')
                raise RuntimeError("Video generation failed")
            
            # Capture narration summary for series continuity
            narration_summary = getattr(self.pipeline, '_last_narration_summary', None)
            
            # Step 2: Upload to YouTube with series-aware title
            logger.info("📺 Step 2: Uploading to YouTube...")
            youtube_video_id = self.upload_to_youtube(video_path, topic, duration, planned_video=planned)
            if not youtube_video_id:
                logger.warning("⚠️ YouTube upload failed, but continuing with Oracle")
            else:
                # Track video for analytics (enables viewership-based topic selection)
                try:
                    from analytics.integrated_analytics import track_uploaded_video
                    metadata = self.dynamic_content.generate_youtube_metadata(
                        topic, duration,
                        part_number=planned.get('part_number') if planned else None,
                        total_parts=planned.get('total_parts') if planned else None,
                        subtitle=planned.get('subtitle') if planned else None
                    ) if self.dynamic_content else None
                    track_uploaded_video(
                        youtube_video_id=youtube_video_id,
                        topic=topic,
                        metadata=metadata
                    )
                    logger.info(f"📊 Video tracked for analytics: {youtube_video_id}")
                except Exception as e:
                    logger.warning(f"⚠️ Analytics tracking failed (non-critical): {e}")
            
            # Step 3: Upload to Oracle Storage (needed before Instagram — Graph API requires public URL)
            logger.info("☁️ Step 3: Uploading to Oracle Object Storage...")
            video_url = self.upload_to_oracle(video_path, job_id)
            if not video_url:
                raise RuntimeError("Oracle upload failed")
            
            # Step 4: Upload to Instagram Reels (via Graph API — needs public video URL)
            logger.info("📱 Step 4: Uploading to Instagram Reels via Graph API...")
            instagram_media_id = None
            try:
                # Generate metadata for Instagram caption
                metadata = None
                try:
                    metadata = self.dynamic_content.generate_youtube_metadata(
                        topic, duration,
                        part_number=planned.get('part_number') if planned else None,
                        total_parts=planned.get('total_parts') if planned else None,
                        subtitle=planned.get('subtitle') if planned else None
                    ) if self.dynamic_content else None
                except:
                    pass
                
                # Graph API uses the Oracle Storage public URL (not local file path)
                instagram_media_id = upload_reel_to_instagram(video_url, topic, metadata)
                if instagram_media_id:
                    logger.info(f"✅ Instagram Reel uploaded: {instagram_media_id}")
                else:
                    logger.info("ℹ️ Instagram upload skipped or disabled")
            except Exception as e:
                logger.warning(f"⚠️ Instagram upload failed: {e}")
            
            # Step 5: Update Firebase (SEPARATE COLLECTION - won't trigger workers)
            logger.info("🔥 Step 5: Updating Firebase (scheduled-videos collection)...")
            update_scheduled_job_status(
                job_id, 
                video_url, 
                status="completed", 
                youtube_video_id=youtube_video_id,
                visual_theme=getattr(self.pipeline, 'visual_theme_name', 'unknown'),
                voice=getattr(self.pipeline, 'selected_voice', 'unknown'),
                series_id=planned['topic_id'] if planned else None,
                part_number=planned['part_number'] if planned else None,
            )
            
            # Step 5b: Mark weekly plan slot as completed
            if planned:
                mark_slot_completed(
                    topic_id=planned['topic_id'],
                    part_number=planned['part_number'],
                    narration_summary=narration_summary or '',
                    youtube_video_id=youtube_video_id,
                )
                logger.info(f"✅ Plan updated: {planned['topic_id']} Part {planned['part_number']} completed")
            logger.info("✅ Firebase updated in 'scheduled-videos' collection")
            logger.info("🔒 This job is isolated from worker queue")
            
            # Step 6: Delete from Oracle bucket (since it's now on YouTube/Instagram)
            if youtube_video_id or instagram_media_id:
                logger.info("🗑️ Step 6: Deleting video from Oracle bucket...")
                try:
                    deleted = self.oracle_storage.delete_video(job_id)
                    if deleted:
                        logger.info("✅ Video deleted from Oracle bucket (already on YouTube/Instagram)")
                    else:
                        logger.warning("⚠️ Failed to delete video from Oracle bucket")
                except Exception as e:
                    logger.warning(f"⚠️ Error deleting from Oracle: {e}")
            else:
                logger.info("ℹ️ Step 6: Keeping video in Oracle (uploads failed)")
            
            # Step 7: Cleanup local file
            try:
                Path(video_path).unlink()
                logger.info("🧹 Local video cleaned up")
            except:
                pass
            
            # Force memory cleanup after upload
            del video_path
            gc.collect()
            resource_monitor.cleanup_memory()
            resource_monitor.log_system_status()
            
            logger.info("=" * 70)
            logger.info("✅ COMPLETE: Video generated and uploaded successfully!")
            logger.info(f"🎉 YouTube: https://youtube.com/watch?v={youtube_video_id}")
            logger.info("=" * 70)
            
            return True, youtube_video_id
            
        except Exception as e:
            logger.error(f"❌ FAILED: {e}")
            logger.error("=" * 70)
            return False, None
    


def main():
    """Main entry point - systemd timer mode"""
    generator = StandaloneYouTubeShortsGenerator()
    
    # Check command line arguments
    if len(sys.argv) > 1 and sys.argv[1] == "--once":
        # Run once and exit (systemd timer mode)
        logger.info("🔄 Running in systemd timer mode...")
        success, video_id = asyncio.run(generator.generate_and_upload_short())
        
        # Force cleanup before exit
        resource_monitor.cleanup_memory()
        
        if success:
            logger.info("✅ Job completed successfully - exiting")
            sys.exit(0)
        else:
            logger.error("❌ Job failed - exiting with error")
            sys.exit(1)
    else:
        # Legacy mode warning
        logger.error("❌ Legacy scheduler mode disabled!")
        logger.error("📝 Use systemd timer instead:")
        logger.error("   sudo systemctl start youtube-shorts-scheduler.timer")
        sys.exit(1)

if __name__ == "__main__":
    main()
