import os
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.prebuilt import create_react_agent

from src.agent.prompts import SYSTEM_PROMPT, QUERY_PREFIX


def create_agent(tools: list, model_name: str = None, temperature: float = 0.2):
    model_name = model_name or os.getenv("GEMINI_MODEL", "gemini-3.1-pro-preview")
    llm = ChatGoogleGenerativeAI(
        model=model_name,
        temperature=temperature,
        google_api_key=os.getenv("GOOGLE_API_KEY"),
    )
    agent = create_react_agent(
        model=llm,
        tools=tools,
        prompt=SYSTEM_PROMPT,
    )
    return agent


class AgentSession:
    def __init__(self, agent):
        self._agent = agent
        self._message_history: list = []

    def query(self, user_question: str) -> str:
        formatted = QUERY_PREFIX.format(question=user_question)
        self._message_history.append(HumanMessage(content=formatted))

        result = self._agent.invoke({"messages": self._message_history})

        all_messages = result["messages"]
        # Find the last AIMessage that has no tool_calls (the final answer)
        final_message = None
        for msg in reversed(all_messages):
            if hasattr(msg, "content") and msg.__class__.__name__ == "AIMessage":
                tool_calls = getattr(msg, "tool_calls", [])
                if not tool_calls and msg.content:
                    final_message = msg
                    break

        if final_message is None:
            final_message = all_messages[-1]

        answer = final_message.content if hasattr(final_message, "content") else str(final_message)

        # Update history with the full message exchange from this turn
        self._message_history = list(all_messages)
        return answer

    def clear_history(self) -> None:
        self._message_history = []
