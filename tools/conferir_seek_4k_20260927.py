"""FFprobe, decode integral e igualdade do bitstream/PCM do A/B em 4K60."""
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/validation/20260927_seek"
benchmark = json.loads((OUT / "benchmark_fixed.json").read_text())
assert benchmark["ok"]
ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
report = {"files": {}, "comparisons": {}}
for name in ("baseline_cold", "seek_fixed_cold", "baseline_edit", "seek_fixed_edit", "seek_fixed_quarter"):
    path = OUT / (name + ".mp4")
    probe = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format",
        "-show_data_hash", "sha256", "-of", "json", str(path)], capture_output=True, timeout=30, check=True)
    assert not probe.stderr
    (OUT / (name + "_probe.json")).write_bytes(probe.stdout)
    meta = json.loads(probe.stdout)
    video = next(s for s in meta["streams"] if s["codec_type"] == "video")
    audio = next(s for s in meta["streams"] if s["codec_type"] == "audio")
    size = (960, 540) if name.endswith("quarter") else (3840, 2160)
    assert (video["width"], video["height"]) == size
    assert video["r_frame_rate"] == "60/1" and int(video["nb_frames"]) == 9015
    assert abs(float(meta["format"]["duration"]) - 150.25) < .025
    assert int(audio["sample_rate"]) == 48000 and int(audio["channels"]) == 2
    # Bitstream e extradata idênticos provam os mesmos pixels sem calcular
    # SHA256 em >100 GB de raw por arquivo. Decode integral continua obrigatório.
    decoded = subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(path),
        "-f", "null", "-"], capture_output=True, timeout=300)
    (OUT / (name + "_decode.log")).write_bytes(decoded.stderr)
    assert decoded.returncode == 0 and not decoded.stderr, decoded.stderr[-2000:]
    hashes = {}
    for kind, options in (("video", ["-map", "0:v:0", "-c:v", "copy"]),
                          ("audio", ["-map", "0:a:0", "-c:a", "pcm_s16le"])):
        result = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), *options,
            "-f", "hash", "-hash", "sha256", "pipe:1"], capture_output=True, check=True, timeout=60)
        assert not result.stderr
        hashes[kind] = result.stdout.decode().strip()
    packet_result = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_packets", "-show_entries", "packet=pts,dts,duration", "-of", "json", str(path)],
        capture_output=True, check=True, timeout=30)
    assert not packet_result.stderr
    packets = json.loads(packet_result.stdout)["packets"]
    tick = Fraction(video["time_base"]) * 60
    assert len(packets) == 9015
    assert all(Fraction(p["pts"]) * tick == i and Fraction(p["duration"]) * tick == 1
               for i, p in enumerate(packets))
    report["files"][name] = {"frames": 9015, "duration": 150.25, "fullDecode": True,
                            "cfrGrid": True, "videoExtradata": video["extradata_hash"], "hashes": hashes}
    (OUT / "media_validation.json").write_text(json.dumps(report, indent=2))
    print("PASS FFprobe/full decode", name, flush=True)
for case in ("cold", "edit"):
    a, b = report["files"]["baseline_"+case], report["files"]["seek_fixed_"+case]
    assert a["videoExtradata"] == b["videoExtradata"] and a["hashes"] == b["hashes"], (case, a, b)
    report["comparisons"][case] = "identical video bitstream/extradata/CFR grid and all decoded PCM samples"
report["ok"] = True
(OUT / "media_validation.json").write_text(json.dumps(report, indent=2))
print("PASS exact A/B bitstream, clock and decoded PCM equivalence", flush=True)
