import OpenAI from "openai";

export const client = new OpenAI({ baseURL: "http://localhost:8080/v1", apiKey: "local" });
