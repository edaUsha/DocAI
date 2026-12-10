import sys
from pathlib import Path

from src.pdf_reader import extract_text

print(extract_text(Path(sys.argv[1]).read_bytes()).text)