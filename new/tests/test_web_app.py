import unittest
from io import BytesIO

from fastapi import HTTPException
from PIL import Image

from web_app import MAX_ANALYSIS_DIMENSION, normalize_upload


class WebUploadTests(unittest.TestCase):
    def test_normalizes_large_upload_to_analysis_size(self):
        source = Image.new("RGB", (1773, 949), color=(30, 90, 150))
        encoded_source = BytesIO()
        source.save(encoded_source, format="PNG")

        normalized = normalize_upload(encoded_source.getvalue())

        with Image.open(BytesIO(normalized)) as result:
            self.assertEqual(result.format, "JPEG")
            self.assertLessEqual(max(result.size), MAX_ANALYSIS_DIMENSION)
            self.assertAlmostEqual(result.width / result.height, 1773 / 949, places=2)

    def test_rejects_invalid_image_upload(self):
        with self.assertRaises(HTTPException) as error:
            normalize_upload(b"not an image")

        self.assertEqual(error.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
