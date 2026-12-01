#!/usr/bin/env bash
# Saves your free API keys to ~/.bss-keys (private to you). Nothing is shown while you type.
# Made for a keyboard with no Shift: type a full stop (.) wherever a key has an underscore (_),
# and a comma (,) wherever it has a real full stop.
f=$HOME/.bss-keys
touch "$f"; chmod 600 "$f"
. "$f"
read -r -s -p "Gemini key (Enter to keep the old one): " g; echo
if [ -n "$g" ]; then g=${g//./_}; GEMINI_API_KEY=${g//,/.}; echo "  saved, length ${#GEMINI_API_KEY} (a Gemini key is 39)"; fi
read -r -s -p "Groq key, WITHOUT the first four letters gsk_ (Enter to skip): " r; echo
if [ -n "$r" ]; then r=${r//./_}; GROQ_API_KEY="gsk_${r//,/.}"; echo "  saved, length ${#GROQ_API_KEY} (a Groq key is 56)"; fi
read -r -p "Newest Gemini Flash model name (Enter to keep: ${GEMINI_MODEL:-none}): " m
[ -n "$m" ] && GEMINI_MODEL=$m
{
  [ -n "${GEMINI_API_KEY:-}" ] && printf "GEMINI_API_KEY='%s'\n" "$GEMINI_API_KEY"
  [ -n "${GROQ_API_KEY:-}" ] && printf "GROQ_API_KEY='%s'\n" "$GROQ_API_KEY"
  [ -n "${GEMINI_MODEL:-}" ] && printf "GEMINI_MODEL='%s'\n" "$GEMINI_MODEL"
} > "$f"
echo "Saved to $f"
