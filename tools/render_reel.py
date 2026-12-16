"""Render a voiced 1080x1920 Instagram Reel from a JSON spec.
Usage: python3 render_reel.py spec.json out.mp4
Spec (tech):  {"type":"tech","handle":"@x","tag":"AI TIP",
               "hook":["3 AI prompts","that save you","HOURS"], "hook_voice":"...",
               "tips":[{"title":"...","label":"TRY THIS PROMPT","box":"...","voice":"..."}],
               "end":["Save this for later","Follow for a new","AI tip every day"], "end_voice":"..."}
Spec (quote): {"type":"quote","handle":"@x","tag":"DAILY MOTIVATION",
               "lines":[["Small steps",0],["you never",1]], "voice":"...",
               "end":["Send this to someone","who needs it today"], "end_voice":"..."}
Needs: kokoro.onnx + voices.bin in /home/claude/tts, ffmpeg, Poppins/DejaVu fonts.
"""
import json, sys, os, math, subprocess, tempfile
import numpy as np, soundfile as sf
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS, SR = 1080, 1920, 30, 24000
VOICE = "af_heart"
TTS = "/home/claude/tts/"
GF = "/usr/share/fonts/truetype/google-fonts/"
POP_B = GF + "Poppins-Bold.ttf"
POP_SB = GF + "Poppins-SemiBold.ttf" if os.path.exists(GF + "Poppins-SemiBold.ttf") else POP_B
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

_k = None
def say(text, speed):
    global _k
    if _k is None:
        from kokoro_onnx import Kokoro
        _k = Kokoro(TTS + "kokoro.onnx", TTS + "voices.bin")
    s, sr = _k.create(text, voice=VOICE, speed=speed, lang="en-us")
    idx = np.where(np.abs(s) > 0.01)[0]
    s = s[max(0, idx[0] - 1200): idx[-1] + 2400]
    return s.astype(np.float32), sr

def font(p, s): return ImageFont.truetype(p, s)
def ease(t): t = max(0.0, min(1.0, t)); return 1 - (1 - t) ** 3

def fit_font(path, text, size, maxw=960):
    f = font(path, size)
    while f.getbbox(text)[2] > maxw and size > 30:
        size -= 4; f = font(path, size)
    return f

def text_img(lines, fnt, color, spacing=1.15):
    if isinstance(lines, str): lines = [lines]
    asc, desc = fnt.getmetrics(); lh = int((asc + desc) * spacing)
    ws = [fnt.getbbox(l)[2] for l in lines]; w = max(ws) + 20
    im = Image.new("RGBA", (w, lh * len(lines) + 20), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for i, l in enumerate(lines): d.text(((w - ws[i]) // 2, 10 + i * lh), l, font=fnt, fill=color)
    return im

def wrap(text, fnt, maxw):
    lines, cur = [], ""
    for w_ in text.split():
        t = (cur + " " + w_).strip()
        if fnt.getbbox(t)[2] <= maxw: cur = t
        else: lines.append(cur); cur = w_
    lines.append(cur); return lines

def with_alpha(img, a):
    if a >= 0.999: return img
    im = img.copy(); im.putalpha(im.getchannel("A").point(lambda v: int(v * a))); return im

def place(fr, img, cx, y, t0, t, dur=0.45, rise=60, t_out=None):
    a = ease((t - t0) / dur)
    if t_out is not None: a *= 1 - ease((t - t_out) / 0.35)
    if a <= 0.001: return
    dy = int((1 - ease((t - t0) / dur)) * rise)
    fr.alpha_composite(with_alpha(img, a), (int(cx - img.width / 2), int(y + dy)))

def glow_bg(base, blobs):
    sm = Image.new("RGB", (W // 4, H // 4), base); d = ImageDraw.Draw(sm)
    for (x, y, r, c) in blobs: d.ellipse([(x - r) / 4, (y - r) / 4, (x + r) / 4, (y + r) / 4], fill=c)
    return sm.filter(ImageFilter.GaussianBlur(70)).resize((W, H), Image.BICUBIC).convert("RGBA")

def rounded(w, h, r, fill, outline=None, width=0):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=fill, outline=outline, width=width); return im

def encode(frame_at, total, audio, out):
    tmpd = tempfile.mkdtemp(); vtmp = os.path.join(tmpd, "v.mp4"); wav = os.path.join(tmpd, "a.wav")
    sf.write(wav, audio, SR)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
                          "-pix_fmt", "yuv420p", vtmp], stdin=subprocess.PIPE)
    for k in range(int(total * FPS)): p.stdin.write(frame_at(k / FPS).tobytes())
    p.stdin.close(); assert p.wait() == 0
    tmp = out[:-4] + ".tmp.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", vtmp, "-i", wav, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", "-shortest", tmp], check=True)
    os.replace(tmp, out)

def mix(clips, total):
    a = np.zeros(int(total * SR) + SR, np.float32)
    for start, s in clips:
        i = int(start * SR); a[i:i + len(s)] += s[: len(a) - i]
    return a[: int(total * SR)]

def tech(spec, out, stills=None):
    CYAN, VIOLET, WHITE, MUTED = (0, 229, 255, 255), (157, 108, 255, 255), (255, 255, 255, 255), (170, 180, 210, 255)
    bg = glow_bg((8, 10, 24), [(150, 300, 900, (40, 30, 110)), (950, 1650, 1000, (0, 70, 100))])
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(ov)
    for x in range(0, W, 90): g.line([(x, 0), (x, H)], fill=(255, 255, 255, 14))
    for y in range(0, H, 90): g.line([(0, y), (W, y)], fill=(255, 255, 255, 14))
    bg.alpha_composite(ov)
    tag = spec.get("tag", "AI TIP"); tf = font(POP_B, 40); pw = tf.getbbox(tag)[2] + 90
    pill = rounded(pw, 84, 42, (0, 229, 255, 40), CYAN, 3)
    ImageDraw.Draw(pill).text((pw // 2, 42), tag, font=tf, fill=CYAN, anchor="mm")
    handle = text_img(spec["handle"], font(POP_SB, 38), MUTED)
    h = spec["hook"]
    hooks = [text_img(h[0], fit_font(POP_B, h[0], 118), WHITE), text_img(h[1], fit_font(POP_B, h[1], 96), WHITE),
             text_img(h[2], fit_font(POP_B, h[2], 190), CYAN)]
    tips = []
    for i, tp in enumerate(spec["tips"]):
        num = text_img(f"0{i+1}", font(POP_B, 260), VIOLET)
        tt = text_img(tp["title"], fit_font(POP_B, tp["title"], 88), WHITE)
        lab = text_img(tp.get("label", "TRY THIS PROMPT"), font(POP_SB, 34), CYAN)
        mf = font(MONO, 46); pl = wrap(tp["box"], mf, 760)
        box = rounded(900, 70 * len(pl) + 110, 34, (255, 255, 255, 18), (255, 255, 255, 60), 2)
        bd = ImageDraw.Draw(box); bd.text((50, 40), ">", font=mf, fill=CYAN)
        for j, l in enumerate(pl): bd.text((95, 40 + j * 70), l, font=mf, fill=WHITE)
        tips.append((num, tt, lab, box))
    e = spec["end"]
    end1 = text_img(e[0], fit_font(POP_B, e[0], 92), WHITE)
    end2 = text_img(e[1:], font(POP_SB, 64), MUTED)
    endh = text_img(spec["handle"], font(POP_B, 70), CYAN)
    # audio + timing
    sp = 1.05
    v_hook = say(spec["hook_voice"], sp)[0]; v_tips = [say(tp["voice"], sp)[0] for tp in spec["tips"]]
    v_end = say(spec["end_voice"], sp)[0]
    HOOK = max(3.0, len(v_hook) / SR + 0.7)
    TIPS = [max(4.0, len(v) / SR + 1.0) for v in v_tips]
    STARTS = [HOOK + sum(TIPS[:i]) for i in range(len(TIPS))]
    END = len(v_end) / SR + 1.0
    total = HOOK + sum(TIPS) + END
    audio = mix([(0.25, v_hook)] + [(STARTS[i] + 0.2, v) for i, v in enumerate(v_tips)] +
                [(HOOK + sum(TIPS) + 0.2, v_end)], total)

    def frame_at(t):
        fr = bg.copy(); ImageDraw.Draw(fr).rectangle([0, 0, int(W * t / total), 10], fill=CYAN)
        fr.alpha_composite(pill, (W // 2 - pw // 2, 150))
        fr.alpha_composite(handle, (W // 2 - handle.width // 2, H - 170))
        if t < HOOK + 0.4:
            to = HOOK - 0.3
            place(fr, hooks[0], W / 2, 740, 0.1, t, t_out=to)
            place(fr, hooks[1], W / 2, 890, 0.4, t, t_out=to)
            s = 1 + 0.04 * math.sin(t * 6) if t > 1.0 else 1
            h3 = hooks[2] if s == 1 else hooks[2].resize((int(hooks[2].width * s), int(hooks[2].height * s)))
            place(fr, h3, W / 2, 1030 - (h3.height - hooks[2].height) / 2, 0.8, t, rise=0, t_out=to)
        for i, (num, tt, lab, box) in enumerate(tips):
            t0, TIP = STARTS[i], TIPS[i]
            if t0 - 0.1 <= t < t0 + TIP + 0.4:
                to = t0 + TIP - 0.3
                place(fr, num, W / 2, 470, t0, t, t_out=to); place(fr, tt, W / 2, 810, t0 + 0.25, t, t_out=to)
                place(fr, lab, W / 2, 990, t0 + 0.5, t, t_out=to); place(fr, box, W / 2, 1060, t0 + 0.6, t, t_out=to)
        t0 = HOOK + sum(TIPS)
        if t >= t0 - 0.1:
            place(fr, end1, W / 2, 790, t0, t); place(fr, end2, W / 2, 950, t0 + 0.3, t)
            place(fr, endh, W / 2, 1170, t0 + 0.6, t)
        return fr
    if stills: return [frame_at(x) for x in stills]
    encode(frame_at, total, audio, out)

def quote(spec, out, stills=None):
    GOLD, WHITE, MUTED = (245, 190, 80, 255), (245, 242, 235, 255), (150, 145, 135, 255)
    bg = glow_bg((6, 6, 8), [(540, 900, 1100, (45, 32, 12))])
    v = Image.new("L", (W // 4, H // 4), 0)
    ImageDraw.Draw(v).ellipse([-60, -40, W // 4 + 60, H // 4 + 40], fill=255)
    v = v.filter(ImageFilter.GaussianBlur(40)).resize((W, H))
    bg = Image.composite(bg, Image.new("RGBA", (W, H), (0, 0, 0, 255)), v)
    qmark = text_img("“", font(SERIF_B, 300), GOLD)
    lines = spec["lines"]; n = len(lines)
    size = 104 if n <= 5 else 88
    limgs = [text_img(l, fit_font(POP_B, l, size), GOLD if acc else WHITE) for l, acc in lines]
    step = 140 if n <= 5 else 120
    top = 1060 - (n * step) // 2
    div = rounded(160, 8, 4, GOLD)
    tag = text_img(spec.get("tag", "DAILY MOTIVATION"), font(POP_SB, 36), MUTED)
    end1 = text_img(spec["end"], font(POP_SB, 60), WHITE)
    endh = text_img(spec["handle"], font(POP_B, 64), GOLD)
    vq = say(spec["voice"], 0.9)[0]; ve = say(spec["end_voice"], 0.95)[0]
    vlen = len(vq) / SR
    reveal = max(0.45, min(0.8, (vlen - 0.3) / n))
    QEND = max(0.6 + vlen + 2.2, 0.6 + n * reveal + 3.0)
    total = QEND + 0.3 + len(ve) / SR + 1.0
    audio = mix([(0.6, vq), (QEND + 0.5, ve)], total)

    def frame_at(t):
        fr = bg.copy(); fr.alpha_composite(tag, (W // 2 - tag.width // 2, 170))
        if t < QEND + 0.5:
            to = QEND
            place(fr, qmark, W / 2, top - 300, 0.1, t, rise=0, t_out=to)
            for i, im in enumerate(limgs):
                place(fr, im, W / 2, top + i * step, 0.6 + i * reveal, t, dur=0.6, rise=50, t_out=to)
            place(fr, div, W / 2, top + n * step + 40, 0.6 + n * reveal, t, rise=0, t_out=to)
        if t >= QEND + 0.2:
            place(fr, end1, W / 2, 780, QEND + 0.3, t); place(fr, endh, W / 2, 1010, QEND + 0.7, t)
        return fr
    if stills: return [frame_at(x) for x in stills]
    encode(frame_at, total, audio, out)

if __name__ == "__main__":
    spec = json.load(open(sys.argv[1])); out = sys.argv[2]
    {"tech": tech, "quote": quote}[spec["type"]](spec, out)
    print("ok", out)
