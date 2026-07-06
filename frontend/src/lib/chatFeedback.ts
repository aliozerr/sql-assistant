import type { ChatMessageFeedbackRating } from "../types";

/**
 * Map a chat feedback rating to the reason code persisted with the feedback.
 * Positive ratings record "correct", negative ratings "not_useful", and any
 * other rating (e.g. "neutral") records "unclear".
 */
export function getChatFeedbackReason(rating: ChatMessageFeedbackRating): string {
  if (rating === "positive") {
    return "correct";
  }
  if (rating === "negative") {
    return "not_useful";
  }
  return "unclear";
}
