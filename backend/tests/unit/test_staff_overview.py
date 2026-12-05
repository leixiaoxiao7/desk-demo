"""Staff overview must show clinic display names, not raw ids."""
import pytest


@pytest.mark.asyncio
async def test_staff_overview_uses_nested_clinic_names(monkeypatch):
    """clinic.json stores name.{yue,en,zh}; the staff page must not fall back to ids."""

    class Repo:
        async def list_handoffs(self, limit=50):
            return []

        async def list_today_assistant_appointments(self, today_iso_date):
            return [
                {
                    "ref": "100001",
                    "patient_name": "黃大明",
                    "phone": "63456789",
                    "doctor_id": "dr_chan_tm",
                    "service_id": "gp",
                    "start": "2026-12-07T14:30:00+08:00",
                }
            ]

        async def execute(self, sql, params=None, fetch_one=False, fetch_all=False):
            # Return empty list for names_to_review queries
            if fetch_all:
                return []
            if fetch_one:
                return None
            return None

    class Deps:
        repo = Repo()
        clinic_data = {
            "doctors": [
                {
                    "id": "dr_chan_tm",
                    "name": {"yue": "陳大文醫生", "en": "Dr Chan Tai Man", "zh": "陈大文医生"},
                }
            ],
            "services": [
                {
                    "id": "gp",
                    "name": {"yue": "普通科", "en": "general consultation", "zh": "普通科"},
                }
            ],
        }

    monkeypatch.setattr("app.deps.get_deps", lambda: Deps())

    from app.api.http import get_staff_overview

    data = await get_staff_overview()
    apt = data["appointments_today"][0]
    assert apt["doctor_name"] == "陳大文醫生"
    assert apt["service_name"] == "普通科"
    assert apt["phone_last4"] == "6789"
    assert apt["doctor_name"] != "dr_chan_tm"
    assert apt["service_name"] != "gp"
