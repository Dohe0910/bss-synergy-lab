#!/usr/bin/env bash
# Saves your free API keys to ~/.bss-keys (private to you). Nothing is shown while you type.
# Paste each key exactly as it is.
f=$HOME/.bss-keys
touch "$f"; chmod 600 "$f"
. "$f"
read -r -s -p "Gemini key (Enter to keep the old one): " g; echo
if [ -n "$g" ]; then GEMINI_API_KEY=$g; echo "  saved, length ${#GEMINI_API_KEY} (a Gemini key is 39)"; fi
read -r -s -p "Groq key (Enter to skip): " r; echo
if [ -n "$r" ]; then GROQ_API_KEY=$r; echo "  saved, length ${#GROQ_API_KEY} (a Groq key is 56)"; fi
read -r -s -p "DeepSeek key (Enter to skip; used by the daily Champions digest): " d; echo
if [ -n "$d" ]; then DEEPSEEK_API_KEY=$d; echo "  saved, length ${#DEEPSEEK_API_KEY}"; fi
read -r -p "Newest Gemini Flash model name (Enter to keep: ${GEMINI_MODEL:-none}): " m
[ -n "$m" ] && GEMINI_MODEL=$m
{
  [ -n "${GEMINI_API_KEY:-}" ] && printf "GEMINI_API_KEY='%s'\n" "$GEMINI_API_KEY"
  [ -n "${GROQ_API_KEY:-}" ] && printf "GROQ_API_KEY='%s'\n" "$GROQ_API_KEY"
  [ -n "${DEEPSEEK_API_KEY:-}" ] && printf "DEEPSEEK_API_KEY='%s'\n" "$DEEPSEEK_API_KEY"
  [ -n "${GEMINI_MODEL:-}" ] && printf "GEMINI_MODEL='%s'\n" "$GEMINI_MODEL"
} > "$f"
echo "Saved to $f"
