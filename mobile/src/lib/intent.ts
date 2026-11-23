/**
 * The user's "looking for" text is sent as written (whitespace tidied, length capped).
 * No keyword rewriting: the live backend uses OpenAlex semantic search, which takes
 * natural language, and the offline sample matches words locally.
 */
export const MAX_INTENT_CHARS = 200;

export function cleanIntent(text: string): string {
  return text.replace(/\s+/g, ' ').trim().slice(0, MAX_INTENT_CHARS);
}

/** True when there is something to search for (otherwise the deck comes from interests). */
export const hasIntent = (text: string | undefined): text is string => !!text && cleanIntent(text).length >= 3;
