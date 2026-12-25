"""Download only the answers (the ground_truth column) of CORD v2 from Hugging Face.

The parquet files also hold the receipt images (about 2.3 GB in all). Parquet lets us
read one column by byte ranges, so this fetches about 4 MB:

    python eval/fetch_cord_labels.py --out cord

writes cord/train_gt.json, cord/validation_gt.json and cord/test_gt.json.
Needs pyarrow and requests.
"""
import io, json, sys, time
import requests
import pyarrow.parquet as pq

class RangeFile(io.RawIOBase):
    def __init__(self, url, block=1 << 20):
        self.url, self.block, self.pos, self.cache = url, block, 0, {}
        r = requests.head(url, allow_redirects=True, timeout=60)
        r.raise_for_status()
        self.url = r.url
        self.size = int(r.headers["Content-Length"])
        self.fetched = 0
    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos
    def _blk(self, i):
        if i not in self.cache:
            a, b = i * self.block, min(self.size, (i + 1) * self.block) - 1
            r = requests.get(self.url, headers={"Range": f"bytes={a}-{b}"}, timeout=120)
            r.raise_for_status()
            self.cache[i] = r.content
            self.fetched += len(r.content)
        return self.cache[i]
    def read(self, n=-1):
        if n is None or n < 0: n = self.size - self.pos
        out = bytearray()
        while n > 0 and self.pos < self.size:
            i, o = divmod(self.pos, self.block)
            chunk = self._blk(i)[o:o + n]
            out += chunk; self.pos += len(chunk); n -= len(chunk)
        return bytes(out)
    def readinto(self, b):
        data = self.read(len(b)); b[:len(data)] = data; return len(data)

BASE = "https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/"
FILES = {
    "train": ["train-00000-of-00004-b4aaeceff1d90ecb.parquet", "train-00001-of-00004-7dbbe248962764c5.parquet",
              "train-00002-of-00004-688fe1305a55e5cc.parquet", "train-00003-of-00004-2d0cd200555ed7fd.parquet"],
    "validation": ["validation-00000-of-00001-cc3c5779fe22e8ca.parquet"],
    "test": ["test-00000-of-00001-9c204eb3f4e11791.parquet"],
}

if __name__ == "__main__":
    import argparse, os
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="cord")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for split, names in FILES.items():
        t = time.time()
        gts = []
        for name in names:
            f = RangeFile(BASE + name)
            tab = pq.ParquetFile(f).read(columns=["ground_truth"])
            gts += [json.loads(x) for x in tab.column("ground_truth").to_pylist()]
        json.dump(gts, open(os.path.join(a.out, f"{split}_gt.json"), "w"))
        print(split, len(gts), "receipts,", round(time.time() - t, 1), "s")
