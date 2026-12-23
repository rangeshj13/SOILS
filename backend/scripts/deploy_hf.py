"""Deploy the API to a free Hugging Face Docker Space.

Creates (or updates) two repos under your HF account:
  <user>/soils-leaf-model   public model repo with leaf_disease.onnx + .json
  <user>/soils-api          Docker Space running this backend (CPU basic, free)

Then sets the Space's secrets and variables. Needs `hf auth login` first.

  python -m scripts.deploy_hf --database-url 'postgresql+psycopg://...' \
      --cors-origins https://soils.vercel.app [--supabase-url https://<ref>.supabase.co]

GEMINI_API_KEY and ADMIN_API_KEY are read from backend/.env unless passed.
"""
import argparse
import secrets
from pathlib import Path

from dotenv import dotenv_values
from huggingface_hub import HfApi

BACKEND = Path(__file__).resolve().parent.parent

SPACE_README = """---
title: Soils API
emoji: 🌱
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 8000
pinned: false
---

FastAPI backend for Soils. Health check: `/health`.
"""

IGNORE = [
    ".venv/**", "**/__pycache__/**", ".pytest_cache/**", ".env", ".env.*",
    "uploads/**", "data/**", "training/**", "eval/results/**", "models/**",
    "*.db", "*.part", "README.md",
]


def main() -> None:
    env = dotenv_values(BACKEND / ".env")
    p = argparse.ArgumentParser()
    p.add_argument("--database-url", required=True)
    p.add_argument("--cors-origins", default="*")
    p.add_argument("--supabase-url", default=None)
    p.add_argument("--admin-phones", default="")
    p.add_argument("--gemini-api-key", default=env.get("GEMINI_API_KEY") or None)
    p.add_argument("--admin-api-key", default=env.get("ADMIN_API_KEY") or secrets.token_urlsafe(32))
    p.add_argument("--space", default="soils-api")
    p.add_argument("--model-repo", default="soils-leaf-model")
    a = p.parse_args()

    api = HfApi()
    user = api.whoami()["name"]
    model_id, space_id = f"{user}/{a.model_repo}", f"{user}/{a.space}"

    # 1. Leaf model (public, so the Space can download it without a token)
    api.create_repo(model_id, repo_type="model", exist_ok=True)
    for name in ("leaf_disease.onnx", "leaf_disease.json"):
        api.upload_file(path_or_fileobj=BACKEND / "models" / name, path_in_repo=name,
                        repo_id=model_id, repo_type="model")
    leaf_url = f"https://huggingface.co/{model_id}/resolve/main/leaf_disease.onnx"
    print("model  ", f"https://huggingface.co/{model_id}")

    # 2. Space settings (set before the code upload so the first build has them)
    api.create_repo(space_id, repo_type="space", space_sdk="docker", exist_ok=True)
    secrets_ = {"DATABASE_URL": a.database_url, "ADMIN_API_KEY": a.admin_api_key}
    if a.gemini_api_key:
        secrets_["GEMINI_API_KEY"] = a.gemini_api_key
    variables = {
        "LLM_PROVIDERS": "gemini,mock" if a.gemini_api_key else "mock",
        "CORS_ORIGINS": a.cors_origins,
        "LEAF_MODEL_URL": leaf_url,
        "AUTO_CREATE_TABLES": "true",
        "RUN_WORKER_IN_API": "true",
        "UPLOAD_DIR": "/tmp/uploads",
        "AUTH_REQUIRED": "true" if a.supabase_url else "false",
        "ADMIN_PHONES": a.admin_phones,
    }
    if a.supabase_url:
        variables["SUPABASE_URL"] = a.supabase_url
    for k, v in secrets_.items():
        api.add_space_secret(space_id, k, v)
    for k, v in variables.items():
        api.add_space_variable(space_id, k, v)

    # 3. Code
    api.upload_file(path_or_fileobj=SPACE_README.encode(), path_in_repo="README.md",
                    repo_id=space_id, repo_type="space")
    api.upload_folder(folder_path=BACKEND, repo_id=space_id, repo_type="space",
                      ignore_patterns=IGNORE, commit_message="Deploy Soils API")

    host = space_id.replace("/", "-").replace("_", "-").lower()
    print("space  ", f"https://huggingface.co/spaces/{space_id}")
    print("api    ", f"https://{host}.hf.space   (set as NEXT_PUBLIC_API_URL)")
    print("admin key is in the Space secrets (ADMIN_API_KEY)")


if __name__ == "__main__":
    main()
