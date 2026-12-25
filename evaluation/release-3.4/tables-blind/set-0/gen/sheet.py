import sys,glob
from PIL import Image
fs=sorted(glob.glob('images/*.png')); n=3
for k in range(0,len(fs),n):
    s=Image.new('RGB',(3*900,1273),'white')
    for i,f in enumerate(fs[k:k+n]): s.paste(Image.open(f).convert('RGB').resize((890,1259),Image.LANCZOS),(i*900,0))
    s.save(f'work/sheet{k//n:02d}.png')
