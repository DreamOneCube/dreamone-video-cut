#!/usr/bin/env python3
"""夢想一號短影音「綜藝字幕」風格：NG 多、要講不停的直式口播片。

- 每句只留最好的 take（keep），字和字之間的停頓剪到 0.06 秒，最後一句講完就切
- 字幕：jf 金萱拿鐵 ExtraBold 白字粗黑邊、置中偏下（約畫面 60%）
- 強調字：金萱 Heavy、放大、黃色 #F2E92A、陰影，講到時彈一下（課程名稱、活動名稱等重要資訊）
- 頂部標題列：深色半透明長條，金萱 Heavy 斜體，白字＋黃字
- 資訊卡（例：從課程介紹圖裁出來的卡片）放在字幕下方、不擋臉，連續的卡直接換卡
- 三角形 Logo 放在標題列左端當徽章（不和字卡重疊）；整支可加速（字幕先燒再一起加速）
- 全部資訊放在 IG Reels 安全範圍內（IG_SAFE）
- 選用：beauty（磨皮＋氣色）、overlays（全畫面 B-roll 圖）、bgm（無版權背景音樂，講話時自動壓低）

    python styled_short.py --dir <專案> --models <辨識模型> [--ss 0 --t 10 --out test.mp4]

專案資料夾放 styled.json（見 styled.example.json）；字幕內容與 take 選擇由 Claude 讀辨識稿後手寫進 cues。
jf 金萱拿鐵是商用字型，不放進 repo，從 fonts_dir（預設 ~/Library/Fonts）讀取。
"""
import argparse, glob, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
LOGO = os.path.join(SKILL, "assets/logo_triangle.png")
SUB_FONT, EMPH_FONT = "jf-jinxuanlatte-2.0 ExtraBold", "jf-jinxuanlatte-2.0 Heavy"
HEAVY_FILE = "JF-JINXUANLATTE-2.0-HEAVY.OTF"
YELLOW = "&H2AE9F2&"                     # ASS 是 BGR：#F2E92A
W, H, FPS = 1080, 1920, 30
# IG Reels 安全範圍（1080×1920）：上方有 Reels 標題／相機鍵、下方 25% 是帳號名稱與說明文字、
# 右側約 120px 是愛心／留言／分享按鈕。標題、Logo、字幕、字卡都要放在這個範圍內。
IG_SAFE = {"top": 250, "bottom": 480, "left": 60, "right": 140}
SUB_SIZE, EMPH_SIZE = 84, 110
TITLE_H = 118                             # title_png 輸出的高度
LOGO_W = 96                               # Logo 放在標題列左端當徽章，不和字卡、標題字重疊
# 磨皮＋氣色：用膚色做遮罩，只在皮膚上做保邊模糊（眉毛、眼睛、頭髮不動），整體微提亮、偏暖紅
SKIN_MASK = "format=rgba,colorkey=0xC89078:0.20:0.15,alphaextract,format=gray,negate,gblur=sigma=6"
BEAUTY = ("split=3[bo][bs][bm];[bs]smartblur=lr=5:ls=1.0:lt=-30:cr=3:cs=0.6:ct=-20,format=rgba[bsb];"
          f"[bm]{SKIN_MASK}[bmk];[bsb][bmk]alphamerge[bsk];[bo][bsk]overlay,"
          "eq=brightness=0.015:saturation=1.10:gamma=1.04,colorbalance=rm=0.04:gm=-0.01:bm=-0.03:rh=0.01")


def load(d):
    c = json.load(open(os.path.join(d, "styled.json"), encoding="utf-8"))
    c.setdefault("speed", 1.0)
    c["safe"] = {**IG_SAFE, **c.get("safe", {})}
    s = c["safe"]
    c["safe_w"] = W - s["left"] - s["right"]
    c["safe_cx"] = s["left"] + c["safe_w"] // 2
    c.setdefault("title_y", s["top"])
    c.setdefault("card_w", c["safe_w"])
    c.setdefault("card_bottom", s["bottom"])
    c.setdefault("fonts_dir", os.path.expanduser("~/Library/Fonts"))
    c["fonts_dir"] = os.path.expanduser(c["fonts_dir"])
    if "sub_y" not in c:                 # 字幕貼在最高那張字卡上方；沒有字卡就放安全範圍底部
        from PIL import Image
        hs = [Image.open(os.path.join(d, p)).size for p, _, _ in c.get("cards", [])]
        top = H - s["bottom"] - max([h * c["card_w"] / w for w, h in hs], default=0)
        c["sub_y"] = int(top - 60)
    return c


def tighten(c, d, models):
    """每段剪到緊貼著字；字和字之間比講話音量低 10dB、超過 0.1 秒的空檔剪到只剩約 0.06 秒。"""
    import wave
    import numpy as np
    import sherpa_onnx
    a16 = os.path.join(d, "work", "_tighten16k.wav")
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", os.path.join(d, c["audio"]), "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", a16], check=True)
    sv = glob.glob(os.path.join(models, "sherpa-onnx-sense-voice-*"))[0]
    rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=os.path.join(sv, "model.int8.onnx"), tokens=os.path.join(sv, "tokens.txt"), use_itn=True, language="zh")
    w = wave.open(a16)
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    env = 20 * np.log10(np.sqrt(np.convolve(x ** 2, np.ones(320) / 320, "same")[::160]) + 1e-9)   # 10ms
    floor = np.percentile(env, 10)

    def decay(j, lim):
        """字尾的尾音：沿著音量往下走，直到接近底噪；音量開始回升（下一個字）就停。中文字尾音衰減慢，用講話音量 -10dB 當字尾會吃掉「呢、哦、吧、元」"""
        lim = min(lim, len(env) - 1)
        while j < lim and env[j] > floor + 10 and env[j + 1] <= env[j] + 2:
            j += 1
        return j
    out = []
    for a, b in c["keep"]:
        st = rec.create_stream(); st.accept_waveform(16000, x[int(a * 16000):int(b * 16000)]); rec.decode_stream(st)
        toks = [a + t for u, t in zip(st.result.tokens, st.result.timestamps) if u not in "，。？！、 "]
        if not toks:
            out.append((a, b)); continue
        th = np.percentile(env[int(a * 100):int(b * 100)], 80) - 10
        loud = lambda i: env[i] > th
        i = int((toks[0] - 0.05) * 100)                    # 開頭：第一個字的音量起點
        while i > a * 100 and loud(i - 1):
            i -= 1
        start = max(a, i / 100 - 0.04)
        j = int((toks[-1] + 0.15) * 100)                   # 結尾：最後一個字的音量終點（講完就切）
        while j < b * 100 and loud(j):
            j += 1
        end = min(b, decay(j, int(b * 100)) / 100 + 0.05)
        cur = start
        for t0, t1 in zip(toks, toks[1:]):
            lo, hi = int((t0 + 0.12) * 100), int((t1 + 0.08) * 100)
            run, best = None, None
            for k in range(lo, hi):
                if not loud(k):
                    run = k if run is None else run
                    if k - run + 1 >= 10 and (best is None or k - run > best[1] - best[0]):
                        best = (run, k)
                else:
                    run = None
            if best:
                # 下一個字前多留 0.06 秒：m、n 鼻音起頭很小聲，剪太近會被吃掉（魔術 -> 武術）
                c0, c1 = best[0] / 100 + 0.03, best[1] / 100 - 0.06
                c0 = max(c0, decay(best[0], int(c1 * 100) - 8) / 100 + 0.03)
                if c1 - c0 >= 0.08:
                    out.append((round(cur, 3), round(c0, 3))); cur = c1
        out.append((round(cur, 3), round(end, 3)))
    for a0, b0, n_end, n_start in c.get("joins", []):     # 看片後指定要更密的接點
        for i, (p, q) in enumerate(out):
            if p <= a0 <= q and n_end:
                out[i] = (p, n_end)
            if p <= b0 <= q and n_start:
                out[i] = (n_start, out[i][1])
    return [(p, q) for p, q in out if q - p > 0.05]


def remapper(keep):
    def remap(t):
        acc = 0.0
        for a, b in keep:
            if t < a:
                return acc
            if t <= b:
                return acc + t - a
            acc += b - a
        return acc
    return remap


def ts(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def fit(c, text, emph):
    """整行（強調字以彈完後的 108% 計）超過安全範圍寬度就整行縮小。"""
    from PIL import ImageFont
    fd = c["fonts_dir"]
    fs = ImageFont.truetype(os.path.join(fd, "JF-JINXUANLATTE-2.0-EXTRABOLD.OTF"), SUB_SIZE)
    fe = ImageFont.truetype(os.path.join(fd, HEAVY_FILE), EMPH_SIZE)
    width, rest = 0.0, text
    for word in emph:
        if word in rest:
            width += fe.getlength(word) * 1.08
            rest = rest.replace(word, "", 1)
    width += fs.getlength(rest) + 16          # 黑邊
    return min(1.0, (c["safe_w"] - 20) / width)


def line(text, emph, dur_ms, k=1.0):
    """強調字換金萱 Heavy、放大、黃色、陰影，講到時彈一下（可以有好幾個）。k：整行縮放。"""
    for word in sorted(emph, key=text.find, reverse=True):
        i = text.find(word)
        if i < 0:
            continue
        o = max(0, int(dur_ms * i / len(text)) - 60)
        tag = (f"{{\\fn{EMPH_FONT}\\c{YELLOW}\\bord4\\3c&H1A1A1A&\\shad7\\4c&H000000&\\4a&H40&"
               f"\\fscx100\\fscy100\\t({o},{o + 120},\\fscx122\\fscy122)\\t({o + 120},{o + 260},\\fscx108\\fscy108)"
               f"\\fs{round(EMPH_SIZE * k)}}}")
        text = text[:i] + tag + word + f"{{\\r\\fs{round(SUB_SIZE * k)}}}" + text[i + len(word):]
    return (f"{{\\fs{round(SUB_SIZE * k)}}}" if k < 1 else "") + text


def write_ass(c, d, remap, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\n\n"
                "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, "
                "Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
                f"Style: Default,{SUB_FONT},{SUB_SIZE},&H00FFFFFF,&H00141414,&H80000000,0,1,8,4,5,30,30,0\n\n"
                "[Events]\nFormat: Layer, Start, End, Style, Text\n")
        for a, b, text, emph in c["cues"]:
            s, e = remap(a), remap(b)
            f.write(f"Dialogue: 0,{ts(s)},{ts(e)},Default,{{\\pos({c['safe_cx']},{c['sub_y']})}}{line(text, emph, int((e - s) * 1000), fit(c, text, emph))}\n")
    with open(os.path.join(d, f"{c['out_name']}_字幕.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(t for _, _, t, _ in c["cues"]) + "\n")


def title_png(c, path):
    """頂部標題列：深色半透明長條，金萱 Heavy 斜體（水平錯切），白字＋黃字；字太多自動縮小。"""
    from PIL import Image, ImageDraw, ImageFont
    S, size = 2, 82
    bh = 118 * S
    lx = c["safe"]["left"] + 10 + LOGO_W + 30             # Logo 右緣（overlay 在 left+10）再留 30px
    rx = W - c["safe"]["right"]

    def draw(size):
        font = ImageFont.truetype(os.path.join(c["fonts_dir"], HEAVY_FILE), size * S)
        txt = Image.new("RGBA", (W * S, bh), (0, 0, 0, 0))
        dr = ImageDraw.Draw(txt)
        x = (lx + rx) / 2 * S - sum(font.getlength(t) for t, _ in c["title"]) / 2
        for t, col in c["title"]:
            fill = (255, 255, 255, 255) if col == "white" else (242, 233, 42, 255)
            dr.text((x + 5 * S, bh / 2 + 6 * S), t, font=font, fill=(0, 0, 0, 160), anchor="lm")
            dr.text((x, bh / 2), t, font=font, fill=fill, anchor="lm")
            x += font.getlength(t)
        txt = txt.transform(txt.size, Image.AFFINE, (1, 0.18, -0.18 * bh / 2, 0, 1, 0), Image.BICUBIC)
        box = txt.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
        # 量實際畫出來的範圍（斜體錯切、陰影會讓字比 getlength 寬），碰到 Logo 就縮小重畫
        if box and box[2] - box[0] > (rx - lx) * S and size > 44:
            return draw(size - 2)
        if box:                                           # 實際範圍在 lx..rx 之間置中
            dx = ((lx + rx) * S - box[0] - box[2]) / 2
            txt = txt.transform(txt.size, Image.AFFINE, (1, 0, -dx, 0, 1, 0), Image.BICUBIC)
        return txt
    im = Image.new("RGBA", (W * S, bh), (20, 22, 26, 170))
    im.alpha_composite(draw(size))
    im.resize((W, bh // S), Image.LANCZOS).save(path)


def burn(d, models, ss, dur, out):
    c = load(d)
    os.makedirs(os.path.join(d, "work"), exist_ok=True)
    raw = sum(b - a for a, b in c["keep"])
    keep = tighten(c, d, models)
    remap = remapper(keep)
    total, speed = sum(b - a for a, b in keep), c["speed"]
    print(f"剪停頓：{raw:.1f} 秒 -> {total:.1f} 秒（{len(keep)} 段），加速 {speed} 倍後 {total / speed:.1f} 秒")
    ass = os.path.join(d, "work", "styled.ass")
    write_ass(c, d, remap, ass)
    inputs = ["-i", c["src"], "-i", os.path.join(d, c["audio"]), "-loop", "1", "-t", f"{raw + 5:.0f}", "-i", LOGO]
    g = [f"[0:v]select='{'+'.join(f'between(t,{a},{b})' for a, b in keep)}',setpts=N/FRAME_RATE/TB[b0]"]
    base, F, cards = "b0", 0.2, c.get("cards", [])
    if c.get("beauty"):
        g[-1] = g[-1][:-4] + "," + BEAUTY + "[b0]"
    for k, (png, a, b, *opt) in enumerate(c.get("overlays", [])):
        # 全畫面 B-roll：1080×1920 透明 png，或 1080×1920 影片（opt：{"ss": 從第幾秒開始}；
        # 影片照真實速度播放，不跟著整支加速——比賽成績畫面不能被加快）
        S, E = remap(a), remap(b)
        n = inputs.count("-i")
        if png.lower().endswith((".mp4", ".mov")):
            inputs += ["-ss", str((opt[0] if opt else {}).get("ss", 0)), "-t", f"{(E - S) / speed:.3f}", "-i", os.path.join(d, png)]
            pts = f"(PTS-STARTPTS)*{speed}+{S}/TB"
        else:
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{E - S:.3f}", "-i", os.path.join(d, png)]
            pts = f"PTS-STARTPTS+{S}/TB"
        g += [f"[{n}:v]fps={FPS},format=rgba,setpts={pts},fade=in:st={S}:d=0.25:alpha=1,"
              f"fade=out:st={E - 0.25}:d=0.25:alpha=1[ov{k}]",
              f"[{base}][ov{k}]overlay=0:0:eof_action=pass[ob{k}]"]
        base = f"ob{k}"
    for k, (png, a, b) in enumerate(cards):
        S, E = remap(a), remap(b)
        prev_join = k > 0 and abs(remap(cards[k - 1][2]) - S) < 0.05     # 剪輯後緊接：直接換卡
        next_join = k + 1 < len(cards) and abs(remap(cards[k + 1][1]) - E) < 0.05
        fx = ("" if prev_join else f"fade=in:st={S}:d={F}:alpha=1,") + ("" if next_join else f"fade=out:st={E - F}:d={F}:alpha=1,")
        n = inputs.count("-i")
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{E - S:.3f}", "-i", os.path.join(d, png)]
        y = f"H-h-{c['card_bottom']}" + ("" if prev_join else f"+max(0\\,{S}+0.25-t)*240")
        g += [f"[{n}:v]scale={c['card_w']}:-1,format=rgba,setpts=PTS-STARTPTS+{S}/TB,{fx}null[cc{k}]",
              f"[{base}][cc{k}]overlay=x={c['safe_cx']}-w/2:y='{y}':eof_action=pass[cv{k}]"]
        base = f"cv{k}"
    if c.get("title"):
        title = os.path.join(d, "work", "title.png")
        title_png(c, title)
        n = inputs.count("-i")
        inputs += ["-loop", "1", "-t", f"{raw + 5:.0f}", "-i", title]
        g += [f"[{base}][{n}:v]overlay=0:{c['title_y']}[tt]"]
        base = "tt"
    esc = lambda p: p.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    sel = "+".join(f"between(t,{a},{b})" for a, b in keep)
    ly = f"{c['title_y'] + TITLE_H // 2}-h/2" if c.get("title") else str(c["title_y"])
    g += [f"[2:v]scale={LOGO_W}:-1[logo]", f"[{base}][logo]overlay={c['safe']['left'] + 10}:{ly}[lg]",
          f"[lg]subtitles='{esc(ass)}':fontsdir='{esc(c['fonts_dir'])}',format=yuv420p,"
          f"sidedata=mode=delete:type=DISPLAYMATRIX,setpts=PTS/{speed}[v]",
          f"[1:a]aselect='{sel}',asetpts=N/SR/TB,atempo={speed}" + ("[vo]" if c.get("bgm") else "[a]")]
    if c.get("bgm"):                     # 背景音樂：循環到片長、降到人聲下方、講話時再自動壓低、頭尾淡入淡出
        m, L = c["bgm"], total / speed
        r = subprocess.run([FFMPEG, "-hide_banner", "-i", os.path.expanduser(m["file"]), "-af", "ebur128", "-f", "null", "-"],
                           capture_output=True, text=True)
        gain = m.get("lufs", -25) - float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])   # 人聲 -16，音樂約低 9dB（使用者要大聲一點）
        n = inputs.count("-i")
        inputs += ["-stream_loop", "-1", "-i", os.path.expanduser(m["file"])]
        g += [f"[{n}:a]atrim=start={m.get('start', 0)}:duration={L:.3f},asetpts=PTS-STARTPTS,aformat=channel_layouts=mono,"
              f"aresample=48000,volume={gain:.1f}dB,afade=in:d=0.5,afade=out:st={L - 1.2:.3f}:d=1.2[bg]",
              "[vo]aresample=48000,asplit[vo1][vo2]",
              "[bg][vo2]sidechaincompress=threshold=0.05:ratio=3:attack=20:release=400[bgd]",
              "[vo1][bgd]amix=inputs=2:normalize=0:duration=first[a]"]
    out = out or os.path.join(d, f"{c['out_name']}_初稿.mp4")
    subprocess.run([FFMPEG, "-v", "error", "-y", *inputs, "-filter_complex", ";".join(g), "-map", "[v]", "-map", "[a]",
                    "-ss", str(ss), "-t", f"{dur or total / speed - ss:.3f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-r", str(FPS),
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("->", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--models", required=True)
    ap.add_argument("--ss", type=float, default=0)
    ap.add_argument("--t", type=float, default=0)
    ap.add_argument("--out")
    a = ap.parse_args()
    burn(os.path.abspath(a.dir), a.models, a.ss, a.t, a.out)
