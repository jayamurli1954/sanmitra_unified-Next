"""Bengaluru reference dates from published Kannada and South Indian calendars.

Sources: Drik Panchang Kannada calendars 2026/2027, Karnataka holiday
notifications, MyPanchang and regional festival pages. See the audit note.
"""
from datetime import date, datetime, timedelta

import pytest

from app.services.panchang.festivals import detect_festivals_for_civil_day, festival_label_map
from app.services.panchang import PanchangService


BLR = (12.9716, 77.5946)


@pytest.mark.parametrize("day,expected", [
    ("2025-08-08", ["Varalakshmi Vrata"]),
    ("2025-09-05", ["Onam"]),
    ("2025-12-04", ["Dattatreya Jayanti"]),
    ("2026-01-14", ["Makar Sankranti", "Pongal", "Shattila Ekadashi"]),
    ("2026-01-13", ["Bhogi"]),
    ("2026-01-15", ["Mattu Pongal / Kanuma"]),
    ("2026-01-03", ["Arudra Darshan"]),
    ("2026-02-01", ["Thai Poosam"]),
    ("2026-01-27", ["Madhva Navami"]),
    ("2026-02-13", ["Kumbha Sankranti"]),
    ("2026-02-15", ["Maha Shivaratri"]),
    ("2026-03-03", ["Holika Dahan"]),
    ("2026-03-04", ["Holi"]),
    ("2026-03-15", ["Meena Sankranti"]),
    ("2026-03-19", ["Ugadi / Gudi Padwa", "Chaitra Navaratri Begins"]),
    ("2026-03-21", ["Soubhagya Gowri Vrata"]),
    ("2026-03-26", ["Rama Navami"]),
    ("2026-03-27", ["Swaminarayan Jayanti"]),
    ("2026-04-19", ["Akshaya Tritiya", "Parashurama Jayanti"]),
    ("2026-04-01", ["Panguni Uthiram"]),
    ("2026-04-22", ["Ramanuja Jayanti"]),
    ("2026-04-14", ["Mesha Sankranti (Sauramana New Year)"]),
    ("2026-04-15", ["Vishu"]),
    ("2026-04-20", ["Basava Jayanti"]),
    ("2026-05-16", ["Vat Savitri Vrat", "Shani Jayanti"]),
    ("2026-05-15", ["Vrishabha Sankranti"]),
    ("2026-05-27", ["Padmini Ekadashi"]),
    ("2026-06-11", ["Parama Ekadashi"]),
    ("2026-06-15", ["Mithuna Sankranti"]),
    ("2026-06-25", ["Nirjala Ekadashi"]),
    ("2026-07-25", ["Devshayani Ekadashi"]),
    ("2026-07-16", ["Karka Sankranti"]),
    ("2026-08-12", ["Bheemana Amavasya"]),
    ("2026-08-17", ["Naga Panchami", "Garuda Panchami", "Simha Sankranti"]),
    ("2026-08-18", ["Mangala Gowri Vrata"]),
    ("2026-08-26", ["Onam"]),
    ("2026-08-28", ["Varalakshmi Vrata", "Raksha Bandhan", "Gayatri Jayanti"]),
    ("2026-08-30", ["Raghavendra Swamy Aradhana"]),
    ("2026-09-04", ["Krishna Janmashtami"]),
    ("2026-09-14", ["Hartalika Teej", "Ganesh Chaturthi"]),
    ("2026-09-15", ["Rishi Panchami"]),
    ("2026-09-16", ["Balarama Jayanti"]),
    ("2026-09-17", ["Kanya Sankranti", "Vishwakarma Puja"]),
    ("2026-09-19", ["Radha Ashtami"]),
    ("2026-09-25", ["Ananta Chaturdashi"]),
    ("2026-09-27", ["Pitru Paksha Begins"]),
    ("2026-10-10", ["Mahalaya Amavasya"]),
    ("2026-10-11", ["Sharada Navaratri Begins"]),
    ("2026-10-16", ["Saraswati Avahana"]),
    ("2026-10-17", ["Saraswati Puja", "Tula Sankranti"]),
    ("2026-10-19", ["Durga Ashtami", "Maha Navami"]),
    ("2026-10-20", ["Vijayadashami (Dussehra)"]),
    ("2026-10-25", ["Kojagari Purnima"]),
    ("2026-11-08", ["Naraka Chaturdashi", "Deepavali (Lakshmi Puja)"]),
    ("2026-11-07", ["Kali Chaudas"]),
    ("2026-11-15", ["Skanda Shashthi", "Chhath Puja"]),
    ("2026-11-16", ["Vrishchika Sankranti"]),
    ("2026-11-21", ["Tulasi Vivaha"]),
    ("2026-11-20", ["Kansa Vadh"]),
    ("2026-11-24", ["Kartika Purnima", "Karthigai Deepam"]),
    ("2026-11-27", ["Kanakadasa Jayanti"]),
    ("2026-12-01", ["Kalabhairava Jayanti"]),
    ("2026-12-14", ["Vivaha Panchami"]),
    ("2026-12-15", ["Subrahmanya Shashthi"]),
    ("2026-12-16", ["Dhanu Sankranti"]),
    ("2026-12-20", ["Gita Jayanti", "Mokshada Ekadashi", "Vaikuntha Ekadashi"]),
    ("2026-12-22", ["Hanumad Vrata"]),
    ("2026-12-23", ["Dattatreya Jayanti"]),
    ("2027-01-15", ["Makar Sankranti", "Pongal"]),
    ("2027-01-14", ["Bhogi"]),
    ("2027-01-16", ["Mattu Pongal / Kanuma"]),
    ("2027-01-22", ["Thai Poosam"]),
    ("2027-02-13", ["Kumbha Sankranti"]),
    ("2027-02-15", ["Madhva Navami"]),
    ("2027-03-06", ["Maha Shivaratri"]),
    ("2027-03-15", ["Meena Sankranti"]),
    ("2027-03-21", ["Holika Dahan"]),
    ("2027-03-22", ["Holi", "Panguni Uthiram"]),
    ("2027-04-07", ["Ugadi / Gudi Padwa"]),
    ("2027-04-14", ["Mesha Sankranti (Sauramana New Year)"]),
    ("2027-04-15", ["Swaminarayan Jayanti"]),
    ("2027-04-15", ["Vishu"]),
    ("2027-05-08", ["Parashurama Jayanti"]),
    ("2027-05-09", ["Akshaya Tritiya", "Basava Jayanti"]),
    ("2027-05-10", ["Ramanuja Jayanti"]),
    ("2027-05-15", ["Vrishabha Sankranti"]),
    ("2027-06-04", ["Vat Savitri Vrat", "Shani Jayanti"]),
    ("2027-06-15", ["Mithuna Sankranti"]),
    ("2027-07-17", ["Karka Sankranti"]),
    ("2027-08-02", ["Bheemana Amavasya"]),
    ("2027-08-06", ["Naga Panchami", "Garuda Panchami"]),
    ("2027-08-13", ["Varalakshmi Vrata"]),
    ("2027-08-17", ["Simha Sankranti"]),
    ("2027-08-19", ["Raghavendra Swamy Aradhana"]),
    ("2027-08-25", ["Krishna Janmashtami"]),
    ("2027-09-03", ["Hartalika Teej"]),
    ("2027-09-04", ["Ganesh Chaturthi", "Rishi Panchami"]),
    ("2027-09-06", ["Balarama Jayanti"]),
    ("2027-09-08", ["Radha Ashtami"]),
    ("2027-09-12", ["Onam", "Vamana Jayanti"]),
    ("2027-09-17", ["Vishwakarma Puja", "Kanya Sankranti"]),
    ("2027-09-29", ["Mahalaya Amavasya"]),
    ("2027-10-06", ["Saraswati Avahana"]),
    ("2027-10-07", ["Saraswati Puja", "Durga Ashtami"]),
    ("2027-10-08", ["Maha Navami"]),
    ("2027-10-09", ["Vijayadashami (Dussehra)"]),
    ("2027-10-14", ["Kojagari Purnima"]),
    ("2027-10-15", ["Valmiki Jayanti"]),
    ("2027-10-18", ["Tula Sankranti"]),
    ("2027-10-29", ["Deepavali (Lakshmi Puja)"]),
    ("2027-10-27", ["Kali Chaudas"]),
    ("2027-11-04", ["Skanda Shashthi"]),
    ("2027-11-10", ["Devutthana Ekadashi"]),
    ("2027-11-08", ["Kansa Vadh"]),
    ("2027-11-16", ["Kanakadasa Jayanti"]),
    ("2027-11-17", ["Vrishchika Sankranti"]),
    ("2027-11-20", ["Kalabhairava Jayanti"]),
    ("2027-12-04", ["Subrahmanya Shashthi"]),
    ("2027-12-11", ["Hanumad Vrata", "Karthigai Deepam"]),
    ("2027-12-13", ["Dattatreya Jayanti"]),
    ("2027-12-16", ["Dhanu Sankranti"]),
    ("2028-04-27", ["Akshaya Tritiya"]),
    ("2028-11-22", ["Subrahmanya Shashthi"]),
    ("2028-12-01", ["Dattatreya Jayanti"]),
    ("2029-12-20", ["Dattatreya Jayanti"]),
    ("2031-12-28", ["Dattatreya Jayanti"]),
])
def test_published_festival_date(day, expected):
    records = detect_festivals_for_civil_day(date.fromisoformat(day), *BLR)
    names = [entry["name"] for entry in records]
    assert set(expected) <= set(names), (day, names)
    assert len(names) == len(set(names))


@pytest.mark.parametrize("day,name", [
    ("2026-03-03", "Holika Dahan"),
    ("2026-04-19", "Akshaya Tritiya"),
    ("2026-08-28", "Varalakshmi Vrata"),
    ("2026-09-15", "Rishi Panchami"),
    ("2027-08-25", "Krishna Janmashtami"),
    ("2027-09-04", "Rishi Panchami"),
    ("2027-09-08", "Radha Ashtami"),
    ("2027-12-13", "Dattatreya Jayanti"),
])
def test_single_festival_day(day, name):
    target = date.fromisoformat(day)
    for offset in (-1, 1):
        assert name not in {entry["name"] for entry in detect_festivals_for_civil_day(target + timedelta(days=offset), *BLR)}


def test_varalakshmi_not_a_week_early():
    assert "Varalakshmi Vrata" not in {entry["name"] for entry in detect_festivals_for_civil_day(date(2026, 8, 21), *BLR)}


def test_regional_labels():
    labels = festival_label_map()
    assert labels["Hartalika Teej"][0].startswith("Gowri Habba")
    assert labels["Maha Navami"][0].endswith("Ayudha Puja")
    assert labels["Hanumad Vrata"][1] == "ಹನುಮದ್ ವ್ರತ (ಹನುಮ ಜಯಂತಿ)"


@pytest.mark.parametrize("day,name", [
    ("2026-08-28", "Varalakshmi Vrata"),
    ("2026-12-22", "Hanumad Vrata"),
    ("2027-09-03", "Hartalika Teej"),
])
def test_vara_vishesha_payload_contains_regional_names(day, name):
    service = PanchangService()
    english, kannada, sanskrit = festival_label_map()[name]
    for hour in (7, 20):
        data = service.calculate_panchang(datetime.fromisoformat(f"{day}T{hour:02d}:00:00"), *BLR, "Bengaluru")
        assert name in data["special_notes"]["festivals"]
        assert any(
            entry["english"] == english and entry["kannada"] == kannada and entry["sanskrit"] == sanskrit
            for entry in data["south_india_special"]
        )


@pytest.mark.parametrize("day,variant", [
    ("2026-01-06", "Lambodara"), ("2026-02-05", "Dwijapriya"),
    ("2026-03-06", "Bhalachandra"), ("2026-04-05", "Vikata"),
    ("2026-05-05", "Ekadanta"), ("2026-06-03", "Vibhuvana"),
    ("2026-07-03", "Krishnapingala"), ("2026-08-02", "Gajanana"),
    ("2026-08-31", "Heramba"), ("2026-09-29", "Vighnaraja"),
    ("2026-10-29", "Vakratunda"), ("2026-11-27", "Ganadhipa"),
    ("2026-12-26", "Akhuratha"), ("2027-01-25", "Lambodara"),
    ("2027-02-24", "Dwijapriya"), ("2027-03-25", "Bhalachandra"),
    ("2027-04-24", "Vikata"), ("2027-05-23", "Ekadanta"),
    ("2027-06-22", "Krishnapingala"), ("2027-07-22", "Gajanana"),
    ("2027-08-20", "Heramba"), ("2027-09-19", "Vighnaraja"),
    ("2027-10-18", "Vakratunda"), ("2027-11-17", "Ganadhipa"),
    ("2027-12-16", "Akhuratha"),
])
def test_named_sankashti_dates(day, variant):
    target = date.fromisoformat(day)
    record = next(entry for entry in detect_festivals_for_civil_day(target, *BLR) if entry["name"] == "Sankashta Chaturthi")
    assert record["labels"][0].startswith(f"{variant} Sankashti Chaturthi")
    assert ("Angaraki" in record["labels"][0]) == (target.weekday() == 1)
