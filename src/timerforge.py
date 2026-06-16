'''Render systemd service and timer units from a small INI job spec.'''
from __future__ import annotations

import argparse
import configparser
import re
import sys
from dataclasses import dataclass
from pathlib import Path

UNIT_NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$')
ENV_KEY_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
TRUE_VALUES = {'1', 'true', 'yes', 'on'}
FALSE_VALUES = {'0', 'false', 'no', 'off'}
RESTART_VALUES = {
    'no',
    'on-success',
    'on-failure',
    'on-abnormal',
    'on-abort',
    'on-watchdog',
}


class SpecError(ValueError):
    '''Raised when a job spec cannot be rendered safely.'''


@dataclass(frozen=True)
class JobSpec:
    name: str
    description: str
    exec_start: str
    working_directory: str | None
    user: str | None
    environment: tuple[tuple[str, str], ...]
    restart: str | None


@dataclass(frozen=True)
class TimerSpec:
    on_calendar: str
    persistent: bool
    randomized_delay: str | None


@dataclass(frozen=True)
class UnitSpec:
    job: JobSpec
    timer: TimerSpec


def _section_value(parser: configparser.ConfigParser, section: str, key: str) -> str:
    value = parser.get(section, key, fallback='').strip()
    if not value:
        raise SpecError(f'missing required value: {section}.{key}')
    if len(value.splitlines()) > 1:
        raise SpecError(f'value must be a single line: {section}.{key}')
    return value


def _optional_value(parser: configparser.ConfigParser, section: str, key: str) -> str | None:
    value = parser.get(section, key, fallback='').strip()
    return value or None


def _parse_bool(raw: str, key: str) -> bool:
    value = raw.strip().lower()
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False
    raise SpecError(f'{key} must be a boolean, got {raw!r}')


def _parse_environment(raw: str) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for line in raw.splitlines():
        entry = line.strip()
        if not entry or entry.startswith('#'):
            continue
        if '=' not in entry:
            raise SpecError(f'environment line is missing an equals sign: {entry!r}')
        key, value = entry.split('=', 1)
        key = key.strip()
        value = value.strip()
        if not ENV_KEY_RE.match(key):
            raise SpecError(f'invalid environment key: {key!r}')
        pairs.append((key, value))
    return tuple(pairs)


def load_spec(path: Path) -> UnitSpec:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding='utf-8') as handle:
            parser.read_file(handle)
    except OSError as exc:
        raise SpecError(f'cannot read spec: {exc}') from exc
    except configparser.Error as exc:
        raise SpecError(f'invalid INI syntax: {exc}') from exc

    for section in ('job', 'timer'):
        if not parser.has_section(section):
            raise SpecError(f'missing [{section}] section')

    name = _section_value(parser, 'job', 'name')
    if not UNIT_NAME_RE.match(name):
        raise SpecError(f'invalid unit name: {name!r}')
    description = _optional_value(parser, 'job', 'description') or f'Scheduled job {name}'
    exec_start = _section_value(parser, 'job', 'exec_start')
    working_directory = _optional_value(parser, 'job', 'working_directory')
    user = _optional_value(parser, 'job', 'user')
    environment = _parse_environment(parser.get('job', 'environment', fallback=''))
    restart = _optional_value(parser, 'job', 'restart')
    if restart is not None and restart not in RESTART_VALUES:
        raise SpecError(f'unsupported restart policy: {restart!r}')

    on_calendar = _section_value(parser, 'timer', 'on_calendar')
    persistent_raw = _optional_value(parser, 'timer', 'persistent') or 'false'
    persistent = _parse_bool(persistent_raw, 'timer.persistent')
    randomized_delay = _optional_value(parser, 'timer', 'randomized_delay')

    return UnitSpec(
        job=JobSpec(
            name=name,
            description=description,
            exec_start=exec_start,
            working_directory=working_directory,
            user=user,
            environment=environment,
            restart=restart,
        ),
        timer=TimerSpec(
            on_calendar=on_calendar,
            persistent=persistent,
            randomized_delay=randomized_delay,
        ),
    )


def _escape_environment_value(value: str) -> str:
    backslash = chr(92)
    quote = chr(34)
    return value.replace(backslash, backslash * 2).replace(quote, backslash + quote)


def render_service(job: JobSpec) -> str:
    lines = [
        '[Unit]',
        f'Description={job.description}',
        '',
        '[Service]',
        'Type=oneshot',
        f'ExecStart={job.exec_start}',
    ]
    if job.working_directory:
        lines.append(f'WorkingDirectory={job.working_directory}')
    if job.user:
        lines.append(f'User={job.user}')
    for key, value in job.environment:
        quoted = _escape_environment_value(value)
        lines.append(f'Environment={chr(34)}{key}={quoted}{chr(34)}')
    if job.restart:
        lines.append(f'Restart={job.restart}')
    lines.extend(['', '[Install]', 'WantedBy=multi-user.target', ''])
    return chr(10).join(lines)


def render_timer(timer: TimerSpec, job_name: str) -> str:
    lines = [
        '[Unit]',
        f'Description=Timer for {job_name}',
        '',
        '[Timer]',
        f'OnCalendar={timer.on_calendar}',
        f'Persistent={str(timer.persistent).lower()}',
        f'Unit={job_name}.service',
    ]
    if timer.randomized_delay:
        lines.append(f'RandomizedDelaySec={timer.randomized_delay}')
    lines.extend(['', '[Install]', 'WantedBy=timers.target', ''])
    return chr(10).join(lines)


def write_units(spec: UnitSpec, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    service_path = out_dir / f'{spec.job.name}.service'
    timer_path = out_dir / f'{spec.job.name}.timer'
    service_path.write_text(render_service(spec.job), encoding='utf-8')
    timer_path.write_text(render_timer(spec.timer, spec.job.name), encoding='utf-8')
    return service_path, timer_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='timerforge',
        description='Render systemd service and timer units from an INI job spec.',
    )
    parser.add_argument('spec', type=Path, help='INI job spec to render')
    parser.add_argument(
        '--out',
        type=Path,
        default=Path('units'),
        help='directory for generated unit files (default: units)',
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        spec = load_spec(args.spec)
        service_path, timer_path = write_units(spec, args.out)
    except (OSError, SpecError) as exc:
        print(f'timerforge: {exc}', file=sys.stderr)
        return 2
    print(service_path)
    print(timer_path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
