"""Skill loading and validation.

Loads skill.md files from the skills directory, validates frontmatter,
and auto-appends decline tool to all skills.
See TECH_PLAN §7.6.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class SkillSpec(BaseModel):
    """Skill specification from frontmatter + body.

    Per §7.6, name must match filename, all 6 skills must be present,
    tools must be valid (checked at startup), examples 3-12 each.
    """

    model_config = {"extra": "forbid"}

    name: Literal["clinic_faq", "booking", "manage_appointment", "profile", "memory_qa", "smalltalk"]
    description: str
    examples: list[str] = Field(min_length=3, max_length=12)
    tools: list[str]
    max_rounds: int = Field(ge=1, le=3)
    abstain_template: Literal["abstain", "memory_none"] = "abstain"
    sop: str  # Body content after frontmatter


def load_skills(skills_dir: Path, tool_registry: set[str] | None = None, enable_reschedule: bool = False) -> dict[str, SkillSpec]:
    """Load and validate all skill files.

    Args:
        skills_dir: Directory containing skill .md files
        tool_registry: Set of valid tool names (if None, skip tool validation)
        enable_reschedule: If True, add reschedule tools to manage_appointment skill

    Returns:
        Dict mapping skill name to SkillSpec

    Raises:
        ValueError: If validation fails (missing skills, invalid frontmatter, etc.)

    Per §7.6:
    - File name must match name field
    - All 6 skills must be present
    - Tools must be in TOOL_REGISTRY
    - Auto-appends decline tool to all skills (deduplicated)
    """
    if not skills_dir.exists():
        raise ValueError(f"Skills directory not found: {skills_dir}")

    required_skills = {
        "clinic_faq",
        "booking",
        "manage_appointment",
        "profile",
        "memory_qa",
        "smalltalk",
    }

    skills: dict[str, SkillSpec] = {}

    # Load all .md files
    for md_file in skills_dir.glob("*.md"):
        skill = _load_skill_file(md_file)

        # Validate filename matches name
        if md_file.stem != skill.name:
            raise ValueError(
                f"Skill file {md_file.name} has mismatched name field: {skill.name}"
            )

        # Auto-append decline tool (deduplicated)
        if "decline" not in skill.tools:
            skill.tools.append("decline")

        # Conditionally add reschedule tools to manage_appointment
        if enable_reschedule and skill.name == "manage_appointment":
            if "find_available_slots" not in skill.tools:
                skill.tools.append("find_available_slots")
            if "propose_reschedule" not in skill.tools:
                skill.tools.append("propose_reschedule")

        # Validate tools if registry provided
        if tool_registry is not None:
            invalid_tools = set(skill.tools) - tool_registry
            if invalid_tools:
                raise ValueError(
                    f"Skill {skill.name} has invalid tools: {invalid_tools}"
                )

        skills[skill.name] = skill

    # Check all required skills present
    missing = required_skills - set(skills.keys())
    if missing:
        raise ValueError(f"Missing required skills: {missing}")

    return skills


def _load_skill_file(path: Path) -> SkillSpec:
    """Load single skill .md file.

    Format:
        ---
        name: booking
        description: ...
        examples:
          - ...
        tools: [...]
        max_rounds: 3
        ---
        ## SOP
        body content
    """
    content = path.read_text(encoding="utf-8")

    # Split frontmatter and body
    if not content.startswith("---\n"):
        raise ValueError(f"Skill file {path.name} missing frontmatter")

    parts = content.split("---\n", 2)
    if len(parts) < 3:
        raise ValueError(f"Skill file {path.name} has malformed frontmatter")

    frontmatter_text = parts[1]
    body = parts[2].strip()

    # Parse frontmatter
    try:
        frontmatter = yaml.safe_load(frontmatter_text)
    except yaml.YAMLError as e:
        raise ValueError(f"Skill file {path.name} has invalid YAML: {e}")

    if not isinstance(frontmatter, dict):
        raise ValueError(f"Skill file {path.name} frontmatter is not a dict")

    # Add body to frontmatter
    frontmatter["sop"] = body

    # Validate with Pydantic
    try:
        return SkillSpec(**frontmatter)
    except Exception as e:
        raise ValueError(f"Skill file {path.name} validation failed: {e}")


def compute_skills_hash(skills_dir: Path) -> str:
    """Compute hash of all skill files for cache invalidation.

    Returns hex digest of combined file hashes, sorted by filename.
    """
    md5 = hashlib.md5()

    for md_file in sorted(skills_dir.glob("*.md")):
        md5.update(md_file.read_bytes())

    return md5.hexdigest()


class SkillRegistry:
    """Registry of loaded skills."""

    def __init__(self, skills: dict[str, SkillSpec]):
        """Initialize registry with loaded skills.

        Args:
            skills: Dict mapping skill name to SkillSpec
        """
        self._skills = skills

    def get(self, name: str) -> SkillSpec:
        """Get skill by name.

        Args:
            name: Skill name

        Returns:
            SkillSpec

        Raises:
            KeyError: If skill not found
        """
        return self._skills[name]

    def all(self) -> dict[str, SkillSpec]:
        """Get all skills.

        Returns:
            Dict mapping skill name to SkillSpec
        """
        return self._skills

    @classmethod
    def load_from_dir(cls, skills_dir: Path, tool_registry: set[str] | None = None, enable_reschedule: bool = False) -> "SkillRegistry":
        """Load skills from directory.

        Args:
            skills_dir: Directory containing skill .md files
            tool_registry: Set of valid tool names (if None, skip tool validation)
            enable_reschedule: If True, add reschedule tools to manage_appointment skill

        Returns:
            SkillRegistry
        """
        skills = load_skills(skills_dir, tool_registry, enable_reschedule)
        return cls(skills)

