import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

# Add parent directory to path to import modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.llm import openrouter_complete_if_cache


async def test_openrouter_complete_if_cache():
    # Mock AsyncOpenAI
    with patch("pathyderm.llm.AsyncOpenAI") as MockAsyncOpenAI:
        mock_client = AsyncMock()
        MockAsyncOpenAI.return_value = mock_client

        # Mock response
        mock_response = MagicMock()
        mock_choice = MagicMock()
        mock_message = MagicMock()
        mock_message.content = "Test response from OpenRouter"
        mock_choice.message = mock_message
        mock_response.choices = [mock_choice]

        mock_client.chat.completions.create.return_value = mock_response

        # Call function
        result = await openrouter_complete_if_cache(
            model="openai/gpt-3.5-turbo", prompt="Hello", api_key="fixture-openrouter-key"
        )

        # Assertions
        assert result == "Test response from OpenRouter"

        # Verify client initialization
        MockAsyncOpenAI.assert_called_with(
            api_key="fixture-openrouter-key", base_url="https://openrouter.ai/api/v1"
        )

        # Verify create call
        mock_client.chat.completions.create.assert_called_once()
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["model"] == "openai/gpt-3.5-turbo"
        assert call_kwargs["extra_headers"] == {
            "HTTP-Referer": "https://pathrag.ai",
            "X-Title": "PathRAG",
        }


if __name__ == "__main__":
    try:
        asyncio.run(test_openrouter_complete_if_cache())
        print("Test passed!")
    except Exception as e:
        print(f"Test failed: {e}")
        raise e
