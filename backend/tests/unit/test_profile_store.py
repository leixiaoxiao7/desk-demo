"""Tests for profile store."""
import pytest

from app import clock
from app.domain.repo import Repository
from app.memory.profile_store import ProfileStore


@pytest.fixture
async def repo(tmp_path):
    """Create fresh repository."""
    db_path = tmp_path / "test.db"
    r = Repository(db_path)
    await r.initialize()
    yield r
    await r.close()


@pytest.fixture
def store(repo):
    """Create profile store."""
    return ProfileStore(repo)


@pytest.mark.asyncio
async def test_get_context_not_found(store):
    """get_context returns None for non-existent patient."""
    result = await store.get_context("P9999")
    assert result is None


def test_facts_use_relation_label():
    """A member labelled 外公 shows as 外公, not the generic 家人, in facts."""
    from app.memory.profile_store import FamilyMember, PatientContext

    ctx = PatientContext(
        patient_id="P0001",
        phone="61234567",
        family=[FamilyMember(member_id="F0001", relation="other", name_zh="肖小", relation_label="外公")],
    )
    texts = [text for _, text in ctx.facts()]
    assert any(t.startswith("外公：肖小") for t in texts)


@pytest.mark.asyncio
async def test_get_context_basic_patient(store, repo):
    """Load basic patient without family."""
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en="Chan Siu Ming",
        surname_zh="陳",
        surname_en="Ming",
        preferred_call="陳先生",
        spelling_note="耳東陳",
        reading_aliases={"陳": "塵"},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0001")
    assert ctx is not None
    assert ctx.patient_id == "P0001"
    assert ctx.phone == "61234567"
    assert ctx.name_zh == "陳小明"
    assert ctx.name_en == "Chan Siu Ming"
    assert ctx.preferred_call == "陳先生"
    assert ctx.spelling_note == "耳東陳"
    assert ctx.reading_aliases == {"陳": "塵"}
    assert ctx.lang_pref == "yue"
    assert ctx.consent_memory is True
    assert len(ctx.family) == 0


@pytest.mark.asyncio
async def test_get_context_with_family(store, repo):
    """Load patient with family members."""
    await repo.insert_patient(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        name_en=None,
        surname_zh="李",
        surname_en=None,
        preferred_call="李太",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    await repo.insert_family_member(
        member_id="F0001",
        patient_id="P0002",
        relation="son",
        name_zh="李子軒",
        name_en="Lee Tsz Hin",
        spelling_note="子女嘅子",
        reading_aliases={},
        proxy_confirmed_at="2026-11-20T10:00",
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0002")
    assert ctx is not None
    assert len(ctx.family) == 1

    son = ctx.family[0]
    assert son.member_id == "F0001"
    assert son.relation == "son"
    assert son.name_zh == "李子軒"
    assert son.name_en == "Lee Tsz Hin"
    assert son.spelling_note == "子女嘅子"
    assert son.proxy_confirmed_at == "2026-11-20T10:00"


@pytest.mark.asyncio
async def test_facts_ordering(store, repo):
    """facts() returns ordered list of (item_id, text)."""
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="張偉",
        name_en="Zhang Wei",
        surname_zh="張",
        surname_en="Wei",
        preferred_call="張先生",
        spelling_note="弓長張",
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0001")
    facts = ctx.facts()

    # Check order: name, preferred_call, phone, lang_pref
    assert len(facts) >= 4

    item_ids = [item_id for item_id, _ in facts]
    assert "profile:name" in item_ids
    assert "profile:preferred_call" in item_ids
    assert "profile:phone" in item_ids
    assert "profile:lang_pref" in item_ids

    # Name should be first
    assert facts[0][0] == "profile:name"
    assert "張偉" in facts[0][1]
    assert "弓長張" in facts[0][1]

    # Phone last 4
    phone_fact = next(text for item_id, text in facts if item_id == "profile:phone")
    assert "4567" in phone_fact


@pytest.mark.asyncio
async def test_facts_with_family(store, repo):
    """facts() includes family members."""
    await repo.insert_patient(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        name_en=None,
        surname_zh="李",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref=None,
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    await repo.insert_family_member(
        member_id="F0001",
        patient_id="P0002",
        relation="son",
        name_zh="李子軒",
        name_en="Lee Tsz Hin",
        spelling_note=None,
        reading_aliases={},
        proxy_confirmed_at="2026-11-20T10:00",
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0002")
    facts = ctx.facts()

    # Should have family member
    family_facts = [text for item_id, text in facts if item_id.startswith("family:")]
    assert len(family_facts) == 1
    assert "兒子" in family_facts[0]
    assert "李子軒" in family_facts[0]


@pytest.mark.asyncio
async def test_hint_names(store, repo):
    """hint_names() returns names for ASR hints."""
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en="Chan Siu Ming",
        surname_zh="陳",
        surname_en="Ming",
        preferred_call="陳先生",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    await repo.insert_family_member(
        member_id="F0001",
        patient_id="P0001",
        relation="daughter",
        name_zh="陳小芳",
        name_en="Chan Siu Fong",
        spelling_note=None,
        reading_aliases={},
        proxy_confirmed_at=clock.now().isoformat(),
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0001")
    hints = ctx.hint_names()

    assert "陳小明" in hints
    assert "Chan Siu Ming" in hints
    assert "陳先生" in hints
    assert "陳小芳" in hints
    assert "Chan Siu Fong" in hints


@pytest.mark.asyncio
async def test_lexicon_entries(store, repo):
    """lexicon_entries() generates TTS pronunciation dictionary."""
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="曾美華",
        name_en=None,
        surname_zh="曾",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={"曾": "增"},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0001")
    lexicon = ctx.lexicon_entries()

    assert "曾美華" in lexicon
    assert lexicon["曾美華"] == "增美華"


@pytest.mark.asyncio
async def test_lexicon_entries_family(store, repo):
    """lexicon_entries() includes family members with reading_aliases."""
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="張偉",
        name_en=None,
        surname_zh="張",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    await repo.insert_family_member(
        member_id="F0001",
        patient_id="P0001",
        relation="mother",
        name_zh="曾美華",
        name_en=None,
        spelling_note=None,
        reading_aliases={"曾": "增"},
        proxy_confirmed_at=clock.now().isoformat(),
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0001")
    lexicon = ctx.lexicon_entries()

    assert "曾美華" in lexicon
    assert lexicon["曾美華"] == "增美華"


@pytest.mark.asyncio
async def test_display_name(store, repo):
    """display_name() returns appropriate name for greetings."""
    # With preferred_call
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en=None,
        surname_zh="陳",
        surname_en=None,
        preferred_call="陳先生",
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0001")
    assert ctx.display_name() == "陳先生"

    # Without preferred_call, with name_zh
    await repo.insert_patient(
        patient_id="P0002",
        phone="92345678",
        name_zh="李美儀",
        name_en="Lee Mei Yi",
        surname_zh="李",
        surname_en="Yi",
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    ctx2 = await store.get_context("P0002")
    assert ctx2.display_name() == "李美儀"

    # With only English name
    await repo.insert_patient(
        patient_id="P0003",
        phone="51234567",
        name_zh=None,
        name_en="John Smith",
        surname_zh=None,
        surname_en="Smith",
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="en",
        consent_memory=True,
        created_at=clock.now().isoformat(),
    )

    ctx3 = await store.get_context("P0003")
    assert ctx3.display_name() == "John Smith"


@pytest.mark.asyncio
async def test_no_consent_memory(store, repo):
    """Patient without consent_memory."""
    await repo.insert_patient(
        patient_id="P0001",
        phone="61234567",
        name_zh="陳小明",
        name_en=None,
        surname_zh="陳",
        surname_en=None,
        preferred_call=None,
        spelling_note=None,
        reading_aliases={},
        lang_pref="yue",
        consent_memory=False,
        created_at=clock.now().isoformat(),
    )

    ctx = await store.get_context("P0001")
    assert ctx.consent_memory is False
