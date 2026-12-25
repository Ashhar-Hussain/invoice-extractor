"""Download SROIE's OCR lines, boxes and answers (not the images) from Hugging Face.

Uses the CC BY 4.0 copy jsdnrs/ICDAR2019-SROIE and reads only the needed parquet
columns by byte ranges (about 11 MB):

    python eval/fetch_sroie.py --out sroie

writes sroie/train.json and sroie/test.json. Needs pyarrow and requests.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_cord_labels import RangeFile  # noqa: E402

BASE = "https://huggingface.co/datasets/jsdnrs/ICDAR2019-SROIE/resolve/main/data/"

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="sroie")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for split in ("train", "test"):
        t = time.time()
        f = RangeFile(BASE + f"{split}-00000-of-00001.parquet")
        rows = pq.ParquetFile(f).read(columns=["key", "image_size", "entities", "words", "bboxes"]).to_pylist()
        json.dump(rows, open(os.path.join(a.out, f"{split}.json"), "w"))
        print(split, len(rows), "receipts,", round(time.time() - t, 1), "s")
