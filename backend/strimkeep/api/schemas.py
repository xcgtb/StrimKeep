"""API 请求/响应的 Pydantic 契约模型。"""
from pydantic import BaseModel, ConfigDict, Field

from strimkeep.domain.organize_options import OrganizeOptions


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Login(Input):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=512)


class CloudThrottle(Input):
    """115 请求节奏：读接口慢一点只是慢，写接口太密会进风控。"""
    read_ms: int = Field(default=350, ge=0, le=5000)
    write_ms: int = Field(default=3000, ge=0, le=15000)
    burst: int = Field(default=15, ge=1, le=200)
    pause_ms: int = Field(default=30000, ge=0, le=600000)


class Settings(Input):
    cookie: str | None = Field(default=None, max_length=16000)
    tmdb_key: str | None = Field(default=None, max_length=1000)
    emby_url: str | None = Field(default=None, max_length=1000)
    emby_key: str | None = Field(default=None, max_length=1000)
    playback_base: str | None = Field(default=None, max_length=1000)
    cloud_throttle: CloudThrottle | None = None


class QRLogin(Input):
    app: str = Field(min_length=1, max_length=40)


class Source(Input):
    file_id: str = Field(pattern=r'^\d{1,24}$')


class OrganizeConfig(OrganizeOptions, Input):
    model_config = ConfigDict(extra="forbid")
    source_cids: list[str] = Field(default_factory=list, max_length=20)
    archive_cid: str = Field(default='', max_length=24)
    pending_cid: str = Field(default='', max_length=24)
    directory_labels: dict[str, str] = Field(default_factory=dict, max_length=30)
    retries: int = Field(default=1, ge=0, le=3)
    retry_interval: int = Field(default=2, ge=0, le=60)
    strm_delay: float = Field(default=1.5, ge=0, le=60)
    notify_emby: bool = True
    ffprobe_enabled: bool = True
    classify_enabled: bool = True
    wash_enabled: bool = True


UNRECOGNIZED_ITEM = (
    "state IN ('pending','review','skipped') "
    "AND step NOT IN ('人工忽略未识别','已人工忽略','已转手动匹配') "
    "AND (step LIKE '%未识别%' OR message LIKE '%未识别%')"
)


class DismissUnrecognized(Input):
    """人工确认未识别项：只改任务记录，不碰云端文件。"""
    item_ids: list[int] = Field(default_factory=list, max_length=200)


class ManualMatch(Input):
    """手动指定 TMDB 作品；整理仍走同一条归档/STRM 链路。"""
    tmdb_id: int = Field(ge=1, le=2_000_000_000)
    media_type: str = Field(pattern=r'^(movie|tv)$')
    season: int | None = Field(default=None, ge=0, le=1000)
    episode: int | None = Field(default=None, ge=1, le=100000)
    remember_alias: bool = False
