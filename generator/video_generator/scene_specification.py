"""
Scene Specification System for High-Quality Manim Video Generation
===================================================================

This module defines the structured scene specification format that enforces:
- One idea per scene
- Maximum object counts
- Visual metaphor mapping
- Semantic beat synchronization

Every scene MUST be defined by a validated specification BEFORE code generation.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Literal
from enum import Enum
import json


# =============================================================================
# ENUMS: Constrained Vocabularies
# =============================================================================

class MetaphorType(str, Enum):
    """Abstract-to-concrete metaphor families."""
    PROCESS_FLOW = "process_flow"        # Arrows, pipelines, conveyor belts
    CONTAINER = "container"               # Boxes, boundaries, nested frames
    TRANSFORMATION = "transformation"     # Morphing shapes, before/after
    RELATIONSHIP = "relationship"         # Lines, connections, graphs
    STATE = "state"                       # Color changes, toggles
    QUANTITY = "quantity"                 # Stacks, grids, counters
    COMPARISON = "comparison"             # Side-by-side, scales
    HIERARCHY = "hierarchy"               # Trees, layers, pyramids
    DIRECT_TECHNICAL = "direct_technical" # Direct code, math, protocol, or system view (no forced analogy)
    CUSTOM = "custom"                     # Open-ended creative visual approach


class ElementType(str, Enum):
    """Visual element primitive types."""
    # Containers
    BOUNDARY_BOX = "boundary_box"
    ROUNDED_RECTANGLE = "rounded_rectangle"
    CIRCLE_CONTAINER = "circle_container"
    
    # Flow elements
    ARROW = "arrow"
    CURVED_ARROW = "curved_arrow"
    FLOW_LINE = "flow_line"
    
    # Entities
    DATA_PACKET = "data_packet"
    NODE = "node"
    ICON = "icon"
    
    # Text (strictly labels only)
    LABEL = "label"
    TITLE = "title"
    TEXT = "text"  # Alias for label (LLM often uses this)
    
    # Shapes
    CIRCLE = "circle"
    RECTANGLE = "rectangle"
    TRIANGLE = "triangle"
    
    # Special
    CHECKPOINT = "checkpoint"
    GATE = "gate"
    LOCK = "lock"
    
    # Modern primitives (engagement-optimized)
    GLASS_CARD = "glass_card"
    CODE_BLOCK = "code_block"
    ICON_BADGE = "icon_badge"
    TAG_PILL = "tag_pill"
    PROGRESS_BAR = "progress_bar"
    # v0.19.0 enriched primitives
    STAR_BADGE = "star_badge"                # Star-shaped emphasis marker
    CURVED_ARROW_ELEM = "curved_arrow_elem"  # Curved connection arrow
    DASHED_LINE_ELEM = "dashed_line_elem"    # Dashed connection line
    BRACE_ANNOTATION = "brace_annotation"    # Curly brace with label
    ANNULUS_RING = "annulus_ring"             # Ring shape for cycles/states
    SECTOR_CHART = "sector_chart"            # Pie-slice sector


class TransformAction(str, Enum):
    """Allowed transformation actions."""
    # Core actions
    APPEAR = "appear"           # Element enters scene
    DISAPPEAR = "disappear"     # Element exits scene
    MOVE = "move"               # Element changes position
    TRANSFORM = "transform"     # Element morphs into another
    HIGHLIGHT = "highlight"     # Element gets emphasis
    PULSE = "pulse"             # Element pulses/flashes
    SCALE = "scale"             # Element grows/shrinks
    CONNECT = "connect"         # Line appears connecting elements
    FLOW = "flow"               # Motion along a path
    # LLM-friendly aliases (common generation patterns)
    SLIDE_IN = "slide_in"       # Alias for appear with slide
    FADE_IN = "fade_in"         # Alias for appear
    FADE_OUT = "fade_out"       # Alias for disappear
    GROW_FROM_CENTER = "grow_from_center"  # Alias for appear
    SHRINK = "shrink"           # Alias for scale down
    ZOOM = "zoom"               # Alias for scale
    ZOOM_IN = "zoom_in"         # Scale up
    ZOOM_OUT = "zoom_out"       # Scale down / exit
    SPIN = "spin"               # Rotation effect
    BOUNCE = "bounce"           # Bounce animation
    WIGGLE = "wiggle"           # Wiggle effect
    FLASH = "flash"             # Flash emphasis
    ENTER = "enter"             # Alias for appear
    EXIT = "exit"               # Alias for disappear
    EMPHASIZE = "emphasize"     # Alias for highlight
    FOCUS = "focus"             # Alias for highlight
    GLOW = "glow"               # Glow effect
    # Directional entries
    SLIDE_IN_FROM_LEFT = "slide_in_from_left"
    SLIDE_IN_FROM_RIGHT = "slide_in_from_right"
    SLIDE_IN_FROM_TOP = "slide_in_from_top"
    SLIDE_IN_FROM_BOTTOM = "slide_in_from_bottom"
    # Drawing / emphasis extras
    DRAW_BORDER_THEN_FILL = "draw_border_then_fill"
    DRAW_ARROW = "draw_arrow"
    CIRCUMSCRIBE = "circumscribe"
    # v0.19.0 enriched animations
    WRITE = "write"                          # Progressive stroke reveal
    APPLY_WAVE = "apply_wave"                # Wave distortion emphasis
    CIRCLE_INDICATE = "circle_indicate"      # Circle drawn around element
    SURROUND = "surround"                    # SurroundingRectangle highlight
    GROW_FROM_POINT = "grow_from_point"      # Grow from specific point
    FADE_TRANSFORM = "fade_transform"        # Smooth morph between elements
    SHOW_PASSING_FLASH = "show_passing_flash" # Flash along element border
    WAVE = "wave"                            # Alias for apply_wave
    RIPPLE = "ripple"                        # Alias for apply_wave
    TRACE = "trace"                          # Alias for write
    MORPH = "morph"                          # Alias for fade_transform


class Position(str, Enum):
    """Grid-aligned positions for deterministic layouts."""
    # 3x3 primary grid
    TOP_LEFT = "top_left"
    TOP_CENTER = "top_center"
    TOP_RIGHT = "top_right"
    CENTER_LEFT = "center_left"
    CENTER = "center"
    CENTER_RIGHT = "center_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_CENTER = "bottom_center"
    BOTTOM_RIGHT = "bottom_right"
    # 5-row extended grid (upper/lower mid rows)
    UPPER_LEFT = "upper_left"
    UPPER_CENTER = "upper_center"
    UPPER_RIGHT = "upper_right"
    LOWER_LEFT = "lower_left"
    LOWER_CENTER = "lower_center"
    LOWER_RIGHT = "lower_right"
    # Relative positions
    LEFT_OF = "left_of"
    RIGHT_OF = "right_of"
    ABOVE = "above"
    BELOW = "below"
    # Simplified aliases (LLM often uses these)
    TOP = "top"           # Maps to top_center
    BOTTOM = "bottom"     # Maps to bottom_center  
    LEFT = "left"         # Maps to center_left
    RIGHT = "right"       # Maps to center_right


class TextRole(str, Enum):
    """Strict text usage roles - NO paragraphs allowed."""
    LABEL = "label"     # 1-3 words, identifies an element
    TITLE = "title"     # 3-6 words, scene heading


# =============================================================================
# DATA CLASSES: Scene Specification Structure
# =============================================================================

_HEX_COLOR_RE = None


def is_valid_color_spec(color: str) -> bool:
    """True for standard Manim named colors or #RGB / #RRGGBB hex colors."""
    import re
    global _HEX_COLOR_RE
    if _HEX_COLOR_RE is None:
        _HEX_COLOR_RE = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")
    if not isinstance(color, str) or not color.strip():
        return False
    c = color.strip()
    if _HEX_COLOR_RE.match(c):
        return True
    allowed = {
        "BLUE", "RED", "GREEN", "YELLOW", "WHITE", "ORANGE",
        "PINK", "PURPLE", "TEAL", "GOLD", "MAROON", "GRAY", "GREY",
        "BLACK", "DARK_GREY", "LIGHT_GREY", "DARK_GRAY", "LIGHT_GRAY",
        "CYAN", "MAGENTA", "LIME", "AMBER",
    }
    if c.upper() in allowed:
        return True
    return bool(re.match(r"^(?:RED|BLUE|GREEN|TEAL|GOLD|PURPLE|MAROON|YELLOW|GREY|GRAY)_[A-E]$", c.upper()))


@dataclass
class VisualElement:
    """A single visual element in the scene."""
    id: str                                     # Unique identifier for referencing
    element_type: ElementType                   # Type from constrained vocabulary
    label: Optional[str] = None                 # Short label (no hard word-count rejection)
    color: str = "BLUE"                         # Named Manim color or #RRGGBB hex
    position: Optional[Position] = None         # Grid position
    relative_to: Optional[str] = None           # ID of element for relative positioning
    size: str = "medium"                        # small, medium, large, custom
    
    def validate(self) -> List[str]:
        """Validate hard technical constraints for this element."""
        errors = []
        if not self.id or not str(self.id).strip():
            errors.append("Visual element is missing a non-empty 'id'")
        if not is_valid_color_spec(self.color):
            errors.append(f"Element '{self.id}': invalid color '{self.color}'")
        return errors


@dataclass
class TransformationStep:
    """A single step in the scene's transformation sequence."""
    action: TransformAction
    target: str                                 # Element ID
    to_position: Optional[Position] = None      # For MOVE action
    to_element: Optional[str] = None            # For TRANSFORM action (target element ID)
    relative_to: Optional[str] = None           # For relative positioning
    duration_weight: float = 1.0                # Relative timing weight
    description: Optional[str] = None           # Creative intent for this step
    timing_cue: Optional[str] = None            # Optional phrase/event cue (anticipate/accompany/follow)
    params: Optional[Dict[str, Any]] = None     # Optional renderer parameters
    
    def validate(self, element_ids: set) -> List[str]:
        """Validate hard technical constraints for this step."""
        errors = []
        
        if not self.target:
            errors.append("Transformation step missing target element ID")
        elif self.target != "all" and self.target not in element_ids:
            errors.append(f"Transformation target '{self.target}' not found in elements")
        
        if self.action in (TransformAction.TRANSFORM, TransformAction.FADE_TRANSFORM, TransformAction.MORPH) and self.to_element:
            if self.to_element not in element_ids:
                errors.append(f"Transform target element '{self.to_element}' not found")
        
        if self.relative_to and self.relative_to not in element_ids:
            errors.append(f"Step relative_to '{self.relative_to}' not found in elements")
        
        if self.action == TransformAction.MOVE and not self.to_position and not self.relative_to and not self.to_element:
            errors.append(f"MOVE action for '{self.target}' requires to_position, relative_to, or to_element")
        
        try:
            if float(self.duration_weight) <= 0:
                errors.append(f"Step for '{self.target}': duration_weight must be > 0 (got {self.duration_weight})")
        except (TypeError, ValueError):
            errors.append(f"Step for '{self.target}': duration_weight must be numeric (got {self.duration_weight!r})")
        
        return errors


@dataclass
class SemanticBeat:
    """Maps a narration phrase or explanation point to a visual synchronization anchor."""
    beat_phrase: str                            # Key phrase from narration
    visual_sync: str                            # Description of what happens visually
    target_elements: List[str] = field(default_factory=list)  # Element IDs involved
    sync_mode: str = "accompany"                # anticipate | accompany | follow | pause
    speaker: Optional[str] = None               # Optional dialogue speaker tag
    
    def validate(self, element_ids: set) -> List[str]:
        """Validate hard technical references for this beat."""
        errors = []
        
        for elem_id in self.target_elements:
            if elem_id and elem_id != "all" and elem_id not in element_ids:
                errors.append(f"Beat '{self.beat_phrase}': element '{elem_id}' not found")
        
        if not (self.visual_sync or "").strip():
            errors.append(f"Beat '{self.beat_phrase}': missing visual_sync description")
        
        return errors


@dataclass
class Concept:
    """The pedagogical concept for this scene."""
    idea: str                                   # Core teaching idea
    pedagogical_goal: str                       # What viewer should understand
    prerequisite_concepts: List[str] = field(default_factory=list)
    
    def validate(self) -> List[str]:
        """Hard technical check only (style/length heuristics are soft warnings)."""
        return []

    def warnings(self) -> List[str]:
        """Soft pedagogical clarity suggestions (never auto-reject)."""
        warns = []
        if not (self.idea or "").strip() and not (self.pedagogical_goal or "").strip():
            warns.append("Concept idea and pedagogical_goal are both empty")
        if self.idea and len(self.idea.split()) > 28:
            warns.append(f"Concept idea is dense ({len(self.idea.split())} words); consider tightening for clarity")
        return warns


@dataclass  
class VisualMetaphor:
    """Maps concept to visual representation (analogy or direct technical visualization)."""
    abstract_concept: str                       # What we're representing
    concrete_representation: str                # What we show
    metaphor_type: MetaphorType
    visual_elements: List[VisualElement] = field(default_factory=list)
    
    def validate(self) -> List[str]:
        """Validate hard technical constraints (no arbitrary element-count caps)."""
        errors = []
        seen_ids = set()
        for elem in self.visual_elements:
            if elem.id in seen_ids:
                errors.append(f"Duplicate element id '{elem.id}'")
            seen_ids.add(elem.id)
            errors.extend(elem.validate())
        # Check relative_to references
        for elem in self.visual_elements:
            if elem.relative_to and elem.relative_to not in seen_ids:
                errors.append(f"Element '{elem.id}': relative_to '{elem.relative_to}' not found in elements")
        return errors

    def warnings(self) -> List[str]:
        """Soft composition/readability suggestions."""
        warns = []
        if len(self.visual_elements) > 14:
            warns.append(
                f"High element count ({len(self.visual_elements)}); verify mobile readability and visual hierarchy"
            )
        return warns
    
    def get_element_ids(self) -> set:
        """Get all element IDs for reference validation."""
        return {elem.id for elem in self.visual_elements}


@dataclass
class Transformation:
    """Optional sequence of visual changes in the scene."""
    transformation_type: str                    # Open-ended descriptor
    sequence: List[TransformationStep] = field(default_factory=list)
    
    def validate(self, element_ids: set) -> List[str]:
        """Validate hard reference/timing constraints (no arbitrary step-count caps)."""
        errors = []
        for step in self.sequence:
            errors.extend(step.validate(element_ids))
        return errors

    def warnings(self) -> List[str]:
        warns = []
        if len(self.sequence) > 20:
            warns.append(
                f"Dense transformation sequence ({len(self.sequence)} steps); ensure pacing stays readable"
            )
        return warns


@dataclass
class Constraints:
    """Optional soft composition targets (never hard creative rejections by default)."""
    max_objects: Optional[int] = None
    max_text_elements: Optional[int] = None
    text_role: TextRole = TextRole.LABEL
    grid_alignment: bool = False
    allow_decorative_animation: bool = True


@dataclass
class Narration:
    """Narration with optional phrase-level semantic beats and dialogue turns."""
    text: str                                   # The spoken narration
    semantic_beats: List[SemanticBeat] = field(default_factory=list)
    emotion: Optional[str] = None               # Emotional beat (curiosity, tension, etc.)
    sound_effects: Optional[List[Dict[str, str]]] = None  # SFX cues [{trigger_word, type, intensity}]
    turns: Optional[List[Dict[str, Any]]] = None  # Option B: [{"speaker": "JUNIOR"|"SENIOR", "text": ..., "emotion": ..., "tone": ..., "pause_after_ms": ...}]
    
    def validate(self, element_ids: set) -> List[str]:
        """Validate hard constraints: valid beat references and non-empty spoken content."""
        errors = []
        has_turns = bool(self.turns and any(isinstance(t, dict) and str(t.get("text") or "").strip() for t in self.turns))
        if not (self.text or "").strip() and not has_turns:
            errors.append("Narration is empty (neither 'text' nor spoken 'turns' provided)")
        for beat in self.semantic_beats:
            errors.extend(beat.validate(element_ids))
        return errors

    def warnings(self) -> List[str]:
        warns = []
        if not self.semantic_beats:
            warns.append("Narration has no semantic_beats anchors (optional; add if phrase-level sync helps)")
        return warns


@dataclass
class Timing:
    """Timing information for the scene."""
    cognitive_duration_estimate_seconds: float  # Estimated time to understand
    audio_duration_seconds: Optional[float] = None  # Filled after TTS
    beat_timings: Optional[Dict[str, float]] = None  # Filled after beat extraction


# =============================================================================
# MAIN SCENE SPECIFICATION CLASS
# =============================================================================

@dataclass
class SceneSpecification:
    """
    Complete specification for a single scene.
    
    This is the authoritative source for what should be generated.
    Manim code generation is CONSTRAINED by this specification.
    """
    scene_id: str
    scene_type: str  # INTRO, CONTENT, OUTRO — used by VisualDirector for pacing
    concept: Concept
    visual_metaphor: VisualMetaphor
    transformation: Transformation
    constraints: Constraints
    narration: Narration
    timing: Timing
    code_example: Optional[Dict[str, Any]] = None  # Optional adaptive code/example block
    # Video-level creative envelope (shared context, optional)
    video_context: Optional[Dict[str, Any]] = None
    # Rich scene-level creative direction (all optional; backward-compatible)
    scene_purpose: Optional[str] = None
    narrative_intent: Optional[str] = None
    visual_concept: Optional[str] = None
    visual_description: Optional[str] = None
    composition: Optional[Dict[str, Any]] = None
    visual_hierarchy: Optional[List[str]] = None
    camera_direction: Optional[str] = None
    character_actions: Optional[List[Dict[str, Any]]] = None
    interaction_design: Optional[str] = None
    animation_choreography: Optional[str] = None
    transition: Optional[str] = None
    continuity_in: Optional[str] = None
    continuity_out: Optional[str] = None
    technical_accuracy_requirements: Optional[List[str]] = None
    extension_events: List[Dict[str, Any]] = field(default_factory=list)  # Updaters, particles, camera tracking, equations, custom FX

    def validate_detailed(self) -> tuple[bool, List[str], List[str]]:
        """
        Validate separated into hard technical errors and soft quality warnings.
        Returns (is_valid, hard_errors, soft_warnings).
        """
        errors: List[str] = []
        warnings: List[str] = []

        if not self.scene_id or not str(self.scene_id).strip():
            errors.append("Missing required 'scene_id'")
        if not self.scene_type or not str(self.scene_type).strip():
            errors.append("Missing required 'scene_type'")

        # Timing boundaries (hard constraint)
        try:
            est_dur = float(self.timing.cognitive_duration_estimate_seconds)
            if est_dur <= 0:
                errors.append(f"Invalid timing estimate {est_dur}s (must be > 0)")
        except (TypeError, ValueError):
            errors.append(f"Invalid timing estimate {self.timing.cognitive_duration_estimate_seconds!r}")
        if self.timing.audio_duration_seconds is not None:
            try:
                if float(self.timing.audio_duration_seconds) <= 0:
                    errors.append(f"Invalid audio_duration_seconds {self.timing.audio_duration_seconds}")
            except (TypeError, ValueError):
                errors.append(f"Non-numeric audio_duration_seconds {self.timing.audio_duration_seconds!r}")

        # Concept (soft heuristics only)
        warnings.extend(self.concept.warnings())

        # Visual metaphor (hard: unique IDs, valid refs & colors; soft: density)
        errors.extend(self.visual_metaphor.validate())
        warnings.extend(self.visual_metaphor.warnings())
        element_ids = self.visual_metaphor.get_element_ids()

        # Transformations (hard: refs, MOVE dest, positive weight; soft: density)
        errors.extend(self.transformation.validate(element_ids))
        warnings.extend(self.transformation.warnings())

        # Narration (hard: non-empty content, valid beat refs; soft: missing beats)
        errors.extend(self.narration.validate(element_ids))
        warnings.extend(self.narration.warnings())

        # Require SOME visual direction (either elements, code_example, visual_description, choreography, or extension_events)
        has_visual = bool(
            self.visual_metaphor.visual_elements
            or (isinstance(self.code_example, dict) and (self.code_example.get("primary_code") or self.code_example.get("buggy_code") or self.code_example.get("secondary_code") or self.code_example.get("fixed_code")))
            or (self.visual_description and self.visual_description.strip())
            or (self.animation_choreography and self.animation_choreography.strip())
            or (self.visual_metaphor.concrete_representation and self.visual_metaphor.concrete_representation.strip())
            or self.extension_events
        )
        if not has_visual:
            errors.append("Scene has no visual elements, code_example, visual_description, choreography, or extension_events")

        # Soft constraint preferences (NEVER hard rejections)
        if self.constraints.max_objects is not None and len(self.visual_metaphor.visual_elements) > self.constraints.max_objects:
            warnings.append(
                f"Element count ({len(self.visual_metaphor.visual_elements)}) exceeds soft preference max_objects ({self.constraints.max_objects})"
            )
        text_elements = [
            e for e in self.visual_metaphor.visual_elements
            if e.element_type in {ElementType.LABEL, ElementType.TITLE}
        ]
        if self.constraints.max_text_elements is not None and len(text_elements) > self.constraints.max_text_elements:
            warnings.append(
                f"Text element count ({len(text_elements)}) exceeds soft preference max_text_elements ({self.constraints.max_text_elements})"
            )

        return len(errors) == 0, errors, warnings
    
    def validate(self) -> tuple[bool, List[str]]:
        """Backward-compatible validator returning (is_valid, hard_errors)."""
        is_valid, errors, _warnings = self.validate_detailed()
        return is_valid, errors
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for lossless JSON serialization."""
        data: Dict[str, Any] = {
            "scene_id": self.scene_id,
            "type": self.scene_type,
            "concept": {
                "idea": self.concept.idea,
                "pedagogical_goal": self.concept.pedagogical_goal,
                "prerequisite_concepts": self.concept.prerequisite_concepts
            },
            "visual_metaphor": {
                "abstract_concept": self.visual_metaphor.abstract_concept,
                "concrete_representation": self.visual_metaphor.concrete_representation,
                "metaphor_type": self.visual_metaphor.metaphor_type.value,
                "visual_elements": [
                    {
                        "id": e.id,
                        "element_type": e.element_type.value,
                        "label": e.label,
                        "color": e.color,
                        "position": e.position.value if e.position else None,
                        "relative_to": e.relative_to,
                        "size": e.size
                    }
                    for e in self.visual_metaphor.visual_elements
                ]
            },
            "transformation": {
                "type": self.transformation.transformation_type,
                "sequence": [
                    {
                        "action": s.action.value,
                        "target": s.target,
                        "to_position": s.to_position.value if s.to_position else None,
                        "to_element": s.to_element,
                        "relative_to": s.relative_to,
                        "duration_weight": s.duration_weight,
                        **({"description": s.description} if s.description else {}),
                        **({"timing_cue": s.timing_cue} if s.timing_cue else {}),
                        **({"params": s.params} if s.params is not None else {}),
                    }
                    for s in self.transformation.sequence
                ]
            },
            "constraints": {
                "max_objects": self.constraints.max_objects,
                "max_text_elements": self.constraints.max_text_elements,
                "text_role": self.constraints.text_role.value,
                "grid_alignment": self.constraints.grid_alignment,
                "allow_decorative_animation": self.constraints.allow_decorative_animation,
            },
            "narration": {
                "text": self.narration.text,
                "semantic_beats": [
                    {
                        "beat_phrase": b.beat_phrase,
                        "visual_sync": b.visual_sync,
                        "target_elements": b.target_elements,
                        **({"sync_mode": b.sync_mode} if b.sync_mode and b.sync_mode != "accompany" else {}),
                        **({"speaker": b.speaker} if b.speaker else {}),
                    }
                    for b in self.narration.semantic_beats
                ],
                **({"emotion": self.narration.emotion} if self.narration.emotion else {}),
                **({"sound_effects": self.narration.sound_effects} if self.narration.sound_effects is not None else {}),
                **({"turns": self.narration.turns} if self.narration.turns is not None else {}),
            },
            "timing": {
                "cognitive_duration_estimate_seconds": self.timing.cognitive_duration_estimate_seconds,
                "audio_duration_seconds": self.timing.audio_duration_seconds,
                "beat_timings": self.timing.beat_timings
            }
        }
        # Include optional creative fields only when present (keeps legacy JSON compact)
        for opt_key in (
            "code_example",
            "video_context",
            "scene_purpose",
            "narrative_intent",
            "visual_concept",
            "visual_description",
            "composition",
            "visual_hierarchy",
            "camera_direction",
            "character_actions",
            "interaction_design",
            "animation_choreography",
            "transition",
            "continuity_in",
            "continuity_out",
            "technical_accuracy_requirements",
        ):
            val = getattr(self, opt_key, None)
            if val is not None:
                data[opt_key] = val
        if self.extension_events:
            data["visual_events"] = self.extension_events
        return data
    
    def to_json(self, indent: int = 2) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict(), indent=indent)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SceneSpecification":
        """Create SceneSpecification from dictionary (supports legacy and upgraded schemas)."""
        vm_data = data.get("visual_metaphor", {}) or {}
        visual_elements = [
            VisualElement(
                id=e["id"],
                element_type=ElementType(e["element_type"]),
                label=e.get("label"),
                color=e.get("color", "BLUE"),
                position=Position(e["position"]) if e.get("position") else None,
                relative_to=e.get("relative_to"),
                size=e.get("size", "medium")
            )
            for e in vm_data.get("visual_elements", [])
        ]
        
        tr_data = data.get("transformation", {}) or {}
        transformation_steps = [
            TransformationStep(
                action=TransformAction(s["action"]),
                target=s["target"],
                to_position=Position(s["to_position"]) if s.get("to_position") else None,
                to_element=s.get("to_element"),
                relative_to=s.get("relative_to"),
                duration_weight=s.get("duration_weight", 1.0),
                description=s.get("description"),
                timing_cue=s.get("timing_cue"),
                params=s.get("params"),
            )
            for s in tr_data.get("sequence", [])
        ]
        
        narr_data = data.get("narration", {}) or {}
        semantic_beats = [
            SemanticBeat(
                beat_phrase=b["beat_phrase"],
                visual_sync=b["visual_sync"],
                target_elements=b.get("target_elements", []),
                sync_mode=b.get("sync_mode", "accompany"),
                speaker=b.get("speaker"),
            )
            for b in narr_data.get("semantic_beats", [])
        ]
        
        c_data = data.get("constraints", {}) or {}
        concept_data = data.get("concept", {}) or {}
        timing_data = data.get("timing", {}) or {}
        
        raw_mt = vm_data.get("metaphor_type", "process_flow")
        try:
            mt = MetaphorType(raw_mt)
        except ValueError:
            mt = MetaphorType.CUSTOM
        
        return cls(
            scene_id=data["scene_id"],
            scene_type=data.get("type", "CONTENT").upper(),
            concept=Concept(
                idea=concept_data.get("idea", ""),
                pedagogical_goal=concept_data.get("pedagogical_goal", ""),
                prerequisite_concepts=concept_data.get("prerequisite_concepts", [])
            ),
            visual_metaphor=VisualMetaphor(
                abstract_concept=vm_data.get("abstract_concept", ""),
                concrete_representation=vm_data.get("concrete_representation", ""),
                metaphor_type=mt,
                visual_elements=visual_elements
            ),
            transformation=Transformation(
                transformation_type=tr_data.get("type", ""),
                sequence=transformation_steps
            ),
            constraints=Constraints(
                max_objects=c_data.get("max_objects"),
                max_text_elements=c_data.get("max_text_elements"),
                text_role=TextRole(c_data.get("text_role", "label")),
                grid_alignment=c_data.get("grid_alignment", False),
                allow_decorative_animation=c_data.get("allow_decorative_animation", True),
            ),
            narration=Narration(
                text=narr_data.get("text", ""),
                semantic_beats=semantic_beats,
                emotion=narr_data.get("emotion"),
                sound_effects=narr_data.get("sound_effects"),
                turns=narr_data.get("turns"),
            ),
            timing=Timing(
                cognitive_duration_estimate_seconds=timing_data.get("cognitive_duration_estimate_seconds", 10.0),
                audio_duration_seconds=timing_data.get("audio_duration_seconds"),
                beat_timings=timing_data.get("beat_timings")
            ),
            code_example=data.get("code_example"),
            video_context=data.get("video_context"),
            scene_purpose=data.get("scene_purpose"),
            narrative_intent=data.get("narrative_intent"),
            visual_concept=data.get("visual_concept"),
            visual_description=data.get("visual_description"),
            composition=data.get("composition"),
            visual_hierarchy=data.get("visual_hierarchy"),
            camera_direction=data.get("camera_direction"),
            character_actions=data.get("character_actions"),
            interaction_design=data.get("interaction_design"),
            animation_choreography=data.get("animation_choreography"),
            transition=data.get("transition"),
            continuity_in=data.get("continuity_in"),
            continuity_out=data.get("continuity_out"),
            technical_accuracy_requirements=data.get("technical_accuracy_requirements"),
            extension_events=list(data.get("visual_events") or data.get("extension_events") or []),
        )
    
    @classmethod
    def from_json(cls, json_str: str) -> "SceneSpecification":
        """Create SceneSpecification from JSON string."""
        return cls.from_dict(json.loads(json_str))


# =============================================================================
# EXAMPLE USAGE
# =============================================================================

def create_example_zero_trust_scene() -> SceneSpecification:
    """Example: Create a scene specification for Zero Trust concept."""
    return SceneSpecification(
        scene_id="scene_001_zero_trust_verification",
        scene_type="CONTENT",
        concept=Concept(
            idea="Zero Trust verifies every access request regardless of origin",
            pedagogical_goal="Understand that location doesn't grant trust",
            prerequisite_concepts=["network perimeter", "authentication"]
        ),
        visual_metaphor=VisualMetaphor(
            abstract_concept="trust verification",
            concrete_representation="checkpoint that inspects all traffic equally",
            metaphor_type=MetaphorType.PROCESS_FLOW,
            visual_elements=[
                VisualElement(
                    id="boundary",
                    element_type=ElementType.BOUNDARY_BOX,
                    label="Network",
                    color="BLUE",
                    position=Position.CENTER,
                    size="large"
                ),
                VisualElement(
                    id="checkpoint",
                    element_type=ElementType.CHECKPOINT,
                    label="Verify",
                    color="GOLD",
                    position=Position.LEFT_OF,
                    relative_to="boundary"
                ),
                VisualElement(
                    id="internal_request",
                    element_type=ElementType.DATA_PACKET,
                    label="Int",
                    color="GREEN",
                    position=Position.CENTER_LEFT
                ),
                VisualElement(
                    id="external_request", 
                    element_type=ElementType.DATA_PACKET,
                    label="Ext",
                    color="RED",
                    position=Position.BOTTOM_LEFT
                )
            ]
        ),
        transformation=Transformation(
            transformation_type="demonstrate_equal_treatment",
            sequence=[
                TransformationStep(action=TransformAction.APPEAR, target="boundary"),
                TransformationStep(action=TransformAction.APPEAR, target="checkpoint"),
                TransformationStep(action=TransformAction.APPEAR, target="internal_request"),
                TransformationStep(
                    action=TransformAction.MOVE, 
                    target="internal_request",
                    relative_to="checkpoint"
                ),
                TransformationStep(action=TransformAction.HIGHLIGHT, target="checkpoint"),
                TransformationStep(action=TransformAction.APPEAR, target="external_request"),
            ]
        ),
        constraints=Constraints(
            max_objects=4,
            max_text_elements=2,
            text_role=TextRole.LABEL,
            grid_alignment=True
        ),
        narration=Narration(
            text="Zero Trust architecture verifies every request, whether it comes from inside or outside the network.",
            semantic_beats=[
                SemanticBeat(
                    beat_phrase="Zero Trust architecture",
                    visual_sync="Boundary and checkpoint appear",
                    target_elements=["boundary", "checkpoint"]
                ),
                SemanticBeat(
                    beat_phrase="verifies every request",
                    visual_sync="Checkpoint highlights as request passes",
                    target_elements=["checkpoint", "internal_request"]
                ),
                SemanticBeat(
                    beat_phrase="inside or outside",
                    visual_sync="Both internal and external requests shown",
                    target_elements=["internal_request", "external_request"]
                )
            ]
        ),
        timing=Timing(
            cognitive_duration_estimate_seconds=8.0
        )
    )


if __name__ == "__main__":
    # Demo: Create and validate example scene
    scene = create_example_zero_trust_scene()
    
    is_valid, errors = scene.validate()
    print(f"Scene valid: {is_valid}")
    if errors:
        print("Errors:")
        for error in errors:
            print(f"  - {error}")
    
    print("\nJSON Output:")
    print(scene.to_json())
