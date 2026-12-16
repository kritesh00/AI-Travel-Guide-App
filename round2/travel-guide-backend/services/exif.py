import io

from PIL import Image

GPS_IFD = 0x8825


def _to_degrees(values, ref) -> float:
    d, m, s = (float(v) for v in values)
    degrees = d + m / 60 + s / 3600
    return -degrees if ref in ("S", "W") else degrees


def extract_gps(data: bytes) -> tuple[float, float] | None:
    """Return (lat, lng) from the photo's EXIF data, or None if it has none."""
    try:
        gps = Image.open(io.BytesIO(data)).getexif().get_ifd(GPS_IFD)
        if not gps:
            return None
        return _to_degrees(gps[2], gps[1]), _to_degrees(gps[4], gps[3])
    except Exception:
        return None
