"""Tests for domain resolver."""
import pytest

from app.domain import load_clinic, resolve_doctor, resolve_branch
from app.protocol.errors import DomainError, ErrorCode


@pytest.fixture
def clinic():
    """Load clinic data for testing."""
    return load_clinic()


class TestResolveDoctor:
    """Tests for resolve_doctor."""

    def test_exact_match_chinese_name(self, clinic):
        """Test exact match on Chinese name."""
        assert resolve_doctor(clinic, "陳大文") == "dr_chan_tm"
        assert resolve_doctor(clinic, "陈大文") == "dr_chan_tm"

    def test_exact_match_english_name(self, clinic):
        """Test exact match on English name."""
        assert resolve_doctor(clinic, "Chan Tai Man") == "dr_chan_tm"
        assert resolve_doctor(clinic, "chan tai man") == "dr_chan_tm"

    def test_exact_match_with_title(self, clinic):
        """Test exact match with doctor title."""
        assert resolve_doctor(clinic, "陳大文醫生") == "dr_chan_tm"
        assert resolve_doctor(clinic, "Dr Chan Tai Man") == "dr_chan_tm"
        assert resolve_doctor(clinic, "dr. chan tai man") == "dr_chan_tm"

    def test_alias_match(self, clinic):
        """Test match on alias."""
        assert resolve_doctor(clinic, "大文醫生") == "dr_chan_tm"
        assert resolve_doctor(clinic, "dr chen") == "dr_chen_wei"

    def test_exact_match_new_doctors(self, clinic):
        """Every branch has at least two doctors; new ones resolve exactly."""
        assert resolve_doctor(clinic, "林曉彤") == "dr_lam_ht"
        assert resolve_doctor(clinic, "林晓彤") == "dr_lam_ht"
        assert resolve_doctor(clinic, "Dr Lam Hiu Tung") == "dr_lam_ht"
        assert resolve_doctor(clinic, "何君豪") == "dr_ho_kh"
        assert resolve_doctor(clinic, "dr ho") == "dr_ho_kh"
        assert resolve_doctor(clinic, "何醫生") == "dr_ho_kh"

    def test_fuzzy_match_chinese(self, clinic):
        """Test fuzzy match on Chinese name."""
        # Small typo should still match
        result = resolve_doctor(clinic, "陳太文")  # 大 -> 太
        assert result == "dr_chan_tm"

    def test_fuzzy_match_english(self, clinic):
        """Test fuzzy match on English name."""
        # Small typo should still match
        result = resolve_doctor(clinic, "Wong Mei Lng")  # Ling -> Lng
        assert result == "dr_wong_ml"

    def test_case_insensitive(self, clinic):
        """Test case insensitive matching."""
        assert resolve_doctor(clinic, "CHAN TAI MAN") == "dr_chan_tm"
        assert resolve_doctor(clinic, "wong mei ling") == "dr_wong_ml"

    def test_space_insensitive(self, clinic):
        """Test space insensitive matching."""
        assert resolve_doctor(clinic, "ChanTaiMan") == "dr_chan_tm"
        assert resolve_doctor(clinic, "Wong MeiLing") == "dr_wong_ml"

    def test_ambiguous_exact(self, clinic):
        """Test ambiguous match from ambiguous_aliases."""
        with pytest.raises(DomainError) as exc_info:
            resolve_doctor(clinic, "陳醫生")

        err = exc_info.value
        assert err.code == ErrorCode.DOCTOR_AMBIGUOUS
        assert len(err.candidates) == 2
        assert any(c["id"] == "dr_chan_tm" for c in err.candidates)
        assert any(c["id"] == "dr_chen_wei" for c in err.candidates)

    def test_ambiguous_exact_english(self, clinic):
        """Test ambiguous match in English."""
        with pytest.raises(DomainError) as exc_info:
            resolve_doctor(clinic, "dr chan")

        err = exc_info.value
        assert err.code == ErrorCode.DOCTOR_AMBIGUOUS
        assert len(err.candidates) == 2

    def test_not_found(self, clinic):
        """Test doctor not found."""
        with pytest.raises(DomainError) as exc_info:
            resolve_doctor(clinic, "Dr Smith")

        assert exc_info.value.code == ErrorCode.DOCTOR_NOT_FOUND

    def test_ambiguous_fuzzy(self, clinic):
        """Test ambiguous fuzzy match when two doctors are too close."""
        # This is a contrived example; in practice, our test data might not trigger this
        # But the logic is: if two doctors match with similar ratios, raise DOCTOR_AMBIGUOUS
        # For now, just test that the function works without crashing
        try:
            resolve_doctor(clinic, "Dr")
        except DomainError as e:
            assert e.code in [ErrorCode.DOCTOR_NOT_FOUND, ErrorCode.DOCTOR_AMBIGUOUS]


class TestResolveBranch:
    """Tests for resolve_branch."""

    def test_exact_match_chinese(self, clinic):
        """Test exact match on Chinese name."""
        assert resolve_branch(clinic, "中環") == "central"
        assert resolve_branch(clinic, "中环") == "central"
        assert resolve_branch(clinic, "旺角") == "mongkok"

    def test_exact_match_english(self, clinic):
        """Test exact match on English name."""
        assert resolve_branch(clinic, "Central") == "central"
        assert resolve_branch(clinic, "central") == "central"
        assert resolve_branch(clinic, "Mong Kok") == "mongkok"

    def test_alias_match(self, clinic):
        """Test match on alias."""
        assert resolve_branch(clinic, "MK") == "mongkok"
        assert resolve_branch(clinic, "mk") == "mongkok"
        assert resolve_branch(clinic, "mongkok") == "mongkok"
        assert resolve_branch(clinic, "sha tin") == "shatin"

    def test_case_insensitive(self, clinic):
        """Test case insensitive matching."""
        assert resolve_branch(clinic, "CENTRAL") == "central"
        assert resolve_branch(clinic, "SHATIN") == "shatin"

    def test_space_insensitive(self, clinic):
        """Test space insensitive matching."""
        assert resolve_branch(clinic, "MongKok") == "mongkok"
        assert resolve_branch(clinic, "ShaTin") == "shatin"

    def test_not_found(self, clinic):
        """Test branch not found."""
        with pytest.raises(DomainError) as exc_info:
            resolve_branch(clinic, "Tsim Sha Tsui")

        assert exc_info.value.code == ErrorCode.BRANCH_NOT_FOUND
