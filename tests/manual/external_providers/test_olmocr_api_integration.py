import asyncio
import base64

from openai import AsyncOpenAI

from pathyderm.db.orm import SessionLocal, UserSettings


async def test_api():
    # Get API Key
    db = SessionLocal()
    settings = db.query(UserSettings).filter(UserSettings.user_id == 4).first()
    api_key = settings.deepinfra_api_key
    db.close()

    if not api_key:
        print("No API key found!")
        return

    print(f"Using API Key: {api_key[:5]}...")

    # Read image
    with open("debug_image_1.png", "rb") as f:
        image_data = f.read()
        image_b64 = base64.b64encode(image_data).decode("utf-8")

    client = AsyncOpenAI(api_key=api_key, base_url="https://api.deepinfra.com/v1/openai")

    print("Sending request to OlmOCR...")
    try:
        response = await client.chat.completions.create(
            model="allenai/olmOCR-2-7B-1025",
            max_tokens=4096,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Transcreva todo o texto desta imagem em formato Markdown. IMPORTANTE: Se houver tabelas, transcreva-as EXCLUSIVAMENTE em formato HTML (tags <table>, <tr>, <td>, etc.), NUNCA use a sintaxe de tabela do Markdown. Não descreva a imagem, apenas extraia o texto.",
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                        },
                    ],
                }
            ],
        )
        result_text = response.choices[0].message.content
        print("\n--- API Response ---")
        print(f"'{result_text}'")
        print("--------------------")
    except Exception as e:
        print(f"API Error: {e}")


if __name__ == "__main__":
    asyncio.run(test_api())
