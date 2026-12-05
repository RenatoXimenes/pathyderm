import os
import sys
import unittest
from unittest.mock import MagicMock

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import the function to test
# We need to import it from the module.
# Note: The module has dependencies like fastapi, sqlalchemy, etc.
# We might need to mock them if they cause import errors, but they should be installed.
from pathyderm.api.features.documents.routes import extract_text_from_file


class TestNulCharSanitization(unittest.TestCase):
    def test_sanitize_nul_chars(self):
        print("Testing NUL character sanitization...")

        # Create a mock UploadFile
        mock_file = MagicMock()
        mock_file.filename = "test.txt"

        # Create content with NUL character
        content_with_nul = b"Hello\x00World"

        # Mock file.read()
        mock_file.file.read.return_value = content_with_nul
        mock_file.file.seek = MagicMock()

        # Call extract_text_from_file
        # We need to handle the fact that extract_text_from_file expects an UploadFile
        # and reads from it.

        try:
            extracted_text = extract_text_from_file(mock_file)
            print(f"Extracted text: {extracted_text!r}")

            if "\x00" in extracted_text:
                print("FAILURE: NUL character found in extracted text.")
            else:
                print("SUCCESS: NUL character removed.")

            self.assertNotIn("\x00", extracted_text)
            self.assertEqual(extracted_text, "HelloWorld")  # Should be removed

        except Exception as e:
            print(f"Error during test: {e}")
            raise


if __name__ == "__main__":
    unittest.main()
