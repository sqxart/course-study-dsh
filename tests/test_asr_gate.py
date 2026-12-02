"""Regression for the ASR safety gates, driven through the real CLI entry (asr_mimo.main).

Everything is fake: temporary TOML configs, placeholder keys, a local stand-in media file,
mocked ffmpeg/ffprobe and a mocked urlopen that records every request. No real course audio,
no paid API, no network. Endpoints use the reserved .invalid TLD so a leaked request could
not reach a real host even if a mock failed.
"""

import importlib.util
import json
import os
import sys
import tempfile
import tomllib
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec = importlib.util.spec_from_file_location('asr_mimo_gate', ROOT / 'scripts' / 'asr_mimo.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


asr = load()

MIMO = 'https://api.xiaomimimo.com/v1/chat/completions'
CUSTOM = 'https://asr.example-test.invalid/v1/chat/completions'
OTHER = 'https://other.example-test.invalid/v1/chat/completions'
KEY_VARS = ('MIMO_API_KEY', 'ASR_API_KEY', 'GROQ_API_KEY', 'CUSTOM_ASR_KEY')


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.status = 200
        self.headers = {}

    def read(self):
        return json.dumps(self.payload).encode('utf-8')

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Cli:
    """One fake CLI run: temp config/key/media, recorded requests and subprocess calls."""

    def __init__(self, config_text=None, mimo_key=None, env=None):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.config = self.base / 'private.toml'
        if config_text is not None:
            self.config.write_text(config_text, encoding='utf-8')
        self.mimo_key_file = self.base / 'mimo.key'
        if mimo_key is not None:
            self.mimo_key_file.write_text(mimo_key, encoding='utf-8')
        self.source = self.base / 'lesson.mp4'
        self.source.write_bytes(b'fake-media-not-real-audio')
        self.out = self.base / 'out-dir' / '2.1.txt'
        self.requests = []
        self.processes = []
        self.env = env or {}

    def cleanup(self):
        self._tmp.cleanup()

    def key_file(self, name, text):
        path = self.base / name
        path.write_text(text, encoding='utf-8')
        return path

    def _urlopen(self, request, timeout=None):
        self.requests.append({
            'url': request.full_url,
            'headers': {key.lower(): value for key, value in request.header_items()},
            'body': json.loads(request.data.decode('utf-8')) if request.data else None,
        })
        return FakeResponse({'choices': [{'message': {'content': ' fake transcript '}}],
                             'usage': {'seconds': 2}})

    def _run(self, command, **kwargs):
        self.processes.append([str(part) for part in command])
        if str(command[0]).endswith('ffprobe'):
            return types.SimpleNamespace(returncode=0, stdout='2.0\n', stderr='')
        Path(command[-1]).write_bytes(b'fake-audio')
        return types.SimpleNamespace(returncode=0, stdout='', stderr='')

    def _environ(self):
        clean = {key: value for key, value in os.environ.items() if key not in KEY_VARS}
        clean.update(self.env)
        return clean

    def run(self, extra=(), source=None):
        argv = ['--source', str(source or self.source), '--out', str(self.out)] + list(extra)
        with mock.patch.object(asr, 'PRIVATE_CONFIG', self.config), \
                mock.patch.object(asr, 'DEFAULT_KEY_FILE', self.mimo_key_file), \
                mock.patch.object(asr, 'find_tool', lambda name: name), \
                mock.patch('urllib.request.urlopen', self._urlopen), \
                mock.patch('subprocess.run', self._run), \
                mock.patch.dict(os.environ, self._environ(), clear=True):
            try:
                code = asr.main(argv)
                error = None
            except SystemExit as exc:
                code = exc.code
                error = str(exc)
        return code, error


class GateTest(unittest.TestCase):
    """Off means off: no request, no ffmpeg, no output file, and a message that says how to fix it."""

    def cli(self, *args, **kwargs):
        harness = Cli(*args, **kwargs)
        self.addCleanup(harness.cleanup)
        return harness

    def assertStopped(self, harness, code, error, *fragments):
        self.assertIsNotNone(error, 'expected SystemExit, got return code {0}'.format(code))
        for fragment in fragments:
            self.assertIn(fragment, error)
        self.assertEqual(harness.requests, [], 'a request was sent while ASR was off')
        self.assertEqual(harness.processes, [], 'ffmpeg/ffprobe ran while ASR was off')
        self.assertFalse(harness.out.exists(), 'transcript was written while ASR was off')
        self.assertFalse(harness.out.parent.exists(), 'output directory was created while ASR was off')

    def assertRan(self, harness, code, error):
        self.assertIsNone(error, 'unexpected SystemExit: {0}'.format(error))
        self.assertEqual(code, 0)
        self.assertTrue(harness.out.is_file())
        self.assertEqual(harness.out.read_text(encoding='utf-8'), 'fake transcript\n')
        self.assertEqual(len(harness.requests), 1)

    def test_missing_config_blocks(self):
        harness = self.cli(config_text=None, mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'enabled = true', '--force', 'missing')

    def test_enabled_false_blocks(self):
        harness = self.cli('[asr]\nenabled = false\n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'enabled = false')

    def test_string_false_blocks(self):
        harness = self.cli('[asr]\nenabled = "false"\n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'not the TOML boolean true')

    def test_string_true_blocks(self):
        harness = self.cli('[asr]\nenabled = "true"\n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'not the TOML boolean true')

    def test_number_enabled_blocks(self):
        harness = self.cli('[asr]\nenabled = 1\n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'not the TOML boolean true')

    def test_missing_enabled_key_blocks(self):
        harness = self.cli('[asr]\nchunk_seconds = 90\n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'no [asr] enabled key')

    def test_broken_toml_blocks(self):
        harness = self.cli('[asr]\nenabled = \n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'unreadable')

    def test_asr_section_string_blocks(self):
        harness = self.cli('asr = "disabled"\n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, '[asr]', 'table', 'enabled = true')

    def test_asr_section_bool_blocks(self):
        harness = self.cli('asr = true\n', mimo_key='fake-mimo-key')
        code, error = harness.run()
        self.assertStopped(harness, code, error, '[asr]', 'table')

    def test_gate_fires_before_key_lookup(self):
        harness = self.cli(config_text=None)  # no key anywhere either
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'ASR is switched off')
        self.assertNotIn('no API key', error)

    def test_gate_fires_before_download(self):
        harness = self.cli(config_text=None, mimo_key='fake-mimo-key')
        code, error = harness.run(source='https://media.example-test.invalid/lesson.mp4')
        self.assertStopped(harness, code, error, 'ASR is switched off')

    def test_force_overrides_missing_config(self):
        harness = self.cli(config_text=None, env={'MIMO_API_KEY': 'fake-mimo-env'})
        code, error = harness.run(['--force'])
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['url'], MIMO)
        self.assertEqual(harness.requests[0]['headers'].get('api-key'), 'fake-mimo-env')

    def test_force_overrides_false(self):
        harness = self.cli('[asr]\nenabled = false\n', env={'MIMO_API_KEY': 'fake-mimo-env'})
        code, error = harness.run(['--force'])
        self.assertRan(harness, code, error)

    def test_python310_without_parser_blocks(self):
        harness = self.cli('[asr]\nenabled = true\n', env={'MIMO_API_KEY': 'fake-mimo-env'})
        with mock.patch.dict(sys.modules, {'tomllib': None, 'tomli': None}):
            code, error = harness.run()
        self.assertStopped(harness, code, error, 'tomli', 'ASR is switched off')

    def test_python310_with_tomli_reads_config(self):
        harness = self.cli('[asr]\nenabled = true\n', env={'MIMO_API_KEY': 'fake-mimo-env'})
        backport = types.ModuleType('tomli')
        backport.loads = tomllib.loads
        with mock.patch.dict(sys.modules, {'tomllib': None, 'tomli': backport}):
            code, error = harness.run()
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['url'], MIMO)

    def test_python310_without_parser_force_runs(self):
        harness = self.cli('[asr]\nenabled = true\n', env={'MIMO_API_KEY': 'fake-mimo-env'})
        with mock.patch.dict(sys.modules, {'tomllib': None, 'tomli': None}):
            code, error = harness.run(['--force'])
        self.assertRan(harness, code, error)


class CredentialTest(unittest.TestCase):
    """The key follows the final endpoint; MiMo keys never travel to another provider."""

    def cli(self, *args, **kwargs):
        harness = Cli(*args, **kwargs)
        self.addCleanup(harness.cleanup)
        return harness

    def assertStopped(self, harness, code, error, *fragments):
        self.assertIsNotNone(error, 'expected SystemExit, got return code {0}'.format(code))
        for fragment in fragments:
            self.assertIn(fragment, error)
        self.assertEqual(harness.requests, [], 'a request was sent without a valid credential')
        self.assertEqual(harness.processes, [], 'ffmpeg ran without a valid credential')
        self.assertFalse(harness.out.exists())
        self.assertFalse(harness.out.parent.exists())

    def assertRan(self, harness, code, error):
        self.assertIsNone(error, 'unexpected SystemExit: {0}'.format(error))
        self.assertEqual(code, 0)
        self.assertTrue(harness.out.is_file())
        self.assertEqual(len(harness.requests), 1)

    def test_mimo_default_key_file_success(self):
        harness = self.cli('[asr]\nenabled = true\n', mimo_key='fake-mimo-file-key')
        code, error = harness.run()
        self.assertRan(harness, code, error)
        request = harness.requests[0]
        self.assertEqual(request['url'], MIMO)
        self.assertEqual(request['headers'].get('api-key'), 'fake-mimo-file-key')
        self.assertEqual(request['body']['model'], 'mimo-v2.5-asr')

    def test_mimo_env_success(self):
        harness = self.cli('[asr]\nenabled = true\n', env={'MIMO_API_KEY': 'fake-mimo-env'})
        code, error = harness.run()
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['headers'].get('api-key'), 'fake-mimo-env')

    def test_mimo_config_key_file_success(self):
        harness = self.cli('[asr]\nenabled = true\n')
        key = harness.key_file('mimo-config.key', 'fake-mimo-config-key')
        harness.config.write_text(
            '[asr]\nenabled = true\nendpoint = "{0}"\nkey_file = "{1}"\n'.format(
                MIMO, str(key).replace('\\', '\\\\')), encoding='utf-8')
        code, error = harness.run()
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['headers'].get('api-key'), 'fake-mimo-config-key')

    def test_custom_provider_from_config_success(self):
        harness = self.cli('[asr]\nenabled = true\n', env={'MIMO_API_KEY': 'fake-mimo-env'})
        key = harness.key_file('custom.key', 'fake-custom-key')
        harness.config.write_text(
            '[asr]\nenabled = true\nendpoint = "{0}"\nmodel = "whisper-test"\n'
            'auth_style = "bearer"\nkey_file = "{1}"\n'.format(
                CUSTOM, str(key).replace('\\', '\\\\')), encoding='utf-8')
        code, error = harness.run()
        self.assertRan(harness, code, error)
        request = harness.requests[0]
        self.assertEqual(request['url'], CUSTOM)
        self.assertEqual(request['headers'].get('authorization'), 'Bearer fake-custom-key')
        self.assertNotIn('api-key', request['headers'])
        self.assertEqual(request['body']['model'], 'whisper-test')

    def test_cli_auth_style_api_key_overrides_config_bearer(self):
        harness = self.cli('[asr]\nenabled = true\n')
        key = harness.key_file('custom.key', 'fake-custom-key')
        harness.config.write_text(
            '[asr]\nenabled = true\nendpoint = "{0}"\nauth_style = "bearer"\nkey_file = "{1}"\n'.format(
                CUSTOM, str(key).replace('\\', '\\\\')), encoding='utf-8')
        code, error = harness.run(['--auth-style', 'api-key'])
        self.assertRan(harness, code, error)
        request = harness.requests[0]
        self.assertEqual(request['headers'].get('api-key'), 'fake-custom-key')
        self.assertNotIn('authorization', request['headers'])

    def test_cli_auth_style_bearer_overrides_config_api_key(self):
        harness = self.cli('[asr]\nenabled = true\n')
        key = harness.key_file('custom.key', 'fake-custom-key')
        harness.config.write_text(
            '[asr]\nenabled = true\nendpoint = "{0}"\nauth_style = "api-key"\nkey_file = "{1}"\n'.format(
                CUSTOM, str(key).replace('\\', '\\\\')), encoding='utf-8')
        code, error = harness.run(['--auth-style', 'bearer'])
        self.assertRan(harness, code, error)
        request = harness.requests[0]
        self.assertEqual(request['headers'].get('authorization'), 'Bearer fake-custom-key')
        self.assertNotIn('api-key', request['headers'])

    def test_custom_named_env_missing_blocks_even_with_force(self):
        harness = self.cli('[asr]\nenabled = true\nendpoint = "{0}"\n'.format(CUSTOM),
                           env={'MIMO_API_KEY': 'fake-mimo-env'})
        code, error = harness.run(['--provider-key-env', 'GROQ_API_KEY', '--force'])
        self.assertStopped(harness, code, error, 'GROQ_API_KEY', 'not set')

    def test_custom_named_env_missing_blocks_without_force(self):
        harness = self.cli('[asr]\nenabled = true\nendpoint = "{0}"\n'.format(CUSTOM),
                           env={'MIMO_API_KEY': 'fake-mimo-env'})
        code, error = harness.run(['--provider-key-env', 'GROQ_API_KEY'])
        self.assertStopped(harness, code, error, 'GROQ_API_KEY')

    def test_custom_never_reads_mimo_env_or_default_key_file(self):
        harness = self.cli('[asr]\nenabled = true\nendpoint = "{0}"\n'.format(CUSTOM),
                           mimo_key='fake-mimo-file-key',
                           env={'MIMO_API_KEY': 'fake-mimo-env', 'ASR_API_KEY': 'fake-asr-env'})
        code, error = harness.run()
        self.assertStopped(harness, code, error, 'no API key for', CUSTOM)

    def test_cli_endpoint_override_drops_config_key_file(self):
        harness = self.cli('[asr]\nenabled = true\n')
        key = harness.key_file('custom.key', 'fake-custom-key')
        harness.config.write_text(
            '[asr]\nenabled = true\nendpoint = "{0}"\nkey_file = "{1}"\n'.format(
                CUSTOM, str(key).replace('\\', '\\\\')), encoding='utf-8')
        code, error = harness.run(['--endpoint', OTHER])
        self.assertStopped(harness, code, error, 'no API key for', OTHER)

    def test_cli_endpoint_matching_config_keeps_key_file(self):
        harness = self.cli('[asr]\nenabled = true\n')
        key = harness.key_file('custom.key', 'fake-custom-key')
        harness.config.write_text(
            '[asr]\nenabled = true\nendpoint = "{0}"\nauth_style = "bearer"\nkey_file = "{1}"\n'.format(
                CUSTOM, str(key).replace('\\', '\\\\')), encoding='utf-8')
        code, error = harness.run(['--endpoint', CUSTOM + '/'])
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['headers'].get('authorization'), 'Bearer fake-custom-key')

    def test_cli_endpoint_mimo_does_not_reuse_custom_config_key(self):
        harness = self.cli('[asr]\nenabled = true\n', mimo_key='fake-mimo-file-key')
        key = harness.key_file('custom.key', 'fake-custom-key')
        harness.config.write_text(
            '[asr]\nenabled = true\nendpoint = "{0}"\nkey_file = "{1}"\n'.format(
                CUSTOM, str(key).replace('\\', '\\\\')), encoding='utf-8')
        code, error = harness.run(['--endpoint', MIMO])
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['url'], MIMO)
        self.assertEqual(harness.requests[0]['headers'].get('api-key'), 'fake-mimo-file-key')

    def test_custom_explicit_key_file_cli_success(self):
        harness = self.cli('[asr]\nenabled = true\nendpoint = "{0}"\n'.format(CUSTOM))
        key = harness.key_file('other.key', 'fake-other-key')
        code, error = harness.run(['--key-file', str(key), '--auth-style', 'bearer'])
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['headers'].get('authorization'), 'Bearer fake-other-key')

    def test_custom_explicit_api_key_cli_success(self):
        harness = self.cli('[asr]\nenabled = true\nendpoint = "{0}"\n'.format(CUSTOM))
        code, error = harness.run(['--api-key', 'fake-inline-key'])
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['headers'].get('api-key'), 'fake-inline-key')

    def test_custom_named_env_present_success(self):
        harness = self.cli('[asr]\nenabled = true\nendpoint = "{0}"\n'.format(CUSTOM),
                           env={'CUSTOM_ASR_KEY': 'fake-custom-env'})
        code, error = harness.run(['--provider-key-env', 'CUSTOM_ASR_KEY', '--auth-style', 'bearer'])
        self.assertRan(harness, code, error)
        self.assertEqual(harness.requests[0]['headers'].get('authorization'), 'Bearer fake-custom-env')

    def test_force_does_not_supply_credentials(self):
        harness = self.cli('[asr]\nenabled = false\n',
                           env={'MIMO_API_KEY': 'fake-mimo-env'})
        code, error = harness.run(['--force', '--endpoint', OTHER])
        self.assertStopped(harness, code, error, 'no API key for', OTHER)

    def test_custom_missing_key_file_blocks(self):
        harness = self.cli('[asr]\nenabled = true\nendpoint = "{0}"\n'.format(CUSTOM))
        code, error = harness.run(['--key-file', str(harness.base / 'absent.key')])
        self.assertStopped(harness, code, error, 'does not exist')


if __name__ == '__main__':
    unittest.main()
