import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
import threading
import subprocess
import os
import sys
import shutil
import json
from pathlib import Path
from datetime import datetime
import numpy as np
import hashlib
import secrets
import webbrowser

try:
    from PIL import Image, ImageTk
    PIL_OK = True
except ImportError:
    PIL_OK = False

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    TKDND_OK = True
except ImportError:
    TKDND_OK = False

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

FFMPEG_DIR = r"C:\Users\ajean"
os.environ["PATH"] = FFMPEG_DIR + ";" + os.environ.get("PATH", "")

WORK_DIR     = Path.home() / "VideoClipper"
SOURCE_DIR   = WORK_DIR / "source"
CLIPS_DIR    = WORK_DIR / "clips"
TEMP_DIR     = WORK_DIR / "temp"
THUMBS_DIR   = WORK_DIR / "thumbs"
AUTH_FILE    = WORK_DIR / "users.json"

SETTINGS_DEFAULTS = {
    "whisper_model":  "base",
    "num_clips":      5,
    "clip_duration":  15,
    "vertical":       False,
    "blur_bg":        True,
    "karaoke":        True,
    "lang":           "Auto (FR/EN)",
    "export_path":    str(CLIPS_DIR),
}

# ─────────────────────────────────────────────
#  INIT
# ─────────────────────────────────────────────
def init_dirs():
    for d in [SOURCE_DIR, CLIPS_DIR, TEMP_DIR, THUMBS_DIR]:
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            messagebox.showerror("Erreur dossier", f"Impossible de créer :\n{d}\n\n{e}")
            sys.exit(1)

def check_ffmpeg():  return shutil.which("ffmpeg") is not None
def check_whisper():
    try:
        import whisper; return True
    except ImportError:
        return False
def check_ytdlp():   return shutil.which("yt-dlp") is not None

# ─────────────────────────────────────────────
#  HISTORIQUE (par utilisateur)
# ─────────────────────────────────────────────
def load_history(username: str = "") -> list:
    path = WORK_DIR / f"history_{username}.json" if username else WORK_DIR / "history.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []

def save_history(entries: list, username: str = ""):
    path = WORK_DIR / f"history_{username}.json" if username else WORK_DIR / "history.json"
    try:
        path.write_text(
            json.dumps(entries[-50:], ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
    except Exception:
        pass

def add_history_entry(video_name: str, nb_clips: int, out_dir: Path, moments: list, username: str = ""):
    entries = load_history(username)
    entries.append({
        "date":     datetime.now().strftime("%Y-%m-%d %H:%M"),
        "video":    video_name,
        "nb_clips": nb_clips,
        "out_dir":  str(out_dir),
        "clips":    [
            {"title": m.get("title", ""), "score": m.get("viral_score", 0),
             "start": m.get("start", 0),  "end":   m.get("end", 0)}
            for m in moments
        ]
    })
    save_history(entries, username)

# ─────────────────────────────────────────────
#  PARAMÈTRES (par utilisateur)
# ─────────────────────────────────────────────
def load_settings(username: str) -> dict:
    if not username:
        return dict(SETTINGS_DEFAULTS)
    path = WORK_DIR / f"settings_{username}.json"
    if path.exists():
        try:
            s = json.loads(path.read_text(encoding="utf-8"))
            return {**SETTINGS_DEFAULTS, **s}
        except Exception:
            pass
    return dict(SETTINGS_DEFAULTS)

def save_settings(settings: dict, username: str):
    if not username:
        return
    path = WORK_DIR / f"settings_{username}.json"
    try:
        path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

# ─────────────────────────────────────────────
#  MINIATURES
# ─────────────────────────────────────────────
def extract_thumbnail(video_path: str, timestamp: float, out_path: Path, size=(160, 90)) -> bool:
    try:
        cmd = [
            "ffmpeg", "-y",
            "-ss", str(max(0, timestamp)),
            "-i", str(video_path),
            "-vframes", "1",
            "-vf", f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease,"
                   f"pad={size[0]}:{size[1]}:(ow-iw)/2:(oh-ih)/2:black",
            str(out_path)
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=10)
        return result.returncode == 0 and out_path.exists()
    except Exception:
        return False

def load_ctk_image(path: Path, size=(160, 90)):
    if not PIL_OK or not path.exists():
        return None
    try:
        img = Image.open(path).resize(size, Image.LANCZOS)
        return ctk.CTkImage(light_image=img, dark_image=img, size=size)
    except Exception:
        return None

# ─────────────────────────────────────────────
#  ASS SUBTITLES — MODE KARAOKE ou CLASSIQUE
# ─────────────────────────────────────────────
def seconds_to_ass(t: float) -> str:
    t  = max(0.0, t)
    h  = int(t) // 3600
    m  = (int(t) % 3600) // 60
    s  = int(t) % 60
    cs = int(round((t - int(t)) * 100))
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

def cs_delta(t: float) -> int:
    return max(1, int(round(t * 100)))

def build_ass_karaoke(segments: list, offset: float, vertical: bool = False, karaoke_mode: bool = True) -> str:
    if vertical:
        res_x, res_y, margin_v, font_size = 1080, 1920, 300, 52
    else:
        res_x, res_y, margin_v, font_size = 1920, 1080, 80, 48

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {res_x}
PlayResY: {res_y}
Collisions: Normal
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Impact,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H00000000,-1,0,0,0,100,100,2,0,1,4,2,2,20,20,{margin_v},1
Style: Karaoke,Impact,{font_size},&H0000FFFF,&H0000FFFF,&H00000000,&H00000000,-1,0,0,0,100,100,2,0,1,4,2,2,20,20,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    GROUP_SIZE = 3

    for seg in segments:
        words = seg.get("words", [])
        if not words or not karaoke_mode:
            if not words:
                t_s = seconds_to_ass(seg["start"] - offset)
                t_e = seconds_to_ass(seg["end"]   - offset)
                lines.append(f"Dialogue: 0,{t_s},{t_e},Default,,0,0,0,,{seg['text'].strip().upper()}")
            else:
                for i in range(0, len(words), GROUP_SIZE):
                    group = words[i:i+GROUP_SIZE]
                    t_s = seconds_to_ass(group[0]["start"]  - offset)
                    t_e = seconds_to_ass(group[-1]["end"]   - offset)
                    text = " ".join(w["word"].strip() for w in group).upper()
                    lines.append(f"Dialogue: 0,{t_s},{t_e},Default,,0,0,0,,{text}")
        else:
            for i in range(0, len(words), GROUP_SIZE):
                group = words[i:i+GROUP_SIZE]
                line_start = group[0]["start"] - offset
                line_end   = group[-1]["end"]  - offset
                t_s = seconds_to_ass(line_start)
                t_e = seconds_to_ass(line_end)
                karaoke_text = ""
                prev_end = line_start
                for w in group:
                    w_start = w["start"] - offset
                    w_end   = w["end"]   - offset
                    gap = w_start - prev_end
                    if gap > 0.01:
                        karaoke_text += f"{{\\k{cs_delta(gap)}}}"
                    duration = max(0.01, w_end - w_start)
                    karaoke_text += f"{{\\kf{cs_delta(duration)}}}{w['word'].strip().upper()} "
                    prev_end = w_end
                lines.append(f"Dialogue: 0,{t_s},{t_e},Default,,0,0,0,,{karaoke_text.rstrip()}")

    return header + "\n".join(lines) + "\n"

# ─────────────────────────────────────────────
#  ANALYSE AUDIO
# ─────────────────────────────────────────────
def compute_audio_features(audio: np.ndarray, start: float, end: float, sr: int = 16000):
    """(mean_rms, peak_ratio, volatility) from a pre-loaded PCM float32 array."""
    s = int(start * sr)
    e = int(end   * sr)
    seg = audio[max(0, s):min(len(audio), e)]
    if len(seg) == 0:
        return 0.0, 0.0, 0.0
    chunk = sr // 2  # 0.5-second chunks
    chunks = [seg[i:i + chunk] for i in range(0, len(seg) - chunk, chunk)]
    if not chunks:
        rms = float(np.sqrt(np.mean(seg ** 2)))
        return rms, float(np.max(np.abs(seg)) / 32768.0), 0.0
    rms_c = np.array([np.sqrt(np.mean(c ** 2)) for c in chunks])
    return float(np.mean(rms_c)), float(np.max(np.abs(seg)) / 32768.0), float(np.std(rms_c))


def get_all_scene_changes(video_path: str, threshold: float = 0.35) -> list:
    """Return timestamps of visual cuts (fast: keyframes only via -skip_frame noref)."""
    try:
        cmd = [
            "ffmpeg", "-skip_frame", "noref",
            "-i", str(video_path),
            "-vf", f"select=gt(scene\\,{threshold}),showinfo",
            "-vsync", "vfr", "-an", "-f", "null", "-"
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        times = []
        for line in result.stderr.splitlines():
            if "pts_time:" in line:
                try:
                    times.append(float(line.split("pts_time:")[1].split()[0]))
                except Exception:
                    pass
        return times
    except Exception:
        return []

# ─────────────────────────────────────────────
#  SCORING MULTILINGUE FR + EN
# ─────────────────────────────────────────────
VIRAL_KEYWORDS_FR = [
    # Émotions fortes
    ("incroyable", 2.5), ("fou", 2.0), ("choquant", 2.0), ("jamais vu", 2.5),
    ("impossible", 1.5), ("victoire", 1.5), ("gagné", 1.5), ("perdu", 1.5),
    ("dingue", 1.5), ("putain", 2.0), ("wtf", 2.0), ("omg", 2.0),
    ("oh mon dieu", 1.5), ("wow", 1.0), ("crazy", 1.5), ("insane", 1.5),
    ("scandale", 2.0), ("inimaginable", 2.0), ("hallucinant", 2.0),
    ("explosif", 1.5), ("surréaliste", 1.5), ("délire", 1.5),
    # Hooks narratifs / révélations
    ("attendez", 2.0), ("regardez", 1.5), ("mais là", 2.0), ("et là", 1.5),
    ("c'est là que", 2.0), ("vous allez voir", 2.0), ("croyez-moi", 1.5),
    ("je vous jure", 2.0), ("sérieusement", 1.0), ("franchement", 1.0),
    # Superlatifs / records
    ("jamais de ma vie", 3.0), ("de toute ma vie", 2.5), ("le meilleur", 1.5),
    ("le pire", 1.5), ("historique", 2.0), ("record", 1.5), ("exceptionnel", 1.5),
    # Tension / contraste
    ("mais non", 1.5), ("pourtant", 1.0), ("sauf que", 1.5),
    ("alors que", 1.0), ("au contraire", 1.0), ("et soudain", 2.0),
    # Engagement direct
    ("vous savez quoi", 2.0), ("devinez quoi", 2.0), ("la vérité", 1.5),
    ("enfin", 1.0), ("exactement", 1.0), ("évidemment", 1.0),
]

VIRAL_KEYWORDS_EN = [
    # Strong emotions
    ("incredible", 2.5), ("unbelievable", 2.5), ("insane", 2.0), ("crazy", 2.0),
    ("shocking", 2.0), ("never seen", 2.0), ("impossible", 1.5), ("victory", 1.5),
    ("won", 1.5), ("lost", 1.5), ("wtf", 2.0), ("omg", 2.0),
    ("oh my god", 1.5), ("wow", 1.0), ("legendary", 2.0), ("epic", 1.5),
    ("viral", 1.5), ("mind-blowing", 2.0), ("no way", 2.0), ("are you kidding", 2.0),
    ("absolutely", 1.0), ("literally", 1.0), ("devastating", 1.5), ("destroyed", 1.5),
    # Narrative hooks / reveals
    ("wait wait", 2.5), ("hold on", 1.5), ("look at this", 2.0), ("watch this", 2.0),
    ("did you see", 2.0), ("right there", 1.5), ("believe me", 1.5),
    ("i'm telling you", 1.5), ("seriously", 1.0), ("honestly", 1.0),
    # Superlatives / records
    ("never in my life", 3.0), ("greatest of all time", 2.5), ("best ever", 2.0),
    ("worst ever", 2.0), ("historic", 2.0), ("record breaking", 2.0), ("perfect", 1.5),
    # Tension / contrast
    ("but wait", 2.0), ("however", 1.0), ("plot twist", 3.0),
    ("suddenly", 1.5), ("out of nowhere", 2.0), ("all of a sudden", 2.0),
    # Direct engagement
    ("you know what", 2.0), ("guess what", 2.0), ("the truth is", 1.5),
    ("finally", 1.0), ("exactly", 1.0), ("obviously", 1.0),
]

EMOTION_PATTERNS = [("!!!", 3.0), ("!!", 2.0), ("???", 2.5), ("??", 1.5)]

TITLE_TEMPLATES_FR = {
    "incroyable": "Moment incroyable", "fou": "C'est complètement fou",
    "choquant": "Moment choquant", "jamais vu": "Jamais vu ça",
    "impossible": "L'impossible se produit", "victoire": "La victoire épique",
    "gagné": "Il a gagné", "perdu": "La défaite terrible",
    "dingue": "Moment dingue", "putain": "Réaction explosive",
    "wtf": "WTF moment", "omg": "OMG moment", "oh mon dieu": "Oh mon dieu...",
    "wow": "Wow, regarde ça", "crazy": "Moment de folie", "insane": "C'est insane",
    "scandale": "Le scandale éclate", "hallucinant": "Hallucinant !",
}

TITLE_TEMPLATES_EN = {
    "incredible": "Incredible moment", "unbelievable": "You won't believe this",
    "insane": "This is insane", "crazy": "Crazy moment",
    "shocking": "Shocking moment", "never seen": "Never seen before",
    "impossible": "The impossible happens", "victory": "Epic victory",
    "won": "He won it all", "lost": "Devastating loss",
    "wtf": "WTF moment", "omg": "OMG moment", "oh my god": "Oh my god...",
    "wow": "Wow, watch this", "legendary": "Legendary play", "epic": "Epic moment",
    "no way": "No way this happened", "mind-blowing": "Mind blowing",
}

def detect_language(text: str) -> str:
    t = text.lower()
    fr_hits = sum(1 for kw, _ in VIRAL_KEYWORDS_FR if kw in t)
    en_hits = sum(1 for kw, _ in VIRAL_KEYWORDS_EN if kw in t)
    fr_hits += sum(2 for w in ["le", "la", "les", "de", "du", "des", "un", "une",
                                "et", "est", "il", "elle", "je", "tu", "nous", "vous"] if f" {w} " in t)
    return "fr" if fr_hits >= en_hits else "en"

def score_segment(text: str, lang: str = "auto") -> float:
    text_low = text.lower()
    if lang == "auto":
        lang = detect_language(text)
    keywords = VIRAL_KEYWORDS_FR if lang == "fr" else VIRAL_KEYWORDS_EN
    score = 0.0
    for keyword, weight in keywords:
        count = text_low.count(keyword)
        if count > 0:
            score += weight * min(count, 2)
    for pattern, weight in EMOTION_PATTERNS:
        if pattern in text:
            score += weight
    score += text.count("!") * 0.5
    score += text.count("?") * 0.4
    words = text.split()
    wc = len(words)
    if 15 <= wc <= 50:   score += 2.0
    elif 10 <= wc <= 60: score += 1.0
    elif wc < 5:         score -= 2.0
    upper_ratio = sum(1 for c in text if c.isupper()) / max(len(text), 1)
    if upper_ratio > 0.3: score += 1.5
    # Phrases interrogatives (engagement direct avec le spectateur)
    q_fr = ["pourquoi", "comment", "qu'est", "quand", "qui est", "c'est quoi"]
    q_en = ["what", "why", "how", "who", "when", "where", "did you"]
    if any(w in text_low for w in (q_fr if lang == "fr" else q_en)):
        score += 0.8
    # Répétition de mots (emphase : "non non non", "attendez attendez")
    if wc >= 4:
        freq = {}
        for w in words:
            k = w.lower().strip(".,!?")
            if len(k) > 2:
                freq[k] = freq.get(k, 0) + 1
        if freq and max(freq.values()) >= 3:
            score += 1.5
    return max(0.0, score)

def normalize_score(score: float, max_score: float) -> int:
    if max_score == 0: return 50
    return int(max(20, min(99, (score / max_score) * 100)))

def generate_clip_title(text: str, index: int, lang: str = "auto") -> str:
    text_low = text.lower()
    if lang == "auto":
        lang = detect_language(text)
    templates = TITLE_TEMPLATES_FR if lang == "fr" else TITLE_TEMPLATES_EN
    for keyword, title in templates.items():
        if keyword in text_low:
            return title
    words = text.strip().split()
    if len(words) >= 5:
        candidate = " ".join(words[:6])
        if len(candidate) < 60:
            return candidate.capitalize()
    return f"Clip #{index + 1} — Viral moment" if lang == "en" else f"Clip #{index + 1} — Moment viral"

def generate_clip_description(text: str, title: str, lang: str = "fr") -> str:
    if lang == "en":
        hashtags = "#shorts #viral #clip #fyp #foryou"
    else:
        hashtags = "#shorts #viral #clip #fyp #pourtoi"
    return f"{title}\n\n{text[:200]}\n\n{hashtags}"

def find_best_moments(transcript, video_path, num_clips=5, clip_duration=15,
                      audio_array=None, scene_changes=None):
    if not transcript:
        return []

    sr = 16000
    full_text = " ".join(s["text"] for s in transcript)
    lang      = detect_language(full_text)

    windows = []
    step = 2
    for i in range(0, len(transcript), step):
        start_idx  = max(0, i - 1)
        end_idx    = min(len(transcript), i + int(clip_duration / 2))
        start_time = transcript[start_idx]["start"]
        end_time   = transcript[end_idx - 1]["end"]
        if end_time - start_time < clip_duration * 0.5:
            continue

        segs         = transcript[start_idx:end_idx]
        segment_text = " ".join(s["text"] for s in segs)
        text_score   = score_segment(segment_text, lang)

        # Audio features from pre-loaded array (fast, no subprocess per window)
        if audio_array is not None and len(audio_array) > 0:
            mean_rms, peak_ratio, volatility = compute_audio_features(
                audio_array, start_time, end_time, sr)
        else:
            mean_rms = peak_ratio = volatility = 0.0

        emotion_count = sum(segment_text.count(p[0]) for p in EMOTION_PATTERNS)
        drama = emotion_count * 0.5 + (1 if "!" in segment_text else 0)

        # Speech rate (mots/seconde — plus vite = plus intense)
        total_words = sum(len(s["text"].split()) for s in segs)
        total_dur   = sum(max(0.0, s["end"] - s["start"]) for s in segs)
        speech_rate = total_words / total_dur if total_dur > 0 else 0.0

        # Densité de changements de scène dans cette fenêtre
        sc_count = sum(1 for t in (scene_changes or []) if start_time <= t <= end_time)
        sc_density = sc_count / max(1.0, end_time - start_time)

        windows.append({
            "start": start_time, "end": end_time, "text": segment_text,
            "text_score":   text_score,  "energy":       mean_rms,
            "peak_ratio":   peak_ratio,  "drama":        drama,
            "volatility":   volatility,  "speech_rate":  speech_rate,
            "sc_density":   sc_density,
            "segments": segs, "lang": lang,
        })

    if not windows:
        return []

    def norm(values):
        mn, mx = min(values), max(values)
        if mx == mn:
            return [0.5] * len(values)
        return [(v - mn) / (mx - mn) for v in values]

    ts = norm([w["text_score"]  for w in windows])
    en = norm([w["energy"]      for w in windows])
    pr = norm([w["peak_ratio"]  for w in windows])
    dr = norm([w["drama"]       for w in windows])
    vo = norm([w["volatility"]  for w in windows])
    sp = norm([w["speech_rate"] for w in windows])
    sc = norm([w["sc_density"]  for w in windows])

    for i, w in enumerate(windows):
        # Pondération :
        # text  35 % — mots-clés viraux, questions, répétition, ponctuation
        # volat 20 % — pics audio (excitation, réactions)
        # energy15 % — niveau sonore moyen
        # peak  10 % — ratio pic absolu
        # speech10 % — débit de parole (émotion)
        # scene  5 % — changements visuels
        # drama  5 % — motifs d'émotion bruts
        w["score"] = (ts[i]*0.35 + vo[i]*0.20 + en[i]*0.15 +
                      pr[i]*0.10 + sp[i]*0.10 + sc[i]*0.05 + dr[i]*0.05)

    max_score = max(w["score"] for w in windows)

    # Suppression non-maximale : on prend le meilleur, on supprime les overlaps, on répète.
    # Évite d'avoir plusieurs clips qui se chevauchent sur le même moment fort.
    sorted_wins = sorted(windows, key=lambda w: w["score"], reverse=True)
    selected    = []
    for candidate in sorted_wins:
        if len(selected) >= num_clips:
            break
        c_dur = candidate["end"] - candidate["start"]
        overlap = any(
            min(candidate["end"], s["end"]) - max(candidate["start"], s["start"]) >
            0.4 * min(c_dur, s["end"] - s["start"])
            for s in selected
        )
        if not overlap:
            selected.append(candidate)

    selected = sorted(selected, key=lambda w: w["start"])

    result = []
    for i, window in enumerate(selected):
        viral_score = normalize_score(window["score"], max_score)
        title = generate_clip_title(window["text"], i, lang)
        desc  = generate_clip_description(window["text"], title, lang)
        result.append({
            "start": window["start"], "end": window["end"],
            "viral_score": viral_score, "title": title,
            "description": desc, "text": window["text"],
            "segments": window["segments"], "lang": lang,
        })
    return result

# ═══════════════════════════════════════════════════════════
#  AUTHENTIFICATION
# ═══════════════════════════════════════════════════════════
def _hash_password(password: str, salt: bytes = None):
    if salt is None:
        salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return salt.hex(), dk.hex()

def _load_users() -> list:
    if AUTH_FILE.exists():
        try:
            return json.loads(AUTH_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []

def _save_users(users: list):
    AUTH_FILE.write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")

def register_user(username: str, password: str):
    if len(username) < 3:
        return False, "Le nom d'utilisateur doit faire au moins 3 caractères."
    users = _load_users()
    if any(u["username"].lower() == username.lower() for u in users):
        return False, "Ce nom d'utilisateur est déjà pris."
    salt_hex, hash_hex = _hash_password(password)
    users.append({"username": username, "salt": salt_hex, "password_hash": hash_hex})
    _save_users(users)
    return True, ""

def authenticate_user(username: str, password: str):
    users = _load_users()
    user = next((u for u in users if u["username"].lower() == username.lower()), None)
    if not user:
        return False, "Nom d'utilisateur introuvable."
    salt = bytes.fromhex(user["salt"])
    _, hash_hex = _hash_password(password, salt)
    if hash_hex == user["password_hash"]:
        return True, ""
    return False, "Mot de passe incorrect."


# ═══════════════════════════════════════════════════════════
#  FENÊTRE CONNEXION / INSCRIPTION
# ═══════════════════════════════════════════════════════════
class LoginWindow(ctk.CTkToplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("🎬 ClipFactory Pro")
        self.resizable(False, False)
        self.configure(fg_color="#0a0a0f")
        self._mode = "login"
        self._build_ui()
        self.update_idletasks()
        w, h = 420, 530
        x = (self.winfo_screenwidth()  - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.lift()
        self.focus_force()
        self.protocol("WM_DELETE_WINDOW", master.destroy)

    def _set_size(self, w, h):
        self.geometry(f"{w}x{h}")

    def _build_ui(self):
        ctk.CTkLabel(self, text="🎬 ClipFactory Pro",
                     font=ctk.CTkFont(size=28, weight="bold"),
                     text_color="#FFD700").pack(pady=(40, 4))
        ctk.CTkLabel(self, text="Créateur de clips viraux automatisé",
                     font=ctk.CTkFont(size=11), text_color="#666").pack(pady=(0, 24))

        card = ctk.CTkFrame(self, fg_color="#12121a", corner_radius=16)
        card.pack(fill="x", padx=40)

        tab_row = ctk.CTkFrame(card, fg_color="transparent")
        tab_row.pack(fill="x", padx=20, pady=(20, 16))

        self.btn_tab_login = ctk.CTkButton(
            tab_row, text="Connexion", width=140, height=36,
            corner_radius=8, fg_color="#FFD700", text_color="#000",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self._switch_mode("login"))
        self.btn_tab_login.pack(side="left", padx=(0, 4))

        self.btn_tab_reg = ctk.CTkButton(
            tab_row, text="Inscription", width=140, height=36,
            corner_radius=8, fg_color="#1e1e2e", text_color="#aaa",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self._switch_mode("register"))
        self.btn_tab_reg.pack(side="left")

        fields = ctk.CTkFrame(card, fg_color="transparent")
        fields.pack(fill="x", padx=20)

        ctk.CTkLabel(fields, text="Nom d'utilisateur",
                     font=ctk.CTkFont(size=10), text_color="#888").pack(fill="x", pady=(0, 4))
        self.entry_user = ctk.CTkEntry(
            fields, placeholder_text="Votre nom d'utilisateur...",
            font=ctk.CTkFont(size=12), fg_color="#1a1a2e",
            text_color="#fff", border_color="#1e1e2e", height=38)
        self.entry_user.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(fields, text="Mot de passe",
                     font=ctk.CTkFont(size=10), text_color="#888").pack(fill="x", pady=(0, 4))
        pw_row = ctk.CTkFrame(fields, fg_color="transparent")
        pw_row.pack(fill="x", pady=(0, 12))
        self.entry_pw = ctk.CTkEntry(
            pw_row, placeholder_text="Mot de passe...", show="•",
            font=ctk.CTkFont(size=12), fg_color="#1a1a2e",
            text_color="#fff", border_color="#1e1e2e", height=38)
        self.entry_pw.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(
            pw_row, text="👁", width=38, height=38,
            fg_color="#1e1e2e", text_color="#aaa",
            command=self._toggle_show_pw).pack(side="left", padx=(4, 0))

        self.lbl_confirm = ctk.CTkLabel(fields, text="Confirmer le mot de passe",
                                         font=ctk.CTkFont(size=10), text_color="#888")
        self.entry_confirm = ctk.CTkEntry(
            fields, placeholder_text="Répétez le mot de passe...", show="•",
            font=ctk.CTkFont(size=12), fg_color="#1a1a2e",
            text_color="#fff", border_color="#1e1e2e", height=38)

        self.lbl_error = ctk.CTkLabel(
            fields, text="", font=ctk.CTkFont(size=10),
            text_color="#ef4444", wraplength=300)
        self.lbl_error.pack(fill="x", pady=(0, 8))

        self.btn_submit = ctk.CTkButton(
            card, text="Se connecter", height=44, corner_radius=10,
            fg_color="#FFD700", text_color="#000",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._submit)
        self.btn_submit.pack(fill="x", padx=20, pady=(0, 20))

        self.bind("<Return>", lambda _: self._submit())
        self.entry_user.focus()

    def _switch_mode(self, mode):
        self._mode = mode
        self.lbl_error.configure(text="")
        if mode == "login":
            self.btn_tab_login.configure(fg_color="#FFD700", text_color="#000")
            self.btn_tab_reg.configure(fg_color="#1e1e2e", text_color="#aaa")
            self.lbl_confirm.pack_forget()
            self.entry_confirm.pack_forget()
            self.btn_submit.configure(text="Se connecter")
            self._set_size(420, 530)
        else:
            self.btn_tab_login.configure(fg_color="#1e1e2e", text_color="#aaa")
            self.btn_tab_reg.configure(fg_color="#FFD700", text_color="#000")
            self.lbl_error.pack_forget()
            self.lbl_confirm.pack(fill="x", pady=(0, 4))
            self.entry_confirm.pack(fill="x", pady=(0, 12))
            self.lbl_error.pack(fill="x", pady=(0, 8))
            self.btn_submit.configure(text="S'inscrire")
            self._set_size(420, 595)

    def _toggle_show_pw(self):
        show = "" if self.entry_pw.cget("show") == "•" else "•"
        self.entry_pw.configure(show=show)
        self.entry_confirm.configure(show=show)

    def _submit(self):
        try:
            username = self.entry_user.get().strip()
            password = self.entry_pw.get()
            if not username or not password:
                self.lbl_error.configure(text="Veuillez remplir tous les champs.")
                return
            if self._mode == "login":
                ok, msg = authenticate_user(username, password)
                if ok:
                    self._launch_app(username)
                else:
                    self.lbl_error.configure(text=msg)
            else:
                if len(password) < 6:
                    self.lbl_error.configure(text="Le mot de passe doit faire au moins 6 caractères.")
                    return
                if password != self.entry_confirm.get():
                    self.lbl_error.configure(text="Les mots de passe ne correspondent pas.")
                    return
                ok, msg = register_user(username, password)
                if ok:
                    self._launch_app(username)
                else:
                    self.lbl_error.configure(text=msg)
        except Exception as e:
            self.lbl_error.configure(text=f"Erreur : {e}")

    def _launch_app(self, username: str):
        try:
            self.withdraw()
            app = VideoClipperPro(self.master, current_user=username)
            app.protocol("WM_DELETE_WINDOW",
                         lambda: (app._save_settings(), app.destroy(), self.master.destroy()))
            app.after(100, lambda: (app.lift(), app.focus_force()))
        except Exception as e:
            self.deiconify()
            self.lbl_error.configure(text=f"Erreur au lancement : {e}")


# ═══════════════════════════════════════════════════════════
#  FENÊTRE HISTORIQUE
# ═══════════════════════════════════════════════════════════
class HistoryWindow(ctk.CTkToplevel):
    def __init__(self, parent, username: str = ""):
        super().__init__(parent)
        self.title("📋 Historique des sessions")
        self.geometry("700x500")
        self.configure(fg_color="#0a0a0f")
        self._username = username
        self.grab_set()

        ctk.CTkLabel(
            self, text="📋 Historique des sessions",
            font=ctk.CTkFont(size=16, weight="bold"), text_color="#FFD700"
        ).pack(pady=(16, 8))

        entries = load_history(username)

        if not entries:
            ctk.CTkLabel(
                self, text="Aucune session enregistrée.",
                font=ctk.CTkFont(size=12), text_color="#666"
            ).pack(expand=True)
            ctk.CTkButton(
                self, text="🗑️ Effacer l'historique", height=32,
                fg_color="#2a1a1a", text_color="#ef4444",
                font=ctk.CTkFont(size=11),
                command=self._clear_history
            ).pack(pady=(0, 12))
            return

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=16, pady=8)

        for entry in reversed(entries):
            card = ctk.CTkFrame(scroll, fg_color="#12121a", corner_radius=10,
                                border_color="#1e1e2e", border_width=1)
            card.pack(fill="x", pady=5)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=12, pady=(10, 4))

            ctk.CTkLabel(
                top, text=f"🎬 {entry.get('video','?')[:40]}",
                font=ctk.CTkFont(size=11, weight="bold"), text_color="#fff"
            ).pack(side="left")

            ctk.CTkLabel(
                top, text=entry.get("date", ""),
                font=ctk.CTkFont(size=10), text_color="#666"
            ).pack(side="right")

            ctk.CTkLabel(
                card, text=f"  {entry.get('nb_clips', 0)} clip(s) créé(s)",
                font=ctk.CTkFont(size=10), text_color="#aaa"
            ).pack(fill="x", padx=12)

            out_dir = entry.get("out_dir", "")
            btn_row = ctk.CTkFrame(card, fg_color="transparent")
            btn_row.pack(fill="x", padx=12, pady=(4, 10))

            ctk.CTkLabel(
                btn_row, text=out_dir[:55],
                font=ctk.CTkFont(size=9), text_color="#444"
            ).pack(side="left")

            if out_dir and Path(out_dir).exists():
                ctk.CTkButton(
                    btn_row, text="📂 Ouvrir", width=80, height=24,
                    fg_color="#1e3a5f", text_color="#60a5fa",
                    font=ctk.CTkFont(size=10),
                    command=lambda d=out_dir: os.startfile(d)
                ).pack(side="right")

        ctk.CTkButton(
            self, text="🗑️ Effacer l'historique", height=32,
            fg_color="#2a1a1a", text_color="#ef4444",
            font=ctk.CTkFont(size=11),
            command=self._clear_history
        ).pack(pady=(0, 12))

    def _clear_history(self):
        if messagebox.askyesno("Confirmer", "Effacer tout l'historique ?"):
            save_history([], self._username)
            self.destroy()


# ═══════════════════════════════════════════════════════════
#  INTERFACE PRINCIPALE
# ═══════════════════════════════════════════════════════════
class VideoClipperPro(ctk.CTkToplevel):
    def __init__(self, master=None, current_user: str = ""):
        super().__init__(master)
        self.title("🎬 ClipFactory Pro")
        self.geometry("1360x920")
        self.minsize(1100, 780)
        self.configure(fg_color="#0a0a0f")

        self.current_user   = current_user
        self.video_path     = None
        self.transcript     = []
        self.moments        = []
        self.clip_vars      = []
        self.processing     = False
        self.thumb_images   = {}
        self._cancel_event  = threading.Event()
        self._whisper_model = None
        self._whisper_name  = None
        self._settings      = load_settings(current_user)

        self._check_dependencies()
        self._build_ui()
        self._apply_settings()

    def _check_dependencies(self):
        errors = []
        if not check_ffmpeg():   errors.append("❌ ffmpeg introuvable.")
        if not check_whisper():  errors.append("❌ openai-whisper non installé.\nLance : pip install openai-whisper")
        if not PIL_OK:           errors.append("⚠️ Pillow non installé — miniatures désactivées.\nLance : pip install Pillow")
        if errors:
            messagebox.showwarning("Dépendances", "\n\n".join(errors))

    # ══════════════════════════════════════════════
    #  PARAMÈTRES
    # ══════════════════════════════════════════════
    def _apply_settings(self):
        s = self._settings
        self.whisper_var.set(s["whisper_model"])
        self.slider_clips.set(s["num_clips"])
        self.lbl_clips_val.configure(text=f"{int(s['num_clips'])} clips")
        self.slider_dur.set(s["clip_duration"])
        self.lbl_dur_val.configure(text=f"{int(s['clip_duration'])} sec")
        self.vertical_var.set(s["vertical"])
        self.blur_bg_var.set(s.get("blur_bg", True))
        self.karaoke_var.set(s["karaoke"])
        self.lang_var.set(s["lang"])
        self.export_path.set(s["export_path"])

    def _save_settings(self):
        save_settings({
            "whisper_model":  self.whisper_var.get(),
            "num_clips":      int(self.slider_clips.get()),
            "clip_duration":  int(self.slider_dur.get()),
            "vertical":       self.vertical_var.get(),
            "blur_bg":        self.blur_bg_var.get(),
            "karaoke":        self.karaoke_var.get(),
            "lang":           self.lang_var.get(),
            "export_path":    self.export_path.get(),
        }, self.current_user)

    # ══════════════════════════════════════════════
    #  BUILD UI
    # ══════════════════════════════════════════════
    def _build_ui(self):
        # ── HEADER
        hdr = ctk.CTkFrame(self, fg_color="#12121a", corner_radius=0, height=72)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        left_hdr = ctk.CTkFrame(hdr, fg_color="transparent")
        left_hdr.pack(side="left", padx=24, fill="y")
        ctk.CTkLabel(left_hdr, text="🎬 ClipFactory Pro",
                     font=ctk.CTkFont(size=24, weight="bold"), text_color="#FFD700").pack(side="left")
        ctk.CTkLabel(left_hdr, text="Créateur de clips viraux automatisé",
                     font=ctk.CTkFont(size=11), text_color="#888").pack(side="left", padx=16)

        right_hdr = ctk.CTkFrame(hdr, fg_color="transparent")
        right_hdr.pack(side="right", padx=24, fill="y")

        ctk.CTkButton(
            right_hdr, text="📋 Historique", width=110, height=30,
            fg_color="#1e1e2e", text_color="#aaa",
            font=ctk.CTkFont(size=10),
            command=self._open_history
        ).pack(side="left", padx=4)

        if self.current_user:
            ctk.CTkLabel(
                right_hdr, text=f"👤 {self.current_user}",
                font=ctk.CTkFont(size=10), text_color="#aaa"
            ).pack(side="left", padx=8)

        ctk.CTkButton(
            right_hdr, text="🚪 Déconnexion", width=110, height=30,
            fg_color="#2a1a1a", text_color="#ef4444",
            font=ctk.CTkFont(size=10),
            command=self._logout
        ).pack(side="left", padx=4)

        self.status_label = ctk.CTkLabel(right_hdr, text="🟢 Prêt",
                                          font=ctk.CTkFont(size=11), text_color="#10b981")
        self.status_label.pack(side="left", padx=8)

        self.progress_bar = ctk.CTkProgressBar(right_hdr, width=200, height=6,
                                                progress_color="#FFD700", fg_color="#1e1e2e")
        self.progress_bar.pack(side="left", padx=8)
        self.progress_bar.set(0)

        # ── MAIN
        main = ctk.CTkFrame(self, fg_color="#0a0a0f")
        main.pack(fill="both", expand=True)

        # ── SIDEBAR
        sidebar = ctk.CTkFrame(main, fg_color="#0d0d15", width=400)
        sidebar.pack(side="left", fill="both")
        sidebar.pack_propagate(False)

        scroll = ctk.CTkScrollableFrame(sidebar, fg_color="transparent",
                                         scrollbar_button_color="#1e1e2e",
                                         scrollbar_button_hover_color="#2a2a3a")
        scroll.pack(fill="both", expand=True, padx=8, pady=8)

        # SOURCE
        self._section(scroll, "📹 Source vidéo")
        self.source_mode = tk.StringVar(value="file")

        tabs = ctk.CTkFrame(scroll, fg_color="transparent")
        tabs.pack(fill="x", padx=12, pady=(0, 8))
        self.btn_tab_file = ctk.CTkButton(tabs, text="📁 Fichier", width=100, height=32,
            corner_radius=6, fg_color="#FFD700", text_color="#000",
            font=ctk.CTkFont(size=10, weight="bold"),
            command=lambda: self._switch_source("file"))
        self.btn_tab_file.pack(side="left", padx=4)
        self.btn_tab_url = ctk.CTkButton(tabs, text="🌐 URL", width=100, height=32,
            corner_radius=6, fg_color="#1e1e2e", text_color="#aaa",
            font=ctk.CTkFont(size=10, weight="bold"),
            command=lambda: self._switch_source("url"))
        self.btn_tab_url.pack(side="left", padx=4)

        # FILE FRAME
        self.file_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.file_frame.pack(fill="x", padx=12)
        ctk.CTkButton(self.file_frame, text="Sélectionner fichier", height=36,
            corner_radius=8, fg_color="#1e3a5f", text_color="#60a5fa",
            font=ctk.CTkFont(size=11), command=self._browse_file).pack(fill="x", pady=4)
        self.lbl_file = ctk.CTkLabel(self.file_frame, text="Aucun fichier",
                                      font=ctk.CTkFont(size=10), text_color="#666")
        self.lbl_file.pack(fill="x", padx=4, pady=(2, 0))

        if TKDND_OK:
            self.file_frame.drop_target_register(DND_FILES)
            self.file_frame.dnd_bind("<<Drop>>", self._on_drop)
            ctk.CTkLabel(self.file_frame, text="💡 ou glissez-déposez une vidéo ici",
                         font=ctk.CTkFont(size=9), text_color="#444").pack(fill="x", padx=4, pady=(2, 0))

        # URL FRAME
        self.url_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        self.entry_url = ctk.CTkEntry(self.url_frame, placeholder_text="https://youtu.be/...",
            font=ctk.CTkFont(size=11), fg_color="#1a1a2e", text_color="#fff", border_color="#1e1e2e")
        self.entry_url.pack(fill="x", pady=(0, 4))

        qual_row = ctk.CTkFrame(self.url_frame, fg_color="transparent")
        qual_row.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(qual_row, text="Qualité :", font=ctk.CTkFont(size=10), text_color="#888").pack(side="left")
        self.quality_var = tk.StringVar(value="720p (rapide)")
        ctk.CTkComboBox(qual_row, variable=self.quality_var,
            values=["480p (très rapide)", "720p (rapide)", "1080p (lent)", "Meilleure dispo"],
            state="readonly", fg_color="#1a1a2e", text_color="#fff",
            button_color="#FFD700", border_color="#1e1e2e", width=185
        ).pack(side="left", padx=6)

        self.btn_load_url = ctk.CTkButton(self.url_frame, text="⬇️ Télécharger la vidéo", height=36,
            corner_radius=8, fg_color="#1e3a5f", text_color="#60a5fa",
            font=ctk.CTkFont(size=11), command=self._download_video)
        self.btn_load_url.pack(fill="x", pady=4)

        self._divider(scroll)

        # EXPORT FOLDER
        self._section(scroll, "📂 Dossier d'export")
        self.export_path = tk.StringVar(value=str(CLIPS_DIR))
        export_row = ctk.CTkFrame(scroll, fg_color="transparent")
        export_row.pack(fill="x", padx=12, pady=(0, 4))
        self.lbl_export = ctk.CTkLabel(export_row, textvariable=self.export_path,
            font=ctk.CTkFont(size=9), text_color="#666", wraplength=280, justify="left")
        self.lbl_export.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(export_row, text="📁", width=32, height=28,
            fg_color="#1e1e2e", text_color="#FFD700",
            command=self._choose_export_folder).pack(side="right")

        self._divider(scroll)

        # WHISPER
        self._section(scroll, "🤖 Modèle Whisper")

        lang_row = ctk.CTkFrame(scroll, fg_color="transparent")
        lang_row.pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(lang_row, text="Langue :", font=ctk.CTkFont(size=10), text_color="#888").pack(side="left")
        self.lang_var = tk.StringVar(value="Auto (FR/EN)")
        ctk.CTkComboBox(lang_row, variable=self.lang_var,
            values=["Auto (FR/EN)", "Français", "Anglais"],
            state="readonly", fg_color="#1a1a2e", text_color="#fff",
            button_color="#FFD700", border_color="#1e1e2e", width=160
        ).pack(side="left", padx=6)

        self.whisper_var = tk.StringVar(value="base")
        ctk.CTkComboBox(scroll, variable=self.whisper_var,
            values=["tiny", "base", "small", "medium", "large"],
            state="readonly", fg_color="#1a1a2e", text_color="#fff",
            button_color="#FFD700", border_color="#1e1e2e"
        ).pack(fill="x", padx=12, pady=(0, 8))

        self._divider(scroll)

        # CLIP SETTINGS
        self._section(scroll, "⚙️ Paramètres clips")
        ctk.CTkLabel(scroll, text="Nombre de clips",
                     font=ctk.CTkFont(size=11), text_color="#888").pack(fill="x", padx=12)
        self.slider_clips = ctk.CTkSlider(scroll, from_=1, to=10, number_of_steps=9,
                                           progress_color="#FFD700", button_color="#FFD700")
        self.slider_clips.set(5)
        self.slider_clips.pack(fill="x", padx=12, pady=(0, 4))
        self.lbl_clips_val = ctk.CTkLabel(scroll, text="5 clips",
                                           font=ctk.CTkFont(size=10), text_color="#FFD700")
        self.lbl_clips_val.pack(fill="x", padx=12)
        self.slider_clips.configure(command=lambda v: self.lbl_clips_val.configure(text=f"{int(v)} clips"))

        ctk.CTkLabel(scroll, text="Durée clips (sec)",
                     font=ctk.CTkFont(size=11), text_color="#888").pack(fill="x", padx=12, pady=(12, 0))
        self.slider_dur = ctk.CTkSlider(scroll, from_=5, to=60, number_of_steps=11,
                                         progress_color="#FFD700", button_color="#FFD700")
        self.slider_dur.set(15)
        self.slider_dur.pack(fill="x", padx=12, pady=(0, 4))
        self.lbl_dur_val = ctk.CTkLabel(scroll, text="15 sec",
                                         font=ctk.CTkFont(size=10), text_color="#FFD700")
        self.lbl_dur_val.pack(fill="x", padx=12)
        self.slider_dur.configure(command=lambda v: self.lbl_dur_val.configure(text=f"{int(v)} sec"))

        self._divider(scroll)

        # SOUS-TITRES
        self._section(scroll, "💬 Sous-titres")
        self.vertical_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(scroll, text="Format vertical (9:16)", variable=self.vertical_var,
                        font=ctk.CTkFont(size=11), fg_color="#FFD700", hover_color="#e6c200"
                        ).pack(fill="x", padx=12, pady=(0, 6))
        self.blur_bg_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(scroll, text="🎨 Fond flouté (haut/bas si vertical)", variable=self.blur_bg_var,
                        font=ctk.CTkFont(size=11), fg_color="#FFD700", hover_color="#e6c200"
                        ).pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(scroll, text="ℹ️ Remplace les bandes noires par un fond flouté",
                     font=ctk.CTkFont(size=9), text_color="#555", justify="left"
                     ).pack(fill="x", padx=16, pady=(0, 4))
        self.karaoke_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(scroll, text="✨ Mode karaoke (mots en jaune)", variable=self.karaoke_var,
                        font=ctk.CTkFont(size=11), fg_color="#FFD700", hover_color="#e6c200"
                        ).pack(fill="x", padx=12, pady=(0, 4))
        ctk.CTkLabel(scroll, text="ℹ️ Karaoke = chaque mot s'allume en jaune au bon moment",
                     font=ctk.CTkFont(size=9), text_color="#555", justify="left"
                     ).pack(fill="x", padx=16, pady=(0, 4))

        self._divider(scroll)

        # BOUTONS PRINCIPAUX
        self.btn_analyze = ctk.CTkButton(scroll, text="🔍 Analyser la vidéo", height=42, corner_radius=10,
            fg_color="#FFD700", text_color="#000",
            font=ctk.CTkFont(size=13, weight="bold"), command=self._start_analysis)
        self.btn_analyze.pack(fill="x", padx=12, pady=6)

        self.btn_cancel = ctk.CTkButton(scroll, text="⏹ Annuler l'analyse", height=36, corner_radius=10,
            fg_color="#2a1a1a", text_color="#ef4444",
            font=ctk.CTkFont(size=11), command=self._cancel_analysis)

        self.btn_create = ctk.CTkButton(scroll, text="🚀 Créer les clips sélectionnés", height=42, corner_radius=10,
            fg_color="#1e3a5f", text_color="#60a5fa",
            font=ctk.CTkFont(size=13, weight="bold"), state="disabled", command=self._start_create)
        self.btn_create.pack(fill="x", padx=12, pady=6)

        self._divider(scroll)

        # PAYMENT
        self._section(scroll, "💳 Licence")
        ctk.CTkButton(scroll, text="Acheter une licence", height=36, corner_radius=8,
            fg_color="#1e3a5f", text_color="#60a5fa",
            font=ctk.CTkFont(size=11), command=self._open_payment).pack(fill="x", padx=12, pady=6)

        # ── RIGHT CONTENT
        content = ctk.CTkFrame(main, fg_color="#0a0a0f")
        content.pack(side="left", fill="both", expand=True)

        top_bar = ctk.CTkFrame(content, fg_color="#0d0d15", height=48)
        top_bar.pack(fill="x")
        top_bar.pack_propagate(False)

        self.lbl_count = ctk.CTkLabel(top_bar, text="0 clip(s)",
                                       font=ctk.CTkFont(size=12, weight="bold"), text_color="#FFD700")
        self.lbl_count.pack(side="left", padx=20, pady=12)

        self.lbl_lang_badge = ctk.CTkLabel(top_bar, text="",
                                            font=ctk.CTkFont(size=10), text_color="#888")
        self.lbl_lang_badge.pack(side="left", padx=8)

        self.lbl_kara_badge = ctk.CTkLabel(top_bar, text="✨ Karaoke ON",
                                            font=ctk.CTkFont(size=10), text_color="#FFD700")
        self.lbl_kara_badge.pack(side="left", padx=8)
        self.karaoke_var.trace_add("write", self._update_kara_badge)

        self.clips_frame = ctk.CTkScrollableFrame(content, fg_color="transparent",
                                                   scrollbar_button_color="#1e1e2e",
                                                   scrollbar_button_hover_color="#2a2a3a")
        self.clips_frame.pack(fill="both", expand=True, padx=12, pady=12)

    # ── Helpers UI
    def _divider(self, p):
        ctk.CTkFrame(p, fg_color="#1e1e2e", height=1).pack(fill="x", padx=12, pady=8)

    def _section(self, p, title):
        ctk.CTkLabel(p, text=title, font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#aaa").pack(fill="x", padx=12, pady=(12, 6))

    def _set_status(self, msg, color):
        self.status_label.configure(text=msg, text_color=color)
        self.update_idletasks()

    def _set_progress(self, val):
        self.progress_bar.set(val)
        self.update_idletasks()

    def _update_kara_badge(self, *_):
        if self.karaoke_var.get():
            self.lbl_kara_badge.configure(text="✨ Karaoke ON", text_color="#FFD700")
        else:
            self.lbl_kara_badge.configure(text="Karaoke OFF", text_color="#555")

    def _open_history(self):
        HistoryWindow(self, self.current_user)

    def _choose_export_folder(self):
        folder = filedialog.askdirectory(title="Choisir le dossier d'export")
        if folder:
            self.export_path.set(folder)

    def _logout(self):
        if messagebox.askyesno("Déconnexion", f"Déconnecter {self.current_user} ?"):
            self._save_settings()
            root = self.master
            self.destroy()
            LoginWindow(root)

    def _open_payment(self):
        import time
        # Start payment server
        subprocess.Popen([sys.executable, "payment.py"], cwd=os.path.dirname(__file__))
        # Wait for server to start
        time.sleep(3)
        webbrowser.open("http://127.0.0.1:5001")

    def _switch_source(self, mode):
        self.source_mode.set(mode)
        if mode == "url":
            self.btn_tab_url.configure(fg_color="#FFD700", text_color="#000")
            self.btn_tab_file.configure(fg_color="#1e1e2e", text_color="#aaa")
            self.file_frame.pack_forget()
            self.url_frame.pack(fill="x", padx=12)
        else:
            self.btn_tab_url.configure(fg_color="#1e1e2e", text_color="#aaa")
            self.btn_tab_file.configure(fg_color="#FFD700", text_color="#000")
            self.url_frame.pack_forget()
            self.file_frame.pack(fill="x", padx=12)

    def _browse_file(self):
        f = filedialog.askopenfilename(
            filetypes=[("Vidéos", "*.mp4 *.mov *.avi *.mkv"), ("Tous", "*.*")])
        if f:
            self.video_path = Path(f)
            self.lbl_file.configure(text=f"✅ {self.video_path.name[:35]}")

    def _on_drop(self, event):
        path = event.data.strip()
        if path.startswith("{") and path.endswith("}"):
            path = path[1:-1]
        p = Path(path)
        if p.exists() and p.suffix.lower() in (".mp4", ".mov", ".avi", ".mkv"):
            self.video_path = p
            self.lbl_file.configure(text=f"✅ {p.name[:35]}")
            self._switch_source("file")

    # ══════════════════════════════════════════════
    #  TÉLÉCHARGEMENT
    # ══════════════════════════════════════════════
    def _quality_to_format(self) -> str:
        q = self.quality_var.get()
        if   q.startswith("480p"):  return "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]"
        elif q.startswith("720p"):  return "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]"
        elif q.startswith("1080p"): return "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080]"
        else:                       return "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"

    def _download_video(self):
        url = self.entry_url.get().strip()
        if not url: messagebox.showwarning("⚠️", "Rentre une URL !"); return
        if self.processing: return
        self.processing = True
        self.btn_load_url.configure(state="disabled", text="⏳ Téléchargement...")
        self._set_progress(0)
        threading.Thread(target=self._run_download, args=(url,), daemon=True).start()

    def _run_download(self, url):
        try:
            if not check_ytdlp(): raise RuntimeError("yt-dlp non installé. Fais : pip install yt-dlp")
            self._set_status("⬇️ Téléchargement...", "#60a5fa")
            out_template = str(SOURCE_DIR / "%(title).50s.%(ext)s")
            cmd = [
                "yt-dlp", "-f", self._quality_to_format(),
                "--concurrent-fragments", "16",
                "--buffer-size", "16K",
                "--http-chunk-size", "10M",
                "--retries", "5",
                "--fragment-retries", "5",
                "--no-playlist", "--merge-output-format", "mp4",
                "--no-overwrites", "-o", out_template, url
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode == 0:
                videos = sorted(SOURCE_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
                if videos:
                    self.video_path = videos[0]
                    name = self.video_path.name[:35]
                    self.after(0, lambda: self.lbl_file.configure(text=f"✅ {name}"))
                    self.after(0, lambda: self._set_status("✅ Vidéo téléchargée !", "#10b981"))
                    self.after(0, lambda: self._switch_source("file"))
                else:
                    raise RuntimeError("Vidéo non trouvée après téléchargement.")
            else:
                raise RuntimeError(f"Erreur yt-dlp :\n{result.stderr[-400:]}")
        except Exception as e:
            self.after(0, lambda: self._set_status(f"❌ {str(e)[:80]}", "#ef4444"))
            self.after(0, lambda: messagebox.showerror("Erreur téléchargement", str(e)))
        finally:
            self.processing = False
            self.after(0, lambda: self.btn_load_url.configure(state="normal", text="⬇️ Télécharger la vidéo"))

    # ══════════════════════════════════════════════
    #  ANALYSE
    # ══════════════════════════════════════════════
    def _start_analysis(self):
        if not self.video_path or not self.video_path.exists():
            messagebox.showwarning("⚠️", "Sélectionne une vidéo d'abord !"); return
        if self.processing: return
        self.processing = True
        self._cancel_event.clear()
        self.btn_analyze.configure(state="disabled", text="⏳ Analyse en cours...")
        self.btn_cancel.pack(fill="x", padx=12, pady=(0, 6))
        threading.Thread(target=self._run_analysis, daemon=True).start()

    def _cancel_analysis(self):
        self._cancel_event.set()
        self.btn_cancel.configure(state="disabled", text="⏳ Annulation...")
        self._set_status("⏹ Annulation en cours...", "#f59e0b")

    def _get_whisper_lang(self) -> str:
        v = self.lang_var.get()
        if v == "Français": return "fr"
        if v == "Anglais":  return "en"
        return None

    def _run_analysis(self):
        try:
            import whisper

            if self._cancel_event.is_set():
                raise RuntimeError("annulée")

            self._set_progress(0.05)
            self._set_status("⏳ Étape 1/5 — Extraction audio...", "#60a5fa")

            wav_file = TEMP_DIR / "temp_audio.wav"
            r = subprocess.run([
                "ffmpeg", "-y", "-i", str(self.video_path),
                "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(wav_file)
            ], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"Erreur extraction audio : {r.stderr[-200:]}")

            # Charger l'audio en mémoire une seule fois pour toute l'analyse
            res_pcm = subprocess.run(
                ["ffmpeg", "-y", "-i", str(wav_file), "-f", "s16le", "pipe:1"],
                capture_output=True
            )
            audio_array = (
                np.frombuffer(res_pcm.stdout, dtype=np.int16).astype(np.float32)
                if res_pcm.returncode == 0 else np.array([], dtype=np.float32)
            )

            if self._cancel_event.is_set():
                raise RuntimeError("annulée")

            self._set_progress(0.15)
            model_name = self.whisper_var.get()
            if self._whisper_model is None or self._whisper_name != model_name:
                self._set_status(f"⏳ Étape 2/5 — Chargement modèle '{model_name}'...", "#60a5fa")
                self._whisper_model = whisper.load_model(model_name)
                self._whisper_name  = model_name
            else:
                self._set_status("⏳ Étape 2/5 — Transcription Whisper (modèle en cache)...", "#60a5fa")

            if self._cancel_event.is_set():
                raise RuntimeError("annulée")

            self._set_status("⏳ Étape 2/5 — Transcription Whisper...", "#60a5fa")
            whisper_lang = self._get_whisper_lang()
            transcribe_kwargs = {
                "word_timestamps":             True,
                "beam_size":                   5,
                "temperature":                 0,      # 0 = décodage glouton, zéro hallucinations
                "compression_ratio_threshold": 2.4,   # filtre segments probablement faux
                "logprob_threshold":           -1.0,  # filtre mots peu fiables
                "no_speech_threshold":         0.6,   # détecte mieux les silences
                "condition_on_previous_text":  True,  # cohérence entre phrases
            }
            if whisper_lang:
                transcribe_kwargs["language"] = whisper_lang

            result = self._whisper_model.transcribe(str(wav_file), **transcribe_kwargs)

            if self._cancel_event.is_set():
                raise RuntimeError("annulée")

            self.transcript = []
            for seg in result.get("segments", []):
                entry = {"start": seg["start"], "end": seg["end"], "text": seg["text"], "words": []}
                for w in seg.get("words", []):
                    entry["words"].append({
                        "word":  w.get("word", ""),
                        "start": w.get("start", seg["start"]),
                        "end":   w.get("end",   seg["end"])
                    })
                self.transcript.append(entry)

            if not self.transcript:
                raise RuntimeError("Aucun segment détecté dans la vidéo.")

            self._set_progress(0.40)
            if self._cancel_event.is_set():
                raise RuntimeError("annulée")

            self._set_status("⏳ Étape 3/5 — Détection changements de scène...", "#60a5fa")
            scene_changes = get_all_scene_changes(str(self.video_path))

            self._set_progress(0.55)
            if self._cancel_event.is_set():
                raise RuntimeError("annulée")

            self._set_status("⏳ Étape 4/5 — Analyse moments viraux...", "#60a5fa")

            self.moments = find_best_moments(
                self.transcript, str(self.video_path),
                int(self.slider_clips.get()), int(self.slider_dur.get()),
                audio_array=audio_array, scene_changes=scene_changes,
            )

            if self.moments:
                lang = self.moments[0].get("lang", "?")
                lang_label = "🇫🇷 Français" if lang == "fr" else "🇬🇧 English"
                self.after(0, lambda l=lang_label: self.lbl_lang_badge.configure(text=l, text_color="#60a5fa"))

            if self._cancel_event.is_set():
                raise RuntimeError("annulée")

            self._set_progress(0.75)
            self._set_status("⏳ Étape 5/5 — Génération miniatures...", "#60a5fa")

            self.thumb_images = {}
            for i, moment in enumerate(self.moments):
                if self._cancel_event.is_set():
                    break
                ts = (moment["start"] + moment["end"]) / 2
                thumb_path = THUMBS_DIR / f"thumb_{i}.jpg"
                ok = extract_thumbnail(str(self.video_path), ts, thumb_path)
                if ok:
                    img = load_ctk_image(thumb_path)
                    if img:
                        self.thumb_images[i] = img

            self._set_progress(0.9)
            self.after(0, self._display_moments)
            self.after(0, lambda: self._set_status("✅ Analyse terminée !", "#10b981"))

        except RuntimeError as e:
            if "annulée" in str(e):
                self.after(0, lambda: self._set_status("⏹ Analyse annulée", "#f59e0b"))
                self.after(0, lambda: self._set_progress(0))
            else:
                self.after(0, lambda: self._set_status(f"❌ {str(e)[:80]}", "#ef4444"))
                self.after(0, lambda: messagebox.showerror("Erreur analyse", str(e)))
        except Exception as e:
            self.after(0, lambda: self._set_status(f"❌ {str(e)[:80]}", "#ef4444"))
            self.after(0, lambda: messagebox.showerror("Erreur analyse", str(e)))
        finally:
            self.processing = False
            self._cancel_event.clear()
            self.after(0, lambda: self.btn_analyze.configure(state="normal", text="🔍 Analyser la vidéo"))
            self.after(0, self.btn_cancel.pack_forget)
            self.after(0, lambda: self.btn_cancel.configure(state="normal", text="⏹ Annuler l'analyse"))

    # ══════════════════════════════════════════════
    #  AFFICHAGE CLIPS
    # ══════════════════════════════════════════════
    def _display_moments(self):
        for w in self.clips_frame.winfo_children():
            w.destroy()
        self.clip_vars = []

        for i, moment in enumerate(self.moments):
            var = tk.BooleanVar(value=True)
            self.clip_vars.append((i, var))
            self._build_clip_card(i, moment, var)

        self.lbl_count.configure(text=f"{len(self.moments)} clip(s)")
        self.btn_create.configure(state="normal")

    def _build_clip_card(self, i, moment, var):
        score = moment.get("viral_score", 50)
        title = moment.get("title", f"Clip {i+1}")
        lang  = moment.get("lang", "fr")

        if score >= 75:   border_col, badge_text, badge_col = "#10b981", "🔥 TOP", "#10b981"
        elif score >= 50: border_col, badge_text, badge_col = "#f59e0b", "⚡ BON", "#f59e0b"
        else:             border_col, badge_text, badge_col = "#3a3a5a", "📌 OK",  "#666"

        card = ctk.CTkFrame(self.clips_frame, fg_color="#12121a",
                             border_color=border_col, border_width=1, corner_radius=12)
        card.pack(fill="x", pady=6)

        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=12, pady=(12, 6))

        ctk.CTkCheckBox(hdr, text="", variable=var,
                        fg_color="#FFD700", hover_color="#e6c200").pack(side="left")

        thumb = self.thumb_images.get(i)
        if thumb and PIL_OK:
            ctk.CTkLabel(hdr, image=thumb, text="").pack(side="left", padx=(8, 4))
        else:
            placeholder = ctk.CTkFrame(hdr, fg_color="#1a1a2e", width=80, height=45, corner_radius=4)
            placeholder.pack(side="left", padx=(8, 4))
            placeholder.pack_propagate(False)
            ctk.CTkLabel(placeholder, text="🎬", font=ctk.CTkFont(size=20)).pack(expand=True)

        inf = ctk.CTkFrame(hdr, fg_color="transparent")
        inf.pack(side="left", fill="both", expand=True, padx=8)

        ctk.CTkLabel(inf, text=title,
                     font=ctk.CTkFont(size=12, weight="bold"), text_color="#fff").pack(fill="x")
        ctk.CTkLabel(inf,
                     text=f"De {int(moment['start'])}s à {int(moment['end'])}s  •  {'🇫🇷' if lang=='fr' else '🇬🇧'}",
                     font=ctk.CTkFont(size=9), text_color="#888").pack(fill="x")

        right_col = ctk.CTkFrame(hdr, fg_color="transparent")
        right_col.pack(side="right")

        badge = ctk.CTkFrame(right_col, fg_color=badge_col, corner_radius=4, width=80, height=24)
        badge.pack(pady=(0, 4))
        badge.pack_propagate(False)
        ctk.CTkLabel(badge, text=badge_text,
                     font=ctk.CTkFont(size=10, weight="bold"), text_color="#000").pack(expand=True)
        ctk.CTkLabel(right_col, text=f"{score}%",
                     font=ctk.CTkFont(size=10), text_color=border_col).pack()

        text_preview = moment.get("text", "")[:140]
        ctk.CTkLabel(card, text=text_preview,
                     font=ctk.CTkFont(size=10), text_color="#aaa",
                     justify="left", wraplength=500).pack(fill="x", padx=12, pady=(0, 6))

        # ── Boutons d'action
        action_row = ctk.CTkFrame(card, fg_color="transparent")
        action_row.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkButton(
            action_row, text="📋 Description", width=120, height=28,
            fg_color="#1e1e2e", text_color="#aaa", font=ctk.CTkFont(size=10),
            command=lambda m=moment: self._show_description(m)
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            action_row, text="▶ Prévisualiser", width=120, height=28,
            fg_color="#1e1e2e", text_color="#aaa", font=ctk.CTkFont(size=10),
            command=lambda m=moment: self._preview_moment(m)
        ).pack(side="left")

    def _show_description(self, moment):
        win = ctk.CTkToplevel(self)
        win.title("📋 Description TikTok / YouTube")
        win.geometry("480x360")
        win.configure(fg_color="#0a0a0f")
        win.grab_set()

        ctk.CTkLabel(win, text=moment.get("title", ""),
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color="#FFD700").pack(pady=(16, 8), padx=16)

        box = ctk.CTkTextbox(win, fg_color="#12121a", text_color="#ddd",
                             font=ctk.CTkFont(size=11), corner_radius=8)
        box.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        box.insert("end", moment.get("description", ""))
        box.configure(state="disabled")

        def copy_desc():
            win.clipboard_clear()
            win.clipboard_append(moment.get("description", ""))
            btn_copy.configure(text="✅ Copié !")
            win.after(2000, lambda: btn_copy.configure(text="📋 Copier dans le presse-papier"))

        btn_copy = ctk.CTkButton(win, text="📋 Copier dans le presse-papier", height=38,
                                  fg_color="#1e3a5f", text_color="#60a5fa",
                                  font=ctk.CTkFont(size=11), command=copy_desc)
        btn_copy.pack(fill="x", padx=16, pady=(0, 16))

    def _preview_moment(self, moment):
        if not self.video_path or not self.video_path.exists():
            messagebox.showwarning("⚠️", "Vidéo source introuvable."); return
        start    = moment.get("start", 0)
        duration = moment.get("end", start + 30) - start
        if shutil.which("ffplay"):
            subprocess.Popen([
                "ffplay", "-ss", str(start), "-t", str(duration),
                "-autoexit", "-window_title", f"Aperçu — {moment.get('title', '')}",
                str(self.video_path)
            ])
        else:
            os.startfile(str(self.video_path))

    # ══════════════════════════════════════════════
    #  CRÉATION CLIPS
    # ══════════════════════════════════════════════
    def _start_create(self):
        selected = [i for i, var in self.clip_vars if var.get()]
        if not selected: messagebox.showwarning("⚠️", "Sélectionne au moins 1 clip !"); return
        if self.processing: return
        self.processing = True
        self.btn_create.configure(state="disabled", text="⏳ Création...")
        threading.Thread(target=self._run_create, args=(selected,), daemon=True).start()

    def _run_create(self, selected_indices):
        base_export = Path(self.export_path.get())
        out_dir = base_export / datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir.mkdir(parents=True, exist_ok=True)

        total = len(selected_indices)
        nb_ok, nb_fail = 0, 0
        fail_msgs = []
        karaoke_on = self.karaoke_var.get()
        created_moments = []

        for n, idx in enumerate(selected_indices):
            moment     = self.moments[idx]
            score      = moment.get("viral_score", 0)
            title      = moment.get("title", f"clip_{idx+1}")
            safe_title = "".join(c for c in title if c.isalnum() or c in " _-")[:40]
            out_path   = out_dir / f"clip_{idx+1:02d}_{safe_title}_{score}pct.mp4"
            log_path   = out_dir / f"clip_{idx+1:02d}_info.txt"
            ass_path   = None
            temp_clip  = TEMP_DIR / f"temp_clip_{idx}.mp4"

            self.after(0, lambda n=n: self._set_progress(0.1 + 0.9 * n / total))
            self.after(0, lambda i=idx: self._set_status(f"🎬 Clip {i+1}/{total}...", "#60a5fa"))

            try:
                start    = moment["start"]
                end      = moment["end"]
                duration = end - start
                segments = moment.get("segments", [])

                r = subprocess.run([
                    "ffmpeg", "-y", "-i", str(self.video_path),
                    "-ss", str(start), "-to", str(end),
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(temp_clip)
                ], capture_output=True, text=True)
                if r.returncode != 0: raise RuntimeError(f"Erreur extraction : {r.stderr[-200:]}")

                vert_on = self.vertical_var.get()
                blur_on = self.blur_bg_var.get()
                if vert_on and blur_on:
                    # Fond flouté vertical : background = vidéo zoomée+floutée, foreground = vidéo contenue centrée
                    vf_base = (
                        "split[a][b];"
                        "[a]scale=1080:1920:force_original_aspect_ratio=increase,"
                        "crop=1080:1920,gblur=sigma=30[bg];"
                        "[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
                        "[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1"
                    )
                elif blur_on:
                    # Fond flouté horizontal : même principe, en 1920x1080
                    vf_base = (
                        "split[a][b];"
                        "[a]scale=1920:1080:force_original_aspect_ratio=increase,"
                        "crop=1920:1080,gblur=sigma=30[bg];"
                        "[b]scale=1920:1080:force_original_aspect_ratio=decrease[fg];"
                        "[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1"
                    )
                elif vert_on:
                    vf_base = "crop=ih*9/16:ih,scale=1080:1920:flags=lanczos"
                else:
                    vf_base = "scale=1920:1080:flags=lanczos"
                if segments:
                    ass_filename = f"temp_subs_{idx}.ass"
                    ass_path = TEMP_DIR / ass_filename
                    ass_path.write_text(
                        build_ass_karaoke(segments, start, vert_on, karaoke_on),
                        encoding="utf-8"
                    )
                    # Use filename only (no full path) + cwd=TEMP_DIR to avoid Windows
                    # drive-letter escaping issues in ffmpeg's filter string parser.
                    vf = f"{vf_base},subtitles={ass_filename}"
                else:
                    vf = vf_base

                r = subprocess.run([
                    "ffmpeg", "-y", "-i", str(temp_clip),
                    "-vf", vf, "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                    "-c:a", "aac", "-b:a", "192k", str(out_path)
                ], capture_output=True, text=True, cwd=str(TEMP_DIR))
                if r.returncode != 0: raise RuntimeError(f"Erreur FFmpeg final : {r.stderr[-300:]}")

                log_path.write_text(json.dumps({
                    "title": title, "score": score, "start": start, "end": end,
                    "duration": duration, "karaoke": karaoke_on,
                    "lang": moment.get("lang", "?"),
                    "description": moment.get("description", ""),
                    "text": moment.get("text", "")
                }, ensure_ascii=False, indent=2))

                created_moments.append(moment)
                nb_ok += 1

            except Exception as e:
                nb_fail += 1
                fail_msgs.append(f"Clip {idx+1}: {str(e)[:100]}")
            finally:
                for p in [temp_clip, ass_path]:
                    if p and Path(p).exists():
                        try: Path(p).unlink()
                        except: pass

        if nb_ok > 0 and self.video_path:
            add_history_entry(self.video_path.name, nb_ok, out_dir, created_moments, self.current_user)

        self.after(0, lambda: self._set_progress(1.0))
        if nb_fail == 0:
            self.after(0, lambda: self._set_status(f"✅ {nb_ok} clip(s) créé(s) !", "#10b981"))
            msg = f"✅ {nb_ok} clip(s) créé(s) avec succès !\n\nDossier :\n{out_dir}"
        else:
            self.after(0, lambda: self._set_status(f"⚠️ {nb_ok} réussi(s), {nb_fail} échoué(s)", "#f59e0b"))
            msg = f"{nb_ok} réussi(s), {nb_fail} échoué(s).\n\nErreurs :\n" \
                  + "\n".join(fail_msgs[:5]) + f"\n\nDossier :\n{out_dir}"

        self.after(0, lambda m=msg: self._ask_open_folder(m, out_dir))
        self.processing = False
        self.after(0, lambda: self.btn_create.configure(state="normal", text="🚀 Créer les clips sélectionnés"))

    def _ask_open_folder(self, msg, out_dir):
        if messagebox.askyesno("✅ Terminé !", msg + "\n\nOuvrir le dossier ?"):
            os.startfile(out_dir)


if __name__ == "__main__":
    init_dirs()
    if TKDND_OK:
        _root = TkinterDnD.Tk()
        _root.withdraw()
    else:
        _root = ctk.CTk()
        _root.withdraw()
    LoginWindow(_root)
    _root.mainloop()
