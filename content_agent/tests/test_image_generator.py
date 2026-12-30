import base64
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from django.test import SimpleTestCase
from PIL import Image, UnidentifiedImageError

from content_agent.services.image_generator import ImageGenerator


def png_bytes():
    stream = BytesIO()
    Image.new('RGB', (8, 6), 'white').save(stream, format='PNG')
    return stream.getvalue()


class ImageGeneratorTests(SimpleTestCase):
    def setUp(self):
        self.client = Mock()
        self.client.with_options.return_value = self.client
        self.generator = ImageGenerator(client=self.client)

    def response(self, **kwargs):
        self.client.images.generate.return_value = SimpleNamespace(
            data=[SimpleNamespace(b64_json=None, url=None)], usage=None)
        for key, value in kwargs.items():
            setattr(self.client.images.generate.return_value.data[0], key, value)

    def test_default_high_and_base64(self):
        self.response(b64_json=base64.b64encode(png_bytes()).decode())
        result = self.generator.generate('A business conversation')
        self.client.with_options.assert_called_once_with(timeout=180, max_retries=0)
        self.client.images.generate.assert_called_once_with(
            model='gpt-image-2', prompt='A business conversation',
            size='1536x1024', quality='high', n=1)
        self.assertEqual((result['width'], result['height']), (8, 6))
        self.assertEqual(result['format'], 'PNG')

    def test_url_download(self):
        self.response(url='https://cdn.example.com/banner.png')
        http = MagicMock()
        http.return_value.__enter__.return_value.status_code = 200
        http.return_value.__enter__.return_value.iter_content.return_value = [png_bytes()]
        result = ImageGenerator(self.client, http).generate('A scene')
        self.assertEqual(result['image_bytes'], png_bytes())
        http.assert_called_once_with('https://cdn.example.com/banner.png', timeout=(10, 60), stream=True, allow_redirects=False)

    def test_empty_prompt_does_not_call_api(self):
        with self.assertRaises(ValueError):
            self.generator.generate(' ')
        self.client.with_options.assert_not_called()

    def test_missing_image_rejected(self):
        self.response()
        with self.assertRaises(ValueError):
            self.generator.generate('A scene')

    def test_invalid_image_rejected(self):
        self.response(b64_json=base64.b64encode(b'not an image').decode())
        with self.assertRaises(UnidentifiedImageError):
            self.generator.generate('A scene')
