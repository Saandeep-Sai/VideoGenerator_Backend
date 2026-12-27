"""
Gemini Direct Manim Script Generator
=====================================

Replaces template-based code generation in the quality pipeline.
Gemini receives scene direction + narration and outputs RAW EXECUTABLE
Manim Python scripts — no templates involved.

Flow:
  narration + scene_spec + visual_intent + duration + config
  → Gemini prompt
  → Raw Manim Python script
  → Static validation
  → Error correction loop (reuses legacy correction)
  → Render-ready script

This module provides:
  • generate_manim_script()      — single-segment Gemini → Manim code
  • generate_manim_scripts_bulk() — batch generation for all segments
  • validate_script_static()      — pre-render static validation
  • correct_script_error()        — post-render error correction
"""

import re
import json
import logging
from typing import Optional, Tuple, List

logger = logging.getLogger(__name__)

# ═════════════════════════════════════════════════════════════════════
# ASPECT RATIO CONFIGS
# ═════════════════════════════════════════════════════════════════════

ASPECT_RATIO_CONFIGS = {
    "16:9": {
        "frame_width": 16, "frame_height": 9,
        "pixel_width": 1920, "pixel_height": 1080,
        "safe_x": 7.0, "safe_y": 3.5,
        "layout_hint": "horizontal",
    },
    "9:16": {
        "frame_width": 9, "frame_height": 16,
        "pixel_width": 720, "pixel_height": 1280,
        "safe_x": 3.8, "safe_y": 6.5,  # Tighter horizontal, generous vertical
        "layout_hint": "vertical",
    },
    "1:1": {
        "frame_width": 1, "frame_height": 1,
        "pixel_width": 1080, "pixel_height": 1080,
        "safe_x": 4.0, "safe_y": 4.0,
        "layout_hint": "square",
    },
    "4:3": {
        "frame_width": 4, "frame_height": 3,
        "pixel_width": 1440, "pixel_height": 1080,
        "safe_x": 5.5, "safe_y": 4.0,
        "layout_hint": "horizontal",
    },
}

# ═════════════════════════════════════════════════════════════════════
# SAFE MANIM API REFERENCE (injected into every prompt)
# ═════════════════════════════════════════════════════════════════════

SAFE_MANIM_API = """
## MANIM v0.19.0 — COMPLETE SAFE API REFERENCE

### Shapes (from manim import *)
Circle, Ellipse, Dot, SmallDot, LabeledDot, Square, Rectangle, RoundedRectangle,
Triangle, Polygon, RegularPolygon, Star, Sector, AnnularSector, Annulus,
Arc, ArcBetweenPoints, Arrow, DoubleArrow, Vector, Line, DashedLine,
CurvedArrow, CurvedDoubleArrow, Cross, Checkmark, Angle, RightAngle,
ArrowTip, Elbow, TangentLine, ConvexHull (NEW v0.19.0), LabeledPolygram (NEW v0.19.0)

### Text & LaTeX
Text(text, font="sans-serif", font_size=24, color=WHITE, weight=BOLD/NORMAL,
     slant=NORMAL/ITALIC, t2c={"word": RED}, t2f={}, t2w={}, line_spacing=-1)
MarkupText(text) — Pango markup for inline rich styling
MathTex(r"\\latex") — LaTeX math expressions
Tex(r"\\latex") — LaTeX text
Title, BulletedList, Paragraph, Code (rewritten in v0.19.0)
Integer, DecimalNumber, Variable
IMPORTANT: Always use .scale_to_fit_width(config.frame_width * WIDTH_FACTOR) on Text!

### Groups & Layout
VGroup(*mobjects) — group VMobjects (supports iterables in v0.19.0)
Group(*mobjects) — group any Mobjects
VDict — dictionary of VMobjects by key
.arrange(direction, buff=0.5) — arrange children in a line
.arrange_in_grid(rows, cols) — grid layout

### Brace & Annotations
Brace, BraceBetweenPoints, BraceLabel, BraceText
Label (NEW v0.19.0), SurroundingRectangle, BackgroundRectangle, UnderLine

### Graphing & Data
Axes, NumberPlane, PolarPlane, NumberLine, BarChart
axes.plot(func), axes.get_area(graph), axes.get_riemann_rectangles(graph)
axes.coords_to_point(x, y), axes.get_vertical_line(x)

### Graph Theory
Graph(vertices, edges), DiGraph(vertices, edges)

### Matrix & Table
Matrix, IntegerMatrix, Table, MathTable, MobjectTable

### Animations — Creation
Create, Uncreate, DrawBorderThenFill, Write, Unwrite,
ShowPassingFlash, ShowIncreasingSubsets, ShowSubobjectsOneByOne,
AddTextLetterByLetter (NEW), RemoveTextLetterByLetter (NEW),
AddTextWordByWord (NEW), Add (NEW — instant add, run_time=0)

### Animations — Transform
Transform, ReplacementTransform, TransformFromCopy,
MoveToTarget, ApplyMethod, ApplyFunction, ApplyMatrix,
CyclicReplace, Swap, Rotate, ScaleInPlace, ShrinkToCenter, Restore,
ClockwiseTransform, CounterclockwiseTransform, FadeTransform

### Animations — Fading
FadeIn(mob, shift=UP*0.3, scale=0.8), FadeOut(mob, shift=DOWN*0.2),
FadeInFromPoint, FadeOutToPoint, FadeInFromLarge,
FadeOutAndShift, FadeTransform, FadeTransformPieces

### Animations — Growing & Shrinking
GrowFromCenter, GrowFromEdge, GrowFromPoint, GrowArrow,
SpinInFromNothing, ShrinkToCenter

### Animations — Indication
Indicate(mob, color=YELLOW, scale_factor=1.2),
Flash(mob, color=YELLOW, flash_radius=0.5, num_lines=12),
CircleIndicate, Circumscribe(mob, color=WHITE, time_width=1.5),
ApplyWave(mob, amplitude=0.2, direction=UP),
Wiggle(mob, scale_value=1.1, rotation_angle=0.05*TAU),
WiggleOutThenIn, Blink, FocusOn,
ShowCreationThenDestructionAround, ShowCreationThenFadeAround

### Animations — Movement
MoveAlongPath(mob, path), Rotating(mob, angle=TAU),
Homotopy, PhaseFlow

### Animations — Composition
AnimationGroup(*anims, lag_ratio=0), LaggedStart(*anims, lag_ratio=0.15),
LaggedStartMap(anim_class, group, lag_ratio=0.1),
Succession(*anims), Wait(duration)

### Rate Functions — Direct (rate_func=NAME)
linear, smooth, smoothstep, smootherstep, rush_into, rush_from,
slow_into, double_smooth, there_and_back, there_and_back_with_pause,
running_start, not_quite_there, wiggle, lingering, exponential_decay

### Rate Functions — via rate_functions.NAME prefix
rate_functions.ease_in_sine, ease_out_sine, ease_in_out_sine
rate_functions.ease_in_quad, ease_out_quad, ease_in_out_quad
rate_functions.ease_in_cubic, ease_out_cubic, ease_in_out_cubic
rate_functions.ease_in_quart, ease_out_quart, ease_in_out_quart
rate_functions.ease_in_expo, ease_out_expo, ease_in_out_expo
rate_functions.ease_in_back, ease_out_back, ease_in_out_back
rate_functions.ease_in_elastic, ease_out_elastic, ease_in_out_elastic
rate_functions.ease_in_bounce, ease_out_bounce, ease_in_out_bounce

### Updater Utilities (use sparingly — max 3 per scene)
always_redraw(lambda: ...), ValueTracker, DecimalNumber
mob.add_updater(func), mob.clear_updaters()

### Color Constants
RED, BLUE, GREEN, YELLOW, WHITE, ORANGE, PURPLE, TEAL, PINK,
GOLD, MAROON, GREY/GRAY, DARK_GREY, LIGHT_GREY,
RED_A through RED_E, BLUE_A through BLUE_E, GREEN_A through GREEN_E,
TEAL_A through TEAL_E, GOLD_A through GOLD_E, PURPLE_A through PURPLE_E

### Direction & Math Constants
UP, DOWN, LEFT, RIGHT, ORIGIN, UL, UR, DL, DR, IN, OUT
PI, TAU, DEGREES, BOLD, NORMAL, ITALIC

### Mobject Methods (commonly needed)
.move_to(point), .next_to(mob, direction, buff=0.2), .shift(vector)
.to_edge(direction, buff=0.5), .to_corner(corner), .center()
.scale(factor), .scale_to_fit_width(w), .scale_to_fit_height(h)
.set_color(color), .set_fill(color, opacity), .set_stroke(color, width)
.set_opacity(alpha), .rotate(angle), .flip(axis)
.get_center(), .get_width(), .get_height(), .get_top(), .get_bottom()
.copy(), .become(other), .align_to(mob, direction)
.arrange(direction, buff), .arrange_in_grid(rows, cols, buff)
.animate — property animator for smooth transitions (e.g. mob.animate.shift(UP))

### Scene Methods
self.play(*animations, run_time=1.0, rate_func=smooth)
self.wait(duration), self.add(*mobs), self.remove(*mobs)
self.bring_to_front(*mobs), self.bring_to_back(*mobs)

### Config
config.frame_width, config.frame_height, config.pixel_width, config.pixel_height
config.background_color

## COMMON ERRORS TO AVOID (CRITICAL — read carefully!)

### 1. Text/MathTex Errors
- WRONG: Text("Hello", size=24) — 'size' does not exist
- RIGHT: Text("Hello", font_size=24)
- WRONG: Text("Hi", bold=True) — 'bold' does not exist  
- RIGHT: Text("Hi", weight=BOLD)
- ALWAYS scale Text to fit: text.scale_to_fit_width(config.frame_width * 0.6)

### 2. Transform Errors
- WRONG: Transform(a, b, c) — Transform only takes 2 mobjects
- RIGHT: Transform(a, b), then Transform(b, c) separately
- WRONG: ReplacementTransform(a, b, c)
- RIGHT: AnimationGroup(ReplacementTransform(a, b), ReplacementTransform(c, d))

### 3. Position/Movement Errors
- WRONG: mob.move_to(3, 2) — move_to takes a SINGLE point
- RIGHT: mob.move_to([3, 2, 0]) or mob.move_to(RIGHT*3 + UP*2)
- WRONG: mob.shift(UP, 2) — shift takes a vector, not separate args
- RIGHT: mob.shift(UP * 2)

### 4. Animation Parameter Errors
- WRONG: self.play(Create(mob), duration=2) — 'duration' does not exist
- RIGHT: self.play(Create(mob), run_time=2)
- WRONG: FadeIn(mob, direction=UP)
- RIGHT: FadeIn(mob, shift=UP)

### 5. Color Errors
- WRONG: mob.set_color("red") — colors are constants, not strings
- RIGHT: mob.set_color(RED)
- WRONG: Circle(color="#FF0000") — hex colors need special handling
- RIGHT: Circle(color=RED) or Circle(color=ManimColor("#FF0000"))

### 6. VGroup Errors
- WRONG: VGroup.add(mob) — VGroup is a class, not an instance
- RIGHT: group = VGroup(); group.add(mob)
- WRONG: for mob in vgroup.submobjects: mob.shift(UP) — modifies during iteration
- RIGHT: for mob in list(vgroup): mob.shift(UP) — copy list first

### 7. Axes/Graph Errors
- WRONG: axes.plot(lambda x: x**2) without axes being added to scene first
- RIGHT: self.add(axes) THEN self.play(Create(axes.plot(...)))
- WRONG: axes.get_graph(func) — deprecated
- RIGHT: axes.plot(func) — v0.19.0 syntax

### 8. Rate Function Errors
- WRONG: rate_func=ease_out_expo — not directly imported
- RIGHT: rate_func=rate_functions.ease_out_expo (need prefix)
- Directly available: linear, smooth, rush_into, rush_from, slow_into, wiggle

### 9. Index Out of Bounds
- ALWAYS check list length before accessing: if len(items) > i: items[i]
- Use enumerate() for safer iteration: for i, item in enumerate(items):

### 10. Timing Errors
- Total animation time MUST equal segment duration
- Calculate: sum(all run_times) + sum(all self.wait()) = duration
- End with self.wait(remaining_time) to fill any gap

## FORBIDDEN (will crash)
- ThreeDScene, Surface, ParametricSurface, Sphere, Cube (3D objects)
- OpenGLRenderer references
- External file I/O (open, PIL, requests, subprocess, os.system)
- input(), print() inside construct()
- Infinite loops without self.wait()
- time.sleep() — use self.wait() instead
- HGroup — does NOT exist in Manim v0.19.0
- ShowCreation — DEPRECATED, use Create instead
"""

# ═════════════════════════════════════════════════════════════════════
# SAFE STRUCTURAL PATTERNS (injected into all prompts)
# ═════════════════════════════════════════════════════════════════════

SAFE_STRUCTURAL_PATTERNS = """
## SAFE STRUCTURAL PATTERNS (CRITICAL — MUST FOLLOW)

### Object Composition (THE #1 CRASH CAUSE)
✅ GOOD: Create objects separately, then group:
   box = Rectangle(width=3, height=1.5, color=BLUE, fill_opacity=0.2)
   label = Text("Label", font_size=22)
   card = VGroup(box, label).arrange(DOWN, buff=0.3)

❌ BAD: Never use .add() to attach text to shapes:
   card = Rectangle(...).add(text)  ← WILL CRASH during animation

### Animation Safety
✅ GOOD: One mutation per .animate chain:
   self.play(obj.animate.move_to(UP*2), run_time=1)
   self.play(obj.animate.set_opacity(0.5), run_time=0.5)

❌ BAD: Multiple mutations in one chain (UNSTABLE):
   self.play(obj.animate.move_to(UP*2).set_opacity(0.5).scale(2))

### Object Lifecycle
✅ GOOD: After FadeOut, stop referencing the object:
   self.play(FadeOut(old_obj), run_time=0.5)
   # old_obj is gone — use new objects now

❌ BAD: Animating removed/faded objects:
   self.remove(obj)
   self.play(obj.animate.shift(UP))  ← obj is already removed!

### Play Block Size
✅ GOOD: Max 4 animations per self.play():
   self.play(FadeIn(a), FadeIn(b), Create(arrow), run_time=1)

❌ BAD: Too many concurrent animations (>6):
   self.play(a, b, c, d, e, f, g, h)  ← animation conflict risk

### Transform Safety
✅ GOOD: ReplacementTransform between separate objects:
   self.play(ReplacementTransform(old, new), run_time=1)
   # After this, only reference 'new'

❌ BAD: Transforming VGroup children independently:
   group = VGroup(a, b)
   self.play(Transform(a, c))  ← 'a' is inside group, conflict!

### Arrow Safety
✅ GOOD: Create arrows AFTER positioning source/target nodes:
   node_a.move_to(UP*3)
   node_b.move_to(DOWN*3)
   arrow = Arrow(node_a.get_bottom(), node_b.get_top(), buff=0.1)

❌ BAD: Creating arrows before nodes are positioned
"""

# ═════════════════════════════════════════════════════════════════════
# COMPACT API REFERENCE (for STANDARD/LIGHTWEIGHT prompt tiers)
# ═════════════════════════════════════════════════════════════════════

SAFE_MANIM_API_COMPACT = """
## MANIM v0.19.0 — ESSENTIAL SAFE API

### Shapes
Circle, Rectangle, RoundedRectangle, Square, Triangle, Polygon, Star,
Arc, Arrow, DoubleArrow, Line, DashedLine, Dot, Cross

### Text
Text(text, font_size=24, color=WHITE, weight=BOLD/NORMAL)
MarkupText(text) — Pango rich text
IMPORTANT: Always use .scale_to_fit_width(config.frame_width * WIDTH_FACTOR)

### Groups & Layout
VGroup(*mobjects) — group VMobjects
.arrange(direction, buff=0.5), .arrange_in_grid(rows, cols)

### Animations — Essential
Create, Write, FadeIn(mob, shift=UP*0.3), FadeOut(mob),
ReplacementTransform(a, b), GrowFromCenter,
Indicate(mob, color=YELLOW, scale_factor=1.2),
AnimationGroup(*anims), LaggedStart(*anims, lag_ratio=0.15)

### Mobject Methods
.move_to(point), .next_to(mob, direction, buff=0.2), .shift(vector)
.to_edge(direction), .scale(factor), .set_color(color)
.set_fill(color, opacity), .set_opacity(alpha), .copy()
.animate — property animator (e.g. mob.animate.shift(UP))

### Scene
self.play(*animations, run_time=1.0)
self.wait(duration), self.add(*mobs), self.remove(*mobs)

### Colors
RED, BLUE, GREEN, YELLOW, WHITE, ORANGE, PURPLE, TEAL, PINK, GOLD, GREY

### Constants
UP, DOWN, LEFT, RIGHT, ORIGIN, UL, UR, DL, DR, PI, TAU

## COMMON ERRORS TO AVOID
- WRONG: Text("Hi", size=24) → RIGHT: Text("Hi", font_size=24)
- WRONG: Text("Hi", bold=True) → RIGHT: Text("Hi", weight=BOLD)
- WRONG: self.play(Create(mob), duration=2) → RIGHT: run_time=2
- WRONG: FadeIn(mob, direction=UP) → RIGHT: FadeIn(mob, shift=UP)
- WRONG: mob.move_to(3, 2) → RIGHT: mob.move_to([3, 2, 0])
- ShowCreation is DEPRECATED → use Create

## FORBIDDEN
- ThreeDScene, Surface, Sphere, Cube (3D objects)
- External I/O: PIL, requests, subprocess, os.system
- HGroup — does NOT exist
"""

# ═════════════════════════════════════════════════════════════════════
# GENERATION PROMPT
# ═════════════════════════════════════════════════════════════════════

GEMINI_MANIM_PROMPT = """You are an expert Manim v0.19.0 animation engineer.

Generate one complete, executable Manim script for the supplied segment.
Your responsibility is to faithfully implement the supplied scene direction and narration — do not redesign the educational concept.

SEGMENT:
- Class name: Segment{index:03d}
- Duration: {duration:.2f} seconds
- Aspect ratio: {aspect_ratio}
- Frame: {frame_width} x {frame_height} units

NARRATION:
"{narration}"

SCENE SPECIFICATION:
{scene_direction}

VISUAL INTENT:
{visual_intent}

DIALOGUE DIRECTION:
{dialogue_visual_direction}

{safe_api_reference}

{structural_patterns}

{blueprint_guidance}

## SPATIAL SAFETY BOUNDS ({aspect_ratio})
- Horizontal: LEFT*{safe_x} to RIGHT*{safe_x}
- Vertical: UP*{safe_y} to DOWN*{safe_y}
- Fit wide labels inside their actual container or `config.frame_width * {width_factor}` (font_size <= {max_font}).

LAYOUT:
{layout_guidance}

## ASPECT RATIO CONFIGURATION (MUST appear immediately after imports)
config.frame_width = {frame_width}
config.frame_height = {frame_height}
config.pixel_width = {pixel_width}
config.pixel_height = {pixel_height}

{creative_guidelines}

## IMPLEMENTATION & TIMING REQUIREMENTS
1. Use Manim Community v0.19.0 and only supported APIs from the supplied reference.
2. Preserve the approved composition, visual hierarchy, and technical correctness.
3. Animate only when it communicates meaning; intentional static intervals are valid.
4. Keep text and mathematics readable; avoid clipping and overlapping objects.
5. Respect narration synchronization and keep the complete timeline within {duration:.2f} seconds.
6. Calculate all `self.play(..., run_time=X)` + `self.wait(Y)` accurately (never stretch animations unnaturally or hide broken math with a huge trailing wait).

## FINAL OUTPUT
Return ONLY the complete Python script.
Start with: from manim import *
No markdown, no explanations, no placeholders, no omitted sections.
"""

# ═════════════════════════════════════════════════════════════════════
# ERROR CORRECTION PROMPT  
# ═════════════════════════════════════════════════════════════════════

ERROR_CORRECTION_PROMPT = """You are a senior Manim v0.19.0 debugging engineer. Repair the supplied script after a rendering failure.

## RULES
- Identify the actual cause and apply the smallest possible fix.
- Preserve visual composition, animation intent, technical meaning, object identities, narration sync, class name, and duration ({duration:.2f}s).
- Do NOT rewrite working code, remove animations to simplify, or impose arbitrary universal font-size/spacing rules.
- If a requested operation genuinely cannot be implemented, report the limitation in a brief code comment rather than silently deleting it.

## ERROR MESSAGE
{error}

## BROKEN SCRIPT
{script}

Return ONLY the corrected Python code. No markdown, no explanation, no code fences.
Start with: from manim import *
"""

# ═════════════════════════════════════════════════════════════════════
# MINIMAL REPAIR PROMPT (last resort — more conservative)  
# ═════════════════════════════════════════════════════════════════════

MINIMAL_REPAIR_PROMPT = """This Manim v0.19.0 script keeps failing. Apply a surgical, minimal fix.

## CONSTRAINTS
- Fix ONLY the specific cause of failure; preserve all working animations and layout.
- Do NOT impose arbitrary universal font sizes or spacing rules.
- Class name: Segment{index:03d}
- Duration: {duration:.2f}s (MUST be preserved accurately)

## ERROR
{error}

## SCRIPT
{script}

Return ONLY corrected Python code. No markdown, no code fences.
Start with: from manim import *
"""

# ═════════════════════════════════════════════════════════════════════
# STATIC SCRIPT VALIDATION
# ═════════════════════════════════════════════════════════════════════

class StaticValidationResult:
    """Result of pre-render static validation."""
    
    def __init__(self):
        self.passed = True
        self.issues: List[str] = []
        self.warnings: List[str] = []
    
    def fail(self, reason: str):
        self.passed = False
        self.issues.append(reason)
    
    def warn(self, reason: str):
        self.warnings.append(reason)
    
    def summary(self) -> str:
        if self.passed:
            w = f" ({len(self.warnings)} warnings)" if self.warnings else ""
            return f"PASSED{w}"
        return f"FAILED: {'; '.join(self.issues[:3])}"


def validate_script_static(script: str) -> StaticValidationResult:
    """
    Pre-render static validation of a Gemini-generated Manim script.
    
    Checks structure, imports, forbidden patterns, and basic safety.
    This catches issues BEFORE attempting Manim render (faster feedback).
    
    Returns:
        StaticValidationResult with pass/fail and issue details
    """
    result = StaticValidationResult()
    
    if not script or len(script.strip()) < 50:
        result.fail("Script is empty or too short")
        return result
    
    # ── Check 1: Must have 'from manim import *' ──
    if "from manim import" not in script:
        result.fail("Missing 'from manim import *'")
    
    # ── Check 2: Must have a Scene subclass ──
    if not re.search(r'class\s+\w+\(Scene\)', script):
        result.fail("No Scene subclass found")
    
    # ── Check 3: Must have construct() method ──
    if "def construct(self)" not in script:
        result.fail("Missing construct(self) method")
    
    # ── Check 4: Forbidden imports ──
    forbidden_imports = [
        r'import\s+subprocess', r'import\s+os\b', r'import\s+sys\b',
        r'from\s+PIL', r'import\s+requests', r'import\s+urllib',
        r'import\s+socket', r'import\s+http',
    ]
    for pattern in forbidden_imports:
        if re.search(pattern, script):
            result.fail(f"Forbidden import: {pattern}")
    
    # ── Check 5: Forbidden function calls ──
    forbidden_calls = [
        (r'\bopen\s*\(', "File I/O (open)"),
        (r'\bexec\s*\(', "exec()"),
        (r'\beval\s*\(', "eval()"),
        (r'os\.system', "os.system()"),
        (r'subprocess\.', "subprocess"),
        (r'\binput\s*\(', "input()"),
    ]
    for pattern, name in forbidden_calls:
        if re.search(pattern, script):
            result.fail(f"Forbidden call: {name}")
    
    # ── Check 6: 3D Scene (not supported in our pipeline) ──
    if re.search(r'ThreeDScene|Surface|ParametricSurface', script):
        result.fail("3D scenes not supported")
    
    # ── Check 7: Has at least one animation call ──
    animation_patterns = [
        r'self\.play\s*\(', r'self\.wait\s*\(', r'self\.add\s*\(',
    ]
    has_animation = any(re.search(p, script) for p in animation_patterns)
    if not has_animation:
        result.fail("No animation calls (self.play/self.wait/self.add) found")
    
    # ── Check 8: Basic Python syntax ──
    try:
        compile(script, "<gemini_script>", "exec")
    except SyntaxError as e:
        result.fail(f"Python syntax error: {e.msg} (line {e.lineno})")
    
    # ── Warnings (non-blocking) ──
    
    # Text without scaling
    text_count = len(re.findall(r'(?:Text|MarkupText|Tex)\s*\(', script))
    scale_count = len(re.findall(r'\.scale_to_fit_width\s*\(', script))
    if text_count > 0 and scale_count == 0:
        result.warn(f"{text_count} text objects without .scale_to_fit_width()")
    
    # Excessive updaters
    updater_count = len(re.findall(r'always_redraw|add_updater', script))
    if updater_count > 3:
        result.warn(f"High updater count ({updater_count}) — may cause performance issues")
    
    # Check if class name is reasonable
    class_match = re.search(r'class\s+(\w+)\(Scene\)', script)
    if class_match:
        class_name = class_match.group(1)
        if not re.match(r'^(Segment\d{3}|GeneratedAnimation\d+)$', class_name):
            result.warn(f"Unexpected class name '{class_name}' — may cause render issues")
    
    return result


# ═════════════════════════════════════════════════════════════════════
# SCRIPT GENERATION
# ═════════════════════════════════════════════════════════════════════

DIALOGUE_VISUAL_DIRECTION = """
## VISUAL DIRECTION — AUTHORITATIVE CREATIVE CONTRACT

You are implementing an already-designed educational visual experience.
The supplied scene specification is the source of truth for learning objective, technical meaning, visual concept, composition, hierarchy, continuity, character behavior, camera direction, animation intent, and narration synchronization.

### 1. Creative Interpretation & Visual Hierarchy
- Interpret each scene according to its actual subject; do NOT impose a universal template.
- Do NOT automatically introduce code editors, speaker HUDs, equalizers, progress bars, cards, node diagrams, arrows, particles, character reactions, watermarks, or brand badges unless they fit the approved creative direction.
- Maintain clear hierarchy (primary focus -> supporting explanation -> secondary context -> optional atmosphere) with readable typography, strong contrast, balanced spacing, and safe margins.

### 2. Event Decisions, Camera & Continuity
- Every animation must communicate meaning. Creation, revelation, movement, transformation, replacement, connection, highlighting, scaling, rotation, focus, removal, persistence, and intentional stillness are all valid.
- Static intervals and a static camera are valid, high-quality outcomes — never animate unrelated objects or add camera moves just to avoid stillness.
- If multiple speakers are used, reflect speaker identity only when it improves clarity (indicator, reaction, gesture, pointer, or alternating focus); persistent HUDs and equalizers are optional, not mandatory.
- Preserve relevant objects, identities, positions, states, and color meaning across scenes (recreate deterministically across independent Manim render processes).

### 3. Topic-Specific Fit & Optional Patterns
- Code concepts -> source code, execution traces, references, memory relationships; when rendering an editor card, build lines with `Text(..., font="Monospace")` instead of `Code()`, keep highlight bars strictly inside card width (`width=card_w - 0.36`, centered behind text), auto-size pills around text, and leave vertical breathing room (`buff >= 0.40`) between stacked cards.
- Algorithms/networking/AI-ML/architecture -> state transitions, graphs, packet timelines, equations, tensors, layers, gradients, or architecture flows as suited to the concept.
- If a requested visual effect is unsupported in plain Manim `Scene`, preserve its intent in a comment and do not silently swap it for an unrelated animation.

### 4. Non-Negotiable Technical & Caption Safety Guards (Manim v0.19.0)
- **Bottom 28% (`y < -3.4` in 9:16) strictly EMPTY** for burned karaoke captions; never fade the ending to black.
- **NEVER** call `self.camera.frame` (plain `Scene` has no camera frame!).
- **NEVER** use `color=TRANSPARENT` (`TRANSPARENT` does not exist in Manim — use `stroke_opacity=0` / `fill_opacity=0`).
- **NEVER** use `Transform()` or `ReplacementTransform()` on multi-character `Text`/code (scrambles letters) — use `FadeOut` + `AddTextLetterByLetter` or `FadeIn`.
"""


def _build_scene_direction_text(scene_spec, visual_contract: dict = None, speaker_timeline: list = None) -> str:
    """
    Convert a SceneSpecification into a rich text description for the LLM prompt.
    Extracts the creative intent without forcing templates.
    """
    parts = []
    
    if scene_spec is None:
        return "Create an engaging educational animation."
    
    # Video-level creative context (optional shared envelope)
    vctx = getattr(scene_spec, 'video_context', None)
    if isinstance(vctx, dict) and vctx:
        vc_lines = []
        for k in ("learning_objective", "audience_level", "story_mode", "visual_style", "creative_direction"):
            val = vctx.get(k)
            if val:
                vc_lines.append(f"  {k}: {val}")
        if vc_lines:
            parts.append("Video creative context:\n" + "\n".join(vc_lines))

    # Concept (fix: Concept uses idea / pedagogical_goal / prerequisite_concepts, NOT core_idea)
    if hasattr(scene_spec, 'concept') and scene_spec.concept:
        c = scene_spec.concept
        idea = getattr(c, 'idea', None) or getattr(c, 'core_idea', None)
        goal = getattr(c, 'pedagogical_goal', None)
        if idea:
            parts.append(f"Core idea: {idea}")
        if goal:
            parts.append(f"Pedagogical goal: {goal}")
        prereqs = getattr(c, 'prerequisite_concepts', None)
        if prereqs:
            parts.append(f"Prerequisites: {', '.join(str(p) for p in prereqs)}")
        if hasattr(c, 'emotional_arc') and c.emotional_arc:
            parts.append(f"Emotional arc: {c.emotional_arc}")

    # Rich scene-level creative direction (all optional)
    for attr, label in (
        ("scene_purpose", "Scene purpose"),
        ("narrative_intent", "Narrative intent"),
        ("visual_concept", "Visual concept"),
        ("visual_description", "Visual description"),
        ("camera_direction", "Camera direction"),
        ("interaction_design", "Interaction design"),
        ("animation_choreography", "Animation choreography"),
        ("transition", "Transition"),
        ("continuity_in", "Continuity in"),
        ("continuity_out", "Continuity out"),
    ):
        val = getattr(scene_spec, attr, None)
        if val:
            parts.append(f"{label}: {val}")
    comp = getattr(scene_spec, 'composition', None)
    if comp:
        parts.append(f"Composition: {json.dumps(comp, ensure_ascii=False) if isinstance(comp, (dict, list)) else comp}")
    vh = getattr(scene_spec, 'visual_hierarchy', None)
    if vh:
        parts.append("Visual hierarchy: " + " > ".join(str(x) for x in vh))
    char_acts = getattr(scene_spec, 'character_actions', None)
    if char_acts:
        parts.append(f"Character actions: {json.dumps(char_acts, ensure_ascii=False)}")
    tech_reqs = getattr(scene_spec, 'technical_accuracy_requirements', None)
    if tech_reqs:
        parts.append("Technical accuracy invariants:\n" + "\n".join(f"  - {r}" for r in tech_reqs))
    ext_events = getattr(scene_spec, 'extension_events', None)
    if ext_events:
        ev_lines = []
        for ev in ext_events:
            if isinstance(ev, dict):
                ev_type = ev.get("event_type") or ev.get("type") or "custom"
                ev_desc = ev.get("description") or json.dumps(ev, ensure_ascii=False)
                ev_cue = ev.get("timing_cue") or ""
                ev_lines.append(f"  - [{ev_type}] {ev_desc}" + (f" (cue: {ev_cue})" if ev_cue else ""))
            else:
                ev_lines.append(f"  - {ev}")
        parts.append("Advanced visual events (optional capabilities):\n" + "\n".join(ev_lines))
    
    # Visual metaphor
    if hasattr(scene_spec, 'visual_metaphor') and scene_spec.visual_metaphor:
        vm = scene_spec.visual_metaphor
        if hasattr(vm, 'abstract_concept') and vm.abstract_concept:
            parts.append(f"Abstract concept: {vm.abstract_concept}")
        if hasattr(vm, 'concrete_representation') and vm.concrete_representation:
            parts.append(f"Visual representation: {vm.concrete_representation}")
        if hasattr(vm, 'metaphor_type') and vm.metaphor_type:
            mt = vm.metaphor_type.value if hasattr(vm.metaphor_type, 'value') else str(vm.metaphor_type)
            parts.append(f"Metaphor type: {mt}")
        
        # Elements — describe them as CREATIVE INTENT, not as template instructions
        if hasattr(vm, 'visual_elements') and vm.visual_elements:
            elem_descs = []
            for elem in vm.visual_elements:
                etype = elem.element_type.value if hasattr(elem.element_type, 'value') else str(elem.element_type)
                label = elem.label or ""
                pos = elem.position.value if elem.position and hasattr(elem.position, 'value') else str(elem.position or "")
                elem_descs.append(f"  - {label or etype} ({etype}) at {pos}")
            parts.append("Visual elements:\n" + "\n".join(elem_descs))
    
    # Transformation sequence — the STORY of what should happen
    if hasattr(scene_spec, 'transformation') and scene_spec.transformation:
        t = scene_spec.transformation
        if hasattr(t, 'sequence') and t.sequence:
            steps = []
            for step in t.sequence:
                action = step.action.value if hasattr(step.action, 'value') else str(step.action)
                target = step.target or ""
                desc = getattr(step, 'description', '') or ""
                step_text = f"  {action} → {target}"
                if desc:
                    step_text += f" ({desc})"
                steps.append(step_text)
            parts.append("Animation sequence:\n" + "\n".join(steps))
    
    # Semantic beats (with optional sync_mode + speaker metadata)
    if hasattr(scene_spec, 'narration') and scene_spec.narration:
        n = scene_spec.narration
        if hasattr(n, 'semantic_beats') and n.semantic_beats:
            beats = []
            for beat in n.semantic_beats:
                if hasattr(beat, 'beat_phrase'):
                    mode = getattr(beat, 'sync_mode', 'accompany') or 'accompany'
                    spk = getattr(beat, 'speaker', None)
                    prefix = f"[{spk}/{mode}] " if spk else (f"[{mode}] " if mode != "accompany" else "")
                    beats.append(f"  - {prefix}\"{beat.beat_phrase}\" → {beat.visual_sync}")
                else:
                    beats.append(f"  - {beat}")
            parts.append("Key moments:\n" + "\n".join(beats))

    # Option B: concrete story_mode + code/example snippet
    code_ex = getattr(scene_spec, 'code_example', None)
    if isinstance(code_ex, dict) and (
        code_ex.get("primary_code") or code_ex.get("buggy_code") or code_ex.get("secondary_code") or code_ex.get("fixed_code")
    ):
        s_mode = code_ex.get("story_mode") or "DEBUG_TRAP"
        fname = code_ex.get("filename") or ("bug.py" if s_mode == "DEBUG_TRAP" else "demo.py")
        steps_lbl = code_ex.get("stepper_labels") or []
        p_code = code_ex.get("primary_code") or code_ex.get("buggy_code") or ""
        s_code = code_ex.get("secondary_code") or code_ex.get("fixed_code") or ""
        hl_line = code_ex.get("highlight_line") if code_ex.get("highlight_line") is not None else code_ex.get("bug_line", "?")
        p_out = code_ex.get("primary_output") or code_ex.get("error_output") or ""
        s_out = code_ex.get("secondary_output") or code_ex.get("fixed_output") or ""
        step_txt = f"\n  Stepper labels: {' | '.join(steps_lbl)}" if steps_lbl else ""
        if s_mode == "DEBUG_TRAP":
            parts.append(
                f"\nStory Mode: DEBUG_TRAP (filename: {fname}){step_txt}\n"
                f"Code Example ({code_ex.get('language', 'python')}):\n"
                f"  Buggy code:\n{p_code}\n"
                f"  Highlight/bug line (1-indexed): {hl_line}\n"
                f"  Buggy error output: {p_out}\n"
                f"  Fixed code:\n{s_code}\n"
                f"  Fixed expected output: {s_out}"
            )
        else:
            parts.append(
                f"\nStory Mode: {s_mode} (filename: {fname}){step_txt}\n"
                f"Code Example ({code_ex.get('language', 'python')}):\n"
                f"  Primary code:\n{p_code}\n"
                f"  Highlight line (1-indexed): {hl_line}\n"
                f"  Primary output: {p_out}\n"
                f"  Secondary/follow-up code:\n{s_code}\n"
                f"  Secondary output: {s_out}"
            )

    # Option B: exact post-TTS speaker turn timings for tight lip/badge/diff sync
    if speaker_timeline:
        tl_lines = [
            f"  [{float(t['start']):.2f}s - {float(t['end']):.2f}s] {t.get('speaker', 'SPEAKER')}: \"{t.get('text', '')}\""
            for t in speaker_timeline
        ]
        parts.append("\nSpeaker Timeline (SYNC speaker badges + bug/diff reveals to these exact timestamps):\n" + "\n".join(tl_lines))
    
    # Visual contract context (skip simulation-only constraints during Option B code-review mode)
    has_code_or_dialogue = bool(speaker_timeline) or (
        isinstance(getattr(scene_spec, 'code_example', None), dict)
        and bool(scene_spec.code_example.get("buggy_code") or scene_spec.code_example.get("fixed_code"))
    )
    if visual_contract and not has_code_or_dialogue:
        dep_mode = visual_contract.get("depiction_mode", "")
        if dep_mode:
            parts.append(f"\nDepiction mode: {dep_mode}")
        vis_model = visual_contract.get("visual_model", "")
        if vis_model:
            parts.append(f"Visual model: {vis_model}")
        entities = visual_contract.get("entities", [])
        if entities:
            entity_strs = []
            for e in entities[:8]:
                if isinstance(e, dict):
                    entity_strs.append(e.get("type", str(e)))
                else:
                    entity_strs.append(str(e))
            parts.append(f"Key entities: {', '.join(entity_strs)}")
        behaviors = visual_contract.get("behaviors", [])
        if behaviors:
            parts.append(f"Expected behaviors: {', '.join(str(b) for b in behaviors[:6])}")
        chain = visual_contract.get("transformation_chain", [])
        if chain:
            parts.append(f"Transformation chain: {' → '.join(str(c) for c in chain[:6])}")
    
    return "\n".join(parts) if parts else "Create an engaging educational animation."


def _get_aspect_config(aspect_ratio: str) -> dict:
    """Get frame/pixel config for aspect ratio."""
    return ASPECT_RATIO_CONFIGS.get(aspect_ratio, ASPECT_RATIO_CONFIGS["9:16"])


def _get_layout_guidance(aspect_ratio: str) -> str:
    """Get layout-specific guidance for the aspect ratio."""
    if aspect_ratio == "9:16":
        return """VERTICAL LAYOUT (9:16 YouTube Shorts):
- Stack elements VERTICALLY using .arrange(DOWN, buff=0.5)
- Keep text SHORT (max 15 words per text object)
- Use multiple smaller text blocks instead of one large paragraph
- Position main content in CENTER, titles at TOP, labels at BOTTOM
- Break long explanations into 2-3 separate animated text blocks
- Use VGroup().arrange(DOWN) for multi-line content
- Keep diagrams/shapes COMPACT (max width: config.frame_width * 0.8)
- Leave 15% margin on left/right edges for mobile viewing
- Prefer vertical flow: TOP → CENTER → BOTTOM"""
    elif aspect_ratio == "1:1":
        return """SQUARE LAYOUT (1:1 Instagram):
- Center content both horizontally and vertically
- Use quadrant layout for multiple elements
- Keep text concise for readability"""
    else:
        return """HORIZONTAL LAYOUT (16:9/4:3):
- Use LEFT to RIGHT flow for process animations
- Wide text can span most of frame width
- Side-by-side comparisons work well"""


def _select_prompt_components(
    model_name: str,
    scene_spec=None,
    narration: str = "",
) -> Tuple[str, str, str]:
    """
    Select prompt components based on model capability tier.
    
    Returns:
        (api_reference, structural_patterns, blueprint_guidance)
    """
    try:
        from .scene_complexity import get_model_tier
        from .structural_blueprints import select_blueprint
    except ImportError:
        try:
            from scene_complexity import get_model_tier
            from structural_blueprints import select_blueprint
        except ImportError:
            # Fallback: use full API ref + structural patterns, no blueprint
            return SAFE_MANIM_API, SAFE_STRUCTURAL_PATTERNS, ""

    tier = get_model_tier(model_name) if model_name else "HIGH_INTELLIGENCE"
    
    # Select API reference based on tier
    if tier == "HIGH_INTELLIGENCE":
        api_ref = SAFE_MANIM_API
    else:
        api_ref = SAFE_MANIM_API_COMPACT
    
    # Structural patterns — ALWAYS included (the whole point of this change)
    struct_patterns = SAFE_STRUCTURAL_PATTERNS
    
    # Blueprint guidance — more important for weaker models
    try:
        blueprint = select_blueprint(scene_spec, narration)
        bp_guidance = blueprint.to_prompt_guidance()
    except Exception:
        bp_guidance = ""
    
    # For LIGHTWEIGHT tier, emphasize structure even more
    if tier == "LIGHTWEIGHT":
        struct_patterns = (
            "## ⚠️ STRUCTURAL SAFETY IS YOUR TOP PRIORITY\n"
            "Follow these patterns EXACTLY. Violation will cause render crashes.\n\n"
            + struct_patterns
        )
    
    logger.info(
        f"📋 Prompt tier: {tier} (model={model_name or 'unknown'}) — "
        f"API={'compact' if tier != 'HIGH_INTELLIGENCE' else 'full'}, "
        f"blueprint={'yes' if bp_guidance else 'no'}"
    )
    
    return api_ref, struct_patterns, bp_guidance


def generate_manim_script(
    llm_client,
    narration: str,
    scene_spec,
    index: int,
    duration: float,
    aspect_ratio: str = "9:16",
    visual_contract: dict = None,
    model_name: str = "",
) -> Optional[str]:
    """
    Generate a complete Manim script using Gemini (or compatible LLM).
    
    Args:
        llm_client: LLM client with .generate(prompt, temperature) method
        narration: The narration text for this segment
        scene_spec: SceneSpecification object (creative direction)
        index: Segment index (0-based)
        duration: Exact duration in seconds
        aspect_ratio: Video aspect ratio string
        visual_contract: Optional visual contract dict
        model_name: Model name for prompt tier selection
    
    Returns:
        Cleaned Manim Python script string, or None on failure
    """
    config = _get_aspect_config(aspect_ratio)
    
    # Build rich scene direction from spec (preserving Option B speaker timeline on retry)
    scene_direction = _build_scene_direction_text(
        scene_spec,
        visual_contract,
        speaker_timeline=getattr(scene_spec, '_speaker_timeline_hint', None),
    )
    
    # Build visual intent summary
    visual_intent = narration  # The narration IS the visual intent
    if scene_spec and hasattr(scene_spec, 'concept') and scene_spec.concept:
        if hasattr(scene_spec.concept, 'core_idea') and scene_spec.concept.core_idea:
            visual_intent = scene_spec.concept.core_idea
    
    # Width factor for text scaling - 9:16 needs tighter constraints
    width_factors = {"16:9": 0.85, "9:16": 0.55, "1:1": 0.70, "4:3": 0.80}
    width_factor = width_factors.get(aspect_ratio, 0.55)
    max_fonts = {"16:9": 48, "9:16": 28, "1:1": 38, "4:3": 44}
    max_font = max_fonts.get(aspect_ratio, 28)
    
    # Layout guidance based on aspect ratio
    layout_guidance = _get_layout_guidance(aspect_ratio)
    
    # ── Model-tier-aware prompt selection ──
    api_ref, struct_patterns, bp_guidance = _select_prompt_components(
        model_name, scene_spec, narration
    )
    
    is_dialogue = "Speaker Timeline" in scene_direction or "Code Example" in scene_direction or "Story Mode:" in scene_direction
    dialogue_guidelines = """## CREATIVE IMPLEMENTATION GUIDANCE (DIALOGUE MODE)
1. Implement the scene's approved visual specification, `story_mode`, and `Speaker Timeline` faithfully — never force a bug template, HUD, equalizer, or card layout that the spec did not request.
2. NEVER call `self.camera.frame` (plain `Scene` has no camera frame!).
3. NEVER use `color=TRANSPARENT` (use `stroke_opacity=0` / `fill_opacity=0`) or `Transform()`/`ReplacementTransform()` on multi-character `Text`/code.
4. Keep bottom 28% (`y < -3.4` in 9:16) clear for karaoke captions; never fade the ending to black.
5. Static intervals and pauses are valid when they help comprehension — never animate just to fill time."""
    legacy_guidelines = """## CREATIVE IMPLEMENTATION GUIDANCE
1. Implement the approved visual specification faithfully — do not force templates, cards, arrows, or motion quotas.
2. Guide attention clearly with readable typography, balanced spacing, and safe margins.
3. Static intervals and pauses are valid when they help comprehension.
4. Calculate `self.play(..., run_time=X)` + `self.wait(Y)` accurately to match the exact segment duration."""

    prompt = GEMINI_MANIM_PROMPT.format(
        index=index,
        duration=duration,
        aspect_ratio=aspect_ratio,
        frame_width=config["frame_width"],
        frame_height=config["frame_height"],
        pixel_width=config["pixel_width"],
        pixel_height=config["pixel_height"],
        safe_x=config["safe_x"],
        safe_y=config["safe_y"],
        narration=narration,
        scene_direction=scene_direction,
        dialogue_visual_direction=DIALOGUE_VISUAL_DIRECTION if is_dialogue else "",
        creative_guidelines=dialogue_guidelines if is_dialogue else legacy_guidelines,
        visual_intent=visual_intent,
        safe_api_reference=api_ref,
        structural_patterns=struct_patterns,
        blueprint_guidance=bp_guidance,
        width_factor=width_factor,
        max_font=max_font,
        layout_guidance=layout_guidance,
    )
    
    try:
        response = llm_client.generate(prompt, temperature=0.75)
        if response:
            script = _clean_script(response)
            # Ensure correct class name
            script = _fix_class_name(script, index)
            return script
        logger.warning(f"Segment {index+1}: Empty LLM response")
        return None
    except Exception as e:
        logger.error(f"Segment {index+1}: Gemini generation failed: {e}")
        return None


# ═════════════════════════════════════════════════════════════════════
# BATCH GENERATION PROMPT (all scripts in one LLM call)
# ═════════════════════════════════════════════════════════════════════

GEMINI_MANIM_BATCH_PROMPT = """You are a senior Python engineer, Manim v0.19.0 specialist, motion-graphics artist, and educational animation implementation engineer.

Generate executable Manim Python scripts for the supplied {num_segments} educational video segments in ONE PASS.
You are implementing an approved visual specification, not inventing a new video concept.

## AUTHORITATIVE INPUT PRIORITY
1. Technical correctness requirements.
2. Scene specification.
3. Visual direction and composition.
4. Narration and speaker timeline.
5. Continuity information.
6. Creative implementation decisions.

Never alter technical meaning to simplify animation or contradict the supplied narration.

## CREATIVE IMPLEMENTATION & STABILITY
- Do not use a generic template for every topic; do not force code editors, cards, HUDs, equalizers, particles, or arrows.
- Static scenes and intentional pauses are valid; complex animation is valid when justified.
- Use Manim Community v0.19.0 APIs only; initialize objects before use; avoid conflicting updates on grouped objects, unbounded loops, and external file I/O.
- Keep text and MathTex readable and fitted inside their actual containers without clipping or overlap.

## ASPECT RATIO: {aspect_ratio}
- Frame: {frame_width} x {frame_height} units
- Pixel: {pixel_width} x {pixel_height}

## ASPECT RATIO CONFIG (MUST appear immediately after imports in EVERY script)
config.frame_width = {frame_width}
config.frame_height = {frame_height}
config.pixel_width = {pixel_width}
config.pixel_height = {pixel_height}

## SPATIAL SAFETY BOUNDS
- Horizontal: LEFT*{safe_x} to RIGHT*{safe_x}
- Vertical: UP*{safe_y} to DOWN*{safe_y}
- Fit wide labels inside their actual parent box or `config.frame_width * {width_factor}` (font_size <= {max_font}).

## SEGMENT INPUTS
{dialogue_visual_direction}
{all_segments_block}

## TECHNICAL REFERENCES
{safe_api_reference}

{structural_patterns}

## CREATIVE IMPLEMENTATION GUIDANCE
{creative_guidelines}

## SEGMENT INDEPENDENCE, CONTINUITY & DURATION
- Each script must have its exact required class name, include all imports, and be independently executable (no cross-script Python state). Recreate persistent objects deterministically across segments.
- Calculate total timeline accurately from `self.play(..., run_time=X)` + `self.wait(Y)` (`self.add`/`self.remove` consume 0s). Do NOT exceed the exact segment duration, stretch animations unnaturally, or hide wrong timing behind a huge trailing wait.

## OUTPUT FORMAT
Generate exactly {num_segments} scripts separated by ===SCRIPT START=== on its own line.
Return ONLY raw Python code — NO markdown fences (no ```python), NO explanation text.

===SCRIPT START===
from manim import *
import numpy as np
import random

class Segment000(Scene):
    def construct(self):
        ...
===SCRIPT START===
from manim import *
import numpy as np
import random

class Segment001(Scene):
    def construct(self):
        ...
"""


def generate_manim_scripts_bulk(
    llm_client,
    segments: list,
    aspect_ratio: str = "9:16",
    model_name: str = "",
) -> List[Optional[str]]:
    """
    Generate ALL Manim scripts in a SINGLE bulk LLM call.
    
    Builds one prompt containing every segment's narration + scene spec,
    and asks Gemini to return all scripts separated by ===SCRIPT START===.
    
    This mirrors the legacy bulk approach but with scene spec context
    for richer creative understanding.
    
    Args:
        llm_client: LLM client with .generate() method
        segments: List of QualityNarrationSegment with scene_spec
        aspect_ratio: Video aspect ratio
    
    Returns:
        List of script strings (None for failures)
    """
    config = _get_aspect_config(aspect_ratio)
    width_factors = {"16:9": 0.85, "9:16": 0.65, "1:1": 0.75, "4:3": 0.80}
    width_factor = width_factors.get(aspect_ratio, 0.65)
    max_fonts = {"16:9": 48, "9:16": 32, "1:1": 42, "4:3": 44}
    max_font = max_fonts.get(aspect_ratio, 32)
    
    # ── Build per-segment blocks with full scene spec context ──
    all_segments_block = ""
    has_dialogue = False
    for i, segment in enumerate(segments):
        narration = segment.text if hasattr(segment, 'text') else ""
        spec = segment.scene_spec if hasattr(segment, 'scene_spec') else None
        speaker_tl = getattr(segment, 'speaker_timeline', None)
        if speaker_tl or (spec and getattr(spec, 'code_example', None)):
            has_dialogue = True
        dur = (
            getattr(segment, '_audio_duration_final', None)
            or segment.duration
            or 10.0
        )
        
        # Deserialize visual contract
        contract = None
        contract_json = getattr(segment, 'visual_contract', None)
        if contract_json:
            try:
                from .visual_validation import deserialize_contract
                contract = deserialize_contract(contract_json)
            except Exception:
                pass
        
        # Build rich scene direction from spec (+ Option B code & speaker timings)
        scene_direction = _build_scene_direction_text(spec, contract, speaker_timeline=speaker_tl)
        
        all_segments_block += f"""
--- Segment {i+1} ---
Class: Segment{i:03d}
Duration: {dur:.2f}s (EXACT)
Narration: "{narration}"

Scene Direction:
{scene_direction}

"""
    
    # ── Model-tier-aware prompt selection ──
    api_ref, struct_patterns, _ = _select_prompt_components(
        model_name, None, ""
    )
    
    batch_dialogue_guidelines = """## CREATIVE GUIDELINES (DIALOGUE MODE)
1. Implement each segment's approved specification, `story_mode`, and `Speaker Timeline` faithfully — never force a bug template, HUD, equalizer, or card layout that the spec did not request.
2. Recreate persistent objects deterministically across the 4 independent scripts so continuity holds.
3. NEVER call `self.camera.frame` (plain `Scene` has no camera frame!).
4. NEVER use `color=TRANSPARENT` (use `stroke_opacity=0` / `fill_opacity=0`) or `Transform()`/`ReplacementTransform()` on multi-character `Text`/code.
5. Keep bottom 28% (`y < -3.4` in 9:16) empty for karaoke captions; never fade the ending to black.
6. Intentional pauses and static frames are valid; each script's `run_time` + `self.wait()` must accurately match its exact Duration."""
    batch_legacy_guidelines = """## CREATIVE GUIDELINES
1. Implement each segment's approved visual specification faithfully without forcing templates, cards, arrows, or motion quotas.
2. Keep visual hierarchy clear with readable typography, balanced spacing, and safe margins.
3. Intentional pauses and static frames are valid when they aid comprehension.
4. Each script's sum of `self.play(..., run_time=X)` + `self.wait(Y)` must accurately match its exact Duration."""

    prompt = GEMINI_MANIM_BATCH_PROMPT.format(
        num_segments=len(segments),
        aspect_ratio=aspect_ratio,
        frame_width=config["frame_width"],
        frame_height=config["frame_height"],
        pixel_width=config["pixel_width"],
        pixel_height=config["pixel_height"],
        safe_x=config["safe_x"],
        safe_y=config["safe_y"],
        safe_api_reference=api_ref,
        structural_patterns=struct_patterns,
        width_factor=width_factor,
        max_font=max_font,
        dialogue_visual_direction=DIALOGUE_VISUAL_DIRECTION if has_dialogue else "",
        creative_guidelines=batch_dialogue_guidelines if has_dialogue else batch_legacy_guidelines,
        all_segments_block=all_segments_block,
    )
    
    logger.info(
        f"🎬 Bulk generating {len(segments)} Manim scripts in one Gemini call "
        f"(prompt: {len(prompt)} chars)"
    )
    
    # ── Call LLM ──
    try:
        response = llm_client.generate(prompt, temperature=0.75)
    except Exception as e:
        logger.error(f"❌ Bulk Gemini generation failed: {e}")
        # Fall back to per-segment generation
        return _generate_per_segment_fallback(llm_client, segments, aspect_ratio)
    
    if not response:
        logger.warning("⚠️ Empty Gemini response for bulk generation, falling back to per-segment")
        return _generate_per_segment_fallback(llm_client, segments, aspect_ratio)
    
    # ── Parse bulk response into individual scripts ──
    scripts = _parse_bulk_response(response, len(segments))
    path = "./scripts.txt"
    with open(path, "w", encoding="utf-8") as f:
        # Joins the list items into one string, separated by newlines
        content = "\n".join(scripts) 
        f.write(content)
        logger.info("Script written in scripts.txt")
    if len(scripts) < len(segments):
        logger.warning(
            f"⚠️ Bulk parse got {len(scripts)}/{len(segments)} scripts, "
            f"generating missing ones individually"
        )
        # Pad with None and fill gaps via individual generation
        while len(scripts) < len(segments):
            scripts.append(None)
        
        for i, script in enumerate(scripts):
            if script is None:
                narration = segments[i].text if hasattr(segments[i], 'text') else ""
                spec = segments[i].scene_spec if hasattr(segments[i], 'scene_spec') else None
                dur = getattr(segments[i], '_audio_duration_final', None) or segments[i].duration or 10.0
                contract = None
                contract_json = getattr(segments[i], 'visual_contract', None)
                if contract_json:
                    try:
                        from .visual_validation import deserialize_contract
                        contract = deserialize_contract(contract_json)
                    except Exception:
                        pass
                
                logger.info(f"  🔄 Generating missing segment {i+1} individually...")
                scripts[i] = generate_manim_script(
                    llm_client, narration, spec, i, dur, aspect_ratio, contract
                )
    
    # ── Static validation + targeted Option B regen for any syntax-broken script ──
    for i, script in enumerate(scripts):
        if script:
            validation = validate_script_static(script)
            if validation.passed:
                logger.info(f"  ✅ Segment {i+1}: validated ({len(script)} chars)")
            else:
                logger.warning(f"  ⚠️ Segment {i+1} validation: {validation.summary()} — regenerating with full context")
                seg_obj = segments[i]
                narration = seg_obj.text if hasattr(seg_obj, 'text') else ""
                spec = seg_obj.scene_spec if hasattr(seg_obj, 'scene_spec') else None
                dur = getattr(seg_obj, '_audio_duration_final', None) or seg_obj.duration or 10.0
                speaker_tl = getattr(seg_obj, 'speaker_timeline', None)
                contract = None
                contract_json = getattr(seg_obj, 'visual_contract', None)
                if contract_json:
                    try:
                        from .visual_validation import deserialize_contract
                        contract = deserialize_contract(contract_json)
                    except Exception:
                        pass
                # Pass speaker_timeline directly into single-segment retry so Option B visuals survive!
                if spec is not None and speaker_tl:
                    spec._speaker_timeline_hint = speaker_tl
                regen = generate_manim_script(
                    llm_client, narration, spec, i, dur, aspect_ratio, contract, model_name
                )
                if regen and validate_script_static(regen).passed:
                    scripts[i] = regen
                    logger.info(f"  ✅ Segment {i+1}: regenerated cleanly ({len(regen)} chars)")
                elif regen:
                    scripts[i] = regen
                    logger.warning(f"  ⚠️ Segment {i+1}: regen still had warnings ({validate_script_static(regen).summary()})")
    
    valid = sum(1 for s in scripts if s is not None)
    logger.info(f"✅ Bulk generated {valid}/{len(segments)} Manim scripts via Gemini")
    return scripts


def _parse_bulk_response(response: str, expected_count: int) -> List[Optional[str]]:
    """
    Parse a bulk LLM response into individual Manim scripts.
    
    Tries multiple splitting strategies in order:
      0. JSON array of script strings (Gemini sometimes returns this)
      1. ===SCRIPT START=== / ===SCRIPT_N=== / ===SEGMENT_N=== markers
      2. Multiple ```python ... ``` code blocks (one per script)
      3. 'from manim import' boundaries
      4. 'class Segment' boundaries
    """
    # ── Step 0: Light markdown cleanup for bulk (preserve separators) ──
    content = response.strip()
    
    # Remove OUTER markdown fence if the whole response is one code block,
    # but preserve any ===...=== markers inside.
    outer_fence = re.match(r'^```(?:python)?\s*\n(.*?)\n```\s*$', content, re.DOTALL)
    if outer_fence:
        content = outer_fence.group(1).strip()

    # Log first 300 chars for debugging
    logger.debug(f"📋 Bulk response preview ({len(content)} chars): {content[:300]}...")
    
    # ── Strategy 0: JSON array of script strings ──
    # Gemini sometimes returns scripts as: ["script1", "script2", ...]
    if content.lstrip().startswith('['):
        try:
            parsed = json.loads(content)
            if isinstance(parsed, list) and len(parsed) >= 1:
                scripts = []
                for item in parsed:
                    if isinstance(item, str) and len(item.strip()) > 50:
                        # JSON strings have literal \n — they're already proper newlines after json.loads
                        cleaned = _clean_single_script(item.strip())
                        if 'class ' in cleaned and 'construct' in cleaned:
                            scripts.append(cleaned)
                if len(scripts) >= expected_count:
                    logger.info(f"📊 Bulk parse: {len(scripts)} scripts via JSON array parse")
                    return [_fix_class_name(s, i) for i, s in enumerate(scripts[:expected_count])]
                elif len(scripts) > 0:
                    logger.info(f"📊 JSON array parsed {len(scripts)}/{expected_count} scripts")
                    # Partial success — return what we have, caller fills gaps
                    return [_fix_class_name(s, i) for i, s in enumerate(scripts)]
        except (json.JSONDecodeError, TypeError, ValueError):
            pass  # Not valid JSON, try other strategies
    
    # ── Strategy 1: Split on ===SCRIPT...=== markers ──
    marker_pattern = r'={2,}\s*(?:SCRIPT|SEGMENT)[\s_]*(?:START|\d+)?\s*={2,}'
    parts = re.split(marker_pattern, content)
    parts = [p.strip() for p in parts if p.strip() and len(p.strip()) > 50]
    
    if len(parts) >= expected_count:
        logger.info(f"📊 Bulk parse: {len(parts)} scripts via marker split")
        return [_fix_class_name(_clean_single_script(p), i) for i, p in enumerate(parts[:expected_count])]
    
    marker_count = len(parts)
    
    # ── Strategy 2: Multiple ```python ... ``` code blocks ──
    code_blocks = re.findall(r'```python\s*\n(.*?)```', content, re.DOTALL)
    code_blocks = [b.strip() for b in code_blocks if b.strip() and len(b.strip()) > 50]
    
    if len(code_blocks) >= expected_count:
        logger.info(f"📊 Bulk parse: {len(code_blocks)} scripts via code-block split")
        return [_fix_class_name(b, i) for i, b in enumerate(code_blocks[:expected_count])]
    
    # ── Strategy 3: Split on 'from manim import' boundaries ──
    # Use \n as anchor since each script starts on a new line after previous script ends
    parts2 = re.split(r'\n(?=from manim import)', content)
    # Also handle case where content starts with 'from manim import' (no leading newline)
    if content.startswith('from manim import'):
        parts2 = [content.split('\n', 1)[0] + '\n' + p if i == 0 else p for i, p in enumerate(parts2)]
    parts2 = [p.strip() for p in parts2 if p.strip() and 'class ' in p and len(p.strip()) > 50]
    
    if len(parts2) >= expected_count:
        logger.info(f"📊 Bulk parse: {len(parts2)} scripts via 'from manim' split")
        return [_fix_class_name(_clean_single_script(p), i) for i, p in enumerate(parts2[:expected_count])]
    
    # ── Strategy 4: Split on 'class Segment' boundaries ──
    # Splits before each 'class SegmentNNN' while keeping config lines with the class
    parts3 = re.split(r'\n(?=class Segment\d+\s*\()', content)
    parts3 = [p.strip() for p in parts3 if p.strip() and 'def construct' in p]
    if parts3:
        for idx, p in enumerate(parts3):
            if 'from manim' not in p:
                parts3[idx] = 'from manim import *\nimport numpy as np\nimport random\n\n' + p
    
    if len(parts3) >= expected_count:
        logger.info(f"📊 Bulk parse: {len(parts3)} scripts via class boundary split")
        return [_fix_class_name(_clean_single_script(p), i) for i, p in enumerate(parts3[:expected_count])]
    
    # ── Return best result (caller fills gaps individually) ──
    candidates = [
        (parts, "marker"),
        (code_blocks, "code-block"),
        (parts2, "from-manim"),
        (parts3, "class-boundary"),
    ]
    best_parts, best_strategy = max(candidates, key=lambda x: len(x[0]))
    logger.warning(
        f"⚠️ Bulk parse: only {len(best_parts)}/{expected_count} scripts parsed "
        f"(best: {best_strategy}, marker={marker_count}, blocks={len(code_blocks)}, "
        f"from_manim={len(parts2)}, class={len(parts3)})"
    )
    result = [_fix_class_name(_clean_single_script(p), i) for i, p in enumerate(best_parts)]
    return result


_MANIM_COLOR_ALIASES = {
    "CYAN": 'ManimColor("#00E5FF")',
    "MAGENTA": 'ManimColor("#FF4DFF")',
    "LIME": 'ManimColor("#3FB950")',
    "AMBER": 'ManimColor("#FFB000")',
}


def _sanitize_manim_quirks(script: str) -> str:
    """Fix common LLM Manim hallucinations before compile (e.g. TRANSPARENT, CYAN)."""
    if not script:
        return script
    has_color_alias = any(name in script for name in _MANIM_COLOR_ALIASES)
    if "TRANSPARENT" not in script and not has_color_alias:
        return script
    fixed_lines = []
    for line in script.splitlines():
        if "TRANSPARENT" in line:
            if re.search(r'\bstroke_color\s*=\s*TRANSPARENT\b', line):
                repl = "" if "stroke_opacity=" in line else "stroke_opacity=0"
                line = re.sub(r'\bstroke_color\s*=\s*TRANSPARENT\b\s*(,\s*)?', (repl + ", ") if repl else "", line)
            if re.search(r'\bfill_color\s*=\s*TRANSPARENT\b', line):
                repl = "" if "fill_opacity=" in line else "fill_opacity=0"
                line = re.sub(r'\bfill_color\s*=\s*TRANSPARENT\b\s*(,\s*)?', (repl + ", ") if repl else "", line)
            if re.search(r'(?<!\w)color\s*=\s*TRANSPARENT\b', line):
                repl = "" if "stroke_opacity=" in line else "stroke_opacity=0"
                line = re.sub(r'(?<!\w)color\s*=\s*TRANSPARENT\b\s*(,\s*)?', (repl + ", ") if repl else "", line)
            line = re.sub(r',\s*\)', ')', line)
            line = re.sub(r'\(\s*,', '(', line)
        # Only replace bare color keyword values (never strings, comments, or identifiers)
        for alias, replacement in _MANIM_COLOR_ALIASES.items():
            if alias in line:
                line = re.sub(
                    rf'((?:fill_color|stroke_color|(?<!\w)color)\s*=\s*){alias}\b',
                    rf'\1{replacement}',
                    line,
                )
        fixed_lines.append(line)
    return "\n".join(fixed_lines)


def _clean_single_script(script: str) -> str:
    """Remove markdown fencing from a single extracted script chunk."""
    text = script.strip()
    # Remove leading ```python and trailing ```
    text = re.sub(r'^```(?:python)?\s*\n?', '', text)
    text = re.sub(r'\n?```\s*$', '', text)
    return _sanitize_manim_quirks(text.strip())


def _generate_per_segment_fallback(
    llm_client,
    segments: list,
    aspect_ratio: str,
) -> List[Optional[str]]:
    """Fallback: generate each script individually when bulk fails."""
    logger.info("🔄 Per-segment fallback generation...")
    scripts = []
    for i, segment in enumerate(segments):
        narration = segment.text if hasattr(segment, 'text') else ""
        spec = segment.scene_spec if hasattr(segment, 'scene_spec') else None
        dur = getattr(segment, '_audio_duration_final', None) or segment.duration or 10.0
        
        contract = None
        contract_json = getattr(segment, 'visual_contract', None)
        if contract_json:
            try:
                from .visual_validation import deserialize_contract
                contract = deserialize_contract(contract_json)
            except Exception:
                pass
        
        logger.info(f"  🎬 Generating segment {i+1}/{len(segments)} individually...")
        script = generate_manim_script(
            llm_client, narration, spec, i, dur, aspect_ratio, contract
        )
        scripts.append(script)
    
    valid = sum(1 for s in scripts if s is not None)
    logger.info(f"✅ Per-segment fallback: {valid}/{len(segments)} scripts")
    return scripts


# ═════════════════════════════════════════════════════════════════════
# ERROR CORRECTION (reuses legacy correction strategy)
# ═════════════════════════════════════════════════════════════════════

def correct_script_error(
    llm_client,
    script: str,
    error: str,
    index: int,
    duration: float,
    attempt: int = 1,
    max_attempts: int = 3,
) -> str:
    """
    Fix a broken Manim script using LLM error correction.
    
    Uses progressive strategy:
      attempt 1-2: Full correction (preserve creative intent)
      attempt 3+:  Minimal repair (comment out broken parts)
    
    Args:
        llm_client: LLM client with .generate() method
        script: The broken script
        error: The error message / traceback
        index: Segment index
        duration: Required duration
        attempt: Current attempt number
        max_attempts: Maximum correction attempts
    
    Returns:
        Corrected script string (may be same as input if correction fails)
    """
    if attempt <= 2:
        # Full correction — preserve everything
        prompt = ERROR_CORRECTION_PROMPT.format(
            duration=duration,
            error=error[:2000],  # Truncate long errors
            script=script,
        )
        temperature = 0.2
    else:
        # Minimal repair — more conservative
        prompt = MINIMAL_REPAIR_PROMPT.format(
            index=index,
            duration=duration,
            error=error[:1500],
            script=script,
        )
        temperature = 0.1
    
    try:
        response = llm_client.generate(prompt, temperature=temperature)
        if response:
            corrected = _clean_script(response)
            corrected = _fix_class_name(corrected, index)
            
            # Quick sanity check
            if len(corrected) > 50 and "class " in corrected and "construct" in corrected:
                return corrected
            else:
                logger.warning(f"Correction attempt {attempt} produced invalid output")
                return script
        return script
    except Exception as e:
        logger.error(f"Error correction attempt {attempt} failed: {e}")
        return script


# ═════════════════════════════════════════════════════════════════════
# SCRIPT CLEANUP UTILITIES
# ═════════════════════════════════════════════════════════════════════

def _clean_script(response: str) -> str:
    """Remove markdown formatting, extract pure Python code."""
    if not response:
        return ""
    
    text = response.strip()
    
    # Extract from markdown code block
    if "```python" in text:
        start = text.find("```python") + len("```python")
        end = text.rfind("```")
        if end > start:
            text = text[start:end].strip()
    elif "```" in text:
        start = text.find("```") + 3
        end = text.rfind("```")
        if end > start:
            text = text[start:end].strip()
    
    # Remove stray backtick markers
    text = re.sub(r'^```\w*\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'\s*```\s*$', '', text, flags=re.MULTILINE)
    
    return _sanitize_manim_quirks(text.strip())


def _fix_class_name(script: str, index: int) -> str:
    """Ensure the class name matches the expected Segment{index:03d} pattern and sanitize quirks."""
    script = _sanitize_manim_quirks(script)
    expected_name = f"Segment{index:03d}"
    
    # Find existing class name
    match = re.search(r'class\s+(\w+)\(Scene\)', script)
    if match:
        current_name = match.group(1)
        if current_name != expected_name:
            # Replace class name and any self-references
            script = script.replace(f"class {current_name}(Scene)", f"class {expected_name}(Scene)")
    
    return script
