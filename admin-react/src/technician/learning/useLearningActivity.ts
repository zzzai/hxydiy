import { useEffect, type MutableRefObject, type RefObject } from 'react';
import { activityClock, idlePeriod, pulsePeriod } from './learningActivity';
import type { LearningActor, LearningGateway } from './learningModel';

export function useLearningActivity(surface: RefObject<HTMLElement>, actor: LearningActor, gateway: LearningGateway,
  planId: string | undefined, entered: MutableRefObject<{ planId: string; at: number } | null>, warn: (failed: boolean) => void) {
  useEffect(() => {
    const node = surface.current;
    const cycle = gateway.cycle;
    if (!node || !planId || !cycle || actor.role !== 'technician') return;
    let mounted = true;
    let idleTimer: number | undefined;
    let heartbeat: number | undefined;
    const clock = activityClock(event => cycle.activity(actor, planId, event), failed => { if (mounted) warn(failed); });
    const foreground = () => document.visibilityState === 'visible' && document.hasFocus();
    function pause() {
      window.clearTimeout(idleTimer);
      window.clearInterval(heartbeat);
      heartbeat = undefined;
      clock.stop();
    }
    function engage() {
      if (!foreground()) return;
      clock.engage(performance.now());
      window.clearTimeout(idleTimer);
      idleTimer = window.setTimeout(pause, idlePeriod);
      heartbeat ??= window.setInterval(() => {
        if (foreground()) clock.pulse(performance.now());
        else pause();
      }, pulsePeriod);
    }
    function input(event: Event) {
      if (!event.isTrusted) return;
      const target = event.target;
      const pageKey = event instanceof KeyboardEvent && target === document.body &&
        ['PageDown', 'PageUp', 'ArrowDown', 'ArrowUp', 'Home', 'End', ' '].includes(event.key) && node!.querySelector('[data-learning-study]');
      if (pageKey || target instanceof Element && node!.contains(target) && target.closest('[data-learning-study]')) engage();
      else pause();
    }
    function checkVisibility() { if (!foreground()) pause(); }
    const events = ['pointerdown', 'touchstart', 'touchmove', 'keydown', 'wheel'];
    for (const type of events) document.addEventListener(type, input, { passive: true });
    document.addEventListener('visibilitychange', checkVisibility);
    window.addEventListener('blur', pause);
    window.addEventListener('pagehide', pause);
    const opening = entered.current;
    if (opening?.planId === planId && performance.now() - opening.at < pulsePeriod && foreground() && node.querySelector('[data-learning-study]')) {
      entered.current = null;
      engage();
    }
    return () => {
      mounted = false;
      pause();
      for (const type of events) document.removeEventListener(type, input);
      document.removeEventListener('visibilitychange', checkVisibility);
      window.removeEventListener('blur', pause);
      window.removeEventListener('pagehide', pause);
    };
  }, [actor, gateway, planId, surface, entered, warn]);
}
