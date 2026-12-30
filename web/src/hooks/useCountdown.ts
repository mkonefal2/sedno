import { useEffect, useState } from 'react';

interface CountdownParts {
  hours: string;
  minutes: string;
  seconds: string;
}

function resolveTargetTimestamp(nextEditionAt: string): number {
  const now = Date.now();
  const parsed = Date.parse(nextEditionAt);

  if (!Number.isNaN(parsed) && parsed > now) {
    return parsed;
  }

  // Fallback: next upcoming 07:00 local time so the countdown stays positive.
  const nextMorning = new Date(now);
  nextMorning.setHours(7, 0, 0, 0);
  if (nextMorning.getTime() <= now) {
    nextMorning.setDate(nextMorning.getDate() + 1);
  }
  return nextMorning.getTime();
}

function computeCountdown(targetMs: number): CountdownParts {
  const diffSec = Math.max(0, Math.floor((targetMs - Date.now()) / 1000));
  const hours = Math.floor(diffSec / 3600);
  const minutes = Math.floor((diffSec % 3600) / 60);
  const seconds = diffSec % 60;

  return {
    hours: String(hours).padStart(2, '0'),
    minutes: String(minutes).padStart(2, '0'),
    seconds: String(seconds).padStart(2, '0'),
  };
}

export function useCountdown(nextEditionAt: string): CountdownParts {
  const [countdown, setCountdown] = useState<CountdownParts>(() =>
    computeCountdown(resolveTargetTimestamp(nextEditionAt))
  );

  useEffect(() => {
    const update = () => {
      const target = resolveTargetTimestamp(nextEditionAt);
      setCountdown(computeCountdown(target));
    };

    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [nextEditionAt]);

  return countdown;
}
