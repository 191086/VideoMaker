"""LLM 连通性自检：用当前配置的 LLM 跑一次「策划 + 单个分镜场景」。

用法：
    cd apps/api && uv run python -m scripts.llm_smoke            # 使用 .env 中的配置
    cd apps/api && uv run python -m scripts.llm_smoke --mock     # 强制使用 mock
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time

from app.core.config import get_settings
from app.schemas.scene import validate_scene
from app.services.director import Director
from app.services.llm import get_llm


async def main(use_mock: bool) -> int:
    if use_mock:
        os.environ["LLM_PROVIDER"] = "mock"
        get_settings.cache_clear()
    llm = get_llm()
    settings = get_settings()
    print(
        f"LLM provider: {llm.provider}"
        + ("" if llm.provider == "mock" else f" ({settings.llm_model} @ {settings.llm_base_url})")
    )
    director = Director(llm)

    started = time.perf_counter()
    plan = await director.plan(topic="梯度下降", audience="算法工程师", target_duration=60)
    print(f"[plan] {time.perf_counter() - started:.1f}s → {plan['title']}")

    started = time.perf_counter()
    result = await director.scene(
        shot_id="smoke_1",
        shot_title="核心原理",
        narration="梯度下降的核心是用负梯度方向更新参数。",
        visual="公式 + 坐标系",
        duration=10,
        index=0,
        total=1,
        topic="梯度下降",
    )
    elapsed = time.perf_counter() - started
    if result.success:
        scene = result.scene or {}
        types = [el["type"] for el in scene.get("elements", [])]
        print(f"[scene] {elapsed:.1f}s, attempts={result.attempts} → elements={types}")
        assert validate_scene(scene).success
        print(json.dumps(scene, ensure_ascii=False, indent=2)[:1200])
        return 0
    print(f"[scene] FAILED after {result.attempts} attempts ({elapsed:.1f}s):")
    for issue in result.issue_lines():
        print(f"  - {issue}")
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true", help="强制使用 mock 导演")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.mock)))
