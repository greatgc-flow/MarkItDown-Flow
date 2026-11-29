"""Command-line protocol (SPEC section 10); no engine configuration files."""

import argparse
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import struct
import sys
import tempfile
import zlib

from . import approve, assemble, classify, convert, core_guard, exiftool, orchestrate, providers, report, runtime_temp, sniff_io, transcribe, triage, write
from .executable import resolve_executable, resolve_override
from .hashing import SHA256_HEX

_DISCLOSURE = ("A remote request can be billed even if its result is never stored: when the run is killed or "
               "cancelled, the connection drops or times out, the reply is unusable, or the cache write fails. Such "
               "units are sent and billed again on the next approved run (a duplicate charge); --force, cache clearing "
               "and concurrent runs can also resend. --command-egress is your declaration, not verified. "
               "A trusted command runs with your privileges on every OCR unit.")


class UsageError(ValueError):
    pass


class _Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs['allow_abbrev'] = False
        super().__init__(*args, **kwargs)

    def error(self, message):
        # argparse's raw message may echo an unrecognised credential argument.
        raise UsageError("Invalid command or option; use --help for the supported syntax.")


def _nonnegative(text: str) -> int:
    number = int(text)
    if number < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative integer")
    return number


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="mdflow", description="Local document conversion and selective OCR.", epilog=_DISCLOSURE)
    commands = parser.add_subparsers(dest="command_name", required=True)
    for name in ("run", "extract-text"):
        cmd = commands.add_parser(name, description="Inspect and convert local files without OCR.")
        cmd.add_argument("paths", nargs="*", type=Path)
        cmd.add_argument("--input-list", type=Path)
        cmd.add_argument("-o", "--out", type=Path)
        cmd.add_argument("--policy", choices=["strict-v1"], default="strict-v1")
        cmd.add_argument("--expected-sha256")
        cmd.add_argument("--member")
        cmd.add_argument("--exclude", type=Path, action="append", default=[])
        if name == "run":
            cmd.add_argument("--dry-run", action="store_true")
    for name in ("legacy-run", "plan"):
        cmd = commands.add_parser(name, description=_DISCLOSURE)
        cmd.add_argument("paths", nargs="+", type=Path)
        cmd.add_argument("-o", "--out", type=Path, required=name == "legacy-run")
        cmd.add_argument("--provider", choices=providers.NAMES, default="none")
        cmd.add_argument("--model")
        cmd.add_argument("--dpi", type=int, choices=(200, 300), default=200)
        cmd.add_argument("--prompt-version", default="p1")
        cmd.add_argument("--yes", nargs="?", const=True, action="append", default=[])
        cmd.add_argument("--yes-file", type=Path, action="append", default=[])
        cmd.add_argument("--approved-by", default="cli:--yes")
        cmd.add_argument("--sensitive", action="append", default=[])
        cmd.add_argument("--min-priority", choices=("low", "normal"), default="low")
        for option in ("approve_threshold", "max_units", "max_bytes", "max_pixels", "zip_depth", "zip_entries", "zip_total_bytes"):
            cmd.add_argument("--" + option.replace("_", "-"), type=_nonnegative, default=orchestrate.DEFAULTS[option])
        cmd.add_argument("--force", action="store_true")
        cmd.add_argument('--preconvert-legacy', action='store_true', help='Convert eligible legacy files locally with LibreOffice.')
        cmd.add_argument('--preconvert-timeout-s', type=_nonnegative, default=60)
        cmd.add_argument("--cache", type=Path, default=Path.home() / ".mdflow/cache")
        cmd.add_argument("--progress", choices=("none", "jsonl"), default="none")
        cmd.add_argument("--report", type=Path)
        cmd.add_argument("--command")
        cmd.add_argument("--command-egress", choices=("true", "false"),
                         help="false is your declaration; mdflow does not sandbox or verify it. false skips the "
                              "approval step; the plan's per-file request limit (max_requests) still applies.")
        cmd.add_argument("--command-env", action="append", default=[])
        cmd.add_argument("--trust-command", action="store_true",
                         help="The command runs with your privileges on every OCR unit.")
        cmd.add_argument("--cost-hint")
    from .source_actions import PHOTO_FIELDS
    for name in ("handoff-copy", "photo-info"):
        cmd = commands.add_parser(name)
        cmd.add_argument("path", type=Path)
        cmd.add_argument("--sha256", required=True)
        cmd.add_argument("--original-sha256", required=True)
        cmd.add_argument("--member")
        if name == "handoff-copy":
            cmd.add_argument("-o", "--out", type=Path, required=True)
            cmd.add_argument("--relative")
        else:
            cmd.add_argument("--field", choices=PHOTO_FIELDS, action="append", required=True)
    from .originals import MODES
    cmd = commands.add_parser("organize-originals", description="Preview or apply local original-file transfers.")
    cmd.add_argument("mode", choices=MODES)
    cmd.add_argument("--input-list", type=Path, required=True)
    cmd.add_argument("--destination", type=Path, required=True)
    cmd.add_argument("--apply")
    cmd.add_argument("--journal-dir", type=Path)
    cmd = commands.add_parser("classify")
    cmd.add_argument("path", type=Path)
    cmd.add_argument('--preconvert-legacy', action='store_true')
    cmd.add_argument('--preconvert-timeout-s', type=_nonnegative, default=60)
    for name in ("version", "providers", "selftest"):
        commands.add_parser(name)
    cmd = commands.add_parser("cache")
    cmd.add_argument("operation", choices=("stats", "clear"))
    cmd.add_argument("--cache", type=Path, default=Path.home() / ".mdflow/cache")
    return parser


def _check_core() -> None:
    try:
        version = metadata.version("markitdown-gc")
    except metadata.PackageNotFoundError:
        raise RuntimeError("markitdown-gc is not installed") from None
    match = re.fullmatch(r"0\.3\.(\d+)(.*)", version)
    if not match or int(match[1]) < 10 or (int(match[1]) == 10 and match[2] and
                                        not match[2].startswith((".post", "+"))):
        raise RuntimeError("markitdown-gc must be >=0.3.10,<0.4")


def _print(value: object, *, pretty: bool = False) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2 if pretty else None) + "\n")
    sys.stdout.flush()


def _error(code: str, message: str) -> int:
    value = report.diagnostics({"code": code, "message": message})
    sys.stderr.write(json.dumps({"error": value}, ensure_ascii=False) + "\n")
    return 1


def _options(args: argparse.Namespace) -> dict:
    opts = vars(args).copy()
    if opts['provider'] != 'command' and (
            opts['command'] is not None or opts['command_egress'] is not None or
            opts['command_env'] or opts['trust_command']):
        raise UsageError('Command options require --provider command.')
    if opts["max_bytes"] > 268435456:
        raise UsageError("--max-bytes exceeds Core's 256 MiB cap.")
    try:
        transcribe.load_prompt(opts["prompt_version"])
    except LookupError:
        raise UsageError("Unknown --prompt-version.") from None
    if opts["cost_hint"] is not None:
        try:
            cost = Decimal(opts["cost_hint"])
        except InvalidOperation:
            raise UsageError("--cost-hint must be a finite nonnegative decimal.") from None
        if not cost.is_finite() or cost < 0:
            raise UsageError("--cost-hint must be a finite nonnegative decimal.")
    opts["yes_hashes"] = [value for value in opts["yes"] if isinstance(value, str)]
    opts["yes"] = any(value is True for value in opts["yes"])
    for path in opts.pop("yes_file"):
        try:
            opts["yes_hashes"].extend(approve.parse_yes_lines(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError):
            raise UsageError("The approval hash file could not be read.") from None
    if any(not SHA256_HEX.fullmatch(value) for value in opts["yes_hashes"]):
        raise UsageError("Approval hashes must be 64 lowercase hexadecimal characters.")
    if opts["command_egress"] is not None:
        opts["command_egress"] = opts["command_egress"] == "true"
    return opts


def _classification(path: Path, *, logical: str | None = None, preconvert_legacy: bool = False,
                    preconvert_timeout_s: float = 60) -> dict:
    core_guard.check()
    sniff = sniff_io.sniff(path, logical=logical or path.name)
    if convert.legacy_enabled(sniff, preconvert_legacy):
        try:
            raw = orchestrate._source_bytes(path, sniff, 268435456)
            with runtime_temp.run_directory() as work:
                prepared = convert.convert_legacy(raw, sniff, run_temp=work, timeout_s=preconvert_timeout_s)
        except OSError:
            sniff['issues'].append(dict(code='E_SNIFF_IO', message='Legacy source changed after Sniff.'))
        else:
            if prepared['provenance']:
                value = dict(sniff=sniff, triage=dict(prepared['outcome']['report']) if prepared['outcome']['report'] is not None else None,
                             classification=prepared['classification'], preconversion=prepared['provenance'])
                if value['triage'] is not None:
                    value['triage']['derived_media'] = [dict(id=a['id'], report=a['outcome']['report'])
                                                        for a in prepared['outcome']['derived_media']]
                value['classification']['issues'].extend(prepared['issues'])
                return value
            sniff['issues'].extend(prepared['issues'])
    if sniff['route'] == 'NATIVE' and not any(i['code'].startswith('E_') for i in sniff['issues']):
        try:
            data = orchestrate._source_bytes(path, sniff, 268435456)
        except OSError:
            sniff['issues'].append({'code': 'E_SNIFF_IO', 'message': 'Source changed or could not be read after Sniff.'})
            outcome = triage.run_triage(path, sniff)
        else:
            with tempfile.TemporaryDirectory(prefix='mdflow-classify-') as work:
                snapshot = Path(work) / ('source.' + sniff['format'])
                snapshot.write_bytes(data)
                outcome = triage.run_triage(snapshot, sniff)
    else:
        outcome = triage.run_triage(path, sniff)
    decision = classify.classify(dict(sniff, issues=[*sniff["issues"], *outcome["issues"]]), outcome["report"])
    return dict(sniff=sniff, triage=outcome["report"], classification=decision)


def _selftest_documents() -> dict[str, bytes]:
    """Bundled smoke fixtures encoded using stdlib only; no test-tree dependency."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    scan = b"".join(b"\0" + bytes((i * 37 + row * 11) % 256 for i in range(96)) for row in range(32))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(scan)) + chunk(b"IEND", b"")
    text = ("Bundled local conversion selftest text. " * 20).encode("ascii")
    stream = b"BT /F1 10 Tf 20 500 Td (" + text + b") Tj ET\n"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 612] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream"]
    pdf, offsets = b"%PDF-1.4\n", [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(f"{n:010} 00000 n \n".encode() for n in offsets[1:])
    pdf += f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return {"smoke.pdf": pdf, "smoke.png": png}


def _exiftool_versions() -> dict:
    """`version` fields for the optional exiftool helper (R31); absence is a normal state, never an error."""
    found = exiftool.detect()
    return dict(exiftool=found["version"] if found["available"] else "unavailable",
                exiftool_status=found["status"], exiftool_source=found["source"])


def _libreoffice_versions() -> dict:
    """Informational probe via Core's public ``markitdown.tools.probe_libreoffice``."""
    explicit = os.environ.get('SOFFICE_PATH', '').strip()
    return dict(_probe_libreoffice(explicit, os.environ.get('PATH', '')))


@lru_cache(maxsize=16)
def _probe_libreoffice(explicit: str, search_path: str) -> dict:
    # Cache successes and failures per process/environment, as exiftool does.
    found = dict(libreoffice='unavailable', libreoffice_status='not_found', libreoffice_source=None)
    try:
        # soffice, or a bare SOFFICE_PATH name, is looked up in absolute PATH folders only (security review C1);
        # Core's probe only ever receives that absolute path, never None (its own default lookup).
        executable = resolve_override(explicit, search_path) if explicit else resolve_executable('soffice', search_path)
        found.update(libreoffice_status='unusable' if explicit or executable else 'not_found',
                     libreoffice_source='SOFFICE_PATH' if explicit else 'PATH' if executable else None)
        if executable:
            with core_guard.quiet_output():
                from markitdown import tools
            # Stable Core probe: soffice.exe -> soffice.com, throwaway macro-disabled profile, contained run.
            probe = tools.probe_libreoffice(executable, timeout=exiftool.VERSION_TIMEOUT_S)
            version = probe.get('version')
            if probe.get('status') == 'ok' and isinstance(version, str) and re.fullmatch(r'\d+(?:\.\d+)+', version):
                found.update(libreoffice=version, libreoffice_status='ok')
    except Exception:
        found.update(libreoffice_status='unusable')
    return found


def _optional_tool_versions() -> dict:
    """Optional diagnostics cannot turn a valid gate response into a CLI error."""
    result = {}
    for name, env, probe in (('exiftool', 'EXIFTOOL_PATH', _exiftool_versions),
                             ('libreoffice', 'SOFFICE_PATH', _libreoffice_versions)):
        try:
            result.update(probe())
        except Exception:
            result.update({name: 'unavailable', name + '_status': 'unusable',
                           name + '_source': env if os.environ.get(env, '').strip() else None})
    return result


def reset_optional_tool_probes() -> None:
    """Forget both tool caches after environment/tool changes in long-lived hosts."""
    exiftool.reset()
    _probe_libreoffice.cache_clear()


def _selftest_exiftool(png: bytes) -> dict:
    """Informational only: does the detected exiftool actually yield metadata for the bundled PNG?"""
    found = exiftool.detect()
    metadata = False
    if found["available"]:
        try:
            metadata = "ImageSize:" in convert.core_convert(png, ".png", exiftool_path=found["path"])
        except Exception:
            metadata = False
    return dict(status=found["status"], version=found["version"], metadata=metadata)


def _selftest() -> int:
    core_guard.check()
    expected = {
        "pdf": dict(route="NATIVE", need="NONE", label="T", action="convert_only", decision="no_candidates",
                    coverage_state="complete", candidates_unique=[], uninspected_pages=0, reasons=[], issues=[]),
        "png": dict(route="NATIVE", need="FULL", label="S", action="convert_and_ocr", decision="ocr_recommended",
                    coverage_state="complete", candidates_unique=[dict(id="image", kind="image", page=None,
                    priority="normal", priority_core="high", refs=1)], uninspected_pages=0,
                    reasons=["cand:standalone_image"], issues=[]),
    }
    matched = True
    documents = _selftest_documents()
    with tempfile.TemporaryDirectory(prefix="mdflow-selftest-") as folder:
        for name, data in documents.items():
            path = Path(folder) / name
            path.write_bytes(data)
            value = _classification(path)
            matched = (value["classification"] == expected[path.suffix[1:]]) and matched
    _print({"ok": matched, "exiftool": _selftest_exiftool(documents["smoke.png"])})
    return 0 if matched else 2


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        args = _parser().parse_args(argv)
        core_guard.check()
        if args.command_name == "version":
            value = dict(orchestrate.tools(), python=platform.python_version(), platform=platform.platform(),
                         protocol=2, triage_schema=1, strict_policy="strict-v1", report_schema=2)
            value.update(_optional_tool_versions())
            _print(value)
            return 0
        try:
            _check_core()
        except RuntimeError as exc:
            return _error("E_CORE_VERSION", str(exc))
        if args.command_name == "organize-originals":
            from .originals import action
            return action(args, _print)
        if args.command_name in {"handoff-copy", "photo-info"}:
            from .source_actions import action
            value = action(args)
            _print(value)
            return 2 if value["status"] in {"read_failed", "source_changed", "write_failed", "edited_output", "unusable"} else 0
        if args.command_name == "providers":
            _print(providers.describe())
            return 0
        if args.command_name == "selftest":
            return _selftest()
        if args.command_name == "classify":
            value = _classification(args.path, preconvert_legacy=args.preconvert_legacy,
                                    preconvert_timeout_s=args.preconvert_timeout_s)
            _print(report.diagnostics(value))
            return assemble.exit_code([i["code"] for i in value["classification"]["issues"]])
        if args.command_name == "cache":
            cache = args.cache.expanduser()
            if args.operation == "clear":
                _print({"removed": write.clear_cache(cache)})
            else:
                files = [p for p in cache.rglob("*") if p.is_file() and not p.is_symlink()] if cache.exists() else []
                _print({"files": len(files), "bytes": sum(p.stat().st_size for p in files)})
            return 0
        if args.command_name in {"run", "extract-text"}:
            from . import strict_workflow
            preview = getattr(args, "dry_run", False)
            if preview == bool(args.out):
                raise UsageError("Preview takes no output directory. Conversion and partial export require -o.")
            if args.input_list is not None:
                if args.paths or args.input_list.stat().st_size > 16 * 1024 * 1024:
                    raise UsageError("Use either positional inputs or one bounded UTF-8 JSON list.")
                data = json.loads(args.input_list.read_text(encoding="utf-8"))
                if not isinstance(data, list) or not all(isinstance(p, str) and Path(p).is_absolute() for p in data):
                    raise UsageError("Expected an array of absolute input paths.")
                args.paths = list(map(Path, data))
            if args.member and not args.expected_sha256:
                raise UsageError("Selecting an archive member requires its recorded digest.")
            if not args.paths:
                raise UsageError("Select at least one file or folder.")
            if args.expected_sha256 and (len(args.paths) != 1 or not SHA256_HEX.fullmatch(args.expected_sha256)):
                raise UsageError("Digest verification requires a single source and lowercase SHA-256.")
            try:
                from markitdown.document_inspection import inspect_pdf
            except ImportError:
                return _error("E_CORE_VERSION", "Install markitdown-gc >=0.3.10,<0.4 for strict inspection.")
            return strict_workflow.run(args.paths, mode="preview" if preview else args.command_name,
                                       out=args.out, emit=_print, expected=args.expected_sha256, exclude=args.exclude, member=args.member)
        if args.command_name == "legacy-run":
            args.command_name = "run"
        opts = _options(args)
        provider = providers.build_provider(opts["provider"], **{k: opts[k] for k in
            ("model", "cost_hint", "command", "command_egress", "command_env", "trust_command")})
        if args.command_name == "plan":
            opts.update(_plan_only=True, _on_plan=lambda value: _print(value, pretty=True))
        terminal = []
        if args.command_name == 'run':
            opts['_on_run_end'] = terminal.append
        value = orchestrate.run(args.paths, opts, provider=provider)
        if args.command_name == "run":
            if args.report is not None:
                try:
                    write.atomic_write(args.report, (report._json(value) + '\n').encode('utf-8'))
                except OSError:
                    issue = {'code': 'E_OUTPUT_IO', 'message': 'Run report could not be written.'}
                    if value['files']:
                        value['files'][0]['issues'].append(issue)
                    else:
                        value.setdefault('issues', []).append(issue)
                    value['exit'] = assemble.exit_code(['E_OUTPUT_IO'], cancelled=value['exit'] == 130)
                    if args.progress == 'jsonl':
                        report.emit_progress(dict(v=1, ev='error', ts=value['finished'], file=None, **issue), sys.stderr)
            if args.progress == 'jsonl':
                event = terminal[0]
                failed = sum(bool(assemble.exit_code([i['code'] for i in f['issues']])) for f in value['files'])
                event.update(exit=value['exit'], files_failed=failed, files_ok=len(value['files']) - failed)
                report.emit_progress(event, sys.stderr)
            report.publish(value, stdout=sys.stdout)
        return value["exit"]
    except core_guard.CoreConflict as exc:
        return _error('E_CORE_CONFLICT', str(exc))
    except UsageError as exc:
        return _error("E_USAGE", str(exc))
    except providers.ProviderConfigError as exc:
        return _error("E_PROVIDER_CONFIG", str(exc))
    except (OSError, ValueError) as exc:
        return _error("E_USAGE", f"Command could not complete ({type(exc).__name__}).")
    except KeyboardInterrupt:
        return 130
    except SystemExit as exc:
        return int(exc.code or 0)
