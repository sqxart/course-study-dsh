"""Transcribe a course video (or a local audio file) with an OpenAI-compatible ASR endpoint.

The default provider is MiMo, which exposes ASR through a chat completion:
`POST https://api.xiaomimimo.com/v1/chat/completions` with `model=mimo-v2.5-asr`
and one `input_audio` part carrying base64 mp3/wav. Auth is the `api-key` header.

The endpoint is not MiMo-specific: any service that accepts the same `input_audio`
chat payload works — point `--endpoint` / `--model` at it, and use `--auth-style bearer`
when it wants `Authorization: Bearer <key>` instead of the `api-key` header.

The course player serves a signed direct MP4 (`s2.cldisk.com/.../sd.mp4?at_=...`), so the
pipeline is: download → ffmpeg to 16 kHz mono mp3 → chunk → base64 per chunk → transcript.

    python scripts/asr_mimo.py --source "<signed mp4 url>" --out runs/<task>/asr/2.1.txt
    python scripts/asr_mimo.py --source "<mp4>" --out out.txt `
        --endpoint https://api.groq.com/openai/v1/chat/completions `
        --model whisper-large-v3-turbo --auth-style bearer --provider-key-env GROQ_API_KEY

Transcription is OFF by default. It starts only when local/private.toml carries the real
TOML boolean `[asr] enabled = true`, or this run passes `--force`. A missing, unreadable or
key-less config, a non-boolean value (the string "false" included), and Python 3.10 without
a TOML parser all stop the run before any key is read, any media downloaded, ffmpeg started
or output file created. `--force` enables this run only; it never supplies credentials.

The credential is chosen for the FINAL endpoint, never the other way round. MiMo's official
endpoint keeps the original lookup: `--api-key`, then `$MIMO_API_KEY` / `$ASR_API_KEY` / the
provider env named by `--provider-key-env`, then the key file (default `local/mimo.key`).
Any other endpoint only accepts a key explicitly named for it — `--api-key`, an existing
`--provider-key-env` variable, or an explicit `--key-file` / `[asr] key_file`. A named env
var that is missing is an immediate error, and MiMo env vars / the default MiMo key file are
never sent to another provider. Overriding the endpoint on the command line also drops the
config's key file unless it names the same endpoint. Keys never reach the transcript or log.
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ENDPOINT = 'https://api.xiaomimimo.com/v1/chat/completions'
MODEL = 'mimo-v2.5-asr'
DEFAULT_KEY_FILE = Path(__file__).resolve().parents[1] / 'local' / 'mimo.key'
PRIVATE_CONFIG = Path(__file__).resolve().parents[1] / 'local' / 'private.toml'
KEY_ENV_VARS = ('MIMO_API_KEY', 'ASR_API_KEY')


def load_private_config(path=None):
    """Parse local/private.toml once: (payload, reason). payload is None when it cannot be trusted.

    Python 3.11+ ships tomllib; Python 3.10 can use the `tomli` backport. With neither, the
    config cannot be read, so the caller must treat ASR as off (the reason says how to fix it).
    """
    target = Path(path) if path is not None else PRIVATE_CONFIG
    try:
        import tomllib as toml
    except ImportError:                     # Python < 3.11
        try:
            import tomli as toml            # optional backport keeps 3.10 supported
        except ImportError:
            return None, ('no TOML parser: Python 3.10 has no tomllib; run `pip install tomli` '
                          '(or use Python 3.11+) so [asr] enabled can be read')
    if not target.is_file():
        return None, ('local/private.toml is missing (copy private.toml.example to '
                      'local/private.toml and set [asr] enabled = true)')
    try:
        return toml.loads(target.read_text(encoding='utf-8')), None
    except Exception as error:              # noqa: BLE001 - a broken config must be visible
        return None, 'local/private.toml is unreadable: {0}'.format(error)


def asr_off_message(enabled, reason):
    """Explain why transcription refused to start, and how to turn it on legitimately."""
    parts = ['ASR is switched off: transcription starts only when local/private.toml sets the '
             'TOML boolean [asr] enabled = true, or this run passes --force.']
    if reason:
        parts.append(reason)
    elif enabled is None:
        parts.append('local/private.toml has no [asr] enabled key; add enabled = true under [asr].')
    elif enabled is False:
        parts.append('[asr] enabled = false; set it to true to allow transcription.')
    else:
        parts.append('[asr] enabled = {0!r} is not the TOML boolean true (quoted strings like '
                     '"true"/"false" and numbers do not enable it); write enabled = true '
                     'without quotes.'.format(enabled))
    parts.append('Nothing was downloaded, transcoded or sent. Fix the config and re-run, or '
                 'pass --force to enable this run only.')
    return ' '.join(parts)


def is_mimo_endpoint(endpoint):
    """Only the exact official URL counts as MiMo; everything else is a custom provider."""
    return (endpoint or ENDPOINT).strip().rstrip('/') == ENDPOINT


def find_tool(name):
    path = shutil.which(name) or shutil.which(name + '.exe')
    if not path:
        raise SystemExit(name + ' not found on PATH')
    return path


def read_key(args, endpoint=ENDPOINT, config=None, config_credentials_apply=True):
    """Pick the credential for the FINAL endpoint.

    MiMo's official endpoint keeps the original lookup order. A custom endpoint only accepts
    a key explicitly named for it; a named env var that is missing fails immediately instead
    of falling back to MiMo. `config_credentials_apply` is False when the command line moved
    the request to a different endpoint than the config's provider, so the config's key file
    (minted for the old provider) is not reused.
    """
    if args.api_key:
        return args.api_key.strip()
    config = config or {}
    provider_env = getattr(args, 'provider_key_env', None)
    key_file_cli = getattr(args, 'key_file', None)
    config_key_file = config.get('key_file') if config_credentials_apply else None
    if not isinstance(config_key_file, str) or not config_key_file.strip():
        config_key_file = None
    if is_mimo_endpoint(endpoint):
        candidates = list(KEY_ENV_VARS)
        if provider_env:
            candidates.insert(0, provider_env)
        for name in candidates:
            value = os.environ.get(name)
            if value:
                return value.strip()
        path = Path(key_file_cli or config_key_file or DEFAULT_KEY_FILE)
        if path.is_file():
            return path.read_text(encoding='utf-8').strip()
        raise SystemExit('no API key: set {0}, or write {1}'.format(' or '.join(candidates), path))
    # Custom endpoint: no MiMo env vars, no default MiMo key file, no silent fallback.
    if provider_env:
        value = os.environ.get(provider_env)
        if not value:
            raise SystemExit('environment variable {0} was named for {1} but is not set; set it, '
                             'or pass --api-key / --key-file. MiMo keys are never used for '
                             'another provider.'.format(provider_env, endpoint))
        return value.strip()
    if key_file_cli or config_key_file:
        path = Path(key_file_cli or config_key_file)
        if path.is_file():
            return path.read_text(encoding='utf-8').strip()
        raise SystemExit('key file {0} (named for {1}) does not exist'.format(path, endpoint))
    raise SystemExit('no API key for {0}: a non-MiMo endpoint needs a key explicitly given for '
                     'it (--api-key, --provider-key-env, --key-file, or [asr] key_file in '
                     'local/private.toml). MiMo credentials are never sent to other '
                     'providers.'.format(endpoint))


def fetch(url, target, timeout=600, referer='https://mooc1.chaoxing.com/', attempts=8):
    """Download with resume: the media CDN drops the connection every few MB.

    It also answers 403 without a platform Referer (no cookie is needed). Each retry asks
    for the missing byte range, so a 30 MB lecture costs several short responses, not a
    restart from zero.
    """
    headers = {'User-Agent': 'Mozilla/5.0', 'Referer': referer, 'Accept': '*/*'}
    for attempt in range(attempts):
        have = os.path.getsize(target) if os.path.exists(target) else 0
        request_headers = dict(headers)
        if have:
            request_headers['Range'] = 'bytes={0}-'.format(have)
        request = urllib.request.Request(url, headers=request_headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                total = response.headers.get('Content-Range')
                expected = None
                if total and '/' in total:
                    expected = int(total.rsplit('/', 1)[1])
                elif response.headers.get('Content-Length'):
                    expected = have + int(response.headers['Content-Length'])
                mode = 'ab' if have and response.status == 206 else 'wb'
                if mode == 'wb' and have:
                    have = 0
                with open(target, mode) as handle:
                    shutil.copyfileobj(response, handle)
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(1.5)
            continue
        size = os.path.getsize(target)
        if expected is None or size >= expected:
            return size
        time.sleep(0.8)
    return os.path.getsize(target)


def to_audio(ffmpeg, source, target, sample_rate=16000):
    command = [ffmpeg, '-y', '-loglevel', 'error', '-i', source, '-vn', '-ac', '1',
               '-ar', str(sample_rate), '-b:a', '64k', target]
    subprocess.run(command, check=True)
    return os.path.getsize(target)


def chunk_audio(ffmpeg, audio, out_dir, seconds):
    duration = probe_duration(ffmpeg, audio)
    pieces = []
    index = 0
    start = 0.0
    while start < duration:
        target = str(Path(out_dir) / 'chunk-{0:03d}.mp3'.format(index))
        subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-ss', str(start), '-t', str(seconds),
                        '-i', audio, '-c', 'copy', target], check=True)
        pieces.append((target, start))
        index += 1
        start += seconds
    return pieces, duration


def probe_duration(ffmpeg, audio):
    ffprobe = find_tool('ffprobe')
    result = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format=duration',
                             '-of', 'default=noprint_wrappers=1:nokey=1', audio],
                            capture_output=True, text=True)
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def transcribe(key, audio_path, language='zh', timeout=300, endpoint=None, model=None,
               auth_style='api-key'):
    payload = {
        'model': model or MODEL,
        'messages': [{
            'role': 'user',
            'content': [{
                'type': 'input_audio',
                'input_audio': {
                    'data': 'data:audio/mpeg;base64,' + base64.b64encode(
                        Path(audio_path).read_bytes()).decode('ascii'),
                    'format': 'mp3',
                },
            }],
        }],
        'asr_options': {'language': language},
    }
    body = json.dumps(payload).encode('utf-8')
    headers = {'Content-Type': 'application/json'}
    if auth_style == 'bearer':
        headers['Authorization'] = 'Bearer ' + key
    else:
        headers['api-key'] = key
    request = urllib.request.Request(endpoint or ENDPOINT, data=body, method='POST', headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode('utf-8'))
    text = data['choices'][0]['message']['content']
    usage = data.get('usage') or {}
    return text.strip(), usage


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', required=True, help='Signed mp4 URL or a local media file')
    parser.add_argument('--out', required=True, help='Transcript path (.txt)')
    parser.add_argument('--chunk-seconds', type=float, default=600, help='Chunk length (default 600)')
    parser.add_argument('--language', default='zh', choices=('zh', 'en', 'auto'))
    parser.add_argument('--api-key', help='API key (else env MIMO_API_KEY/ASR_API_KEY or key file)')
    parser.add_argument('--key-file', default=None,
                        help='Key file (MiMo default: local/mimo.key; other providers need one named for them)')
    parser.add_argument('--provider-key-env', help='Extra env var to read the key from, e.g. GROQ_API_KEY')
    parser.add_argument('--endpoint', help='OpenAI-compatible chat-completions URL (default: MiMo)')
    parser.add_argument('--model', help='ASR model name (default: mimo-v2.5-asr)')
    parser.add_argument('--auth-style', default=None, choices=('api-key', 'bearer'),
                        help='api-key header (MiMo) or Authorization: Bearer (most other providers); '
                             'overrides [asr] auth_style, which overrides the api-key default')
    parser.add_argument('--keep-audio', action='store_true', help='Keep the intermediate mp3 chunks')
    parser.add_argument('--force', action='store_true',
                        help='Enable transcription for this run only, even when [asr] enabled is not '
                             'true (missing/broken config included); does not supply credentials')
    args = parser.parse_args(argv)

    # Gate first: nothing below may read a key, download media, start ffmpeg or create output
    # unless the config carries the real boolean true or this run explicitly forces it.
    payload, config_reason = load_private_config()
    asr_value = (payload or {}).get('asr')
    if asr_value is not None and not isinstance(asr_value, dict):
        # `asr = "disabled"` (or any non-table) is a config mistake, not a switch: refuse to
        # guess, send nothing, and show the correct shape.
        config_reason = ('[asr] must be a TOML table, got {0} {1!r}; write it as a section:\n'
                         '[asr]\nenabled = true'.format(type(asr_value).__name__, asr_value))
        asr_value = None
    config = asr_value or {}
    enabled = config.get('enabled')
    if enabled is not True and not args.force:
        raise SystemExit(asr_off_message(enabled, config_reason))

    # Resolve the FINAL endpoint before choosing any credential.
    cli_endpoint = args.endpoint.strip() if isinstance(args.endpoint, str) and args.endpoint.strip() else None
    config_endpoint = config.get('endpoint')
    config_endpoint = config_endpoint.strip() if isinstance(config_endpoint, str) and config_endpoint.strip() else None
    endpoint = cli_endpoint or config_endpoint or ENDPOINT
    config_credentials_apply = cli_endpoint is None or (
        cli_endpoint.rstrip('/') == (config_endpoint or ENDPOINT).rstrip('/'))
    args.endpoint = endpoint
    args.model = args.model or config.get('model')
    # auth_style precedence: explicit CLI > config > api-key default.
    config_auth = config.get('auth_style')
    if config_auth not in ('api-key', 'bearer'):
        config_auth = None
    args.auth_style = args.auth_style or config_auth or 'api-key'

    key = read_key(args, endpoint=endpoint, config=config,
                   config_credentials_apply=config_credentials_apply)
    ffmpeg = find_tool('ffmpeg')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='mimo-asr-'))
    started = time.time()
    try:
        source = args.source
        if source.startswith(('http://', 'https://')):
            media = str(work / 'media.mp4')
            size = fetch(source, media)
            print('DOWNLOAD bytes={0} seconds={1:.1f}'.format(size, time.time() - started), file=sys.stderr)
            source = media
        audio = str(work / 'audio.mp3')
        size = to_audio(ffmpeg, source, audio)
        print('AUDIO bytes={0} seconds={1:.1f}'.format(size, time.time() - started), file=sys.stderr)
        pieces, duration = chunk_audio(ffmpeg, audio, work, args.chunk_seconds)
        print('DURATION {0:.1f}s CHUNKS {1}'.format(duration, len(pieces)), file=sys.stderr)
        texts, seconds = [], 0
        for index, (path, start) in enumerate(pieces):
            text, usage = transcribe(key, path, args.language, endpoint=args.endpoint,
                                     model=args.model, auth_style=args.auth_style)
            texts.append(text)
            seconds += usage.get('seconds') or 0
            print('CHUNK {0}/{1} at {2:.0f}s chars={3} billed_seconds={4}'.format(
                index + 1, len(pieces), start, len(text), seconds), file=sys.stderr)
        out.write_text('\n'.join(texts).strip() + '\n', encoding='utf-8')
        print('WROTE {0} chars={1} seconds={2:.1f} audio_seconds={3:.0f}'.format(
            out, sum(len(text) for text in texts), time.time() - started, seconds))
    finally:
        if args.keep_audio:
            print('AUDIO KEPT ' + str(work), file=sys.stderr)
        else:
            shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
