import { describe, expect, it } from "vitest";

import { getChatFeedbackReason } from "./chatFeedback";

describe("getChatFeedbackReason", () => {
  it("maps positive ratings to 'correct'", () => {
    expect(getChatFeedbackReason("positive")).toBe("correct");
  });

  it("maps negative ratings to 'not_useful'", () => {
    expect(getChatFeedbackReason("negative")).toBe("not_useful");
  });

  it("maps any other rating to 'unclear'", () => {
    expect(getChatFeedbackReason("neutral")).toBe("unclear");
  });
});
