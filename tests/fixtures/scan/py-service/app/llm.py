import os

import boto3
from anthropic import Anthropic
from openai import OpenAI

client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
claude = Anthropic()
bedrock = boto3.client("bedrock-runtime", region_name="us-east-1")


def answer(q):
    return client.chat.completions.create(
        model="gpt-6.2-sol",
        messages=[{"role": "user", "content": q}],
        stream=True,
    )


def classify(q):
    return claude.messages.create(
        model="claude-sonnet-5-6",
        max_tokens=64,
        messages=[{"role": "user", "content": q}],
        tools=[],
    )


def summarize(q):
    return bedrock.converse(
        modelId="anthropic.claude-sonnet-5-6",
        messages=[{"role": "user", "content": [{"text": q}]}],
    )
