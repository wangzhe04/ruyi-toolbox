import sys, os, wave, random, numpy as np
d = os.path.dirname(os.path.abspath(__file__)); lines = [l.strip() for l in open(d + "/lines.txt", encoding="utf-8") if l.strip()]; R = random.Random(7); g = np.random.default_rng(7)
def load(i): w = wave.open("%s/s%02d.wav" % (d, i)); a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32); return a
order = [R.randrange(len(lines)) for _ in range(int(sys.argv[1]))]; order[:len(lines)] = range(len(lines)); parts = [np.zeros(8000, np.float32)]
for i in order: a = load(i); nz = np.flatnonzero(np.abs(a) > 200); a = a[max(0, nz[0] - 800):nz[-1] + 800]; parts += [a, np.zeros(int(16000 * R.choice([.25, .4, .6, .9, 1.5, 3])), np.float32)]
x = np.concatenate(parts); rms = np.sqrt(np.mean(x[np.abs(x) > 200] ** 2)); x += g.normal(0, rms * 10 ** (-float(sys.argv[2]) / 20), len(x))
w = wave.open(sys.argv[3], "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes()); w.close()
open(sys.argv[3] + ".txt", "w", encoding="utf-8").write("\n".join(lines[i] for i in order)); print(round(len(x) / 16000 / 60, 1), "min", len(order), "sentences")
