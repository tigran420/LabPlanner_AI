from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "LabPlanner AI"

    # MongoDB
    mongo_uri: str = "mongodb://127.0.0.1:27017"
    mongo_db_name: str = "labplanner_db"

    # AI provider
    ai_provider: str = "ollama"

    # Ollama
    ollama_base_url: str = "http://10.0.2.2:11434"
    ollama_model: str = "qwen3.5:4b"
    ollama_timeout_seconds: float = 300.0

    # Maximum amount of extracted document text sent to AI
    ai_max_input_chars: int = 18000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
