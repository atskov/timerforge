# timerforge

timerforge renders a matched systemd service and timer pair from a small INI job spec. It is intended for log archive jobs where the schedule and unit files should be reviewed before installation.

## Quick start

Render the included example into a local `units/` directory:

```sh
python src/timerforge.py examples/job.ini --out units/
```

The command prints the generated paths:

```text
units/log-archive.service
units/log-archive.timer
```

Inspect the timer before copying it to a host:

```sh
sed -n '1,20p' units/log-archive.timer
```

## What it generates

For a job named `log-archive`, the tool writes:

- `log-archive.service`: a `Type=oneshot` service with the configured command, user, working directory, environment, and restart policy.
- `log-archive.timer`: an `OnCalendar` timer that points at `log-archive.service`, with optional persistence and randomized delay.

The output is plain systemd unit syntax. The tool does not install, enable, or start units.

## Spec format

A spec has two INI sections:

```ini
[job]
name = log-archive
description = Archive rotated log files
exec_start = /usr/local/bin/log-archive --source /var/log/archive
working_directory = /srv/archive
user = archiver
environment =
    ARCHIVE_RETENTION_DAYS=14
    ARCHIVE_ROOT=/srv/archive
restart = on-failure

[timer]
on_calendar = *-*-* 03:30:00
persistent = true
randomized_delay = 5m
```

Required fields are `job.name`, `job.exec_start`, and `timer.on_calendar`. Environment lines are rendered as separate `Environment=` entries. Blank lines and lines beginning with `#` are ignored in the environment block.

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--out` | `units` | Directory that receives the generated unit files |

The command exits with status `0` after writing both files. A missing section, invalid unit name, bad boolean, unsupported restart policy, or unreadable spec exits with status `2` and prints a message on stderr.

## How it works

1. `load_spec()` reads the INI file with interpolation disabled, so `%` characters in commands and environment values survive unchanged.
2. Validation checks the unit name, required single-line values, environment keys, and restart policy.
3. `render_service()` and `render_timer()` build the unit text.
4. `write_units()` creates the output directory and writes `<name>.service` and `<name>.timer`.

## Project layout

```text
src/timerforge.py          parser, renderer, and CLI
tests/test_timerforge.py   unittest coverage
examples/job.ini           sample log archive spec
```

## Development and tests

Run the test suite with the standard library only:

```sh
python -m unittest discover -s tests
```

The tests cover spec parsing, environment handling, service and timer rendering, file output, and CLI error paths.

## Limitations and license

The renderer does not resolve `ExecStart` paths, check systemd syntax with `systemd-analyze`, or manage installed units. Review generated files before deployment. Released under the MIT license; see `LICENSE`.
