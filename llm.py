"""Re-export src.core.llm at repo root for convenience and CLI health checks (`python llm.py`)."""
from src.core.llm import call_tier, get_config, health_check, load_dotenv

if __name__ == "__main__":
    import json
    print(json.dumps(health_check(), indent=2))
