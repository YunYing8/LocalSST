"""Fechas del formato, independientes de la hora real de creación del archivo.

Feriados nacionales del Perú, sector privado. Verificado 04/12/2026.
Fuentes: https://www.gob.pe/feriados
https://elperuano.pe/noticia/286039-fin-de-semana-largo-el-2-de-enero-del-2026-sera-dia-no-laborable
No incluye días no laborables compensables del sector público ni feriados locales.
"""
from datetime import date, datetime, timedelta, timezone


def hoy_local():
    # Perú mantiene UTC-5. No requiere paquete tzdata en Windows.
    return datetime.now(timezone(timedelta(hours=-5))).date()


def _pascua(year):
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def feriados_nacionales(year):
    fixed = ((1, 1), (5, 1), (6, 7), (6, 29), (7, 23), (7, 28),
             (7, 29), (8, 6), (8, 30), (10, 8), (11, 1), (12, 8),
             (12, 9), (12, 25))
    easter = _pascua(year)
    return {date(year, month, day) for month, day in fixed} | {
        easter - timedelta(days=3), easter - timedelta(days=2)}


def validar_fecha_documental(fecha):
    try:
        value = datetime.strptime(str(fecha), "%d/%m/%Y").date()
    except (ValueError, TypeError):
        raise ValueError("Indica una fecha válida en dd/mm/aaaa.") from None
    today = hoy_local()
    if value > today:
        raise ValueError("La fecha del formato no puede ser futura.")
    if value < today - timedelta(days=15):
        raise ValueError("La fecha del formato admite hasta 15 días de antigüedad.")
    if value.weekday() == 6:
        raise ValueError("La fecha del formato no puede ser domingo.")
    if value in feriados_nacionales(value.year):
        raise ValueError("La fecha del formato no puede ser feriado nacional del Perú.")
    return value.strftime("%d/%m/%Y")


def fecha_predeterminada():
    today = hoy_local()
    value = today
    while value.weekday() == 6 or value in feriados_nacionales(value.year):
        value -= timedelta(days=1)
    return value.strftime("%d/%m/%Y"), {
        "tipo": "hoy_lima" if value == today else "ultimo_dia_permitido",
        "hoy_lima": today.isoformat(),
        "ajuste_dias": (today - value).days,
        "regla": "Máximo 15 días, sin futuro, domingos ni feriados nacionales de Perú",
    }
