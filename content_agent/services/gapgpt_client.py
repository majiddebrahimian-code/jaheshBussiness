import os

from openai import OpenAI


class GapGPTClient:
    DEFAULT_MODEL = "gpt-4o"

    MODEL_ENV_MAP = {
        "analyzer": "GAPGPT_ANALYZER_MODEL",
        "vision": "GAPGPT_VISION_MODEL",
        "researcher": "GAPGPT_RESEARCH_MODEL",
        "writer": "GAPGPT_WRITER_MODEL",
        "reviewer": "GAPGPT_REVIEWER_MODEL",
        "seo": "GAPGPT_SEO_MODEL",
        "llmo": "GAPGPT_LLMO_MODEL",
        "final_assessment": "GAPGPT_FINAL_ASSESSMENT_MODEL",
    }

    def __init__(self):
        api_key = os.getenv("GAPGPT_API_KEY")
        base_url = os.getenv("GAPGPT_BASE_URL")

        if not api_key or not base_url:
            raise ValueError("GapGPT configuration is missing.")

        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=45,
            max_retries=2,
        )

    def get_model(self, agent_type=None):
        if agent_type is None:
            return self.DEFAULT_MODEL

        if agent_type not in self.MODEL_ENV_MAP:
            raise ValueError(
                f"Unknown agent type: {agent_type}"
            )

        env_name = self.MODEL_ENV_MAP[agent_type]

        return os.getenv(env_name) or self.DEFAULT_MODEL

    def chat(
        self,
        messages,
        agent_type=None,
        model=None,
        tools=None,
        response_format=None,
        tool_choice=None,
        max_tokens=None,
        web_search_options=None,
        timeout=None,
    ):
        params = {
            "model": model or self.get_model(agent_type),
            "messages": messages,
        }

        if timeout is not None:
            params["timeout"] = timeout

        if tools:
            params["tools"] = tools

        if response_format:
            params["response_format"] = response_format

        if tool_choice is not None:
            params["tool_choice"] = tool_choice

        if max_tokens is not None:
            params["max_tokens"] = max_tokens

        if web_search_options is not None:
            params["web_search_options"] = web_search_options

        return self.client.chat.completions.create(**params)
    
    def research_with_web_search(
        self,
        instructions: str,
        input_text: str,
        max_output_tokens: int = 1500,
    ):
        return self.client.responses.create(
            model=self.get_model("researcher"),
            instructions=instructions,
            input=input_text,
            tools=[
                {"type": "web_search"}
            ],
            tool_choice="required",
            max_output_tokens=max_output_tokens,
        )