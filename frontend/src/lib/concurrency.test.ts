import { describe, expect, it } from "vitest";

import { createConcurrencyLimiter } from "./concurrency";

type Deferred<T> = {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
};

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

// Flush pending microtasks so queued tasks get a chance to start.
function flush(): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

describe("createConcurrencyLimiter", () => {
  it("runs at most maxConcurrent tasks at once and queues the rest", async () => {
    const limiter = createConcurrencyLimiter(2);
    const gates = [deferred<void>(), deferred<void>(), deferred<void>(), deferred<void>()];
    let started = 0;

    const results = gates.map((gate, index) =>
      limiter.run(async () => {
        started += 1;
        await gate.promise;
        return index;
      }),
    );

    await flush();
    // Only two of the four report runs are in flight; the other two wait.
    expect(started).toBe(2);
    expect(limiter.active).toBe(2);
    expect(limiter.pending).toBe(2);

    gates[0].resolve();
    await flush();
    // Freeing a slot starts exactly one queued run, never more.
    expect(started).toBe(3);
    expect(limiter.active).toBe(2);
    expect(limiter.pending).toBe(1);

    gates[1].resolve();
    gates[2].resolve();
    gates[3].resolve();
    expect(await Promise.all(results)).toEqual([0, 1, 2, 3]);
    expect(limiter.active).toBe(0);
    expect(limiter.pending).toBe(0);
  });

  it("resolves and rejects with each task's own outcome", async () => {
    const limiter = createConcurrencyLimiter(1);
    await expect(limiter.run(async () => 7)).resolves.toBe(7);
    await expect(
      limiter.run(async () => {
        throw new Error("boom");
      }),
    ).rejects.toThrow("boom");
  });

  it("keeps draining the queue after a task rejects", async () => {
    const limiter = createConcurrencyLimiter(1);
    const failing = limiter.run(async () => {
      throw new Error("nope");
    });
    const following = limiter.run(async () => "ok");

    await expect(failing).rejects.toThrow("nope");
    await expect(following).resolves.toBe("ok");
  });

  it("treats a non-positive limit as one in-flight task", async () => {
    const limiter = createConcurrencyLimiter(0);
    const first = deferred<void>();
    let started = 0;

    const running = limiter.run(async () => {
      started += 1;
      await first.promise;
    });
    void limiter.run(async () => {
      started += 1;
    });

    await flush();
    expect(started).toBe(1);
    expect(limiter.active).toBe(1);

    first.resolve();
    await running;
    await flush();
    expect(started).toBe(2);
  });
});
