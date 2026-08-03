// A small FIFO concurrency limiter. At most `maxConcurrent` tasks run at once;
// the rest wait in a queue and start as slots free up. DOM-free so it can be
// unit tested without jsdom.
//
// Used so opening a dashboard with many saved reports does not fire every
// report-run request at the customer's database at the same instant — the runs
// are capped and queued instead, while each card still renders the moment its
// own run resolves.

export type ConcurrencyLimiter = {
  // Run `task` once a slot is free, resolving or rejecting with its outcome.
  // Tasks start in the order they were queued.
  run: <T>(task: () => Promise<T>) => Promise<T>;
  // Tasks currently executing.
  readonly active: number;
  // Tasks queued but not yet started.
  readonly pending: number;
};

export function createConcurrencyLimiter(maxConcurrent: number): ConcurrencyLimiter {
  const limit = Math.max(1, Math.floor(maxConcurrent));
  const queue: Array<() => void> = [];
  let active = 0;

  const startNext = (): void => {
    if (active >= limit) {
      return;
    }
    const next = queue.shift();
    if (next === undefined) {
      return;
    }
    active += 1;
    next();
  };

  const run = <T>(task: () => Promise<T>): Promise<T> =>
    new Promise<T>((resolve, reject) => {
      const execute = (): void => {
        // Route a synchronous throw from task() through the promise too, and free
        // the slot on any outcome so the queue keeps draining even after a
        // failure.
        Promise.resolve()
          .then(task)
          .then(resolve, reject)
          .finally(() => {
            active -= 1;
            startNext();
          });
      };
      queue.push(execute);
      startNext();
    });

  return {
    run,
    get active() {
      return active;
    },
    get pending() {
      return queue.length;
    },
  };
}
