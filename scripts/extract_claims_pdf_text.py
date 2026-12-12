"""Use the bundled PDF Python; reads one public PDF from stdin."""

import io
import json
import sys

import pypdf

reader = pypdf.PdfReader(io.BytesIO(sys.stdin.buffer.read()))
print(json.dumps({"text": reader.pages[0].extract_text(), "pypdf_version": pypdf.__version__}))
