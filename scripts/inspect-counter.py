"""Read-only inspection of the approved WebP, before integrating a live counter."""
import hashlib
import json
import struct
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT / "experiments/developer-os-refined-v3-once.webp"
REPORT = ROOT / "experiments/developer-os-refined-v3-once-validation.json"
OUT = ROOT / "counter-preflight-output"
EXPECTED = "2b065fd7aa802b46f9c7ade9d41ac91d45e46276ed27ffd6a80dc794ed243864"

def main():
    original = ASSET.read_bytes()
    approved = json.loads(REPORT.read_text())
    assert hashlib.sha256(original).hexdigest() == EXPECTED == approved["sha256"]
    assert original[:4] == b"RIFF" and original[8:12] == b"WEBP"
    assert struct.unpack_from("<I", original, 4)[0] + 8 == len(original)
    pos, frames, duration, loop = 12, 0, 0, None
    while pos < len(original):
        assert pos + 8 <= len(original)
        kind, size = struct.unpack_from("<4sI", original, pos)
        data = original[pos+8:pos+8+size]
        assert len(data) == size
        if kind == b"ANIM":
            assert size == 6
            loop = int.from_bytes(data[4:6], "little")
        elif kind == b"ANMF":
            assert size >= 16
            frames += 1
            duration += int.from_bytes(data[12:15], "little")
        pos += 8 + size + (size & 1)
    assert pos == len(original)
    assert (frames, duration, loop) == (853, 34755, 1)
    OUT.mkdir(exist_ok=True)
    with Image.open(ASSET) as im:
        assert im.size == (896, 181) and im.n_frames == frames
        targets = [0, 3000, 6000, 9000, 12000, 15000, 18000, 21000, 24000, 27000, 30000, 33000, 34754]
        sampled = []
        elapsed = 0
        for index in range(im.n_frames):
            im.seek(index)
            frame = im.convert("RGBA")
            ms = im.info.get("duration")
            assert isinstance(ms, int) and ms > 0
            while targets and elapsed + ms > targets[0]:
                target = targets.pop(0)
                sampled.append((target, index, frame.copy()))
            elapsed += ms
        assert elapsed == duration and not targets
    sheet = Image.new("RGB", (896, len(sampled)*205), "#161b22")
    draw = ImageDraw.Draw(sheet)
    for row, (target, index, frame) in enumerate(sampled):
        y = row*205
        draw.text((8,y+4), f"{target/1000:.3f}s | frame {index}", fill="#e6edf3")
        sheet.paste(frame, (0,y+24), frame)
    sheet.save(OUT / "counter-track.png")
    sampled[-1][2].save(OUT / "final-frame.png")
    results = {"asset": ASSET.name, "sha256": EXPECTED, "frames": frames, "duration_ms": duration,
               "loop": loop, "width":896,"height":181,
               "status":"approved static asset verified; counter region still requires visual calibration",
               "samples":[{"time_ms":t,"frame":i} for t,i,_ in sampled]}
    (OUT / "preflight.json").write_text(json.dumps(results,indent=2)+"\n")
    assert hashlib.sha256(ASSET.read_bytes()).hexdigest() == EXPECTED
    print(json.dumps(results))

if __name__ == "__main__":
    main()
