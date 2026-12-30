"""Generate and validate a banner image without persisting it."""
import base64
import binascii
import os
from io import BytesIO
from urllib.parse import urlsplit

import requests
from PIL import Image

from content_agent.services.gapgpt_client import GapGPTClient


class ImageGenerator:
    MAX_IMAGE_BYTES = 25 * 1024 * 1024

    def __init__(self, client=None, http_get=None):
        # The existing GapGPT wrapper owns credentials and base URL.
        # Image requests have a longer timeout and no automatic paid retries.
        self.client = client if client is not None else GapGPTClient().client
        self.http_get = http_get or requests.get

    def _download(self, url):
        parts = urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
            raise ValueError('Invalid image download URL.')
        with self.http_get(url, timeout=(10, 60), stream=True, allow_redirects=False) as response:
            response.raise_for_status()
            if not 200 <= response.status_code < 300:
                raise ValueError('Image download was redirected or failed.')
            chunks, total = [], 0
            for chunk in response.iter_content(65536):
                total += len(chunk)
                if total > self.MAX_IMAGE_BYTES:
                    raise ValueError('Image exceeds size limit.')
                chunks.append(chunk)
        return b''.join(chunks)

    def generate(self, prompt, model=None, size=None, quality=None):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError('Image prompt is required.')
        model = model or os.getenv('GAPGPT_IMAGE_MODEL', 'gpt-image-2')
        size = size or os.getenv('GAPGPT_IMAGE_SIZE', '1536x1024')
        quality = quality or os.getenv('GAPGPT_IMAGE_QUALITY', 'high')
        if quality not in {'low', 'medium', 'high'}:
            raise ValueError('Unsupported image quality.')
        response = self.client.with_options(timeout=180, max_retries=0).images.generate(
            model=model, prompt=prompt.strip(), size=size, quality=quality, n=1,
        )
        if len(response.data or []) != 1:
            raise ValueError('Expected exactly one image.')
        item = response.data[0]
        encoded = getattr(item, 'b64_json', None)
        url = getattr(item, 'url', None)
        if encoded:
            try:
                image_bytes = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError('Invalid base64 image.') from exc
        elif url:
            image_bytes = self._download(url)
        else:
            raise ValueError('Image response contains neither bytes nor URL.')
        if len(image_bytes) > self.MAX_IMAGE_BYTES:
            raise ValueError('Image exceeds size limit.')
        with Image.open(BytesIO(image_bytes)) as image:
            image.verify()
            actual_size, image_format = image.size, image.format
        if image_format not in {'PNG', 'JPEG', 'WEBP'}:
            raise ValueError('Unsupported image format.')
        return {
            'image_bytes': image_bytes, 'format': image_format,
            'width': actual_size[0], 'height': actual_size[1],
            'model': model, 'requested_size': size, 'quality': quality,
            'usage': getattr(response, 'usage', None),
        }
