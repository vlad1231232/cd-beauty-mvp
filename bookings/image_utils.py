"""
Сжатие и уменьшение размера загружаемых изображений для экономии места на сервере.
"""
import logging
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

# Максимальная сторона в пикселях (большая сторона уменьшается до этого значения)
MAX_SIZE = 1200
# Качество JPEG (1–100). Меньше — меньше файл, хуже качество.
JPEG_QUALITY = 82


def compress_image(file_path, max_size=MAX_SIZE, quality=JPEG_QUALITY):
    """
    Уменьшает размер изображения: ресайз по большей стороне и сжатие.
    Перезаписывает файл по тому же пути.
    file_path: str или Path — путь к файлу на диске (MEDIA_ROOT + field.name).
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return

    try:
        with Image.open(path) as img:
            img.load()
            fmt = (img.format or '').upper()
            if fmt == 'JPG':
                fmt = 'JPEG'

            # Ресайз по большей стороне
            w, h = img.size
            if w > max_size or h > max_size:
                img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)

            # Для JPEG — конвертация в RGB и сжатие по качеству
            if fmt == 'JPEG':
                if img.mode in ('RGBA', 'P'):
                    img = img.convert('RGB')
                img.save(path, 'JPEG', quality=quality, optimize=True)
            else:
                if img.mode == 'P' and img.info.get('transparency') is not None:
                    img = img.convert('RGBA')
                img.save(path, fmt or 'PNG')
    except Exception as e:
        logger.warning('Ошибка сжатия изображения %s: %s', path, e)
