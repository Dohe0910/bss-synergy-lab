#!/usr/bin/env bash
# Shows which Gemini models still have free quota right now (200 = usable, 429 = used up today, 503 = busy).
. "$HOME/.bss-keys"
for m in gemini-3.6-flash gemini-3.5-flash gemini-3.5-flash-lite gemini-3.1-flash-lite gemini-3.7-flash gemini-3.8-flash; do
  printf "%-26s" "$m"
  curl -s -o /dev/null -w "%{http_code}\n" -H "x-goog-api-key: $GEMINI_API_KEY" -H "Content-Type: application/json" \
    -d '{"contents":[{"parts":[{"text":"hi"}]}]}' "https://generativelanguage.googleapis.com/v1beta/models/$m:generateContent"
done
