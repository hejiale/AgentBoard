import { useCallback, useEffect, useRef, useState } from 'react';
import { api, postJson } from '../api';
import type { GenerationJob } from '../types';

type GenerationKind = 'agent' | 'skill' | 'test_case';

interface Options {
  kind: GenerationKind;
  onDone: (job: GenerationJob) => void;
  onError: (message: string) => void;
}

export function useGenerationJob({ kind, onDone, onError }: Options) {
  const [job, setJob] = useState<GenerationJob | null>(null);
  const [running, setRunning] = useState(false);
  const timerRef = useRef<number | null>(null);
  const stoppedRef = useRef(true);
  const onDoneRef = useRef(onDone);
  const onErrorRef = useRef(onError);

  useEffect(() => {
    onDoneRef.current = onDone;
    onErrorRef.current = onError;
  }, [onDone, onError]);

  const stop = useCallback(() => {
    stoppedRef.current = true;
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const reset = useCallback(() => {
    stop();
    setJob(null);
    setRunning(false);
  }, [stop]);

  useEffect(() => () => stop(), [stop]);

  const start = useCallback(
    async (payload: unknown) => {
      stop();
      stoppedRef.current = false;
      setRunning(true);
      setJob(null);
      const base =
        kind === 'agent'
          ? '/agents/generate'
          : kind === 'skill'
            ? '/skills/generate'
            : '/test-cases/refine';

      let started: GenerationJob;
      try {
        started = await postJson<GenerationJob>(`${base}/jobs`, payload);
      } catch (err) {
        stoppedRef.current = true;
        setRunning(false);
        throw err;
      }
      if (stoppedRef.current) return;
      setJob(started);

      const poll = async () => {
        if (stoppedRef.current) return;
        try {
          const next = await api<GenerationJob>(`${base}/jobs/${started.id}`);
          if (stoppedRef.current) return;
          setJob(next);
          if (next.status === 'running') {
            timerRef.current = window.setTimeout(poll, 400);
            return;
          }
          setRunning(false);
          if (next.status === 'done') {
            onDoneRef.current(next);
          } else {
            onErrorRef.current(next.error || 'AI 生成失败');
          }
        } catch (err) {
          if (stoppedRef.current) return;
          setRunning(false);
          onErrorRef.current((err as Error).message);
        }
      };

      timerRef.current = window.setTimeout(poll, 250);
    },
    [kind, stop],
  );

  return { job, running, start, reset, stop };
}