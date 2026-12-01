import type { ActivityEvent } from './learningCycleModel';

export const pulsePeriod = 15_000;
export const idlePeriod = 60_000;

export function activityClock(post: (event: ActivityEvent) => Promise<unknown>, warn: (failed: boolean) => void,
  makeId: () => string = () => crypto.randomUUID(), now: () => number = () => performance.now()) {
  let session: { id: string; sequence: number; started: boolean; failed: boolean } | null = null;
  let lastInteraction = 0;
  let outstanding = 0;
  let tail = Promise.resolve();

  function send(active: NonNullable<typeof session>, kind: ActivityEvent['kind']) {
    const observed = now();
    outstanding++;
    tail = tail.then(async () => {
      try {
        if (active.failed || kind !== 'stop' && session !== active) return;
        // A delayed stop would credit background time at the server's receipt time.
        if (kind === 'stop' && (!active.started || now() - observed > 1_000)) return;
        const event = { session_id: active.id, sequence: ++active.sequence, kind };
        await post(event);
        if (kind === 'start') active.started = true;
        if (session === active) warn(false);
      } catch {
        active.failed = true;
        if (session === active) {
          session = null;
          warn(true);
        }
      } finally {
        outstanding--;
      }
    });
  }
  function stop() {
    if (!session) return;
    const previous = session;
    session = null;
    send(previous, 'stop');
  }
  return {
    engage(now: number) {
      if (now - lastInteraction >= idlePeriod) stop();
      lastInteraction = now;
      if (session) return;
      session = { id: makeId(), sequence: 0, started: false, failed: false };
      send(session, 'start');
    },
    pulse(now: number) {
      if (now - lastInteraction >= idlePeriod) stop();
      if (session && outstanding === 0) send(session, 'pulse');
    },
    stop,
    settled: () => tail,
  };
}
