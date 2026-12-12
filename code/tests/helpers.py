import os
import sys

CODE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REPO = os.path.normpath(os.path.join(CODE, ".."))
DATASET = os.path.join(REPO, "dataset")
if CODE not in sys.path:
    sys.path.insert(0, CODE)
