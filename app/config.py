from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Core Trading App"
    secret_key: str = "change-this-in-production"
    database_url: str = "sqlite:///./trading.db"
    access_token_minutes: int = 1440
    cors_origins: str = "*"
    starting_capital: float = 10000000.0
    dhan_client_id: str | None = None
    dhan_access_token: str | None = None
    # When true (and credentials are valid), pull real last-traded data
    # from Dhan's REST option-chain snapshot — works even when the market
    # is closed. When false or Dhan is unreachable, fall back to the demo
    # price simulator.
    use_dhan: bool = False
    # Dhan option-chain REST is rate-limited (~1 request / 3s). The poller
    # sleeps this many seconds between snapshots.
    dhan_poll_seconds: int = 8
    # While the WebSocket feed is delivering ticks, LTPs come from the feed
    # and the chain snapshot only refreshes greeks / OI / IV.
    dhan_chain_seconds_when_live: int = 30
    # ATM +/- this many strikes are ingested from the Dhan chain.
    dhan_strikes_each_side: int = 15
    # How many nearest expiries to ingest, so the chain's expiry selector
    # offers the weekly plus the monthly, not just the single nearest.
    dhan_expiries: int = 4
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

settings = Settings()