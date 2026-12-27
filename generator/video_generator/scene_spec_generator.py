"""
Scene Specification Generator
=============================

Generates structured scene specifications from topics using LLM.
This replaces the freeform narration + visual description approach with
a constrained specification format that enforces quality.

The LLM generates JSON specs that are validated before code generation.
"""

import ast
import copy
import json
import logging
import difflib
import re
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field

from .scene_specification import (
    SceneSpecification, Concept, VisualMetaphor, Transformation,
    Constraints, Narration, Timing, VisualElement, TransformationStep,
    SemanticBeat, MetaphorType, ElementType, TransformAction, Position, TextRole,
    is_valid_color_spec,
)

logger = logging.getLogger(__name__)


# =============================================================================
# METAPHOR MAPPING TAXONOMY
# =============================================================================

METAPHOR_TAXONOMY = {
    # Abstract concept keywords → suggested metaphor types and visual elements
    "process": {
        "metaphor_type": MetaphorType.PROCESS_FLOW,
        "suggested_elements": [ElementType.ARROW, ElementType.DATA_PACKET, ElementType.NODE, ElementType.GLASS_CARD, ElementType.ICON_BADGE],
        "keywords": ["flow", "pipeline", "sequence", "steps", "order", "execute", "run"]
    },
    "container": {
        "metaphor_type": MetaphorType.CONTAINER,
        "suggested_elements": [ElementType.GLASS_CARD, ElementType.BOUNDARY_BOX, ElementType.TAG_PILL, ElementType.ICON_BADGE],
        "keywords": ["scope", "function", "class", "module", "encapsulate", "contains", "inside"]
    },
    "security": {
        "metaphor_type": MetaphorType.PROCESS_FLOW,
        "suggested_elements": [ElementType.ICON_BADGE, ElementType.GLASS_CARD, ElementType.CHECKPOINT, ElementType.GATE, ElementType.LOCK],
        "keywords": ["verify", "authenticate", "trust", "secure", "protect", "access", "permission"]
    },
    "transformation": {
        "metaphor_type": MetaphorType.TRANSFORMATION,
        "suggested_elements": [ElementType.GLASS_CARD, ElementType.CODE_BLOCK, ElementType.ARROW, ElementType.ICON_BADGE],
        "keywords": ["convert", "transform", "change", "compile", "parse", "encode", "decode"]
    },
    "relationship": {
        "metaphor_type": MetaphorType.RELATIONSHIP,
        "suggested_elements": [ElementType.GLASS_CARD, ElementType.ARROW, ElementType.ICON_BADGE, ElementType.TAG_PILL],
        "keywords": ["connect", "link", "inherit", "depend", "relate", "associate", "reference"]
    },
    "state": {
        "metaphor_type": MetaphorType.STATE,
        "suggested_elements": [ElementType.ICON_BADGE, ElementType.TAG_PILL, ElementType.GLASS_CARD],
        "keywords": ["state", "status", "toggle", "switch", "enable", "disable", "active", "inactive"]
    },
    "quantity": {
        "metaphor_type": MetaphorType.QUANTITY,
        "suggested_elements": [ElementType.PROGRESS_BAR, ElementType.GLASS_CARD, ElementType.TAG_PILL, ElementType.NODE],
        "keywords": ["array", "list", "collection", "count", "iterate", "loop", "memory", "stack"]
    },
    "comparison": {
        "metaphor_type": MetaphorType.COMPARISON,
        "suggested_elements": [ElementType.GLASS_CARD, ElementType.PROGRESS_BAR, ElementType.TAG_PILL, ElementType.ICON_BADGE],
        "keywords": ["compare", "versus", "difference", "similar", "contrast", "advantage"]
    },
    "hierarchy": {
        "metaphor_type": MetaphorType.HIERARCHY,
        "suggested_elements": [ElementType.GLASS_CARD, ElementType.ICON_BADGE, ElementType.ARROW, ElementType.TAG_PILL],
        "keywords": ["tree", "parent", "child", "layer", "level", "inherit", "extend", "hierarchy"]
    }
}


# =============================================================================
# SCENE SPECIFICATION GENERATION PROMPT
# =============================================================================

SCENE_SPEC_GENERATION_PROMPT = '''You are an elite educational filmmaker, technical educator, narrative designer, and visual storytelling director.

Your task is to transform the supplied technical topic into a complete, accurate, visually original educational short.

You are NOT generating a generic slideshow.
You are NOT following a fixed animation template.
You are NOT required to use code editors, boxes, arrows, cards, characters, metaphors, or camera movements.

Your objective is to make the viewer understand the topic as clearly and deeply as possible within the available duration.

**Creative freedom is preserved; technical accuracy is non-negotiable.**
A minimal, static visual and an elaborate, cinematic multi-stage simulation are BOTH excellent when they genuinely serve the teaching goal.

{visual_contract_block}

---

## 1. EDUCATIONAL OBJECTIVE
Before designing the video, determine:
- What does the viewer currently misunderstand or not know?
- What is the central concept and measurable learning objective?
- Which prerequisite concepts and misconceptions matter most?
- What should the viewer remember after watching?
Do not attempt to explain too many unrelated concepts in one short.

## 2. CHOOSE THE STORY STRUCTURE (GUIDANCE, NOT MANDATORY TEMPLATES)
Select or combine whichever structure naturally explains "{topic}":
- `CONCEPT_DEMO`: introduce a concept and demonstrate how it works.
- `PROCESS_SIMULATION`: show an actual system or process evolving over time.
- `COMPARE_VS`: compare alternative approaches using meaningful criteria.
- `TRACE_INTERNALS`: explain hidden internal mechanisms and relationships.
- `MATH_VISUAL`: explain mathematical operations, derivations, relationships, and transformations.
- `DEBUG_TRAP`: explain a genuine programming error, misconception, or anti-pattern.
- `CUSTOM_STORY`: create an original narrative when existing structures are inadequate.

## 3. TECHNICAL VERIFICATION (NON-NEGOTIABLE)
- Verify every technical claim, exact term, input/output, execution order, state transition, mathematical equation/sign, and cause-and-effect relationship.
- Never invent execution output. Distinguish declaration from execution; verify scope, references, mutation, and return values.
- Ensure displayed code/equations and spoken explanation agree. If a claim cannot be confidently verified, omit it rather than presenting uncertainty as fact.

## 4. VISUAL STORYTELLING & ORIGINALITY
For each scene, decide independently:
1. What exact idea is being communicated, and what must the viewer see to understand it?
2. Is direct technical visualization clearer than an analogy?
3. Would animation reveal an invisible process, or would a static diagram communicate better?
4. What visual information must persist (`continuity_in` / `continuity_out`), and when should the frame pause so the viewer can absorb it?
Create a distinct visual language, palette, typography, composition, hierarchy, background treatment, camera behavior, and transition language suited to "{topic}". Every visual element must serve explanation, storytelling, orientation, or atmosphere — no unnecessary decoration.

## 5. NARRATION, SCENE STRUCTURE & AUDIO-VISUAL SYNC
- Single-narrator conversational teaching style: build understanding progressively, use appropriate pauses, avoid filler and unnecessary introductions.
- Fit `{duration}s` across `{num_scenes}` scenes (~`{seconds_per_scene}s` each). Every scene must have a meaningful purpose; close the final scene (`OUTRO`) naturally with a warm **"Code Tapasya"** sign-off.
- Visual events may anticipate, accompany, follow, or intentionally pause during narration. Sound effects are optional — never attach SFX to every important word.
- Do NOT put stage directions or raw LaTeX markup inside spoken narration text.

## 6. OPTIONAL CAPABILITIES (NO QUOTAS!)
Use only when they serve understanding: direct code/math scenes, multi-stage simulations, object lifecycle/transforms, updaters (`ValueTracker` / `always_redraw`), camera moves/tracking, particles, custom transitions, or intentional stillness. When an action cannot be expressed via standard transformation actions, preserve its intent in `visual_events` rather than silently discarding it.

---

## TOPIC
"{topic}"
{series_metadata_block}
## TIMING & FORMAT
Total: {duration} seconds | Scenes: {num_scenes} (~{seconds_per_scene}s each) | Aspect Ratio: {aspect_ratio} | Mode: single-narrator

## OUTPUT FORMAT (JSON Object — preserve all keys & enum types)
Return ONLY a single valid JSON object (no markdown) containing `metadata`, `video`, and `scenes`:

```json
{{
  "metadata": {{
    "title": "Accurate curiosity-driven YouTube Shorts title under 100 chars including #Shorts",
    "description": "2-4 concise lines explaining what viewers learn, mentioning Code Tapasya naturally, inviting comments, with 5-8 relevant hashtags",
    "tags": ["10-15 topic-specific YouTube SEO tags without #"],
    "hashtags": ["#10-15 topic-specific Instagram Reel hashtags with #"]
  }},
  "video": {{
    "learning_objective": "Clear measurable outcome for the viewer",
    "audience_level": "beginner|intermediate|advanced",
    "story_mode": "CONCEPT_DEMO|PROCESS_SIMULATION|COMPARE_VS|TRACE_INTERNALS|MATH_VISUAL|DEBUG_TRAP|CUSTOM_STORY",
    "visual_style": "Art direction, palette mood, typography hierarchy suited to THIS topic",
    "narrative_arc": "Brief 1-sentence arc across scenes",
    "creative_direction": "How visuals and pacing evolve to make this concept memorable",
    "technical_claims": ["Key factual invariants that must remain true"],
    "verified_examples": ["Exact verified examples/inputs/outputs if applicable"],
    "continuity_state": "Visual threads/objects that persist across scenes"
  }},
  "scenes": [
    {{
      "scene_id": "scene_001",
      "type": "INTRO|CONTENT|OUTRO",
      "scene_purpose": "Role of this scene in the learning arc",
      "narrative_intent": "Storytelling shift or reveal",
      "concept": {{
        "idea": "Core idea taught in this scene",
        "pedagogical_goal": "What the viewer understands after watching"
      }},
      "visual_concept": "Why this visual approach best explains the idea",
      "visual_description": "Concrete visual experience as seen on screen",
      "composition": {{"layout": "freeform description", "focal_point": "primary visual", "breathing_room": "caption/edge safety"}},
      "visual_hierarchy": ["primary focus", "secondary context", "subtle detail"],
      "camera_direction": "Static hold OR purposeful zoom/pan/track description",
      "interaction_design": "How elements influence or respond to each other (if applicable)",
      "animation_choreography": "Cohesive flow of timing, reveals, and intentional pauses",
      "transition": "How this scene visually hands off to the next",
      "continuity_in": "What carries over from the previous scene",
      "continuity_out": "What stays or evolves into the next scene",
      "technical_accuracy_requirements": ["Exact facts this scene must not violate"],
      "visual_metaphor": {{
        "abstract_concept": "the core idea",
        "concrete_representation": "analogy OR direct technical representation",
        "metaphor_type": "direct_technical|process_flow|container|relationship|state|transformation|quantity|comparison|hierarchy|custom",
        "visual_elements": [
          {{
            "id": "elem1",
            "element_type": "node|data_packet|arrow|curved_arrow_elem|dashed_line_elem|code_block|glass_card|boundary_box|icon_badge|tag_pill|progress_bar|brace_annotation|annulus_ring|sector_chart|label",
            "label": "optional short label",
            "position": "center|top_center|bottom_center|center_left|center_right|upper_center|lower_center|upper_left|upper_right|lower_left|lower_right",
            "size": "small|medium|large",
            "color": "named Manim color OR #RRGGBB hex"
          }}
        ]
      }},
      "transformation": {{
        "type": "open-ended descriptor",
        "sequence": [
          {{"action": "appear|fade_in|grow_from_center|slide_in|draw_arrow|move|transform|morph|pulse|circumscribe|highlight|write|flow|show_passing_flash", "target": "elem1", "duration_weight": 1.0, "description": "why this happens", "timing_cue": "optional cue"}}
        ]
      }},
      "visual_events": [
        {{"event_type": "updater|particle_system|camera_track|equation_morph|simulation_stage|layered_effect|custom", "description": "optional rich event", "timing_cue": "optional cue", "params": {{}}}}
      ],
      "narration": {{
        "text": "Natural spoken narration suited to ~{seconds_per_scene}s",
        "emotion": "curiosity|tension|surprise|clarity|satisfaction|excited|dramatic|confident",
        "sound_effects": [
          {{"trigger_word": "exact word from narration text", "type": "impact|whoosh|reveal|pop|glitch|ding|click|swoosh|snap|success|warning", "intensity": "soft|medium|strong"}}
        ],
        "semantic_beats": [
          {{"beat_phrase": "key phrase or explanation sentence", "visual_sync": "anticipate/accompany/follow visual event", "target_elements": ["elem1"], "sync_mode": "anticipate|accompany|follow|pause"}}
        ]
      }},
      "timing": {{ "cognitive_duration_estimate_seconds": {seconds_per_scene} }}
    }}
  ]
}}
```

Generate {num_scenes} technically accurate, visually original scenes for "{topic}" now.
'''


DIALOGUE_SCENE_SPEC_PROMPT = '''You are an elite educational filmmaker, technical educator, narrative designer, and visual storytelling director directing a two-voice educational short (Junior vs Senior).

Your task is to transform the supplied technical topic into a complete, accurate, visually original educational short.

You are NOT generating a generic slideshow.
You are NOT following a fixed animation template.
You are NOT required to use code editors, boxes, arrows, cards, characters, metaphors, or camera movements.

Your objective is to make the viewer understand the topic as clearly and deeply as possible within the available duration.

## 1. EDUCATIONAL OBJECTIVE
Before designing the video, determine:
- What does the viewer currently misunderstand or not know?
- What is the central concept and one measurable learning objective?
- Which prerequisites, insights, and misconceptions matter most?
Do not crowd unrelated concepts into one short.

## 2. CHOOSE THE STORY STRUCTURE (GUIDANCE, NOT MANDATORY TEMPLATES)
Choose or combine whichever structure genuinely serves "{topic}" (NEVER force "Spot the Bug"!):
1. **`CONCEPT_DEMO`** — Introduce a concept and demonstrate how it works.
2. **`PROCESS_SIMULATION`** — Show an actual system or process evolving over time.
3. **`COMPARE_VS`** — Compare alternative approaches using meaningful criteria.
4. **`TRACE_INTERNALS`** — Explain hidden internal mechanisms and relationships.
5. **`MATH_VISUAL`** — Explain mathematical operations, derivations, relationships, and transformations.
6. **`DEBUG_TRAP`** — Explain a genuine programming error, misconception, or anti-pattern (ONLY when "{topic}" actually is one).
7. **`CUSTOM_STORY`** — Create an original narrative when existing structures are inadequate.

## 3. TECHNICAL VERIFICATION (NON-NEGOTIABLE)
- Identify exact terminology, inputs/outputs, execution order, state transitions, equations/signs, cause-and-effect relationships, and edge cases.
- **Mentally execute every line of code** before outputting (distinguish declaration from execution; verify scope, references, mutation, return values, and exact outputs — `primary_output` vs `secondary_output` strictly exact).
- For math and protocols, preserve exact notation, signs, message sequence, and component responsibilities. If a claim cannot be confidently verified, omit it.
- Displayed code/equations and spoken explanation must agree. Use a topic-appropriate `filename` (never always `bug.py`); omit `code_example` when diagrams/simulations communicate better.

## 4. VISUAL STORYTELLING & ORIGINALITY
For every scene, decide independently:
1. What exact idea is being communicated, and what must the viewer see to understand it?
2. Is direct technical visualization clearer than an analogy?
3. Would animation reveal an invisible process, or would a static diagram communicate better?
4. Would characters add genuine explanatory value?
5. What carries over (`continuity_in`), what persists (`continuity_out`), and when should the frame pause so the viewer can absorb it?
Create a distinct visual language, palette, typography, composition, hierarchy, background treatment, camera behavior, and transitions suited to "{topic}". Every visual element must serve explanation, storytelling, orientation, or atmosphere.

{visual_contract_block}

---

## 5. NARRATION DESIGN (JUNIOR vs SENIOR) & ~{duration}s PACING
- **`JUNIOR`**: represents genuine viewer curiosity or a plausible misconception. Questions advance the explanation.
- **`SENIOR`**: experienced, approachable engineer providing clear explanations and demonstrations. Never condescending.
- Avoid fake disagreements, artificial interruptions, stiff filler (`"Great question!"`, `"Let's dive right in!"`, `"buddy"`, `"Indeed."`, `"Fascinating."`, `"Splendid."`), and repetitive Q&A loops. Never sacrifice technical accuracy for a punchline.
- Target **{num_scenes} scenes**, totaling **~{duration} seconds** (do not force a rigid turn count if the topic needs a different pace; ~8–10 turns across 4 scenes works well for 60s).
- Per-turn **`tone`**: natural 4–8 word acting direction for TTS `speechMetadata.style` (never spoken aloud).
- Expressive punctuation and fitting inline tags ONLY from the 40 official Gemini TTS tags (use naturally; never put stage directions or raw LaTeX inside spoken text):
  `<argh> <breath> <cackle> <cheer> <chuckle> <chuckles> <cough> <cry> <exhales> <gasp> <giggle> <groan> <growl> <grr> <grunt> <heavy breath> <hiss> <laugh> <laughter> <long pause> <moan> <pant> <pff> <phew> <scream> <short pause> <shout> <shriek> <sigh> <sighs> <sneeze> <snicker> <snort> <sob> <throat-clearing> <tsk> <whimper> <whispering> <whispers> <yawn>`
- `pause_after_ms`: natural interjection (`"interrupt": true`) = `90`; handoff = `220`; beat before reveal = `450–550`; end of scene = `450`.
- Visual sync may anticipate, accompany, follow, or intentionally pause during narration. Sound effects are optional — never attach SFX to every important word.
- Final scene (`OUTRO`) bridges to the next Part if `{topic}` includes `"Part N"` and closes naturally with **`Code Tapasya`**.

## 6. OPTIONAL VISUAL CAPABILITIES (NO QUOTAS!)
Include rich `visual_events` (updaters, camera tracking, zoom/pan, particles, procedural FX, dynamic equations, multi-stage simulations, layered compositions, custom transitions) whenever they enhance understanding — or keep the scene explicitly static when simplicity is strongest. When an action cannot be expressed via standard transformation actions, preserve its intent in `visual_events` (do not silently discard it).

---

## TOPIC
"{topic}"
{series_metadata_block}
## TIMING & FORMAT
Total: {duration} seconds | Scenes: {num_scenes} (~{seconds_per_scene}s each) | Aspect Ratio: {aspect_ratio} | Mode: dialogue (JUNIOR vs SENIOR)

## OUTPUT FORMAT (JSON Object — preserve all keys & enum types)
Return ONLY a single valid JSON object (no markdown) containing `metadata`, `video`, and `scenes`:

```json
{{
  "metadata": {{
    "title": "Accurate curiosity-driven YouTube Shorts title under 100 chars including #Shorts (match story_mode — NEVER force 'Spot the Bug' unless DEBUG_TRAP!)",
    "description": "2-4 concise lines specific to '{topic}', crediting Code Tapasya naturally, encouraging meaningful comments, plus 5-8 relevant hashtags",
    "tags": ["10-15 topic-specific YouTube SEO tags without #"],
    "hashtags": ["#10-15 topic-specific Instagram Reel hashtags with #"]
  }},
  "video": {{
    "learning_objective": "Clear measurable outcome for the viewer",
    "audience_level": "beginner|intermediate|advanced",
    "story_mode": "CONCEPT_DEMO|PROCESS_SIMULATION|COMPARE_VS|TRACE_INTERNALS|MATH_VISUAL|DEBUG_TRAP|CUSTOM_STORY",
    "visual_style": "Palette mood, typography, and visual language tailored to THIS topic",
    "narrative_arc": "Brief arc tying all {num_scenes} scenes together",
    "creative_direction": "What makes this video visually distinct and memorable",
    "technical_claims": ["Key factual invariants that must remain true"],
    "verified_examples": ["Exact verified inputs/outputs, equations, or state sequences"],
    "continuity_state": "Elements, colors, or code snippets persisting across scenes"
  }},
  "scenes": [
    {{
      "scene_id": "scene_001",
      "type": "INTRO|CONTENT|OUTRO",
      "scene_purpose": "Why this scene exists in the arc",
      "narrative_intent": "Hook, question, demonstration, contrast, reveal, or resolution",
      "visual_concept": "Why this representation best teaches this scene",
      "visual_description": "Concrete on-screen story viewers see",
      "composition": {{"layout": "freeform description", "focal_point": "primary visual", "safe_area": "keep bottom 28% clear for captions"}},
      "visual_hierarchy": ["primary focus", "secondary context", "accent detail"],
      "camera_direction": "Static hold OR purposeful zoom/pan/tracking move",
      "character_actions": [{{"speaker": "JUNIOR|SENIOR", "action": "optional reaction/pointer/badge cue when helpful"}}],
      "interaction_design": "How on-screen elements affect one another (optional)",
      "animation_choreography": "Cohesive timing, reveals, and intentional pauses",
      "transition": "Visual handoff to the next scene",
      "continuity_in": "What carries over from the previous scene",
      "continuity_out": "What stays/evolves into the next scene",
      "technical_accuracy_requirements": ["Exact facts this scene must not violate"],
      "concept": {{
        "idea": "Core idea of this scene",
        "pedagogical_goal": "What the viewer realizes here"
      }},
      "code_example": {{
        "story_mode": "CONCEPT_DEMO|PROCESS_SIMULATION|COMPARE_VS|TRACE_INTERNALS|MATH_VISUAL|DEBUG_TRAP|CUSTOM_STORY",
        "filename": "topic-appropriate filename",
        "stepper_labels": ["STEP1", "STEP2", "STEP3", "RULE"],
        "language": "python",
        "primary_code": "<optional 3-6 real accurate lines for THIS topic>",
        "secondary_code": "<optional comparison/follow-up/fixed lines>",
        "highlight_line": 1,
        "primary_output": "<exact real output of primary_code>",
        "secondary_output": "<exact real output of secondary_code>"
      }},
      "visual_metaphor": {{
        "abstract_concept": "core idea, process, tradeoff, equation, or pitfall",
        "concrete_representation": "direct technical visual OR analogy suited to THIS topic",
        "metaphor_type": "direct_technical|process_flow|comparison|container|transformation|relationship|state|quantity|hierarchy|custom",
        "visual_elements": [
          {{
            "id": "elem1",
            "element_type": "code_block|glass_card|node|data_packet|icon_badge|tag_pill|arrow|curved_arrow_elem|dashed_line_elem|progress_bar|brace_annotation|annulus_ring|sector_chart|boundary_box|label",
            "label": "short label if helpful",
            "position": "center|top_center|upper_center|lower_center|bottom_center|center_left|center_right",
            "size": "small|medium|large",
            "color": "named Manim color OR #RRGGBB hex"
          }}
        ]
      }},
      "transformation": {{
        "type": "open-ended descriptor",
        "sequence": [
          {{"action": "appear|fade_in|grow_from_center|slide_in_from_left|slide_in_from_right|pulse|circumscribe|flash|draw_arrow|move|transform|morph|write|flow", "target": "elem1", "duration_weight": 1.0, "description": "why", "timing_cue": "phrase or turn"}}
        ]
      }},
      "visual_events": [
        {{"event_type": "updater|particle_system|camera_track|equation_morph|simulation_stage|layered_effect|custom", "description": "optional rich event", "timing_cue": "phrase or turn", "params": {{}}}}
      ],
      "narration": {{
        "turns": [
          {{
            "speaker": "JUNIOR",
            "text": "Natural spoken turn advancing the explanation.",
            "emotion": "confident|curious|surprise|clarity|excited|satisfaction",
            "tone": "curious natural inflection, conversational pace",
            "pause_after_ms": 220
          }},
          {{
            "speaker": "SENIOR",
            "text": "<short pause> Natural spoken response explaining clearly.",
            "emotion": "curiosity|tension|dramatic|clarity|confident|satisfaction",
            "tone": "calm composed delivery, clear emphasis",
            "interrupt": false,
            "pause_after_ms": 450
          }}
        ],
        "text": "Full joined dialogue text of all turns in order",
        "emotion": "curiosity|tension|surprise|clarity|satisfaction|confident",
        "sound_effects": [
          {{"trigger_word": "exact spoken word from turns (optional)", "type": "impact|whoosh|reveal|pop|glitch|ding|click|swoosh|snap|success|warning", "intensity": "soft|medium|strong"}}
        ],
        "semantic_beats": [
          {{"beat_phrase": "key phrase/sentence from turns", "visual_sync": "anticipate/accompany/follow visual event", "target_elements": ["elem1"], "sync_mode": "anticipate|accompany|follow|pause", "speaker": "JUNIOR|SENIOR"}}
        ]
      }},
      "timing": {{ "cognitive_duration_estimate_seconds": {seconds_per_scene} }}
    }}
  ]
}}
```

Generate {num_scenes} technically accurate, visually original dialogue scenes for "{topic}" now.
'''


# =============================================================================
# SCENE SPEC GENERATOR CLASS
# =============================================================================

@dataclass
class GenerationConfig:
    """Configuration for scene specification generation."""
    max_scenes: int = 4
    min_scene_duration: float = 12.0
    max_scene_duration: float = 20.0
    target_scene_duration: float = 15.0
    aspect_ratio: str = "9:16"
    video_type: str = "short"  # "short" = casual/friendly, "regular" = professional


@dataclass
class ValidationReport:
    """Structured hard-error vs soft-warning validation result for one scene."""
    scene_id: str
    valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    score: float = 1.0
    breakdown: Dict[str, float] = field(default_factory=dict)
    repaired_fields: List[str] = field(default_factory=list)


class SceneSpecGenerator:
    """
    Generates validated scene specifications from topics.
    
    Flow:
    1. Call LLM with structured prompt
    2. Parse JSON response
    3. Validate against schema constraints
    4. Return validated specifications or errors
    """
    
    def __init__(self, llm_client, config: GenerationConfig = None):
        """
        Initialize generator.
        
        Args:
            llm_client: Any LLM client with a `generate(prompt: str) -> str` method
            config: Generation configuration
        """
        self.llm_client = llm_client
        self.config = config or GenerationConfig()
        self.last_publish_metadata: Optional[Dict[str, Any]] = None
        self.last_video_context: Optional[Dict[str, Any]] = None
        self.last_validation_reports: List[ValidationReport] = []
        self.last_parse_issues: List[Dict[str, Any]] = []

    @staticmethod
    def _build_semantic_contract_block(contract: dict) -> str:
        """Render visual contract strictly as semantic invariants (NOT layout mandates)."""
        entities = contract.get("entities", [])
        behaviors = contract.get("behaviors", [])
        chain = contract.get("transformation_chain", [])
        lines = [
            "## SEMANTIC INVARIANTS (PROTECT ACCURACY — DO NOT RESTRICT CREATIVITY)",
            "Honor the technical roles, cause-and-effect relationships, and conceptual progression below.",
            "You have FULL creative freedom over visual layout, artistic style, object count, animation count, metaphor vs direct view, and camera movement.",
        ]
        if entities:
            ent_items = [
                f"{e.get('type', '?')} ({e.get('semantic_role', '')})" if isinstance(e, dict) else str(e)
                for e in entities[:10]
            ]
            lines.append("Key concept entities/roles: " + "; ".join(ent_items))
        if behaviors:
            lines.append("Conceptual behaviors to represent accurately: " + ", ".join(str(b) for b in behaviors[:10]))
        if chain:
            c_items = [
                f"{s.get('from_state', '?')} -> {s.get('to_state', '?')}" if isinstance(s, dict) else str(s)
                for s in chain[:8]
            ]
            lines.append("Cause-and-effect progression: " + " | ".join(c_items))
        return "\n".join(lines)

    @staticmethod
    def _check_code_technical_consistency(spec: SceneSpecification) -> List[str]:
        """Safe read-only static verification for code_example (never executes untrusted code)."""
        errors: List[str] = []
        code_ex = getattr(spec, "code_example", None)
        if not isinstance(code_ex, dict):
            return errors
        lang = str(code_ex.get("language") or "python").lower()
        p_code = code_ex.get("primary_code") or code_ex.get("buggy_code") or ""
        s_code = code_ex.get("secondary_code") or code_ex.get("fixed_code") or ""
        hl_line = code_ex.get("highlight_line") if code_ex.get("highlight_line") is not None else code_ex.get("bug_line")

        if lang == "python":
            for field_name, snippet in (("primary_code", p_code), ("secondary_code", s_code)):
                if snippet and snippet.strip():
                    try:
                        ast.parse(snippet)
                    except SyntaxError as exc:
                        # Allow explicit intentional SyntaxError demos in DEBUG_TRAP mode
                        out_txt = str(code_ex.get("primary_output") or code_ex.get("error_output") or "").lower()
                        if not (field_name == "primary_code" and code_ex.get("story_mode") == "DEBUG_TRAP" and "syntaxerror" in out_txt):
                            errors.append(
                                f"code_example.{field_name} has Python SyntaxError at line {exc.lineno}: {exc.msg}"
                            )
        if hl_line is not None and p_code:
            line_count = len(p_code.splitlines())
            if hl_line < 1 or hl_line > line_count:
                errors.append(
                    f"code_example.highlight_line ({hl_line}) out of bounds for {line_count}-line primary_code"
                )
        if code_ex.get("story_mode") == "DEBUG_TRAP":
            p_out = str(code_ex.get("primary_output") or code_ex.get("error_output") or "").strip()
            s_out = str(code_ex.get("secondary_output") or code_ex.get("fixed_output") or "").strip()
            if p_code and s_code and p_code.strip() == s_code.strip():
                errors.append("DEBUG_TRAP primary_code and secondary_code are identical")
            if p_out and s_out and p_out == s_out:
                errors.append("DEBUG_TRAP primary_output and secondary_output are identical")
        return errors
    
    def generate_specifications(
        self,
        topic: str,
        total_duration: int,
        visual_contracts: Optional[List[dict]] = None,
        series_context: Optional[dict] = None,
        dialogue_mode: Optional[bool] = None,
    ) -> Tuple[List[SceneSpecification], List[str]]:
        """
        Generate scene specifications for a topic.
        
        Args:
            topic: The educational topic to explain
            total_duration: Total video duration in seconds
            visual_contracts: Optional list of visual contract dicts (one per segment).
                When provided, the FIRST contract's depiction_mode and entities
                are injected as HIGHEST AUTHORITY at the top of the prompt.
            series_context: Optional weekly-plan series metadata dict.
            dialogue_mode: Override Option B 2-voice Spot-the-Bug mode (defaults to env config).
            
        Returns:
            Tuple of (list of validated specs, list of error messages)
        """
        if dialogue_mode is None:
            try:
                from ..model_config import DIALOGUE_MODE_ENABLED
                dialogue_mode = DIALOGUE_MODE_ENABLED
            except ImportError:
                dialogue_mode = True

        # Calculate scene count — Option B needs its full 4-scene arc (Hook → Break → Fix → Rule)
        if dialogue_mode and total_duration >= 45:
            num_scenes = 4
        elif getattr(self.config, 'video_type', 'short') == 'short' and total_duration < 60:
            num_scenes = 3  # Intro, Content, Outro
        else:
            num_scenes = max(3, min(
                self.config.max_scenes,
                int(total_duration / self.config.target_scene_duration)
            ))
            
        seconds_per_scene = total_duration / num_scenes
        
        logger.info(
            f"🎭 Generating {'DIALOGUE (Option B: JR vs SR)' if dialogue_mode else 'single-voice'} "
            f"specs for '{topic}' ({total_duration}s)"
        )
        logger.info(f"   Target: {num_scenes} scenes (~{seconds_per_scene:.1f}s each)")
        logger.info(f"   Style: {getattr(self.config, 'video_type', 'short').upper()} (Head/Tail enforced)")

        # ── Build semantic invariant contract block (never forces layout/quotas) ──
        visual_contract_block = ""
        if dialogue_mode:
            visual_contract_block = (
                "(Adaptive Junior vs Senior dialogue mode — choose the story_mode and visual "
                "approach that genuinely serve the topic; no forced template or quotas.)"
            )
        elif visual_contracts:
            primary_contract = visual_contracts[0] if visual_contracts else {}
            if primary_contract:
                visual_contract_block = self._build_semantic_contract_block(primary_contract)
                mode = primary_contract.get("depiction_mode", "simulation")
                logger.info(
                    f"🔒 Semantic invariants injected (source depiction_mode={mode}, "
                    f"entities={len(primary_contract.get('entities', []))}, "
                    f"behaviors={len(primary_contract.get('behaviors', []))})"
                )

        self.last_publish_metadata = None
        self.last_video_context = None
        self.last_validation_reports = []
        self.last_parse_issues = []
        if not visual_contract_block:
            visual_contract_block = "(No external semantic invariants provided — design freely for accuracy and clarity.)"

        series_metadata_block = ""
        if series_context and series_context.get("part_number"):
            pn = series_context.get("part_number")
            tp = series_context.get("total_parts") or "?"
            sub = series_context.get("subtitle") or ""
            series_metadata_block = (
                f"\n## SERIES INFO (MANDATORY for metadata.title & metadata.description)\n"
                f"- This is Part {pn} of {tp} in the \"{topic}\" series.\n"
                f"- Part subtitle: \"{sub}\"\n"
                f"- `metadata.title` MUST include \"Part {pn}\" (or \"Day {pn}\") and \"#Shorts\", under 100 chars.\n"
                f"- `metadata.description` should mention this is Part {pn}/{tp} of the series.\n"
            )
        
        # Build prompt (Option B dialogue prompt or single-voice fallback)
        prompt_template = DIALOGUE_SCENE_SPEC_PROMPT if dialogue_mode else SCENE_SPEC_GENERATION_PROMPT
        prompt = prompt_template.format(
            topic=topic,
            duration=total_duration,
            num_scenes=num_scenes,
            seconds_per_scene=int(seconds_per_scene),
            aspect_ratio=self.config.aspect_ratio,
            visual_contract_block=visual_contract_block,
            series_metadata_block=series_metadata_block,
        )
        
        try:
            # Call LLM
            logger.info(f"📤 Calling LLM for {num_scenes} scene specs...")
            response = self.llm_client.generate(prompt)
            
            if not response:
                raise ValueError("LLM returned empty response")
            
            # Log the raw narration for analysis (Requested by user)
            self._log_generated_narration(response)
            
            logger.info(f"📥 Received response: {len(response)} chars")
            
            # Parse JSON payload (supports {"metadata", "video", "scenes"}, {"metadata", "scenes"}, or legacy [...])
            specs_data, raw_metadata, raw_video_ctx = self._extract_json_full_payload(response)
            self.last_publish_metadata = self._normalize_publish_metadata(
                raw_metadata, topic, series_context
            )
            self.last_video_context = raw_video_ctx if isinstance(raw_video_ctx, dict) else None
            if self.last_publish_metadata:
                logger.info(
                    f"📦 Extracted publish metadata from scene specs "
                    f"(title='{self.last_publish_metadata['title'][:50]}...', "
                    f"tags={len(self.last_publish_metadata['tags'])}, "
                    f"hashtags={len(self.last_publish_metadata['hashtags'])})"
                )
            if self.last_video_context:
                logger.info(
                    f"🎬 Extracted video creative envelope "
                    f"(story_mode={self.last_video_context.get('story_mode', '?')}, "
                    f"audience={self.last_video_context.get('audience_level', '?')})"
                )
            logger.info(f"✅ Parsed {len(specs_data)} scene specifications from JSON")
            
            # Parse, run hard validation + safe targeted repair (never truncates valid creative work)
            specs = []
            all_errors = []
            validator = SpecificationValidator(strict_mode=False)
            
            for i, spec_data in enumerate(specs_data):
                try:
                    if not isinstance(spec_data, dict):
                        all_errors.append(
                            f"Scene {i+1}: Expected scene object dict, got {type(spec_data).__name__}"
                        )
                        continue
                    spec_copy = copy.deepcopy(spec_data)
                    if "timing" not in spec_copy or not isinstance(spec_copy.get("timing"), dict):
                        spec_copy["timing"] = {}
                    spec_copy["timing"].setdefault("cognitive_duration_estimate_seconds", seconds_per_scene)
                    if float(spec_copy["timing"].get("cognitive_duration_estimate_seconds") or 0) <= 0:
                        spec_copy["timing"]["cognitive_duration_estimate_seconds"] = seconds_per_scene

                    spec = self._parse_spec(spec_copy, i, video_context=self.last_video_context)
                    is_valid, hard_errors, soft_warnings = spec.validate_detailed()
                    tech_errors = self._check_code_technical_consistency(spec)
                    repaired_fields: List[str] = []

                    if not is_valid:
                        repaired_spec, repaired_fields = self._repair_spec_data(spec_copy, i, hard_errors, video_context=self.last_video_context)
                        if repaired_spec is not None:
                            spec = repaired_spec
                            is_valid, hard_errors, soft_warnings = spec.validate_detailed()
                            tech_errors = self._check_code_technical_consistency(spec)
                            logger.info(
                                f"🔧 Scene {i+1} targeted repair applied: {', '.join(repaired_fields) or 'normalized'}"
                            )

                    combined_errors = hard_errors + tech_errors
                    if combined_errors:
                        all_errors.extend([f"Scene {i+1}: {e}" for e in combined_errors])

                    report = validator.inspect_single(spec, extra_errors=tech_errors, extra_warnings=soft_warnings)
                    report.repaired_fields = repaired_fields
                    self.last_validation_reports.append(report)

                    specs.append(spec)
                    logger.debug(
                        f"✅ Scene {i+1} parsed (valid={report.valid}, score={report.score:.2f}, "
                        f"warnings={len(report.warnings)})"
                    )
                        
                except Exception as e:
                    all_errors.append(f"Scene {i+1}: Failed to parse - {str(e)}")
            
            return specs, all_errors
            
        except Exception as e:
            logger.error(f"Scene spec generation failed: {e}")
            return [], [f"Generation failed: {str(e)}"]

    def _log_generated_narration(self, response_text: str):
        """Extract and log narration (or JR/SR dialogue turns) for analysis."""
        try:
            logger.info("📜 --- GENERATED NARRATION ANALYSIS ---")
            import re
            turn_matches = re.findall(
                r'"speaker"\s*:\s*"(JUNIOR|SENIOR)"[^}]*?"text"\s*:\s*"((?:\\.|[^"\\])*)"',
                response_text,
                flags=re.IGNORECASE | re.DOTALL,
            )
            if turn_matches:
                for i, (spk, txt) in enumerate(turn_matches):
                    clean = txt.replace('\\"', '"').replace("\\n", " ")
                    logger.info(f"   Turn {i+1} [{spk.upper()}]: \"{clean}\"")
            else:
                narrations = re.findall(r'"text":\s*"(.*?)"', response_text)
                for i, text in enumerate(narrations):
                    logger.info(f"   Scene {i+1}: \"{text}\"")
                    if i == 0:
                        logger.info("   (Check: Is this a good hook?)")
                    if i == len(narrations) - 1:
                        logger.info("   (Check: Is this a good wrap-up?)")
            logger.info("----------------------------------------")
        except Exception:
            pass  # Don't fail if logging fails
    
    @staticmethod
    def _find_balanced_json(text: str, start_idx: int, open_ch: str, close_ch: str) -> int:
        """Return exclusive end index of balanced JSON block, ignoring braces inside strings."""
        depth = 0
        in_str = False
        escaped = False
        for i in range(start_idx, len(text)):
            ch = text[i]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return i + 1
        return -1

    def _extract_json_full_payload(
        self, response: str
    ) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """Extract (scenes, metadata, video_context) using string-literal-aware JSON parsing."""
        if not response:
            raise ValueError("Empty response from LLM")

        def _unwrap(obj):
            if isinstance(obj, dict) and isinstance(obj.get("scenes"), list):
                meta = obj.get("metadata")
                vctx = obj.get("video") if isinstance(obj.get("video"), dict) else (
                    obj.get("video_context") if isinstance(obj.get("video_context"), dict) else None
                )
                return obj["scenes"], meta if isinstance(meta, dict) else None, vctx
            if isinstance(obj, list):
                return obj, None, None
            return None

        # Strategy 1: fenced ```json ... ``` blocks
        for match in re.finditer(r'```(?:json)?\s*([\s\S]*?)\s*```', response):
            candidate = match.group(1).strip()
            if not candidate.startswith(("{", "[")):
                continue
            for raw_text in (candidate, self._fix_common_json_issues(candidate)):
                try:
                    unwrapped = _unwrap(json.loads(raw_text))
                    if unwrapped is not None:
                        return unwrapped
                except json.JSONDecodeError:
                    continue

        # Strategy 2: balanced outermost { ... } (ignores braces inside quoted strings!)
        cleaned = re.sub(r'```(?:json)?', '', response).strip()
        obj_start = cleaned.find("{")
        arr_start = cleaned.find("[")
        if obj_start != -1 and (arr_start == -1 or obj_start < arr_start):
            obj_end = self._find_balanced_json(cleaned, obj_start, "{", "}")
            if obj_end > obj_start:
                obj_str = cleaned[obj_start:obj_end]
                for raw_text in (obj_str, self._fix_common_json_issues(obj_str)):
                    try:
                        unwrapped = _unwrap(json.loads(raw_text))
                        if unwrapped is not None:
                            return unwrapped
                    except json.JSONDecodeError:
                        continue

        # Strategy 3: balanced JSON array fallback
        return self._extract_json(response), None, None

    def _extract_json_payload(
        self, response: str
    ) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """Backward-compatible wrapper returning (scenes, metadata)."""
        scenes, meta, _vctx = self._extract_json_full_payload(response)
        return scenes, meta

    @staticmethod
    def _normalize_publish_metadata(
        raw: Optional[Dict[str, Any]],
        topic: str,
        series_context: Optional[dict] = None,
    ) -> Optional[Dict[str, Any]]:
        """Normalize embedded metadata dict to match YouTube/Instagram publisher contracts."""
        import re

        if not isinstance(raw, dict):
            return None

        title = re.sub(r"\s+", " ", str(raw.get("title") or "")).strip()
        description = str(raw.get("description") or "").strip()
        if not title and not description:
            return None

        clean_topic = topic.replace('"', "").replace("'", "").strip()
        if not title:
            title = f"Learn {clean_topic} in 60 Seconds! #Shorts"

        pn = series_context.get("part_number") if series_context else None
        tp = series_context.get("total_parts") if series_context else None
        sub = (series_context.get("subtitle") or "").strip() if series_context else ""
        if pn and pn > 0:
            tl = title.lower()
            if f"part {pn}" not in tl and f"day {pn}" not in tl:
                if sub:
                    title = f"{clean_topic} Part {pn}: {sub} #Shorts"
                else:
                    title = f"{clean_topic} Part {pn} #Shorts"

        if "#shorts" not in title.lower():
            title = f"{title} #Shorts"
        if len(title) > 100:
            suffix = " #Shorts"
            core = re.sub(r"\s*#shorts\b", "", title, flags=re.IGNORECASE).strip()
            title = f"{core[: 100 - len(suffix) - 3].rstrip()}...{suffix}"

        if not description:
            series_note = f"\n\nPart {pn}/{tp} of the {clean_topic} series!" if pn and tp else ""
            description = (
                f"Quick breakdown of {clean_topic} by Code Tapasya!{series_note}\n\n"
                "#Programming #Coding #Tutorial #LearnToCode #Shorts"
            )

        raw_tags = raw.get("tags") or []
        if isinstance(raw_tags, str):
            raw_tags = raw_tags.split(",")
        tags: List[str] = []
        seen_tags = set()
        for item in raw_tags:
            t = str(item).strip().lstrip("#").strip()
            if t and t.lower() not in seen_tags:
                seen_tags.add(t.lower())
                tags.append(t)
            if len(tags) >= 15:
                break
        if not tags:
            tags = ["programming", "coding", "tutorial", "shorts", "education", "tech", "developer"]

        raw_hashtags = raw.get("hashtags") or []
        if isinstance(raw_hashtags, str):
            raw_hashtags = re.split(r"[\s,]+", raw_hashtags)
        hashtags: List[str] = []
        seen_hs = set()
        for item in raw_hashtags:
            h = re.sub(r"\s+", "", str(item).strip())
            if not h:
                continue
            if not h.startswith("#"):
                h = f"#{h}"
            if len(h) > 1 and h.lower() not in seen_hs:
                seen_hs.add(h.lower())
                hashtags.append(h)
            if len(hashtags) >= 20:
                break

        result: Dict[str, Any] = {
            "title": title,
            "description": description,
            "tags": tags,
        }
        if hashtags:
            result["hashtags"] = hashtags
        return result

    def _extract_json(self, response: str) -> List[Dict[str, Any]]:
        """Extract JSON array from LLM response with robust parsing."""
        import re
        
        if not response:
            raise ValueError("Empty response from LLM")
        
        original_response = response
        response = response.strip()
        
        # Log first 500 chars for debugging
        logger.debug(f"🔍 Raw LLM response (first 500 chars): {response[:500]}")
        
        # Strategy 1: Try to find ```json ... ``` blocks
        json_block_match = re.search(r'```(?:json)?\s*(\[[\s\S]*?\])\s*```', response)
        if json_block_match:
            json_str = json_block_match.group(1)
            logger.debug(f"✅ Found JSON in markdown code block")
            try:
                return json.loads(json_str)
            except json.JSONDecodeError as e:
                logger.warning(f"⚠️ JSON in code block invalid: {e}")
        
        # Strategy 2: Remove all markdown code block markers and try again
        response_cleaned = re.sub(r'```(?:json)?', '', response)
        response_cleaned = response_cleaned.strip()
        
        # Strategy 3: Balanced [ ... ] pair (string-literal-aware)
        start = response_cleaned.find("[")
        if start != -1:
            end = self._find_balanced_json(response_cleaned, start, "[", "]")
            if end > start:
                json_str = response_cleaned[start:end]
                logger.debug(f"✅ Extracted JSON array from position {start} to {end}")
                for raw_text in (json_str, self._fix_common_json_issues(json_str)):
                    try:
                        parsed = json.loads(raw_text)
                        if isinstance(parsed, list):
                            return parsed
                    except json.JSONDecodeError as e:
                        logger.debug(f"🔍 JSON array attempt failed: {e}")
        
        # Log failure details
        logger.error(f"❌ Could not extract JSON from response")
        logger.error(f"🔍 Response preview: {original_response[:1000]}")
        raise ValueError(f"No valid JSON array found in response. Response started with: '{original_response[:100]}...'")
    
    def _extract_json_single(self, response: str) -> Optional[Dict[str, Any]]:
        """Extract a single JSON object from LLM response.

        Used by the semantic alignment refinement loop where the LLM returns
        one improved scene spec (not an array).  Falls back to extracting the
        first element of a JSON array if the LLM wraps it.
        """
        import re

        if not response:
            return None

        response = response.strip()

        # Strategy 1: ```json ... ``` block
        json_block = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', response)
        if json_block:
            try:
                return json.loads(json_block.group(1))
            except json.JSONDecodeError:
                pass

        # Strategy 2: Balanced { ... } pair (string-literal-aware)
        start = response.find("{")
        if start != -1:
            end = self._find_balanced_json(response, start, "{", "}")
            if end > start:
                obj_str = response[start:end]
                for raw_text in (obj_str, self._fix_common_json_issues(obj_str)):
                    try:
                        parsed = json.loads(raw_text)
                        if isinstance(parsed, dict):
                            return parsed
                    except json.JSONDecodeError:
                        pass

        # Strategy 3: LLM returned an array — take first element
        try:
            arr = self._extract_json(response)
            if arr and isinstance(arr, list) and len(arr) > 0:
                return arr[0]
        except (ValueError, json.JSONDecodeError):
            pass

        logger.warning("Could not extract single JSON object from refinement response")
        return None

    def _fix_common_json_issues(self, json_str: str) -> str:
        """Attempt to fix common JSON formatting issues from LLMs."""
        import re
        
        # Fix trailing commas before ] or }
        json_str = re.sub(r',\s*([}\]])', r'\1', json_str)
        
        # Fix single quotes to double quotes (careful with apostrophes)
        # Only replace single quotes that are likely JSON delimiters
        json_str = re.sub(r"(?<=[{,:\[])\s*'([^']*?)'\s*(?=[},:\]])", r'"\1"', json_str)
        
        # Remove comments (// style)
        json_str = re.sub(r'//.*?(?=\n|$)', '', json_str)
        
        # Fix unquoted keys (e.g., {key: "value"} -> {"key": "value"})
        json_str = re.sub(r'{\s*(\w+)\s*:', r'{"\1":', json_str)
        json_str = re.sub(r',\s*(\w+)\s*:', r',"\1":', json_str)
        
        return json_str
    
    # Allowed Manim colors
    ALLOWED_COLORS = {"BLUE", "RED", "GREEN", "YELLOW", "WHITE", "ORANGE", 
                      "PINK", "PURPLE", "TEAL", "GOLD", "MAROON", "GRAY"}
    
    # Color mapping for common invalid colors
    COLOR_FALLBACKS = {
        "CYAN": "TEAL",
        "LIME": "GREEN", 
        "MAGENTA": "PINK",
        "AQUA": "TEAL",
        "NAVY": "BLUE",
        "SILVER": "GRAY",
        "BLACK": "GRAY",
        "BROWN": "MAROON",
        "INDIGO": "PURPLE",
        "VIOLET": "PURPLE",
    }
    
    def _record_parse_issue(self, field_path: str, raw_value: Any, message: str, severity: str = "warning"):
        """Record explicit parse diagnostic rather than silently swallowing invalid values."""
        self.last_parse_issues.append({
            "field": field_path,
            "value": raw_value,
            "severity": severity,
            "message": message,
        })

    def _sanitize_color(self, color: str, field_path: str = "color") -> str:
        """Accept valid Manim palette colors and #RGB/#RRGGBB hex; flag unknown colors explicitly."""
        if not color:
            return "BLUE"
        if isinstance(color, list):
            color = color[0] if color else "BLUE"
        color_str = str(color).strip()
        if is_valid_color_spec(color_str):
            return color_str if color_str.startswith("#") else color_str.upper()
        color_upper = color_str.upper()
        if color_upper in self.COLOR_FALLBACKS:
            mapped = self.COLOR_FALLBACKS[color_upper]
            self._record_parse_issue(field_path, color_str, f"Mapped color alias '{color_str}' -> '{mapped}'", "info")
            return mapped
        # Preserve original invalid color string so hard validation surfaces it clearly!
        self._record_parse_issue(field_path, color_str, f"Unsupported color '{color_str}'", "error")
        logger.warning(f"⚠️ Unsupported color '{color_str}' at {field_path} (preserved for validation)")
        return color_str
    
    # =========================================================================
    # ROBUST ENUM PARSING WITH ALIAS MAPPINGS
    # =========================================================================
    
    # ElementType aliases - maps common LLM outputs to valid enum values
    ELEMENT_TYPE_ALIASES = {
        "text": "label", "TEXT": "label", "title": "label", "heading": "label",
        "box": "boundary_box", "container": "boundary_box", "frame": "boundary_box",
        "rect": "rectangle", "square": "rectangle", "block": "rectangle",
        "ball": "circle", "dot": "node", "point": "node", "icon": "node",
        "line": "arrow", "connector": "arrow", "link": "arrow",
        "checkpoint": "checkpoint", "check": "checkpoint", "checkmark": "checkpoint",
        # v0.19.0 expanded element type aliases
        "star": "star_badge", "star_badge": "star_badge", "badge_star": "star_badge", "achievement": "star_badge",
        "curved_arrow": "curved_arrow_elem", "curved_arrow_elem": "curved_arrow_elem", "arc_arrow": "curved_arrow_elem",
        "dashed_line": "dashed_line_elem", "dashed_line_elem": "dashed_line_elem", "dotted_line": "dashed_line_elem",
        "brace": "brace_annotation", "brace_annotation": "brace_annotation", "annotation": "brace_annotation", "bracket": "brace_annotation",
        "annulus": "annulus_ring", "annulus_ring": "annulus_ring", "ring": "annulus_ring", "donut": "annulus_ring",
        "sector": "sector_chart", "sector_chart": "sector_chart", "pie": "sector_chart", "pie_slice": "sector_chart",
    }
    
    # Position aliases - maps simplified position names to valid enum values  
    POSITION_ALIASES = {
        "center": "center", "middle": "center", "mid": "center",
        "top": "top_center", "up": "top_center", "upper": "upper_center",
        "bottom": "bottom_center", "down": "bottom_center", "lower": "lower_center",
        "left": "center_left", "leftside": "center_left",
        "right": "center_right", "rightside": "center_right",
        # Top row aliases
        "top-left": "top_left", "topleft": "top_left",
        "top-right": "top_right", "topright": "top_right",
        "top-center": "top_center", "topcenter": "top_center",
        # Upper row aliases (5-row grid — distinct from top)
        "upper-left": "upper_left", "upperleft": "upper_left", "upper_left": "upper_left",
        "upper-right": "upper_right", "upperright": "upper_right", "upper_right": "upper_right",
        "upper-center": "upper_center", "uppercenter": "upper_center", "upper_center": "upper_center",
        # Lower row aliases (5-row grid — distinct from bottom)
        "lower-left": "lower_left", "lowerleft": "lower_left", "lower_left": "lower_left",
        "lower-right": "lower_right", "lowerright": "lower_right", "lower_right": "lower_right",
        "lower-center": "lower_center", "lowercenter": "lower_center", "lower_center": "lower_center",
        # Bottom row aliases
        "bottom-left": "bottom_left", "bottomleft": "bottom_left",
        "bottom-right": "bottom_right", "bottomright": "bottom_right",
        "bottom-center": "bottom_center", "bottomcenter": "bottom_center",
    }
    
    # TransformAction aliases - maps common animation verbs to valid enum values
    ACTION_ALIASES = {
        # Appear variants
        "appear": "appear", "show": "appear", "display": "appear", "reveal": "appear",
        "enter": "enter", "come_in": "enter", "pop": "appear",
        "grow_from_center": "grow_from_center", "grow": "grow_from_center", "expand": "grow_from_center",
        "fade_in": "fade_in", "fadein": "fade_in", "materialize": "fade_in",
        "slide_in": "slide_in", "slidein": "slide_in", "slide": "slide_in",
        "slide_in_from_left": "slide_in_from_left", "slide_from_left": "slide_in_from_left",
        "slide_in_from_right": "slide_in_from_right", "slide_from_right": "slide_in_from_right",
        "slide_in_from_top": "slide_in_from_top", "slide_from_top": "slide_in_from_top",
        "slide_in_from_bottom": "slide_in_from_bottom", "slide_from_bottom": "slide_in_from_bottom",
        "bounce": "bounce", "spring": "bounce", "hop": "bounce",
        # Emphasis variants
        "pulse": "pulse", "throb": "pulse", "beat": "pulse",
        "flash": "flash", "blink": "flash", "sparkle": "flash", "pop": "flash",
        "highlight": "highlight", "emphasize": "emphasize", "focus": "focus",
        "indicate": "highlight", "point": "highlight", "call_out": "highlight",
        "wiggle": "wiggle", "shake": "wiggle", "wobble": "wiggle",
        "glow": "glow", "shine": "glow", "radiate": "glow",
        # Scale variants
        "zoom": "zoom_in", "zoom_in": "zoom_in", "magnify": "zoom_in", "enlarge": "zoom_in",
        "zoom_out": "zoom_out", "shrink_view": "zoom_out", "minimize": "zoom_out",
        "scale": "scale", "resize": "scale", "grow_scale": "scale",
        "shrink": "shrink", "reduce": "shrink", "contract": "shrink",
        # Move variants
        "move": "move", "shift": "move", "relocate": "move", "translate": "move",
        # Exit variants
        "disappear": "disappear", "hide": "disappear", "remove": "disappear",
        "exit": "exit", "leave": "exit", "go_away": "exit",
        "fade_out": "fade_out", "fadeout": "fade_out", "vanish": "fade_out",
        # Transform variants
        "transform": "transform", "morph": "transform", "change": "transform",
        # Rotate variants
        "spin": "spin", "rotate": "spin", "turn": "spin", "twist": "spin",
        # Connect variants
        "connect": "connect", "link": "connect", "attach": "connect",
        "flow": "flow", "animate_path": "flow",
        # Drawing / emphasis extras
        "draw_border_then_fill": "draw_border_then_fill", "draw_border": "draw_border_then_fill",
        "draw_and_fill": "draw_border_then_fill", "border_fill": "draw_border_then_fill",
        "draw_arrow": "draw_arrow", "arrow": "draw_arrow", "create_arrow": "draw_arrow",
        "circumscribe": "circumscribe", "circle": "circumscribe", "outline": "circumscribe",
        # v0.19.0 expanded animation aliases
        "write": "write", "handwrite": "write", "draw_text": "write", "pen": "write",
        "apply_wave": "apply_wave", "wave": "wave", "ripple": "ripple", "undulate": "apply_wave",
        "circle_indicate": "circle_indicate", "circle_highlight": "circle_indicate", "ring_highlight": "circle_indicate",
        "surround": "surround", "surround_highlight": "surround", "box_highlight": "surround",
        "grow_from_point": "grow_from_point", "grow_from": "grow_from_point", "spawn": "grow_from_point",
        "fade_transform": "fade_transform", "cross_fade": "fade_transform", "morph_fade": "fade_transform",
        "show_passing_flash": "show_passing_flash", "trace": "trace", "border_flash": "show_passing_flash",
        "morph": "morph", "shapeshift": "morph", "evolve": "morph",
    }
    
    def _safe_parse_element_type(self, value: str) -> ElementType:
        """Parse element type with alias support and fallback."""
        if not value:
            return ElementType.NODE
        
        # Handle list values (LLM sometimes returns lists)
        if isinstance(value, list):
            value = value[0] if value else "node"
        
        # Ensure string
        value = str(value)
        value_lower = value.lower().strip()
        
        # Direct match
        try:
            return ElementType(value_lower)
        except ValueError:
            pass
        
        # Alias match
        if value_lower in self.ELEMENT_TYPE_ALIASES:
            aliased = self.ELEMENT_TYPE_ALIASES[value_lower]
            logger.debug(f"🔄 ElementType '{value}' → '{aliased}'")
            return ElementType(aliased)
        
        # Fallback
        logger.warning(f"⚠️ Unknown element_type '{value}', using NODE")
        return ElementType.NODE
    
    def _safe_get_string(self, value: Any, default: str = "") -> str:
        """Safely extract a string from a value that might be a list or other type."""
        if value is None:
            return default
        if isinstance(value, list):
            return str(value[0]) if value else default
        if isinstance(value, dict):
            return str(value.get("id", value.get("value", default)))
        return str(value)
    
    def _safe_parse_position(self, value: str) -> Position:
        """Parse position with alias support and fallback."""
        if not value:
            return Position.CENTER
        
        # Handle list values (LLM sometimes returns lists like ["CENTER"] or [0, 0])
        if isinstance(value, list):
            if len(value) == 0:
                return Position.CENTER
            # If it's a coordinate pair like [0, 0], map to position
            if len(value) >= 2 and all(isinstance(v, (int, float)) for v in value[:2]):
                x, y = value[0], value[1]
                # Map coordinates to positions
                if y > 0.3:
                    return Position.TOP if abs(x) < 0.3 else (Position.TOP_LEFT if x < 0 else Position.TOP_RIGHT)
                elif y < -0.3:
                    return Position.BOTTOM if abs(x) < 0.3 else (Position.BOTTOM_LEFT if x < 0 else Position.BOTTOM_RIGHT)
                else:
                    return Position.CENTER if abs(x) < 0.3 else (Position.LEFT if x < 0 else Position.RIGHT)
            value = str(value[0])
        
        # Ensure string
        value = str(value)
        value_lower = value.lower().strip().replace(" ", "_")
        
        # Direct match
        try:
            return Position(value_lower)
        except ValueError:
            pass
        
        # Alias match
        if value_lower in self.POSITION_ALIASES:
            aliased = self.POSITION_ALIASES[value_lower]
            logger.debug(f"🔄 Position '{value}' → '{aliased}'")
            return Position(aliased)
        
        # Fuzzy match: strip trailing punctuation, fix double chars
        import re as _re
        import difflib
        cleaned = _re.sub(r"['\"\s]+$", "", value_lower)  # strip trailing quotes
        cleaned = _re.sub(r'(.)\1{2,}', r'\1\1', cleaned)  # collapse triple+ chars
        # Try cleaned value
        try:
            return Position(cleaned)
        except ValueError:
            pass
        if cleaned in self.POSITION_ALIASES:
            return Position(self.POSITION_ALIASES[cleaned])
        
        # Closest match from valid positions
        valid_positions = [p.value for p in Position]
        matches = difflib.get_close_matches(cleaned, valid_positions, n=1, cutoff=0.7)
        if matches:
            logger.info(f"🔄 Fuzzy position '{value}' → '{matches[0]}'")
            return Position(matches[0])
        
        # Fallback
        logger.warning(f"⚠️ Unknown position '{value}', using CENTER")
        return Position.CENTER
    
    def _safe_parse_action(self, value: str) -> TransformAction:
        """Parse transform action with alias support and fallback."""
        if not value:
            return TransformAction.APPEAR
        
        # Handle list values (LLM sometimes returns lists)
        if isinstance(value, list):
            value = value[0] if value else "appear"
        
        # Ensure string
        value = str(value)
        value_lower = value.lower().strip().replace(" ", "_")
        
        # Direct match
        try:
            return TransformAction(value_lower)
        except ValueError:
            pass
        
        # Alias match
        if value_lower in self.ACTION_ALIASES:
            aliased = self.ACTION_ALIASES[value_lower]
            logger.debug(f"🔄 TransformAction '{value}' → '{aliased}'")
            return TransformAction(aliased)
        
        # Strip trailing 's' (LLM sometimes pluralizes: "fades" → "fade", "draws" → "draw")
        if value_lower.endswith('s') and len(value_lower) > 3:
            stripped = value_lower[:-1]
            try:
                return TransformAction(stripped)
            except ValueError:
                pass
            if stripped in self.ACTION_ALIASES:
                aliased = self.ACTION_ALIASES[stripped]
                logger.debug(f"🔄 TransformAction '{value}' (depluralized) → '{aliased}'")
                return TransformAction(aliased)
        
        # Fuzzy match against all valid action values
        valid_actions = [a.value for a in TransformAction]
        all_candidates = valid_actions + list(self.ACTION_ALIASES.keys())
        matches = difflib.get_close_matches(value_lower, all_candidates, n=1, cutoff=0.7)
        if matches:
            best = matches[0]
            if best in self.ACTION_ALIASES:
                best = self.ACTION_ALIASES[best]
            logger.debug(f"🔄 Fuzzy action '{value}' → '{best}'")
            return TransformAction(best)
        
        # Final fallback — pick the closest semantic match instead of APPEAR
        # Map unknown actions to reasonable defaults based on keyword presence
        for keyword, action in [
            ("slide", "slide_in"), ("fade", "fade_in"), ("draw", "draw_border_then_fill"),
            ("grow", "grow_from_center"), ("shrink", "shrink"), ("zoom", "zoom_in"),
            ("scale", "scale"), ("spin", "spin"), ("flash", "flash"),
            ("glow", "glow"), ("pulse", "pulse"), ("wiggle", "wiggle"),
            ("bounce", "bounce"), ("arrow", "draw_arrow"), ("circle", "circumscribe"),
            ("highlight", "highlight"), ("emphasize", "emphasize"),
            ("move", "move"), ("exit", "exit"), ("enter", "enter"),
            ("disappear", "disappear"), ("appear", "appear"),
        ]:
            if keyword in value_lower:
                logger.debug(f"🔄 Keyword action '{value}' → '{action}'")
                return TransformAction(action)
        
        logger.debug(f"🔄 Unknown action '{value}', using APPEAR")
        return TransformAction.APPEAR
    
    def _parse_spec(
        self,
        data: Dict[str, Any],
        index: int,
        video_context: Optional[Dict[str, Any]] = None,
    ) -> SceneSpecification:
        """Parse a single scene spec preserving creative fields and flagging invalid values explicitly."""
        extension_events: List[Dict[str, Any]] = []
        raw_events = data.get("visual_events") or data.get("extension_events") or []
        if isinstance(raw_events, list):
            for ev in raw_events:
                if isinstance(ev, dict):
                    extension_events.append(copy.deepcopy(ev))

        vm_data = data.get("visual_metaphor", {}) if isinstance(data.get("visual_metaphor"), dict) else {}
        visual_elements = []
        raw_elements = vm_data.get("visual_elements", [])
        if isinstance(raw_elements, list):
            for elem_data in raw_elements:
                if not isinstance(elem_data, dict):
                    self._record_parse_issue(f"scene[{index}].visual_elements", elem_data, "Element entry must be an object", "error")
                    continue
                elem_id = self._safe_get_string(elem_data.get("id"), f"elem_{index}_{len(visual_elements)}")
                raw_etype = elem_data.get("element_type", "node")
                if raw_etype:
                    et_low = str(raw_etype[0] if isinstance(raw_etype, list) and raw_etype else raw_etype).lower().strip()
                    if et_low not in {e.value for e in ElementType} and et_low not in self.ELEMENT_TYPE_ALIASES:
                        self._record_parse_issue(
                            f"scene[{index}].elements.{elem_id}.element_type",
                            raw_etype,
                            f"Unsupported element_type '{raw_etype}' — preserved as extension event",
                            "warning",
                        )
                        extension_events.append({
                            "event_type": "custom_element",
                            "description": f"Custom element '{elem_id}' of type '{raw_etype}': {elem_data.get('label', '')}",
                            "params": copy.deepcopy(elem_data),
                        })
                raw_pos = elem_data.get("position")
                parsed_pos = None
                if raw_pos:
                    pos_low = str(raw_pos[0] if isinstance(raw_pos, list) and raw_pos else raw_pos).lower().strip().replace(" ", "_")
                    if (
                        not (isinstance(raw_pos, list) and len(raw_pos) >= 2 and all(isinstance(v, (int, float)) for v in raw_pos[:2]))
                        and pos_low not in {p.value for p in Position}
                        and pos_low not in self.POSITION_ALIASES
                    ):
                        self._record_parse_issue(
                            f"scene[{index}].elements.{elem_id}.position",
                            raw_pos,
                            f"Unknown position '{raw_pos}'",
                            "warning",
                        )
                    parsed_pos = self._safe_parse_position(raw_pos)
                visual_elements.append(VisualElement(
                    id=elem_id,
                    element_type=self._safe_parse_element_type(raw_etype),
                    label=self._safe_get_string(elem_data.get("label"), None),
                    color=self._sanitize_color(
                        elem_data.get("color", "BLUE"),
                        field_path=f"scene[{index}].elements.{elem_id}.color",
                    ),
                    position=parsed_pos,
                    relative_to=self._safe_get_string(elem_data.get("relative_to"), None),
                    size=self._safe_get_string(elem_data.get("size"), "medium")
                ))

        # Parse transformation steps without silently flattening custom/extension actions
        tr_data = data.get("transformation", {}) if isinstance(data.get("transformation"), dict) else {}
        transformation_steps = []
        raw_seq = tr_data.get("sequence", [])
        valid_action_vals = {a.value for a in TransformAction}
        if isinstance(raw_seq, list):
            for step_idx, step_data in enumerate(raw_seq):
                if not isinstance(step_data, dict):
                    continue
                raw_act = step_data.get("action", "appear")
                act_low = str(raw_act[0] if isinstance(raw_act, list) and raw_act else raw_act).lower().strip().replace(" ", "_")
                if act_low not in valid_action_vals and act_low not in self.ACTION_ALIASES:
                    # Preserve custom/creative action faithfully in extension_events rather than losing intent!
                    self._record_parse_issue(
                        f"scene[{index}].transformation.sequence[{step_idx}].action",
                        raw_act,
                        f"Custom action '{raw_act}' preserved in extension_events",
                        "warning",
                    )
                    extension_events.append({
                        "event_type": "custom_action",
                        "description": f"{raw_act} on '{step_data.get('target', '')}'",
                        "timing_cue": step_data.get("timing_cue") or step_data.get("narration_cue"),
                        "params": copy.deepcopy(step_data),
                    })
                    continue
                transformation_steps.append(TransformationStep(
                    action=self._safe_parse_action(raw_act),
                    target=self._safe_get_string(step_data.get("target"), ""),
                    to_position=self._safe_parse_position(step_data.get("to_position")) if step_data.get("to_position") else None,
                    to_element=self._safe_get_string(step_data.get("to_element"), None),
                    relative_to=self._safe_get_string(step_data.get("relative_to"), None),
                    duration_weight=step_data.get("duration_weight", 1.0),
                    description=self._safe_get_string(step_data.get("description"), None),
                    timing_cue=self._safe_get_string(step_data.get("timing_cue") or step_data.get("narration_cue"), None),
                    params=step_data.get("params") if isinstance(step_data.get("params"), dict) else None,
                ))

        # NO forced auto-generated APPEAR/HIGHLIGHT steps — creative silence/choreography is respected!

        # Parse phrase-level semantic beats (with optional sync_mode + speaker)
        narr_data = data.get("narration", {}) if isinstance(data.get("narration"), dict) else {}
        semantic_beats = []
        raw_beats = narr_data.get("semantic_beats", [])
        if isinstance(raw_beats, list):
            for beat_data in raw_beats:
                if not isinstance(beat_data, dict):
                    continue
                target_elems = beat_data.get("target_elements", [])
                if not isinstance(target_elems, list):
                    target_elems = [target_elems] if target_elems else []
                safe_targets = [
                    str(t[0]) if isinstance(t, list) and t else str(t)
                    for t in target_elems
                    if (isinstance(t, list) and t) or (not isinstance(t, list) and t)
                ]
                sync_mode = str(beat_data.get("sync_mode") or "accompany").strip().lower()
                if sync_mode not in ("anticipate", "accompany", "follow", "pause"):
                    sync_mode = "accompany"
                semantic_beats.append(SemanticBeat(
                    beat_phrase=self._safe_get_string(beat_data.get("beat_phrase"), ""),
                    visual_sync=self._safe_get_string(beat_data.get("visual_sync"), ""),
                    target_elements=safe_targets,
                    sync_mode=sync_mode,
                    speaker=self._safe_get_string(beat_data.get("speaker"), None),
                ))

        # Parse optional Option B dialogue turns & normalize speaker labels
        raw_turns = narr_data.get("turns") or []
        parsed_turns: List[Dict[str, Any]] = []
        if isinstance(raw_turns, list):
            for t in raw_turns:
                if not isinstance(t, dict):
                    continue
                t_text = str(t.get("text") or "").strip()
                if not t_text:
                    continue
                raw_spk = str(t.get("speaker") or "").strip().upper()
                if raw_spk in ("JR", "JUNIOR", "DEV", "HOST", "SPEAKER_1", "SPEAKER 1", "A"):
                    spk = "JUNIOR"
                elif raw_spk in ("SR", "SENIOR", "MENTOR", "LEAD", "SPEAKER_2", "SPEAKER 2", "B"):
                    spk = "SENIOR"
                else:
                    spk = "SENIOR" if (parsed_turns and parsed_turns[-1]["speaker"] == "JUNIOR") else "JUNIOR"
                pause_val = t.get("pause_after_ms")
                try:
                    pause_ms = int(pause_val) if pause_val is not None else None
                    if pause_ms is not None:
                        pause_ms = max(60, min(800, pause_ms))
                except (TypeError, ValueError):
                    pause_ms = None
                turn_obj: Dict[str, Any] = {
                    "speaker": spk,
                    "text": t_text,
                    "emotion": str(t.get("emotion") or narr_data.get("emotion") or "neutral").strip().lower(),
                }
                if t.get("interrupt"):
                    turn_obj["interrupt"] = True
                tone_str = str(t.get("tone") or "").strip()
                if tone_str:
                    turn_obj["tone"] = tone_str[:120]
                if pause_ms is not None:
                    turn_obj["pause_after_ms"] = pause_ms
                parsed_turns.append(turn_obj)

        narration_text = str(narr_data.get("text") or "").strip()
        if parsed_turns:
            # Always keep narration.text synchronized with the exact spoken turns
            narration_text = " ".join(t["text"] for t in parsed_turns)

        # Adaptive code_example (supports all story modes + legacy keys)
        raw_code = data.get("code_example")
        code_example: Optional[Dict[str, Any]] = None
        if isinstance(raw_code, dict):
            primary_code = str(raw_code.get("primary_code") or raw_code.get("buggy_code") or "").strip()
            secondary_code = str(raw_code.get("secondary_code") or raw_code.get("fixed_code") or "").strip()
            if primary_code or secondary_code:
                hl_raw = raw_code.get("highlight_line")
                if hl_raw is None:
                    hl_raw = raw_code.get("bug_line")
                try:
                    highlight_line = int(hl_raw) if hl_raw is not None else None
                except (TypeError, ValueError):
                    highlight_line = None
                raw_mode = str(raw_code.get("story_mode") or "").strip().upper()
                valid_modes = {
                    "CONCEPT_DEMO", "PROCESS_SIMULATION", "COMPARE_VS",
                    "TRACE_INTERNALS", "MATH_VISUAL", "DEBUG_TRAP", "CUSTOM_STORY",
                }
                story_mode = raw_mode if raw_mode in valid_modes else "CONCEPT_DEMO"
                raw_steps = raw_code.get("stepper_labels")
                stepper_labels = (
                    [str(s).strip().upper()[:10] for s in raw_steps[:4] if str(s).strip()]
                    if isinstance(raw_steps, list)
                    else []
                )
                primary_out = str(raw_code.get("primary_output") or raw_code.get("error_output") or "").strip()
                secondary_out = str(raw_code.get("secondary_output") or raw_code.get("fixed_output") or "").strip()
                code_example = {
                    "story_mode": story_mode,
                    "filename": str(raw_code.get("filename") or ("bug.py" if story_mode == "DEBUG_TRAP" else "demo.py")).strip(),
                    "stepper_labels": stepper_labels,
                    "language": str(raw_code.get("language") or "python").strip(),
                    # Legacy keys preserved for backward compatibility
                    "buggy_code": primary_code,
                    "fixed_code": secondary_code,
                    "bug_line": highlight_line,
                    "error_output": primary_out,
                    "fixed_output": secondary_out,
                    "primary_code": primary_code,
                    "secondary_code": secondary_code,
                    "highlight_line": highlight_line,
                    "primary_output": primary_out,
                    "secondary_output": secondary_out,
                }

        # Safe MetaphorType parsing (no crash on creative/direct labels)
        raw_mt = str(vm_data.get("metaphor_type") or "direct_technical").strip().lower()
        try:
            metaphor_type = MetaphorType(raw_mt)
        except ValueError:
            self._record_parse_issue(
                f"scene[{index}].visual_metaphor.metaphor_type",
                raw_mt,
                f"Unknown metaphor_type '{raw_mt}', mapped to 'custom'",
                "warning",
            )
            metaphor_type = MetaphorType.CUSTOM

        concept_data = data.get("concept", {}) if isinstance(data.get("concept"), dict) else {}
        timing_data = data.get("timing", {}) if isinstance(data.get("timing"), dict) else {}

        return SceneSpecification(
            scene_id=str(data.get("scene_id") or f"scene_{index:03d}"),
            scene_type=str(data.get("type") or "CONTENT").upper(),
            concept=Concept(
                idea=str(concept_data.get("idea") or ""),
                pedagogical_goal=str(concept_data.get("pedagogical_goal") or ""),
                prerequisite_concepts=list(concept_data.get("prerequisite_concepts") or []),
            ),
            visual_metaphor=VisualMetaphor(
                abstract_concept=str(vm_data.get("abstract_concept") or ""),
                concrete_representation=str(vm_data.get("concrete_representation") or ""),
                metaphor_type=metaphor_type,
                visual_elements=visual_elements,
            ),
            transformation=Transformation(
                transformation_type=str(tr_data.get("type") or ""),
                sequence=transformation_steps,
            ),
            constraints=Constraints(
                max_objects=None,
                max_text_elements=None,
                text_role=TextRole.LABEL,
                grid_alignment=False,
                allow_decorative_animation=True,
            ),
            narration=Narration(
                text=narration_text,
                semantic_beats=semantic_beats,
                emotion=narr_data.get("emotion", None),
                sound_effects=narr_data.get("sound_effects", None),
                turns=parsed_turns or None,
            ),
            timing=Timing(
                cognitive_duration_estimate_seconds=timing_data.get(
                    "cognitive_duration_estimate_seconds", 10.0
                )
            ),
            code_example=code_example,
            video_context=copy.deepcopy(video_context) if video_context else (
                copy.deepcopy(data["video_context"]) if isinstance(data.get("video_context"), dict) else None
            ),
            scene_purpose=data.get("scene_purpose"),
            narrative_intent=data.get("narrative_intent"),
            visual_concept=data.get("visual_concept"),
            visual_description=data.get("visual_description"),
            composition=data.get("composition") if isinstance(data.get("composition"), dict) else None,
            visual_hierarchy=data.get("visual_hierarchy") if isinstance(data.get("visual_hierarchy"), list) else None,
            camera_direction=data.get("camera_direction"),
            character_actions=data.get("character_actions") if isinstance(data.get("character_actions"), list) else None,
            interaction_design=data.get("interaction_design"),
            animation_choreography=data.get("animation_choreography"),
            transition=data.get("transition"),
            continuity_in=data.get("continuity_in"),
            continuity_out=data.get("continuity_out"),
            technical_accuracy_requirements=(
                data.get("technical_accuracy_requirements")
                if isinstance(data.get("technical_accuracy_requirements"), list)
                else None
            ),
            extension_events=extension_events,
        )
    
    def _repair_spec_data(
        self,
        spec_data: Dict[str, Any],
        index: int,
        errors: List[str],
        video_context: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[SceneSpecification], List[str]]:
        """Targeted deep-copy repair: fix ONLY broken technical fields, NEVER truncate creative work."""
        fixed_data = copy.deepcopy(spec_data)
        repaired: List[str] = []

        if not fixed_data.get("scene_id"):
            fixed_data["scene_id"] = f"scene_{index:03d}"
            repaired.append("scene_id")
        if not fixed_data.get("type"):
            fixed_data["type"] = "CONTENT"
            repaired.append("type")

        vm = fixed_data.setdefault("visual_metaphor", {})
        elements = vm.get("visual_elements", [])
        if not isinstance(elements, list):
            elements = []
            vm["visual_elements"] = elements
            repaired.append("visual_metaphor.visual_elements")

        # Repair duplicate element IDs without deleting any element
        seen_ids = set()
        for idx, elem in enumerate(elements):
            if not isinstance(elem, dict):
                continue
            eid = str(elem.get("id") or f"elem_{index}_{idx}").strip()
            if eid in seen_ids:
                suffix = 2
                while f"{eid}_{suffix}" in seen_ids:
                    suffix += 1
                elem["id"] = f"{eid}_{suffix}"
                repaired.append(f"dedup_id:{eid}->{elem['id']}")
            seen_ids.add(str(elem.get("id") or eid))
            # Only fix truly invalid colors (valid palette & #RRGGBB hex stay untouched!)
            if elem.get("color") and not is_valid_color_spec(str(elem["color"])):
                elem["color"] = "BLUE"
                repaired.append(f"color:{elem['id']}")

        # Clear only broken relative_to references on elements
        for elem in elements:
            if isinstance(elem, dict) and elem.get("relative_to") and str(elem["relative_to"]) not in seen_ids:
                repaired.append(f"relative_to:{elem.get('id')}")
                elem["relative_to"] = None

        # Repair transformation steps (preserve every valid creative step; zero truncation!)
        tr = fixed_data.setdefault("transformation", {})
        seq = tr.get("sequence", [])
        if isinstance(seq, list):
            valid_seq = []
            for s_idx, step in enumerate(seq):
                if not isinstance(step, dict):
                    repaired.append(f"drop_malformed_step[{s_idx}]")
                    continue
                target = step.get("target")
                if isinstance(target, list):
                    target = str(target[0]) if target else ""
                    step["target"] = target
                    repaired.append(f"step[{s_idx}].target")
                if target != "all" and str(target) not in seen_ids:
                    repaired.append(f"drop_dangling_step:{target}")
                    continue
                if step.get("to_element") and str(step["to_element"]) not in seen_ids:
                    step["to_element"] = None
                    repaired.append(f"step[{s_idx}].to_element")
                if step.get("relative_to") and str(step["relative_to"]) not in seen_ids:
                    step["relative_to"] = None
                    repaired.append(f"step[{s_idx}].relative_to")
                dw = step.get("duration_weight", 1.0)
                try:
                    if float(dw) <= 0:
                        step["duration_weight"] = 1.0
                        repaired.append(f"step[{s_idx}].duration_weight")
                except (TypeError, ValueError):
                    step["duration_weight"] = 1.0
                    repaired.append(f"step[{s_idx}].duration_weight")
                if str(step.get("action") or "").lower() == "move" and not (step.get("to_position") or step.get("relative_to") or step.get("to_element")):
                    step["to_position"] = "center"
                    repaired.append(f"step[{s_idx}].to_position")
                valid_seq.append(step)
            tr["sequence"] = valid_seq

        # Repair semantic beat references without removing the beat description itself
        narr = fixed_data.setdefault("narration", {})
        beats = narr.get("semantic_beats", [])
        if isinstance(beats, list):
            clean_beats = []
            for b_idx, beat in enumerate(beats):
                if not isinstance(beat, dict):
                    continue
                if not str(beat.get("visual_sync") or "").strip():
                    repaired.append(f"drop_empty_beat[{b_idx}]")
                    continue
                t_elems = beat.get("target_elements", [])
                if not isinstance(t_elems, list):
                    t_elems = [t_elems] if t_elems else []
                filtered = [
                    str(t[0] if isinstance(t, list) else t)
                    for t in t_elems
                    if str(t[0] if isinstance(t, list) else t) in seen_ids or str(t) == "all"
                ]
                if len(filtered) != len(t_elems):
                    repaired.append(f"beat[{b_idx}].target_elements")
                beat["target_elements"] = filtered
                clean_beats.append(beat)
            narr["semantic_beats"] = clean_beats

        # Repair non-positive timing estimate
        timing = fixed_data.setdefault("timing", {})
        try:
            if float(timing.get("cognitive_duration_estimate_seconds") or 0) <= 0:
                timing["cognitive_duration_estimate_seconds"] = 10.0
                repaired.append("timing.cognitive_duration_estimate_seconds")
        except (TypeError, ValueError):
            timing["cognitive_duration_estimate_seconds"] = 10.0
            repaired.append("timing.cognitive_duration_estimate_seconds")

        try:
            repaired_spec = self._parse_spec(fixed_data, index, video_context=video_context)
            return repaired_spec, repaired
        except Exception as e:
            logger.warning(f"⚠️ Targeted repair failed for scene {index + 1}: {e}")
            return None, repaired

    def _attempt_fix(
        self,
        spec_data: Dict[str, Any],
        errors: List[str]
    ) -> Optional[SceneSpecification]:
        """Backward-compatible wrapper around targeted deep-copy repair."""
        repaired_spec, _fields = self._repair_spec_data(spec_data, 0, errors)
        return repaired_spec
    
    def suggest_metaphor(self, concept_text: str) -> Dict[str, Any]:
        """Suggest a visual metaphor for a concept based on keywords."""
        concept_lower = concept_text.lower()
        
        best_match = None
        max_matches = 0
        
        for category, mapping in METAPHOR_TAXONOMY.items():
            matches = sum(1 for kw in mapping["keywords"] if kw in concept_lower)
            if matches > max_matches:
                max_matches = matches
                best_match = mapping
        
        if best_match:
            return {
                "metaphor_type": best_match["metaphor_type"].value,
                "suggested_elements": [e.value for e in best_match["suggested_elements"]]
            }
        
        # Default fallback
        return {
            "metaphor_type": MetaphorType.PROCESS_FLOW.value,
            "suggested_elements": [ElementType.NODE.value, ElementType.ARROW.value]
        }


# =============================================================================
# VALIDATION GATE
# =============================================================================

class SpecificationValidator:
    """
    Validation gate separating hard technical invariants from soft quality guidance.
    Never rejects scenes for creative simplicity, complexity, or style choices.
    """

    # Deprecated soft-guidance reference only (NOT enforced as hard rejections).
    STRICT_RULES = {
        "max_elements": None,
        "max_text_elements": None,
        "max_label_words": None,
        "max_title_words": None,
        "max_transformation_steps": None,
        "max_concept_words": None,
        "min_semantic_beats": 0,
    }

    def __init__(self, strict_mode: bool = True):
        self.strict_mode = strict_mode

    def inspect_single(
        self,
        spec: SceneSpecification,
        extra_errors: Optional[List[str]] = None,
        extra_warnings: Optional[List[str]] = None,
    ) -> ValidationReport:
        """Return structured ValidationReport with hard errors, soft warnings, and multi-dimensional score."""
        is_valid, errors, warnings = spec.validate_detailed()
        errors = list(errors) + list(extra_errors or [])
        warnings = list(warnings) + list(extra_warnings or [])
        # Also include read-only code consistency checks
        tech_errors = SceneSpecGenerator._check_code_technical_consistency(spec)
        for te in tech_errors:
            if te not in errors:
                errors.append(te)
        is_valid = len(errors) == 0

        breakdown = self._score_dimensions(spec, is_valid, errors, warnings)
        score = sum(breakdown.values()) / len(breakdown) if breakdown else 0.0
        # Technical correctness is a hard gate
        if not is_valid:
            score = min(score, 0.35)
        score = round(max(0.0, min(1.0, score)), 3)

        return ValidationReport(
            scene_id=spec.scene_id,
            valid=is_valid,
            errors=errors,
            warnings=warnings,
            score=score,
            breakdown=breakdown,
        )

    def _score_dimensions(
        self,
        spec: SceneSpecification,
        is_valid: bool,
        errors: List[str],
        warnings: List[str],
    ) -> Dict[str, float]:
        """Score quality without rewarding or penalizing raw object/animation counts."""
        tech = 1.0 if is_valid else 0.2

        has_idea = bool((spec.concept.idea or "").strip())
        has_goal = bool((spec.concept.pedagogical_goal or "").strip())
        pedagogy = 1.0 if (has_idea and has_goal) else (0.75 if (has_idea or has_goal) else 0.4)

        has_narrative = bool(
            (spec.scene_purpose or "").strip()
            or (spec.narrative_intent or "").strip()
            or (spec.scene_type or "").strip()
        )
        narrative = 1.0 if (spec.scene_purpose and spec.narrative_intent) else (0.85 if has_narrative else 0.6)

        has_visual_intent = bool(
            (spec.visual_concept or "").strip()
            or (spec.visual_description or "").strip()
            or (spec.animation_choreography or "").strip()
            or (spec.visual_metaphor.concrete_representation or "").strip()
            or (isinstance(spec.code_example, dict) and (spec.code_example.get("primary_code") or spec.code_example.get("buggy_code")))
        )
        visual_explanatory = 1.0 if has_visual_intent else 0.5

        continuity = 1.0 if (spec.continuity_in or spec.continuity_out or spec.transition) else 0.8

        has_narration = bool((spec.narration.text or "").strip() or spec.narration.turns)
        has_sync = bool(spec.narration.semantic_beats or spec.narration.turns or spec.animation_choreography)
        narration_sync = 1.0 if (has_narration and has_sync) else (0.75 if has_narration else 0.3)

        # Composition: neither penalizes minimalism nor elaboration — checks clarity signals
        composition = 0.9 if not any("High element count" in w for w in warnings) else 0.8
        if spec.composition or spec.visual_hierarchy:
            composition = min(1.0, composition + 0.1)

        creative_fit = 1.0 if (
            spec.visual_metaphor.metaphor_type in (MetaphorType.DIRECT_TECHNICAL, MetaphorType.CUSTOM)
            or spec.visual_concept
            or spec.video_context
            or spec.extension_events
            or spec.visual_metaphor.concrete_representation
        ) else 0.75

        return {
            "technical_correctness": tech,
            "pedagogical_clarity": pedagogy,
            "narrative_coherence": narrative,
            "visual_explanatory_value": visual_explanatory,
            "composition_readability": composition,
            "continuity": continuity,
            "narration_sync": narration_sync,
            "creative_appropriateness": creative_fit,
        }

    def validate_all(
        self,
        specs: List[SceneSpecification]
    ) -> Tuple[List[SceneSpecification], List[str]]:
        """Validate hard constraints across all specs; soft warnings never trigger rejection."""
        valid_specs = []
        all_errors = []

        for i, spec in enumerate(specs):
            report = self.inspect_single(spec)
            for w in report.warnings:
                logger.debug(f"ℹ️ Scene {i+1} ({spec.scene_id}) soft warning: {w}")

            if report.valid:
                valid_specs.append(spec)
            else:
                all_errors.extend([f"Scene {i+1} ({spec.scene_id}): {e}" for e in report.errors])
                if not self.strict_mode:
                    valid_specs.append(spec)

        return valid_specs, all_errors

    def validate_single(self, spec: SceneSpecification) -> Tuple[bool, List[str]]:
        """Validate hard technical constraints for a single specification."""
        report = self.inspect_single(spec)
        return report.valid, report.errors

    def get_quality_score(self, spec: SceneSpecification) -> float:
        """Multi-dimensional quality score (0.0 to 1.0); never rewards/penalizes raw quotas."""
        return self.inspect_single(spec).score


# =============================================================================
# EXAMPLE USAGE
# =============================================================================

if __name__ == "__main__":
    # Example: Create a mock LLM client and test generation
    class MockLLMClient:
        def generate(self, prompt: str) -> str:
            # Return a sample valid spec
            return '''[
                {
                    "scene_id": "scene_001",
                    "concept": {
                        "idea": "Functions encapsulate reusable code",
                        "pedagogical_goal": "Understand code reusability"
                    },
                    "visual_metaphor": {
                        "abstract_concept": "code reusability",
                        "concrete_representation": "factory that produces outputs",
                        "metaphor_type": "container",
                        "visual_elements": [
                            {"id": "factory", "element_type": "boundary_box", "label": "function", "color": "BLUE", "position": "center", "size": "large"},
                            {"id": "input", "element_type": "data_packet", "label": "5", "color": "GREEN", "position": "center_left", "size": "small"},
                            {"id": "output", "element_type": "data_packet", "label": "25", "color": "GOLD", "position": "center_right", "size": "small"}
                        ]
                    },
                    "transformation": {
                        "type": "demonstrate_process",
                        "sequence": [
                            {"action": "appear", "target": "factory"},
                            {"action": "appear", "target": "input"},
                            {"action": "move", "target": "input", "relative_to": "factory"},
                            {"action": "highlight", "target": "factory"},
                            {"action": "appear", "target": "output"}
                        ]
                    },
                    "narration": {
                        "text": "A function takes an input and produces an output.",
                        "semantic_beats": [
                            {"beat_phrase": "function takes an input", "visual_sync": "input enters factory", "target_elements": ["input", "factory"]},
                            {"beat_phrase": "produces an output", "visual_sync": "output appears", "target_elements": ["output"]}
                        ]
                    },
                    "timing": {"cognitive_duration_estimate_seconds": 10}
                }
            ]'''
    
    generator = SceneSpecGenerator(MockLLMClient())
    specs, errors = generator.generate_specifications("How Functions Work", 45)
    
    print(f"Generated {len(specs)} specifications")
    if errors:
        print("Errors:", errors)
    
    for spec in specs:
        print(f"\nScene: {spec.scene_id}")
        print(f"  Concept: {spec.concept.idea}")
        print(f"  Elements: {len(spec.visual_metaphor.visual_elements)}")
        
        validator = SpecificationValidator()
        score = validator.get_quality_score(spec)
        print(f"  Quality Score: {score:.2f}")
