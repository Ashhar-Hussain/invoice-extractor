"""Make phone-style 'scans' of some sample PDFs: 200 dpi, a small tilt, paper tint, noise, JPEG.
Used to test the OCR path. Ground truth is the same as the source PDF."""
import json, random, subprocess, tempfile, os
import numpy as np
from PIL import Image, ImageFilter

random.seed(7); np.random.seed(7)
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = ['invoice_01', 'invoice_04', 'invoice_07', 'invoice_10', 'invoice_13', 'invoice_16', 'receipt_01', 'receipt_03', 'receipt_05', 'receipt_07']
index = []
for i, name in enumerate(src, 1):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-r', '200', '-png', '-singlefile', f'{root}/samples/{name}.pdf', f'{td}/p'], check=True)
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
    out = f'scan_{i:02d}.jpg'
    im.save(f'{root}/samples/scans/{out}', quality=72)
    index.append({'file': out, 'source': f'{name}.pdf', 'tilt_degrees': round(angle, 2)})
json.dump(index, open(f'{root}/samples/scans/index.json', 'w'), indent=1)
print(index)
