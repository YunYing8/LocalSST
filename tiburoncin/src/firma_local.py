"""ExtracciÃƒÂ³n local de tinta, adaptada de Firma IA/firma-transparente."""
from PIL import Image, ImageOps


def extraer_firma(imagen, limpieza=35, *, recortar=True):
    """Retira papel claro, conserva transparencia y recorta los trazos."""
    if not 0 <= limpieza <= 100:
        raise ValueError("La limpieza debe estar entre 0 y 100.")
    image = ImageOps.exif_transpose(imagen).convert("RGBA")
    image.thumbnail((3600, 3600), Image.Resampling.LANCZOS)
    width, height = image.size
    pixels = image.tobytes()
    histograms = [[0] * 256 for _ in range(3)]
    count = transparent = 0
    for offset in range(0, len(pixels), 16):
        pixel = pixels[offset:offset+4]
        if pixel[3] < 250:
            transparent += pixel[3] == 0
            continue
        count += 1
        for channel in range(3):
            histograms[channel][pixel[channel]] += 1
    paper = []
    for histogram in histograms:
        total = 0
        value = 255
        for value in range(255, -1, -1):
            total += histogram[value]
            if total >= max(1, count * 0.15):
                break
        paper.append(max(value, 1))
    cutoff = 0.025 + limpieza * 0.003
    preserve_alpha = transparent > (count + transparent) * 0.1
    cleaned = bytearray(len(pixels))
    for offset in range(0, len(pixels), 4):
        pixel = pixels[offset:offset+4]
        if not pixel[3]:
            continue
        difference = max(1 - pixel[c] / paper[c] for c in range(3))
        ink = 1 if preserve_alpha else min(1, max(0, (difference - cutoff) / (0.62 - cutoff)))
        alpha = int(ink * pixel[3] + 0.5)
        if not alpha:
            continue
        colors = pixel[:3]
        if not preserve_alpha and ink < 1:
            colors = tuple(min(255, max(0, int((pixel[c] - paper[c] * (1 - ink)) / ink + 0.5)))
                           for c in range(3))
        cleaned[offset:offset+4] = bytes((*colors, alpha))
    result = Image.frombytes("RGBA", (width, height), bytes(cleaned))
    bounds = result.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("No se detectaron trazos. Revisa el contraste en Firma IA.")
    if not recortar:
        return result
    pad = max(4, round(min(width, height) * 0.02))
    left, top, right, bottom = bounds
    return result.crop((max(0, left-pad), max(0, top-pad),
                        min(width, right+pad), min(height, bottom+pad)))
