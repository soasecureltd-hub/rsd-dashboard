import { useEffect, useRef } from 'react';

/**
 * Call `fn` now, then every `intervalMs` while the tab is visible.
 * Re-starts when `deps` change; stops on unmount. Calls never overlap.
 */
export default function usePolling(fn, intervalMs, deps = []) {
  const fnRef = useRef(fn);
  fnRef.current = fn;

  useEffect(() => {
    let stopped = false;
    let timer = null;
    let running = false;

    const tick = async () => {
      if (stopped) return;
      if (document.visibilityState === 'visible' && !running) {
        running = true;
        try {
          await fnRef.current();
        } finally {
          running = false;
        }
      }
      if (!stopped) timer = setTimeout(tick, intervalMs);
    };

    const onVisible = () => {
      if (document.visibilityState === 'visible' && !running) {
        clearTimeout(timer);
        tick();
      }
    };

    tick();
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intervalMs, ...deps]);
}
