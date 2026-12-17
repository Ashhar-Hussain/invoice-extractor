"""Phone-style 'scans' of some Pakistani sample PDFs (same transforms as make_scans.py). Ground truth is the source PDF's.
Used to test the OCR path. Ground truth is the same as the source PDF."""
import json, random, subprocess, tempfile, os
import numpy as np
from PIL import Image, ImageFilter

random.seed(18); np.random.seed(18)
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.makedirs(f'{root}/samples/pk/scans', exist_ok=True)
src = ['pk_invoice_01', 'pk_invoice_02', 'pk_invoice_03', 'pk_receipt_01', 'pk_receipt_02']
index = []
for i, name in enumerate(src, 1):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-r', '200', '-png', '-singlefile', f'{root}/samples/pk/{name}.pdf', f'{td}/p'], check=True)
        im = Image.open(f'{td}/p.png').convert('RGB')
    angle = random.uniform(-1.6, 1.6)
    im = im.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=(238, 236, 230))
    a = np.asarray(im).astype(np.float32)
    tint = np.array([random.uniform(0.94, 1.0), random.uniform(0.93, 0.99), random.uniform(0.88, 0.96)])
    a = a * tint
    h, w, _ = a.shape
    shade = np.linspace(random.uniform(0.9, 1.0), random.uniform(0.97, 1.03), w)[None, :, None]   # uneven light
    a = a * shade + np.random.normal(0, 6, a.shape)
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    out = f'pk_scan_{i:02d}.jpg'
    im.save(f'{root}/samples/pk/scans/{out}', quality=72)
    index.append({'file': out, 'source': f'{name}.pdf', 'tilt_degrees': round(angle, 2)})
json.dump(index, open(f'{root}/samples/pk/scans/index.json', 'w'), indent=1)
print(index)
