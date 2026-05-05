from flask import Flask, request, render_template_string, send_from_directory, redirect, url_for
import os
from werkzeug.utils import secure_filename
import threading
import json
from pathlib import Path
import subprocess
import numpy as np
import whisper
from datetime import datetime
import shutil

# Constants from Clipper.py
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

# Functions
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
    q_fr = ["pourquoi", "comment", "qu'est", "quand", "qui est", "c'est quoi"]
    q_en = ["what", "why", "how", "who", "when", "where", "did you"]
    if any(w in text_low for w in (q_fr if lang == "fr" else q_en)):
        score += 0.8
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

def compute_audio_features(audio: np.ndarray, start: float, end: float, sr: int = 16000):
    s = int(start * sr)
    e = int(end   * sr)
    seg = audio[max(0, s):min(len(audio), e)]
    if len(seg) == 0:
        return 0.0, 0.0, 0.0
    chunk = sr // 2
    chunks = [seg[i:i + chunk] for i in range(0, len(seg) - chunk, chunk)]
    if not chunks:
        rms = float(np.sqrt(np.mean(seg ** 2)))
        return rms, float(np.max(np.abs(seg)) / 32768.0), 0.0
    rms_c = np.array([np.sqrt(np.mean(c ** 2)) for c in chunks])
    return float(np.mean(rms_c)), float(np.max(np.abs(seg)) / 32768.0), float(np.std(rms_c))

def get_all_scene_changes(video_path: str, threshold: float = 0.35) -> list:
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

        if audio_array is not None and len(audio_array) > 0:
            mean_rms, peak_ratio, volatility = compute_audio_features(
                audio_array, start_time, end_time, sr)
        else:
            mean_rms = peak_ratio = volatility = 0.0

        emotion_count = sum(segment_text.count(p[0]) for p in EMOTION_PATTERNS)
        drama = emotion_count * 0.5 + (1 if "!" in segment_text else 0)

        total_words = sum(len(s["text"].split()) for s in segs)
        total_dur   = sum(max(0.0, s["end"] - s["start"]) for s in segs)
        speech_rate = total_words / total_dur if total_dur > 0 else 0.0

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
        w["score"] = (ts[i]*0.35 + vo[i]*0.20 + en[i]*0.15 +
                      pr[i]*0.10 + sp[i]*0.10 + sc[i]*0.05 + dr[i]*0.05)

    max_score = max(w["score"] for w in windows)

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

app = Flask(__name__)

UPLOAD_FOLDER = 'uploads'
CLIPS_FOLDER = 'clips'
THUMBS_FOLDER = 'thumbs'
TEMP_FOLDER = 'temp'

for folder in [UPLOAD_FOLDER, CLIPS_FOLDER, THUMBS_FOLDER, TEMP_FOLDER]:
    os.makedirs(folder, exist_ok=True)

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['CLIPS_FOLDER'] = CLIPS_FOLDER
app.config['THUMBS_FOLDER'] = THUMBS_FOLDER
app.config['TEMP_FOLDER'] = TEMP_FOLDER

# Global variables for processing status
processing_status = {}
moments = {}

@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        file = request.files.get('file')
        if file:
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            task_id = str(datetime.now().timestamp())
            processing_status[task_id] = 'starting'
            threading.Thread(target=process_video, args=(filepath, task_id)).start()
            return redirect(url_for('status', task_id=task_id))
    return render_template_string('''
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8">
        <title>ClipFactory Web</title>
    </head>
    <body>
        <h1>🎬 ClipFactory Web</h1>
        <form method="post" enctype="multipart/form-data">
            <input type="file" name="file" accept="video/*">
            <input type="submit" value="Uploader et analyser">
        </form>
    </body>
    </html>
    ''')

@app.route('/status/<task_id>')
def status(task_id):
    stat = processing_status.get(task_id, 'unknown')
    if stat == 'done':
        return redirect(url_for('results', task_id=task_id))
    return f"Status: {stat}. <a href='/status/{task_id}'>Refresh</a>"

@app.route('/results/<task_id>')
def results(task_id):
    if task_id not in moments:
        return "No results yet"
    clips = moments[task_id]
    html = '<h1>Résultats</h1><ul>'
    for i, (clip, path) in enumerate(clips):
        if path:
            html += f'<li>{clip["title"]} ({clip["viral_score"]}%) - <a href="/download/{task_id}/{i}">Télécharger</a></li>'
        else:
            html += f'<li>{clip["title"]} ({clip["viral_score"]}%) - Erreur</li>'
    html += '</ul>'
    return html

@app.route('/download/<task_id>/<int:clip_id>')
def download(task_id, clip_id):
    if task_id not in moments:
        return "Not found", 404
    clips = moments[task_id]
    if clip_id >= len(clips):
        return "Not found", 404
    clip, path = clips[clip_id]
    if not path or not os.path.exists(path):
        return "File not available", 404
    return send_from_directory(app.config['CLIPS_FOLDER'], os.path.basename(path), as_attachment=True)

def process_video(filepath, task_id):
    processing_status[task_id] = 'extracting audio'
    wav_file = os.path.join(app.config['TEMP_FOLDER'], f"{task_id}_audio.wav")
    r = subprocess.run([
        "ffmpeg", "-y", "-i", filepath,
        "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", wav_file
    ], capture_output=True, text=True)
    if r.returncode != 0:
        processing_status[task_id] = 'error'
        return

    processing_status[task_id] = 'loading whisper'
    model = whisper.load_model("base")

    processing_status[task_id] = 'transcribing'
    result = model.transcribe(wav_file, word_timestamps=True)

    transcript = []
    for seg in result.get("segments", []):
        entry = {"start": seg["start"], "end": seg["end"], "text": seg["text"], "words": []}
        for w in seg.get("words", []):
            entry["words"].append({
                "word":  w.get("word", ""),
                "start": w.get("start", seg["start"]),
                "end":   w.get("end",   seg["end"])
            })
        transcript.append(entry)

    processing_status[task_id] = 'analyzing'
    res_pcm = subprocess.run(
        ["ffmpeg", "-y", "-i", wav_file, "-f", "s16le", "pipe:1"],
        capture_output=True
    )
    audio_array = (
        np.frombuffer(res_pcm.stdout, dtype=np.int16).astype(np.float32)
        if res_pcm.returncode == 0 else np.array([], dtype=np.float32)
    )

    scene_changes = get_all_scene_changes(filepath)

    moments_list = find_best_moments(transcript, filepath, audio_array=audio_array, scene_changes=scene_changes)

    processing_status[task_id] = 'creating clips'
    clip_paths = []
    for i, moment in enumerate(moments_list):
        start = moment["start"]
        end = moment["end"]
        clip_path = os.path.join(app.config['CLIPS_FOLDER'], f"{task_id}_clip_{i}.mp4")
        r = subprocess.run([
            "ffmpeg", "-y", "-i", filepath,
            "-ss", str(start), "-to", str(end),
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", clip_path
        ], capture_output=True, text=True)
        if r.returncode == 0:
            clip_paths.append(clip_path)
        else:
            clip_paths.append(None)  # Error

    moments[task_id] = list(zip(moments_list, clip_paths))
    processing_status[task_id] = 'done'

if __name__ == '__main__':
    app.run(debug=True)