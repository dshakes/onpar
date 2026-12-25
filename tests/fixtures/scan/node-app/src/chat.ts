import { GoogleGenAI } from "@google/genai";
import { AzureOpenAI } from "openai";

const azure = new AzureOpenAI({ endpoint: "https://example.openai.azure.com" });
export const ask = (q: string) =>
  azure.chat.completions.create({ model: "my-deployment", messages: [], response_format: { type: "json_object" } });

const ai = new GoogleGenAI({});
export const see = (q: string) =>
  ai.models.generateContentStream({ model: "gemini-3.8-flash", contents: q });
