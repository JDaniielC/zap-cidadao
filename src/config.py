from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://cidadao:cidadao_dev@localhost:5432/cidadao"
    redis_url: str = "redis://localhost:6379/0"
    cgu_api_token: str = ""

    # Camara API
    camara_base_url: str = "https://dadosabertos.camara.leg.br/api/v2"
    camara_items_per_page: int = 100

    # Senado API
    senado_base_url: str = "https://legis.senado.leg.br/dadosabertos"

    # TSE
    tse_ckan_url: str = "https://dadosabertos.tse.jus.br/api/3/action"

    # LLM (OpenRouter)
    openrouter_api_key: str = ""
    llm_model: str = "google/gemini-2.0-flash-001"
    llm_base_url: str = "https://openrouter.ai/api/v1"

    # Twilio WhatsApp
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_number: str = ""  # "whatsapp:+14155238886" (sandbox)

    model_config = {"env_file": "config/.env", "env_file_encoding": "utf-8"}


settings = Settings()
