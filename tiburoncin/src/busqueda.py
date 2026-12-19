import unicodedata


def normalizar(texto):
    return ''.join(c for c in unicodedata.normalize('NFD', str(texto or '').casefold()) if not unicodedata.combining(c))


def filtrar_trabajadores(personas, consulta='', estado='Todos'):
    palabras = normalizar(consulta).split()
    return sorted([t for t in personas if (estado == 'Todos' or t.get('estado') == estado)
                   and all(p in normalizar(' '.join(str(t.get(k) or '') for k in ('dni','nombre','apellido','cargo'))) for p in palabras)],
                  key=lambda t: normalizar(f"{t.get('apellido','')} {t.get('nombre','')}"))
