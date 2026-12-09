"""Cloud smoke-test CLI: python -m backend.app.cli --provider groq --list-models."""

import argparse
import asyncio
import json
import os

import httpx

from .agents.agent_engine import execute
from .api import default_provider
from .config import Settings
from .storage import make_store


async def main():
    parser = argparse.ArgumentParser(description="Run real hosted benchmarks using server environment credentials.")
    parser.add_argument("--provider", choices=["groq", "gemini"], default="groq")
    parser.add_argument("--list-models", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--task", default="refund-escalation")
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--api-url", default=os.getenv("ARENA_API_URL", ""),
                        help="Use a deployed Arena API; only ARENA_ACCESS_TOKEN is needed locally.")
    args = parser.parse_args()
    if not args.list_models and not args.model:
        parser.error("Choose --model from the runtime --list-models output.")
    settings = Settings()
    if args.api_url:
        async with httpx.AsyncClient(base_url=args.api_url.rstrip("/"), timeout=args.timeout + 45,
                                     headers={"Authorization": "Bearer " + settings.access_token}) as client:
            if args.list_models:
                response = await client.get("/api/providers")
            else:
                response = await client.post("/api/benchmarks/run", json={"provider": args.provider,
                    "model": args.model, "task_id": args.task, "timeout": args.timeout})
            if response.is_error:
                print(json.dumps({"error": response.json().get("detail", "Cloud API request failed.")}))
                raise SystemExit(1)
            result = response.json()
            if args.list_models:
                result = next(item for item in result["providers"] if item["id"] == args.provider)
            print(json.dumps(result, indent=2))
            if not args.list_models and not result["success"]:
                raise SystemExit(1)
        return
    provider = default_provider(args.provider, settings)
    if args.list_models:
        try:
            print(json.dumps({"provider": args.provider, "models": await provider.models()}, indent=2))
        finally:
            await provider.close()
        return
    record = await execute(args.task, args.provider, args.model, provider,
                           settings.data_dir / "environments", timeout=args.timeout)
    make_store(settings).save(record)
    print(json.dumps({"id": record["id"], "provider": record["provider"], "model": record["model"],
                      "status": record["status"], "success": record["success"], "error": record["error"],
                      "metrics": record["metrics"]}, indent=2))
    if not record["success"]:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
