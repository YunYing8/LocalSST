"""Reglas locales independientes de Tkinter y Flask.

Adaptación conceptual de YunYing8/SGSST app/validators.py,
blob b6cdcc95bd5c849946eeca813606ce8da425524c; formato local dd/mm/aaaa.
"""
from datetime import datetime
import re


def requerido(valor, campo):
    texto = str(valor or '').strip()
    if not texto:
        raise ValueError(f'{campo} es obligatorio.')
    return texto


def validar_dni(valor):
    texto = requerido(valor, 'DNI')
    if not re.fullmatch(r'[0-9]{8}', texto):
        raise ValueError('El DNI debe tener ocho dígitos.')
    return texto


def validar_fecha(valor):
    texto = requerido(valor, 'Fecha')
    try:
        datetime.strptime(texto, '%d/%m/%Y')
    except ValueError as exc:
        raise ValueError('Ingresa una fecha válida en formato dd/mm/aaaa.') from exc
    return texto


def validar_hora(valor):
    texto = requerido(valor, 'Hora')
    try:
        datetime.strptime(texto, '%H:%M')
    except ValueError as exc:
        raise ValueError('Ingresa una hora válida en formato HH:MM.') from exc
    return texto


def validar_trabajador(t):
    validar_dni(t.get('dni'))
    requerido(t.get('nombre'), 'Nombre del trabajador')
