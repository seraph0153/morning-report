#!/usr/bin/env python3
"""docs/today.json 의 글을 자연스러운 목소리로 읽어 docs/audio/*.m4a 로 만든다. (Supertonic, 이 컴퓨터 안에서 돌아감)
VOICE 를 F1~F5(여성), M1~M5(남성)로 바꾸면 목소리가 바뀐다."""
import json, pathlib, re, subprocess, sys, tempfile
from supertonic import TTS

VOICE, SPEED, STEPS = 'F1', 1.0, 12
ROOT = pathlib.Path(__file__).parent
BASE = 'https://seraph0153.github.io/morning-report/audio/'
NAMES = {'인사': 'hello', '날씨': 'weather', '아이비리그': 'ivy', 'AI': 'ai', '국내 기독교': 'church', '해외 기독교': 'world', '말씀': 'verse', '마무리': 'bye'}
LETTER = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ', '에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 지'.split()))

def spoken(s):
    """귀로 들을 때 어색한 표기를 풀어 쓴다."""
    s = re.sub(r'(?<![A-Za-z])([A-Z]{2,5})(?![A-Za-z])', lambda m: ''.join(LETTER[c] for c in m[1]), s)
    s = s.replace('영도', '영 도').replace('~', '에서 ')
    return re.sub(r'\s+', ' ', s).strip()

def main():
    p = ROOT / 'docs/today.json'
    d = json.loads(p.read_text('utf-8'))
    out = ROOT / 'docs/audio'
    out.mkdir(exist_ok=True)
    tts = TTS(auto_download=True)
    style = tts.get_voice_style(VOICE)
    d['audio'] = {}
    for key, name in NAMES.items():
        wav, _ = tts.synthesize(spoken(d[key]), voice_style=style, lang='ko', total_steps=STEPS, speed=SPEED, silence_duration=0.35)
        with tempfile.TemporaryDirectory() as t:
            tts.save_audio(wav, f'{t}/a.wav')
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', f'{t}/a.wav', '-af', 'highpass=f=70,loudnorm=I=-17:TP=-2:LRA=7,adelay=150,apad=pad_dur=0.45',
                            '-ar', '44100', '-ac', '1', '-c:a', 'aac', '-b:a', '56k', '-movflags', '+faststart', str(out / f'{name}.m4a')], check=True)
        d['audio'][key] = f'{BASE}{name}.m4a?d={d["date"]}-{d["made"].replace(":", "")}'
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), 'utf-8')

if __name__ == '__main__':
    main()
