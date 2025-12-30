import os
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

class ChatEngine:
    def __init__(self):
        self.api_key = os.getenv("GROQ_API_KEY")
        # Default to a model, allow override or fallback
        self.model_name = "llama-3.1-8b-instant" 
        
    def get_llm(self):
        if not self.api_key:
            return None
        return ChatGroq(
            temperature=0.7, 
            groq_api_key=self.api_key, 
            model_name=self.model_name
        )

    def chat(self, message, history=None):
        llm = self.get_llm()
        if not llm:
            return "Error: Groq API Key not configured."
        
        messages = []
        if history:
            for msg in history:
                if msg['role'] == 'user':
                    messages.append(HumanMessage(content=msg['content']))
                elif msg['role'] == 'bot':
                    messages.append(AIMessage(content=msg['content']))
            
        # We don't need to append the current message again if it's already in history
        # via the app.py logic. currently app.py saves it BEFORE calling chat.
        # So we should check if the last message in history is the current message.
        # However, simpler logic: App.py saves it, passes full history. 
        # So 'history' contains the user's latest message at the end.
        
        # WAIT: app.py does: 
        # 1. Save User Msg
        # 2. Get All Msgs (includes User Msg) -> history
        # 3. Call chat(user_message, history)
        
        # So if I append HumanMessage(message) here, it might be duplicated if I also added it from history.
        # But `llm.invoke` expects the full conversation.
        # If `history` is provided, it IS the full conversation including the latest user prompt.
        
        if not history:
             messages.append(HumanMessage(content=message))
        
        try:
            response = llm.invoke(messages)
            return response.content
        except Exception as e:
            return f"Error communicating with AI: {str(e)}"
            
    def generate_title(self, user_message, bot_response):
        llm = self.get_llm()
        if not llm:
            return "New Chat"
            
        # Ask LLM to summarize
        prompt = f"Summarize the following conversation start into a short, 3-5 word title. Do not use quotes. \nUser: {user_message}\nBot: {bot_response}"
        try:
            response = llm.invoke([HumanMessage(content=prompt)])
            return response.content.strip()
        except:
            return "New Chat"
