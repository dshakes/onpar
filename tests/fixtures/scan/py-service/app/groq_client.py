from openai import OpenAI

client = OpenAI(base_url="https://api.groq.com/openai/v1")
client.chat.completions.create(model="openai/gpt-oss-120b", messages=[])
