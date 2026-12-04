#!/bin/sh
# NAS 分组门禁。--check-list 可在无 Docker 的工作区检查退场或改名的用例。
set -eu
PROJECT="${STRIMKEEP_HOME:-$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)}"
cd "$PROJECT"
. ./scripts/image_id.sh

run_group() {
    name=$1
    shift
    if [ "$phase" = check ]; then
        for file do
            [ -f "backend/$file" ] || { echo "$name 缺少 $file" >&2; return 1; }
        done
        return 0
    fi
    printf '\n=== %s ===\n' "$name"
    timeout -k 15 "${VERIFY_TIMEOUT:-900}" sh scripts/test_in_container.sh "$IMAGE" "$@" || {
        status=$?
        echo "门禁失败：$name（退出码 $status）" >&2
        return "$status"
    }
    sleep "${VERIFY_GAP:-30}"
}

groups() {
    run_group "核心流水线" tests/test_iteration1.py tests/test_iteration2.py tests/test_deep_delete.py tests/test_core_contract.py tests/test_app.py tests/test_jobs_repo.py || return 1
    run_group "归档与写入" tests/test_archive.py tests/test_console060.py || return 1
    run_group "同步与巡检" tests/test_sync_notice.py tests/test_sync_incremental.py tests/test_sync_local_scan.py tests/test_sync_trigger_parity.py tests/test_sync_isolation.py tests/test_sync_subtitle_adoption.py || return 1
    run_group "识别与命名" tests/test_organize.py tests/test_audio_representative.py tests/test_review_trace.py tests/test_multilang_identify.py tests/test_identify_alignment.py tests/test_tv_year_policy.py tests/test_unique_fallback.py tests/test_numeral_fallback.py tests/test_region_classification.py tests/test_scan_scope_authority.py || return 1
    run_group "身份与上下文" tests/test_identity_real_names.py tests/test_folder_context.py tests/test_play85.py tests/test_flow058.py || return 1
    run_group "未识别与字幕清理" tests/test_unrecognized063.py tests/test_empty_directories.py tests/test_cleanup_candidates.py tests/test_subtitle_release_names.py tests/test_duplicate_subtitles.py tests/test_merged_episode_copy.py tests/test_recycle_readback.py || return 1
    run_group "通知卡片" tests/test_cards062.py tests/test_message_templates.py tests/test_tg_notification_flow.py tests/test_telegram_error_redaction.py || return 1
    run_group "媒体信息" tests/test_native_media_info.py tests/test_share_task_details.py tests/test_phase2_share_pipeline.py tests/test_share_parent_hint.py tests/test_share_unidentified_layout.py tests/test_share_cleanup_async.py tests/test_share_schedule.py tests/test_emby_delivery_states.py tests/test_emby_prewarm.py tests/test_emby_scan_fallback.py tests/test_emby061.py || return 1
    run_group "转存与洗版" tests/test_transfer.py tests/test_upgrade.py || return 1
    run_group "离线与探索" tests/test_offline_throttle.py tests/test_explore_badge.py tests/test_offline_retry.py tests/test_channel_skip_offline.py || return 1
    run_group "资源接入与订阅" tests/test_resource_discovery.py tests/test_resource_inbox.py tests/test_resource_inbox_api.py tests/test_resource_inbox_health.py tests/test_subscriptions.py tests/test_intake_routing.py tests/test_channel_monitor.py tests/test_schema_migrations.py || return 1
    run_group "自检与计数" tests/test_ops0819.py tests/test_ops0820.py tests/test_ops0821.py tests/test_ops0822.py tests/test_ops0830.py tests/test_ops0831.py tests/test_ops0832.py tests/test_ops0833.py tests/test_notice_sidecars.py tests/test_ops0838.py tests/test_ops0839.py tests/test_ops0840.py tests/test_ops0841.py tests/test_backup_restore.py || return 1
    run_group "反代与媒体信息" tests/test_emby_proxy.py tests/test_media_inject.py tests/test_module_removal.py tests/test_housekeeping.py tests/test_reconcile_ledger.py tests/test_media_info_log.py tests/test_media_info_fallback.py || return 1
    run_group "库存与治理" tests/test_inventory.py tests/test_inventory_audit.py tests/test_inventory_stale.py tests/test_inventory_rules.py tests/test_inventory_preview.py tests/test_inventory_operations.py tests/test_inventory_operations_api.py tests/test_inventory_sources.py tests/test_inventory_snapshot.py tests/test_inventory_plans.py tests/test_inventory_executor.py tests/test_inventory_delete_adapter.py tests/test_inventory_job_gate.py tests/test_inventory_orphans.py tests/test_inventory_mapping.py tests/test_governance_parity_1212.py || return 1
}

phase=check
groups
if [ "${1:-}" = --check-list ]; then
    echo 'NAS 门禁文件清单有效'
    exit 0
fi
IMAGE=$(image_id "${1:-}")
printf '验证镜像：%s\n' "$IMAGE"
phase=test
groups
printf '\n全部通过：%s\n' "$IMAGE"
