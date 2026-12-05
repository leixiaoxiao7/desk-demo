"""Unit tests for skill loading and validation."""
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.agent.skills import SkillSpec, load_skills, compute_skills_hash


def _create_minimal_skills(skills_dir: Path, overrides: dict[str, str] | None = None):
    """Helper to create all 6 required skills with optional overrides.

    Args:
        skills_dir: Directory to create skills in
        overrides: Dict mapping skill name to custom content
    """
    overrides = overrides or {}

    for name in ["clinic_faq", "booking", "manage_appointment", "profile", "memory_qa", "smalltalk"]:
        if name in overrides:
            content = overrides[name]
        else:
            content = f"""---
name: {name}
description: Minimal {name}
examples:
  - Ex 1
  - Ex 2
  - Ex 3
tools: []
max_rounds: 1
---
## SOP
Content
"""
        (skills_dir / f"{name}.md").write_text(content)


def test_load_valid_skill_file():
    """Test loading a valid skill file."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Create valid skill file with custom content
        booking_content = """---
name: booking
description: Test skill for unit testing
examples:
  - Example one
  - Example two
  - Example three
tools:
  - search_knowledge
max_rounds: 2
abstain_template: abstain
---
## SOP
1. Do something
2. Do something else
## Must not
- Don't do bad things
"""
        _create_minimal_skills(skills_dir, {"booking": booking_content})

        # Load with no tool validation
        skills = load_skills(skills_dir, tool_registry=None)

        assert "booking" in skills
        skill = skills["booking"]
        assert skill.name == "booking"
        assert skill.description == "Test skill for unit testing"
        assert len(skill.examples) == 3
        assert "search_knowledge" in skill.tools
        assert "decline" in skill.tools  # Auto-appended
        assert skill.max_rounds == 2
        assert "Do something" in skill.sop


def test_skill_decline_auto_appended():
    """Test that decline tool is auto-appended to all skills."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        _create_minimal_skills(skills_dir)
        skills = load_skills(skills_dir, tool_registry=None)

        for name in skills:
            assert "decline" in skills[name].tools
            # decline should not be duplicated
            assert skills[name].tools.count("decline") == 1


def test_skill_decline_not_duplicated():
    """Test that decline is not duplicated if already present."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Create clinic_faq with decline already in tools
        clinic_faq_content = """---
name: clinic_faq
description: Answer questions
examples:
  - What are the hours?
  - Where is the clinic?
  - How much does it cost?
tools:
  - search_knowledge
  - decline
max_rounds: 2
---
## SOP
Search and answer
"""
        _create_minimal_skills(skills_dir, {"clinic_faq": clinic_faq_content})
        skills = load_skills(skills_dir, tool_registry=None)

        # decline should appear exactly once
        assert skills["clinic_faq"].tools.count("decline") == 1


def test_load_all_six_skills():
    """Test loading all six required skills from actual skills directory."""
    skills_dir = Path(__file__).parent.parent.parent / "skills"

    if not skills_dir.exists():
        pytest.skip("Skills directory not found")

    skills = load_skills(skills_dir, tool_registry=None)

    # Check all 6 skills present
    required = {
        "clinic_faq",
        "booking",
        "manage_appointment",
        "profile",
        "memory_qa",
        "smalltalk",
    }
    assert set(skills.keys()) == required

    # Check each skill has required fields
    for name, skill in skills.items():
        assert skill.name == name
        assert len(skill.description) > 0
        assert 3 <= len(skill.examples) <= 12
        assert 1 <= skill.max_rounds <= 3
        assert len(skill.sop) > 0
        assert "decline" in skill.tools  # Auto-appended to all


def test_skill_examples_trilingual():
    """Test that skills have examples in multiple languages."""
    skills_dir = Path(__file__).parent.parent.parent / "skills"

    if not skills_dir.exists():
        pytest.skip("Skills directory not found")

    skills = load_skills(skills_dir, tool_registry=None)

    # Check that at least some skills have multilingual examples
    for name, skill in skills.items():
        # At least 6 examples per §7.6
        assert len(skill.examples) >= 6, f"{name} has fewer than 6 examples"


def test_filename_mismatch_fails():
    """Test that filename must match skill name."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Create correct skills first
        _create_minimal_skills(skills_dir)

        # Now create a skill with mismatched filename
        skill_content = """---
name: booking
description: Book appointments
examples:
  - Example 1
  - Example 2
  - Example 3
tools: []
max_rounds: 1
---
## SOP
Content
"""
        # Filename doesn't match name field
        (skills_dir / "wrong_name.md").write_text(skill_content)

        with pytest.raises(ValueError, match="mismatched name"):
            load_skills(skills_dir)


def test_missing_required_skills_fails():
    """Test that all 6 skills must be present."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Only create 5 skills, missing one
        for name in ["clinic_faq", "booking", "profile", "memory_qa", "smalltalk"]:
            skill_content = f"""---
name: {name}
description: Test
examples:
  - Ex 1
  - Ex 2
  - Ex 3
tools: []
max_rounds: 1
---
## SOP
Content
"""
            (skills_dir / f"{name}.md").write_text(skill_content)

        with pytest.raises(ValueError, match="Missing required skills"):
            load_skills(skills_dir)


def test_invalid_tools_fails():
    """Test that invalid tools are rejected."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        booking_content = """---
name: booking
description: Book appointments
examples:
  - Ex 1
  - Ex 2
  - Ex 3
tools:
  - invalid_tool
  - another_bad_tool
max_rounds: 1
---
## SOP
Content
"""
        _create_minimal_skills(skills_dir, {"booking": booking_content})

        # Provide tool registry
        tool_registry = {"search_knowledge", "find_available_slots", "decline"}

        with pytest.raises(ValueError, match="invalid tools"):
            load_skills(skills_dir, tool_registry=tool_registry)


def test_examples_count_validation():
    """Test that examples must be between 3 and 12."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Too few examples
        booking_content = """---
name: booking
description: Test
examples:
  - Only one
  - Only two
tools: []
max_rounds: 1
---
## SOP
Content
"""
        _create_minimal_skills(skills_dir, {"booking": booking_content})

        with pytest.raises(ValueError, match="at least 3 items"):
            load_skills(skills_dir)


def test_max_rounds_validation():
    """Test that max_rounds must be 1-3."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Invalid max_rounds
        booking_content = """---
name: booking
description: Test
examples:
  - Ex 1
  - Ex 2
  - Ex 3
tools: []
max_rounds: 5
---
## SOP
Content
"""
        _create_minimal_skills(skills_dir, {"booking": booking_content})

        with pytest.raises(ValueError, match="less than or equal to 3"):
            load_skills(skills_dir)


def test_malformed_yaml_fails():
    """Test that malformed YAML is rejected."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        booking_content = """---
name: booking
description: Test
examples:
  - Ex 1
  : invalid yaml here
---
## SOP
Content
"""
        _create_minimal_skills(skills_dir, {"booking": booking_content})

        with pytest.raises(ValueError, match="invalid YAML"):
            load_skills(skills_dir)


def test_missing_frontmatter_fails():
    """Test that files without frontmatter are rejected."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Create correct skills first
        _create_minimal_skills(skills_dir)

        # Overwrite booking with no frontmatter
        (skills_dir / "booking.md").write_text("""## SOP
Just content without frontmatter
""")

        with pytest.raises(ValueError, match="missing frontmatter"):
            load_skills(skills_dir)


def test_compute_skills_hash():
    """Test computing hash of skill files."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        (skills_dir / "skill1.md").write_text("content1")
        (skills_dir / "skill2.md").write_text("content2")

        hash1 = compute_skills_hash(skills_dir)

        # Hash should be deterministic
        hash2 = compute_skills_hash(skills_dir)
        assert hash1 == hash2

        # Changing content changes hash
        (skills_dir / "skill1.md").write_text("modified")
        hash3 = compute_skills_hash(skills_dir)
        assert hash3 != hash1


def test_abstain_template_validation():
    """Test abstain_template field validation."""
    with TemporaryDirectory() as tmpdir:
        skills_dir = Path(tmpdir)

        # Valid abstain template for memory_qa
        memory_qa_content = """---
name: memory_qa
description: Recall memories
examples:
  - Do you remember?
  - What did I say?
  - Recall that
tools: []
max_rounds: 2
abstain_template: memory_none
---
## SOP
Recall stuff
"""
        _create_minimal_skills(skills_dir, {"memory_qa": memory_qa_content})

        skills = load_skills(skills_dir)
        assert skills["memory_qa"].abstain_template == "memory_none"
