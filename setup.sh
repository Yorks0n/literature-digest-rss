#!/usr/bin/env bash
set -euo pipefail

# Setup script for Google Antigravity Remote Agents (or any Linux VPS/local host).
# Uses paths relative to this script's directory instead of hardcoding /workspace.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_DIR="${ZOTWATCH_WORKSPACE:-$ROOT_DIR}"
ENGINE_DIR="${ZOTWATCH_ENGINE_DIR:-$ROOT_DIR/../ZotWatch}"
VENV_DIR="${ZOTWATCH_VENV:-$ROOT_DIR/zotwatch-venv}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

echo "[1/5] Checking paths..."
echo "  ROOT_DIR:      $ROOT_DIR"
echo "  WORKSPACE_DIR: $WORKSPACE_DIR"
echo "  ENGINE_DIR:    $ENGINE_DIR"
echo "  VENV_DIR:      $VENV_DIR"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "ERROR: $PYTHON_BIN not found." >&2
  exit 1
fi
"$PYTHON_BIN" --version

# Clone ZotWatch only if not already attached/cloned.
if [ ! -d "$ENGINE_DIR/.git" ] && [ ! -f "$ENGINE_DIR/pyproject.toml" ]; then
  echo "[2/5] Cloning Yorks0n/ZotWatch into $ENGINE_DIR..."
  git clone --depth 1 https://github.com/Yorks0n/ZotWatch.git "$ENGINE_DIR"
else
  echo "[2/5] Using existing ZotWatch repo at $ENGINE_DIR"
fi

echo "[3/5] Creating virtual environment and installing ZotWatch (editable)..."
if [ ! -x "$VENV_DIR/bin/python" ]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
python -m pip install --upgrade pip -q
pip install --extra-index-url https://download.pytorch.org/whl/cpu -e "$ENGINE_DIR"
pip install -q beautifulsoup4

echo "[4/5] Pre-downloading sentence-transformers model (all-MiniLM-L6-v2)..."
python - << 'EOF'
from sentence_transformers import SentenceTransformer
import faiss

model = SentenceTransformer("all-MiniLM-L6-v2")
vec = model.encode(["plant biology genomics single-cell bioinformatics"])
print("Model loaded cleanly. Embedding shape:", vec.shape, "FAISS:", faiss.__version__)
EOF

echo "[5/5] Verifying workspace config & scripts..."
mkdir -p "$WORKSPACE_DIR"/{config,scripts,data,reports,logs}
zotwatch config validate --workspace "$WORKSPACE_DIR"
python -m py_compile \
  "$WORKSPACE_DIR/scripts/enrich_abstracts.py" \
  "$WORKSPACE_DIR/scripts/publish_digest_rss.py"

echo "Setup complete."
echo "Next: ensure ZOTERO_USER_ID, ZOTERO_API_KEY, CROSSREF_MAILTO, and GITHUB_TOKEN are configured in Environment/Secrets (do not commit .env)."
