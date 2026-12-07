"""库存治理配置的模型与解析。

从 inventory_api.py 拆出的叶子模块：inventory_api 与 inventory_operations_api
都要用 InventoryConfig / inventory_config_value，之前一个从另一个 import 会形成
循环依赖；抽到独立叶子后两边都只依赖本模块。
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InventoryConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    tie: Literal['cloud', 'share'] = 'cloud'
    single_quality: bool = False
    single_gaps: bool = False
    # 决策模型（对应1.2.12 口径 strategy.decision）：quality_first / keep_local / keep_share
    decision: Literal['quality_first', 'keep_local', 'keep_share'] = 'quality_first'
    # 特别篇策略：compare（比画质）/ delete（两库都删）/ ignore（不动）
    special_action: Literal['compare', 'delete', 'ignore'] = 'compare'
    # 多季保护：compare（不让任何一边被掏空）/ off（逐季独立择优）
    multi_season_protect: Literal['compare', 'off'] = 'compare'
    season_ratio: float = Field(default=0.9, ge=0.5, le=1.0, allow_inf_nan=False)
    quiet_minutes: int = Field(default=15, ge=0, le=1440)
    scan_schedule_enabled: bool = False
    scan_interval_hours: int = Field(default=6, ge=1, le=168)
    # 白名单（1.2.12 exempt_keywords）：作品名命中任一关键词就豁免，不参与清理判定
    exempt_keywords: list[str] = Field(default_factory=list, max_length=50)
    # 作品身份：title_year（剧名+年份，默认）/ tmdb（TMDB 优先；
    # 同一编号对应多个剧名或年份时自动回退到剧名+年份）
    match_strategy: Literal['title_year', 'tmdb'] = 'title_year'


def inventory_config_value(value):
    return InventoryConfig.model_validate(value or {}).model_dump()
