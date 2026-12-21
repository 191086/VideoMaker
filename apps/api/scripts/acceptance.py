"""第一阶段验收：输入「梯度下降」，跑完 策划 → 脚本 → 分镜 → 配音 → 导出，并打印摘要。

用法：
    uv run python -m scripts.acceptance                     # 全新项目
    uv run python -m scripts.acceptance --resume <project>  # 从已有项目继续（已有分镜则跳过策划/脚本）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx

# 默认连本机开发服务；验证栈在别的端口时用 ACCEPTANCE_API 覆盖（如 http://localhost:8001/api）。
API = os.environ.get("ACCEPTANCE_API", "http://localhost:8000/api")
OUT_DIR = Path("/tmp/videomaker-acceptance")
OUT_DIR.mkdir(exist_ok=True)


def step(name: str, call, *args, **kwargs):
    started = time.perf_counter()
    response = call(*args, **kwargs)
    elapsed = time.perf_counter() - started
    if response.status_code >= 400:
        print(f"[{name}] FAILED in {elapsed:.1f}s → {response.status_code} {response.text[:500]}")
        sys.exit(1)
    print(f"[{name}] ok in {elapsed:.1f}s", flush=True)
    return response.json()


def main(resume: str | None) -> None:
    with httpx.Client(timeout=1500) as client:
        if resume:
            pid = resume
            current = client.get(f"{API}/projects/{pid}").json()
        else:
            created = step(
                "create",
                client.post,
                f"{API}/projects",
                json={"name": "梯度下降 60 秒", "topic": "梯度下降", "audience": "算法工程师"},
            )
            pid = created["id"]
            current = created
        print("   project:", pid, flush=True)

        if not current.get("plan"):
            planned = step("plan", client.post, f"{API}/projects/{pid}/plan")
            print("   title:", planned["plan"]["title"], "| provider:", planned["llm_provider"])
            for point in planned["plan"]["core_points"]:
                print("   -", point)

        current = client.get(f"{API}/projects/{pid}").json()
        if not current.get("shots"):
            scripted = step("script", client.post, f"{API}/projects/{pid}/script")
        else:
            scripted = current
            print("[script] reused", flush=True)
        total = sum(s["duration"] for s in scripted["shots"])
        print(f"   shots: {len(scripted['shots'])}, total {total:.0f}s")
        for s in scripted["shots"]:
            print(
                f"   {s['order_index'] + 1}. [{s['duration']:.0f}s] {s['title']} | {s['narration']}"
            )

        # 分镜可能引用 Manim 模板片段：先确认 Manim 可用（真实运行一次模板，几秒钟）。
        clip = step(
            "manim",
            client.post,
            f"{API}/manim/render",
            json={"template": "gradient_descent", "params": {"steps": 4}, "duration": 4},
        )
        print("   clip:", clip["src"], f"{clip['width']}x{clip['height']}")

        boarded = step("storyboard", client.post, f"{API}/projects/{pid}/storyboard")
        for s in boarded["shots"]:
            scene = s["scene"] or {}
            types = [e["type"] for e in scene.get("elements", [])]
            print(
                f"   {s['order_index'] + 1}. {s['title']} → {s['dsl_status']} v{s['scene_version']} "
                f"elements={types} animations={len(scene.get('animations', []))} duration={scene.get('duration')}"
            )
            if s["dsl_errors"]:
                print("      errors:", s["dsl_errors"][:3])

        voiced = step("tts", client.post, f"{API}/projects/{pid}/tts", json={})
        print(
            "   audio:",
            [
                f"{s['audio_duration']:.1f}s" if s["audio_duration"] else "—"
                for s in voiced["shots"]
            ],
        )
        print("   subtitles:", [len(s["subtitles"] or []) for s in voiced["shots"]])

        job = step("export", client.post, f"{API}/projects/{pid}/export")
        started = time.perf_counter()
        while True:
            status = client.get(f"{API}/render-jobs/{job['id']}").json()
            print(
                f"   [{time.perf_counter() - started:5.0f}s] {status['status']:8} {status['progress']:.2f} {status['current_step'] or ''}",
                flush=True,
            )
            if status["status"] in ("succeeded", "failed"):
                break
            time.sleep(5)
        if status["status"] != "succeeded":
            print("   export failed:", status["error"])
            sys.exit(1)

        video = client.get(f"{API}/render-jobs/{job['id']}/download").content
        (OUT_DIR / "acceptance.mp4").write_bytes(video)
        (OUT_DIR / "project.json").write_text(
            json.dumps(
                {"project": pid, "job": job["id"], "detail": voiced}, ensure_ascii=False, indent=1
            )
        )
        print(
            f"done: project={pid} job={job['id']} video={len(video)} bytes → {OUT_DIR / 'acceptance.mp4'}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", help="已有项目 id：跳过创建，已有策划/分镜则跳过对应步骤")
    args = parser.parse_args()
    main(args.resume)
