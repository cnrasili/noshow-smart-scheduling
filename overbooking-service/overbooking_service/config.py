from enum import StrEnum
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

from overbooking_service.rules import OverbookingRule

SERVICE_ROOT = Path(__file__).resolve().parents[1]


class ReminderSettings(BaseModel):
    """Confirmation and reminder message settings."""

    enabled: bool
    hours_before: float = Field(gt=0)
    dispatch_interval_seconds: int = Field(ge=1)
    max_attempts: int = Field(ge=1)


class RecoverySettings(BaseModel):
    """Job that schedules messages for bookings whose booked event was lost."""

    enabled: bool = True
    interval_seconds: int = Field(default=300, ge=1)
    # Only appointments booked within this many hours are recovered
    lookback_hours: float = Field(default=48, gt=0)


class DemoSettings(BaseModel):
    """Job that fills the days around today with dataset appointments."""

    enabled: bool = False
    interval_seconds: int = Field(default=60, ge=1)
    past_days: int = Field(default=30, ge=0)
    # Only slots of this length are filled
    slot_minutes: int = Field(default=12, ge=1)
    requests_per_day: int = Field(default=25, ge=1)


class AbTestSettings(BaseModel):
    """Reminder A/B test settings."""

    enabled: bool
    salt: str = Field(min_length=1)


class SessionDefinition(StrEnum):
    """What counts as the department's session for the KPIs."""

    # First slot start to last slot end of the day
    SLOTS = "slots"
    # The department's working hours of the weekday; days without working hours fall back to SLOTS
    SCHEDULE = "schedule"


class KpiSettings(BaseModel):
    """KPI calculation settings."""

    service_minutes: float = Field(gt=0)
    session: SessionDefinition = SessionDefinition.SLOTS


class Settings(BaseSettings):
    """Service settings read from environment variables and config.yaml."""

    model_config = SettingsConfigDict(
        yaml_file=SERVICE_ROOT / "config.yaml",
        env_nested_delimiter="__",
    )

    model_dir: Path = SERVICE_ROOT / "models"
    # Slot dates follow the clinic's local calendar
    clinic_timezone: ZoneInfo
    overbooking: OverbookingRule
    reminders: ReminderSettings
    # Defaults keep a service whose config.yaml predates the job starting
    message_recovery: RecoverySettings = RecoverySettings()
    demo: DemoSettings = DemoSettings()
    ab_test: AbTestSettings
    kpi: KpiSettings

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Environment variables override config.yaml
        return (init_settings, env_settings, YamlConfigSettingsSource(settings_cls))


settings = Settings()
