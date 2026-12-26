"use client";

import { useEffect, useRef, useState } from "react";
import { POLL_BACKOFF_THRESHOLD, isJobActive, pollIntervalMs, type AiJob } from "@/lib/ai-job";
import { ApiError, api } from "@/lib/api";

/**
 * AI 任务的通用轮询（设计 §8）：正常 2 秒一次；连续失败 3 次起改 10 秒退避并置
 * connectionLost（任务仍在后台运行，别每 2 秒刷一次错误横幅）。轮询到终态后停表并
 * 交一次终态给 onJob，之后的展示与刷新由调用方处理。导出轮询不走这里（本期不动）。
 */
export function useJobPolling(options: { jobId: string | null; onJob: (job: AiJob) => void }): { connectionLost: boolean } {
  const { jobId, onJob } = options;
  // 连接中断按 job 记：jobId 变化（切任务 / 清空）时派生值自动复位，不用在 effect 里 setState。
  const [lost, setLost] = useState<{ jobId: string } | null>(null);
  // onJob 可能带着调用方最新的闭包；轮询定时器只建一次，从 ref 里取。
  const onJobRef = useRef(onJob);
  useEffect(() => {
    onJobRef.current = onJob;
  }, [onJob]);

  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    let consecutiveFailures = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const tick = () => {
      api
        .getAiJob(jobId)
        .then((job) => {
          if (cancelled) return;
          consecutiveFailures = 0;
          setLost(null);
          onJobRef.current(job);
          if (isJobActive(job)) schedule();
        })
        .catch((err: unknown) => {
          if (cancelled) return;
          // 任务不存在 / 无权限：退避也不会好，停止轮询（连接提示一并撤下）。
          if (err instanceof ApiError && (err.status === 404 || err.status === 401)) {
            setLost(null);
            return;
          }
          consecutiveFailures += 1;
          if (consecutiveFailures >= POLL_BACKOFF_THRESHOLD) setLost({ jobId });
          schedule();
        });
    };

    const schedule = () => {
      timer = setTimeout(tick, pollIntervalMs(consecutiveFailures));
    };

    schedule();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [jobId]);

  return { connectionLost: lost !== null && lost.jobId === jobId };
}
