"""Phase 2 test: python test_llm.py"""
import json

from travelmate import config
from travelmate.llm import LLMError, chat, list_models

print(f"Model in use: {config.GROQ_MODEL}\n")

try:
    # Test 1: which models can my account use?
    models = list_models()
    print(f"[PASS] Connected to Groq. {len(models)} models available:")
    for name in models:
        print("   ", name)
    print()

    # Test 2: a plain chat message
    reply = chat([{"role": "user", "content": "Reply with exactly: TravelMate is online"}])
    print("[PASS] Chat reply:", reply.content)
    print()

    # Test 3: can the model decide to call a tool?
    weather_tool = [{
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Get the weather forecast for a city",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "description": "City name"}},
                "required": ["city"],
            },
        },
    }]
    reply = chat([{"role": "user", "content": "What's the weather like in Paris?"}], tools=weather_tool)
    if reply.tool_calls:
        call = reply.tool_calls[0]
        print("[PASS] Model asked to call a tool:", call.function.name, call.function.arguments)
        json.loads(call.function.arguments)  # make sure the arguments are valid JSON
        print("[PASS] Tool arguments are valid JSON")
    else:
        print("[FAIL] Model answered in text instead of calling the tool:", reply.content)
        print("       Try a different model in .env (see the list above).")

except LLMError as exc:
    print("[FAIL]", exc)
except RuntimeError as exc:
    print("[FAIL]", exc)