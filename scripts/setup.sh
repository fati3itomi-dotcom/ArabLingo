#!/usr/bin/env bash
# One-time setup for local development (Linux / macOS). Run from the repository root.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== Python dependencies"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
# CPU-only PyTorch keeps the install small (CAMeL BERT runs fine on CPU)
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r backend/requirements.txt

echo "== CAMeL Tools model data (~1.1 GB)"
for p in morphology-db-msa-r13 morphology-db-egy-r13 morphology-db-glf-01 morphology-db-lev-01 \
         disambig-mle-calima-msa-r13 disambig-mle-calima-egy-r13 \
         disambig-bert-unfactored-msa disambig-bert-unfactored-egy dialectid-model26; do
  camel_data -i "$p"
done

echo "== OCR: install Tesseract with the Arabic model"
echo "   Ubuntu/Debian: sudo apt-get install -y tesseract-ocr tesseract-ocr-ara"
echo "   macOS:         brew install tesseract tesseract-lang"

echo "== Frontend"
(cd frontend && npm ci && npm run build)

[ -f backend/.env ] || cp backend/.env.example backend/.env
echo "Done. Start with:  source .venv/bin/activate && cd backend && uvicorn app.main:app --port 8000"
