package main

import (
	"context"

	"github.com/openai/openai-go/v3"
)

func main() {
	c := openai.NewClient()
	c.Chat.Completions.New(context.TODO(), openai.ChatCompletionNewParams{Model: "gpt-6-luna"})
}
