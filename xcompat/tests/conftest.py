import os
import sys

CODE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if CODE_ROOT not in sys.path:
    sys.path.insert(0, CODE_ROOT)
