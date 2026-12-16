#!/usr/bin/env bash
# Upload ArabLingo to a Hugging Face Space (Docker).  Usage:  ./scripts/deploy_hf.sh USERNAME/SPACE_NAME
# Secrets are NOT uploaded: backend/.env, databases, .venv and node_modules are excluded.
# When git asks for a password, paste your Hugging Face access token (Write) — not your account password.
set -euo pipefail
SPACE="${1:?usage: ./scripts/deploy_hf.sh USERNAME/SPACE_NAME}"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/hf-$(basename "$SPACE")"

command -v git >/dev/null || { echo "git is missing: sudo apt install -y git"; exit 1; }
command -v rsync >/dev/null || { echo "rsync is missing: sudo apt install -y rsync"; exit 1; }
git config --global user.name >/dev/null || git config --global user.name "ArabLingo team"
git config --global user.email >/dev/null || git config --global user.email "arablingo@users.noreply.huggingface.co"

if [ ! -d "$DEST/.git" ]; then
  git clone "https://huggingface.co/spaces/$SPACE" "$DEST"
fi
rsync -a --delete \
  --exclude '.git' --exclude '.venv' --exclude 'node_modules' --exclude 'frontend/dist' \
  --exclude '*.db' --exclude '.env' --exclude '__pycache__' --exclude '.pytest_cache' \
  --exclude 'ai_eval/results' \
  "$SRC/" "$DEST/"

cd "$DEST"
if find . -name '.env' -not -path './.git/*' | grep -q .; then echo "Refusing: a .env file would be uploaded"; exit 1; fi
git add -A
if git diff --cached --quiet; then echo "Nothing changed."; exit 0; fi
git commit -q -m "ArabLingo update $(date -u +%Y-%m-%dT%H:%MZ)"
git push
echo
echo "Uploaded. The Space rebuilds automatically (the first build takes a while)."
echo "Follow it at: https://huggingface.co/spaces/$SPACE  (Logs → Build)"
