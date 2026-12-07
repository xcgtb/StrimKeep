"""版本号只有一个来源：backend/strimkeep/__init__.py。

历史上镜像 tag 在 docker-compose.yml 和 scripts/deploy_config.py 里各写一份，
其中一份还被测试钉死在 0.6.5；后端和前端升到 0.7.0 后，容器一直跑 0.6.5 的标签，
页面显示 0.7.0，回滚和排查都分不清在跑哪一版。这里把落点全部钉住。
"""
import importlib.util
import json
import re
from pathlib import Path

from strimkeep import __version__


ROOT = Path(__file__).resolve().parents[2]
IMAGE = re.compile(r'(?m)^\s*image:\s*(\S*strimkeep\S*)\s*$')


def test_default_compose_pulls_published_image():
    refs = IMAGE.findall((ROOT / 'docker-compose.yml').read_text(encoding='utf-8'))
    assert refs == ['ghcr.io/xcgtb/strimkeep:latest'], f'默认 compose 应跟随发布镜像，实际 {refs}'


def test_dev_compose_builds_local_image():
    text = (ROOT / 'docker-compose.dev.yml').read_text(encoding='utf-8')
    assert IMAGE.findall(text) == ['strimkeep:dev']
    assert re.search(r'(?m)^\s*build:\s*\.\s*$', text), '源码构建覆盖文件必须带 build: .'


def test_frontend_package_version_matches_backend_version():
    package = json.loads((ROOT / 'frontend/package.json').read_text(encoding='utf-8'))
    assert package['version'] == __version__
    lock = json.loads((ROOT / 'frontend/package-lock.json').read_text(encoding='utf-8'))
    assert lock['version'] == __version__
    assert lock['packages']['']['version'] == __version__


def test_readme_heading_has_no_version():
    heading = (ROOT / 'README.md').read_text(encoding='utf-8').splitlines()[0]
    assert heading == '# 🎬 StrimKeep'


def test_deploy_config_renders_current_version_not_a_constant():
    path = ROOT / 'scripts/deploy_config.py'
    spec = importlib.util.spec_from_file_location('deploy_version_check', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text = module.convert({'name': 'existing', 'services': {'strimkeep': {'environment': {}}}})
    assert f'image: strimkeep:{__version__}' in text
    assert '${' not in text


def test_version_script_reports_no_drift():
    path = ROOT / 'scripts/version.py'
    spec = importlib.util.spec_from_file_location('version_script_check', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    version, problems = module.check()
    assert version == __version__
    assert problems == [], problems


def test_webhook_token_is_generated_server_side():
    backend = (ROOT / 'backend/strimkeep/api/phase5_api.py').read_text(encoding='utf-8')
    frontend = (ROOT / 'frontend/src/Sync.vue').read_text(encoding='utf-8')
    assert 'secrets.token_urlsafe(24)' in backend
    assert 'Math.random' not in frontend


def test_compose_has_no_hardcoded_password():
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    # 只要求「引用环境变量」：模板用 ${ADMIN_PASSWORD}，老写法是 ${ADMIN_PASSWORD:-默认值}，
    # 两种都算合格；这条原本写死了带冒号的写法，改模板就误报。
    assert ('ADMIN_PASSWORD=${ADMIN_PASSWORD}' in compose
            or 'ADMIN_PASSWORD=${ADMIN_PASSWORD:' in compose), compose[:200]
    assert 'zzx1234567890' not in compose


def test_deploy_config_moves_password_into_env(tmp_path):
    """更新流程不能把解析后的口令写回 compose：应搬进 .env 只留变量引用。"""
    import importlib.util

    path = ROOT / 'scripts/deploy_config.py'
    spec = importlib.util.spec_from_file_location('sk_deploy_config', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    env = tmp_path / '.env'
    env.write_text("ADMIN_USERNAME='admin'\n", encoding='utf-8')
    assert module.env_reference('ADMIN_PASSWORD', 'secret-pass-1234', str(env)) == '${ADMIN_PASSWORD}'
    text = env.read_text(encoding='utf-8')
    assert 'ADMIN_PASSWORD=secret-pass-1234' in text
    assert 'ADMIN_USERNAME' in text                     # 其它键保留
    module.env_reference('ADMIN_PASSWORD', 'another-pass-5678', str(env))
    text = env.read_text(encoding='utf-8')
    assert text.count('ADMIN_PASSWORD=') == 1 and 'another-pass-5678' in text
    # 没有 .env 路径、或口令含单引号时退回字面值，不卡住更新
    assert module.env_reference('ADMIN_PASSWORD', 'plain-value', None) == 'plain-value'
    assert module.env_reference('ADMIN_PASSWORD', "a'b", str(env)) == "a'b"

    model = {'name': 'x', 'services': {'strimkeep': {'environment': {'ADMIN_PASSWORD': 'p@ss-1234'},
                                                     'volumes': []}}}
    rendered = module.convert(model, str(env))
    assert 'ADMIN_PASSWORD=${ADMIN_PASSWORD}' in rendered
    assert 'p@ss-1234' not in rendered
