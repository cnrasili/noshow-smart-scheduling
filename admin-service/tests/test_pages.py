import json
import re
from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from noshow_db.models.core import Appointment, Patient, Slot

KPIS = {
    "utilization": 0.6,
    "idle_minutes": 24.0,
    "overtime_minutes": 0.0,
    "mean_wait_minutes": 3.5,
    "overbooked_slots": 1,
    "patients_seen": 6,
}


def test_kpi_page_shows_the_department_on_the_selected_day(client: TestClient, log_in, overbooking):
    overbooking.kpis[date(2026, 11, 10)] = KPIS
    overbooking.kpis[date(2026, 11, 9)] = {**KPIS, "utilization": 0.5}
    log_in()
    html = client.get("/kpi", params={"date": "2026-11-10"}).text
    assert "Aile Hekimliği · 10 Kasım 2026 Salı" in html
    assert 'name="doctor_id"' not in html
    assert "%60,0" in html
    assert "24 dk" in html and "3,5 dk" in html
    data = json.loads(re.search(r'id="kpi-data">(.*?)</script>', html).group(1))
    assert [row["date"] for row in data] == ["09.11", "10.11"]
    assert data[-1] == {"date": "10.11", "utilization": 60.0, "idle": 24.0, "overtime": 0.0}


def test_kpi_page_counts_unmarked_appointments(
    client: TestClient, log_in, overbooking, session_factory: sessionmaker[Session]
):
    # NOW is 12:00 in the clinic on 10 November
    with session_factory() as session:
        patients = [
            Patient(
                patient_number=str(n),
                full_name=f"Hasta {n}",
                email=f"{n}@hasta.sehirhastanesi.example",
                age=40,
                gender="F",
            )
            for n in (1, 2, 3, 4)
        ]
        hours = [(10, 6), (10, 7), (10, 13), (9, 8)]
        slots = [
            Slot(
                doctor_id=1,
                start_at=datetime(2026, 11, day, hour - 3, 0, tzinfo=UTC),
                end_at=datetime(2026, 11, day, hour - 3, 15, tzinfo=UTC),
            )
            for day, hour in hours
        ]
        session.add_all(patients + slots)
        session.flush()
        # Started and unmarked, started and marked, not started yet, unmarked the day before
        for patient, slot, attended in zip(patients, slots, [None, True, None, None], strict=True):
            session.add(
                Appointment(
                    patient_id=patient.id,
                    slot_id=slot.id,
                    appointment_date=slot.start_at.date(),
                    booking_date=date(2026, 11, 1),
                    attended=attended,
                )
            )
        session.commit()
    overbooking.kpis[date(2026, 11, 10)] = KPIS
    overbooking.kpis[date(2026, 11, 9)] = KPIS
    log_in()
    html = client.get("/kpi", params={"date": "2026-11-10"}).text
    assert "<span>Geliş kaydı girilmemiş</span><strong>1</strong>" in html
    assert "Bu günün 1 randevusunun saati geçti ama geliş kaydı girilmedi." in html
    rows = re.findall(r"<tr>\s*<td>(\d\d\.11\.2026)</td>(.*?)</tr>", html, re.S)
    last = {day: re.findall(r"<td[^>]*>(.*?)</td>", cells)[-1] for day, cells in rows}
    assert (last["10.11.2026"], last["09.11.2026"]) == ("1", "1")


def test_kpi_page_without_unmarked_appointments(client: TestClient, log_in, overbooking):
    overbooking.kpis[date(2026, 11, 10)] = KPIS
    log_in()
    html = client.get("/kpi", params={"date": "2026-11-10"}).text
    assert "<span>Geliş kaydı girilmemiş</span><strong>0</strong>" in html
    assert "geliş kaydı girilmedi" not in html


def test_kpi_page_defaults_to_today(client: TestClient, log_in, clock):
    # 22:00 UTC is already 11 November in the clinic
    clock.now = datetime(2026, 11, 10, 22, 0, tzinfo=UTC)
    log_in()
    html = client.get("/kpi").text
    assert "Aile Hekimliği · 11 Kasım 2026 Çarşamba" in html
    assert "Bu tarihte slot yok." in html


def test_kpi_page_shows_ab_summary(client: TestClient, log_in):
    log_in()
    html = client.get("/kpi").text
    assert "Hatırlatma A/B testi" in html
    assert "Hatırlatma" in html and "Kontrol" in html
    assert "%15,0" in html and "%25,0" in html
    assert "p = 0,258" in html


def test_kpi_page_when_overbooking_service_is_down(client: TestClient, log_in, overbooking):
    overbooking.available = False
    log_in()
    response = client.get("/kpi")
    assert response.status_code == 200
    assert "Randevu karar servisine ulaşılamıyor" in response.text


def test_kpi_page_needs_no_external_scripts(client: TestClient, log_in, overbooking):
    overbooking.kpis[date(2026, 11, 10)] = KPIS
    log_in()
    html = client.get("/kpi", params={"date": "2026-11-10"}).text
    assert re.findall(r'src="(https?://[^"]+)"', html) == [
        "https://admin.test/static/chart.umd.min.js",
        "https://admin.test/static/kpi.js",
    ]


def test_assets_are_served(client: TestClient):
    for name in ["admin.css", "kpi.js", "chart.umd.min.js"]:
        assert client.get(f"/static/{name}").status_code == 200


def test_pages_link_the_icon(client: TestClient):
    html = client.get("/login").text
    icon = client.get(re.search(r'<link rel="icon" type="image/svg\+xml" href="([^"]+)"', html)[1])
    assert icon.status_code == 200
    assert icon.headers["content-type"] == "image/svg+xml"


def test_audit_page_lists_events(client: TestClient, log_in):
    log_in(password="wrong password")
    log_in()
    html = client.get("/audit").text
    assert "Başarısız giriş" in html
    assert "admin@hospital.local" in html
    assert "127.0.0.1" in html


def test_security_headers(client: TestClient):
    headers = client.get("/login").headers
    assert headers["x-frame-options"] == "DENY"
    assert headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]


def test_api_docs_are_disabled(client: TestClient):
    for path in ["/docs", "/redoc", "/openapi.json"]:
        assert client.get(path).status_code == 404
