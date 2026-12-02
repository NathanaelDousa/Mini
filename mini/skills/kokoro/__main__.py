"""The voice worker process: python -m mini.skills.kokoro <models folder> <seconds to stay loaded>."""
import sys
from pathlib import Path

from . import worker

worker(Path(sys.argv[1]), float(sys.argv[2]))
