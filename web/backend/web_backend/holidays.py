# Official holidays of Türkiye (Law No. 2429); no slots are opened on them. The half-day
# holidays (28 October and the day before each religious holiday) start at 13:00, after the session.
from datetime import date, timedelta

# (month, day) of the holidays that fall on the same date every year
FIXED_HOLIDAYS = {
    (1, 1),  # New Year's Day
    (4, 23),  # National Sovereignty and Children's Day
    (5, 1),  # Labour and Solidarity Day
    (5, 19),  # Commemoration of Atatürk, Youth and Sports Day
    (7, 15),  # Democracy and National Unity Day
    (8, 30),  # Victory Day
    (10, 29),  # Republic Day
}

# First days of the religious holidays, from the official holiday lists of the Presidency of
# Religious Affairs (https://vakithesaplama.diyanet.gov.tr). The lists end in 2035; later years
# have to be added here
EID_AL_FITR_DAYS = 3
EID_AL_FITR = [
    date(2027, 3, 9),
    date(2028, 2, 26),
    date(2029, 2, 14),
    date(2030, 2, 4),
    date(2031, 1, 24),
    date(2032, 1, 14),
    date(2033, 1, 2),
    date(2033, 12, 23),
    date(2034, 12, 12),
    date(2035, 12, 1),
]
EID_AL_ADHA_DAYS = 4
EID_AL_ADHA = [
    date(2027, 5, 16),
    date(2028, 5, 5),
    date(2029, 4, 24),
    date(2030, 4, 13),
    date(2031, 4, 2),
    date(2032, 3, 22),
    date(2033, 3, 11),
    date(2034, 3, 1),
    date(2035, 2, 18),
]

RELIGIOUS_HOLIDAYS = {
    first_day + timedelta(days=n)
    for first_days, length in ((EID_AL_FITR, EID_AL_FITR_DAYS), (EID_AL_ADHA, EID_AL_ADHA_DAYS))
    for first_day in first_days
    for n in range(length)
}


def is_holiday(day: date) -> bool:
    return (day.month, day.day) in FIXED_HOLIDAYS or day in RELIGIOUS_HOLIDAYS
