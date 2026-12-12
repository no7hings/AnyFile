"""生成演示视频，方便第一次打开 AnyMovie 就能看到缩略图墙。

运行： python tools/make_demo.py [--force]
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

BASE_DIR = Path(__file__).resolve().parent.parent
MEDIA_ROOT = BASE_DIR / "资源文件夹"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FONT = "C\\:/Windows/Fonts/msyh.ttc"

SPECS = [
    {"file": "电影/星际漫游.mp4", "title": "星际漫游", "sub": "INTERSTELLAR DRIFT",
     "size": (1920, 1080), "duration": 8, "colors": ("0x2b1b4d", "0x0e0a16"), "tone": 330},
    {"file": "电影/雨夜出租车.mp4", "title": "雨夜出租车", "sub": "MIDNIGHT CAB",
     "size": (1280, 720), "duration": 7, "colors": ("0x1d2a4a", "0x0b0d16"), "tone": 262},
    {"file": "电影/科幻/折叠城市.mp4", "title": "折叠城市", "sub": "FOLDED CITY",
     "size": (1920, 1080), "duration": 9, "colors": ("0x123a3a", "0x08131a"), "tone": 392},
    {"file": "电影/科幻/时间尽头.mp4", "title": "时间尽头", "sub": "END OF TIME",
     "size": (1280, 720), "duration": 6, "pattern": "mandelbrot", "tone": None},
    {"file": "剧集/第一季/第01集 信号.mp4", "title": "第 01 集 · 信号", "sub": "SEASON 1",
     "size": (1280, 720), "duration": 6, "pattern": "smptebars", "tone": 440},
    {"file": "剧集/第一季/第02集 回声.mp4", "title": "第 02 集 · 回声", "sub": "SEASON 1",
     "size": (1280, 720), "duration": 8, "pattern": "life", "tone": 294},
    {"file": "剧集/第二季/第01集 归途.mp4", "title": "第 01 集 · 归途", "sub": "SEASON 2",
     "size": (1280, 720), "duration": 7, "pattern": "cellauto", "tone": 349},
    {"file": "短片/城市夜景.mp4", "title": "城市夜景", "sub": "CITY LIGHTS",
     "size": (1280, 720), "duration": 5, "colors": ("0x3a2a12", "0x0c0a0f"), "tone": 220},
    {"file": "短片/山海之间.mp4", "title": "山海之间", "sub": "BETWEEN MOUNTAINS AND SEA",
     "size": (720, 1280), "duration": 5, "colors": ("0x1b3a4a", "0x0a1016"), "tone": 196},
    {"file": "动画/猫咪的一天.mp4", "title": "猫咪的一天", "sub": "A CATS DAY",
     "size": (960, 720), "duration": 6, "pattern": "testsrc2", "tone": 523},
    {"file": "纪录片/深海.mp4", "title": "深海", "sub": "THE DEEP",
     "size": (1280, 720), "duration": 9, "pattern": "mandelbrot", "tone": None},
    {"file": "纪录片/森林四季.mp4", "title": "森林四季", "sub": "FOUR SEASONS",
     "size": (1280, 720), "duration": 9, "pattern": "life", "tone": 174},
]


def drawtext(text: str, fontsize: int, y: str) -> str:
    # drawtext 的滤镜语法里单引号/冒号需要避开，演示字幕统一转成安全字符
    safe = text.replace("'", "’").replace(":", "：")
    return (
        f"drawtext=fontfile='{FONT}':text='{safe}':fontcolor=0xF3ECFF:fontsize={fontsize}:"
        f"x=(w-text_w)/2:y={y}:shadowcolor=black@0.45:shadowx=0:shadowy=3"
    )


def build_command(spec: dict) -> list[str]:
    width, height = spec["size"]
    duration = spec["duration"]
    fps = 25

    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]

    if spec.get("pattern"):
        pattern = spec["pattern"]
        if pattern == "life":
            source = f"life=s={width}x{height}:rate={fps}:mold=10:life_color=0xBDA8FF:death_color=0x120E1B"
        elif pattern == "mandelbrot":
            source = f"mandelbrot=s={width}x{height}:rate={fps}:maxiter=180"
        elif pattern == "cellauto":
            source = f"cellauto=s={width}x{height}:rate={fps}:rule=110"
        else:
            source = f"{pattern}=s={width}x{height}:rate={fps}"
        cmd += ["-f", "lavfi", "-i", source, "-t", str(duration)]
    else:
        c0, c1 = spec["colors"]
        cmd += ["-f", "lavfi", "-i", f"gradients=s={width}x{height}:d={duration}:speed=0.04:c0={c0}:c1={c1}"]

    if spec.get("tone"):
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={spec['tone']}:duration={duration}"]

    title_size = max(28, height // 11)
    sub_size = max(12, height // 34)
    title_y = "(h-text_h)/2-34" if spec.get("sub") else "(h-text_h)/2"
    filters = [drawtext(spec["title"], title_size, title_y)]
    if spec.get("sub"):
        filters.append(drawtext(spec["sub"], sub_size, "(h-text_h)/2+58"))
    filters.append("vignette=PI/6")

    cmd += [
        "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
        "-pix_fmt", "yuv420p", "-r", str(fps), "-t", str(duration),
    ]
    if spec.get("tone"):
        cmd += ["-c:a", "aac", "-b:a", "96k", "-shortest"]
    else:
        cmd += ["-an"]

    cmd.append(str(MEDIA_ROOT / spec["file"]))
    return cmd


def main() -> int:
    force = "--force" in sys.argv
    MEDIA_ROOT.mkdir(parents=True, exist_ok=True)

    for spec in SPECS:
        target = MEDIA_ROOT / spec["file"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not force:
            print(f"[skip] {spec['file']}")
            continue
        print(f"[make] {spec['file']}", flush=True)
        result = subprocess.run(build_command(spec), capture_output=True, text=True, errors="replace")
        if result.returncode != 0:
            print(result.stderr[-800:], file=sys.stderr)
            return 1

    # 非视频文件，用来验证扫描时会正确忽略
    create_extra_files()

    print(f"\n完成，演示文件位于：{MEDIA_ROOT}")
    return 0


def create_extra_files() -> None:
    """补充图片、音频、文档、代码、压缩包等不同类型的示例文件。"""
    import json
    import os
    import zipfile

    text_files = {
        "说明.txt": "把任意文件放进这个文件夹（支持子文件夹）后，回到 AnyFile 点“刷新”即可。\n",
        "文档/项目说明.md": (
            "# AnyFile\n\n"
            "本地文件工作台：递归扫描资源文件夹，按类型平铺展示，视频、图片、音频可在线预览。\n\n"
            "- 后端：Flask + SQLite\n"
            "- 界面：Vue 3\n"
            "- 桌面端：PySide6 WebEngine + QDock 面板\n"
        ),
        "文档/配置备忘.json": json.dumps(
            {
                "app": "AnyFile",
                "theme": {"mode": "dark", "accent": "#bda8ff"},
                "server": {"host": "127.0.0.1", "port": 8848},
            },
            ensure_ascii=False,
            indent=2,
        ),
        "文档/旅行清单.txt": "相机\n充电器\n移动硬盘\n耳机\n",
        "代码/hello.py": "def greet(name: str) -> str:\n    return f'你好，{name}！这里是 AnyFile。'\n\n\nif __name__ == '__main__':\n    print(greet('世界'))\n",
        "代码/主题配色.css": ":root {\n  --bg: #0b0910;\n  --accent: #bda8ff;\n  --panel: #161120;\n}\n",
    }
    for relative, content in text_files.items():
        target = MEDIA_ROOT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_text(content, encoding="utf-8")
            print(f"[make] {relative}")

    images = [
        ("图片/晚霞.jpg", "gradients=s=1600x900:d=1:speed=0:c0=0x6a2f4a:c1=0x160b12"),
        ("图片/星空.png", "mandelbrot=s=1600x900:rate=1:maxiter=160"),
        ("图片/竖版海报.jpg", "gradients=s=900x1440:d=1:speed=0:c0=0x2b1b4d:c1=0x090710"),
    ]
    for relative, source in images:
        target = MEDIA_ROOT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            print(f"[skip] {relative}")
            continue
        print(f"[make] {relative}", flush=True)
        subprocess.run([
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", source, "-frames:v", "1", "-q:v", "3", str(target),
        ], capture_output=True)

    audio = [
        ("音频/夜航.mp3", "sine=frequency=220:duration=12", ["-c:a", "libmp3lame", "-b:a", "128k"]),
        ("音频/雨声.flac", "sine=frequency=330:duration=8", ["-c:a", "flac"]),
        ("音频/城市脉冲.m4a", "sine=frequency=392:duration=6", ["-c:a", "aac", "-b:a", "128k"]),
    ]
    for relative, source, codec in audio:
        target = MEDIA_ROOT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            print(f"[skip] {relative}")
            continue
        print(f"[make] {relative}", flush=True)
        subprocess.run([
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", source, "-vn", *codec, str(target),
        ], capture_output=True)

    archive = MEDIA_ROOT / "压缩包/素材备份.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("readme.txt", "AnyFile 演示压缩包。\n")
            bundle.writestr("palette.css", ":root { --accent: #bda8ff; }\n")
        print("[make] 压缩包/素材备份.zip")

    binary = MEDIA_ROOT / "其他/演示数据.bin"
    binary.parent.mkdir(parents=True, exist_ok=True)
    if not binary.exists():
        binary.write_bytes(os.urandom(48 * 1024))
        print("[make] 其他/演示数据.bin")


if __name__ == "__main__":
    raise SystemExit(main())
