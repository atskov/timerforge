import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import timerforge


SAMPLE_SPEC = textwrap.dedent(
    '''
    [job]
    name = log-archive
    description = Archive rotated logs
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
    '''
).strip()


class LoadSpecTest(unittest.TestCase):
    def test_parses_sample_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text(SAMPLE_SPEC, encoding='utf-8')
            spec = timerforge.load_spec(path)
        self.assertEqual(spec.job.name, 'log-archive')
        self.assertEqual(spec.timer.on_calendar, '*-*-* 03:30:00')
        self.assertTrue(spec.timer.persistent)
        self.assertEqual(spec.job.environment[0], ('ARCHIVE_RETENTION_DAYS', '14'))

    def test_rejects_missing_timer_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text('[job]\nname = only-job\nexec_start = /bin/true\n', encoding='utf-8')
            with self.assertRaises(timerforge.SpecError):
                timerforge.load_spec(path)

    def test_rejects_bad_environment_line(self):
        bad = SAMPLE_SPEC.replace('ARCHIVE_ROOT=/srv/archive', 'ARCHIVE_ROOT')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text(bad, encoding='utf-8')
            with self.assertRaises(timerforge.SpecError):
                timerforge.load_spec(path)


class RenderTest(unittest.TestCase):
    def test_service_contains_exec_and_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text(SAMPLE_SPEC, encoding='utf-8')
            spec = timerforge.load_spec(path)
        service = timerforge.render_service(spec.job)
        self.assertIn('ExecStart=/usr/local/bin/log-archive --source /var/log/archive', service)
        expected = 'Environment=' + chr(34) + 'ARCHIVE_RETENTION_DAYS=14' + chr(34)
        self.assertIn(expected, service)
        self.assertIn('Restart=on-failure', service)

    def test_timer_uses_service_unit_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text(SAMPLE_SPEC, encoding='utf-8')
            spec = timerforge.load_spec(path)
        timer = timerforge.render_timer(spec.timer, spec.job.name)
        self.assertIn('OnCalendar=*-*-* 03:30:00', timer)
        self.assertIn('Persistent=true', timer)
        self.assertIn('Unit=log-archive.service', timer)

    def test_write_units_creates_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text(SAMPLE_SPEC, encoding='utf-8')
            spec = timerforge.load_spec(path)
            out = Path(tmp) / 'units'
            service_path, timer_path = timerforge.write_units(spec, out)
            self.assertTrue(service_path.is_file())
            self.assertTrue(timer_path.is_file())
            self.assertIn('[Timer]', timer_path.read_text(encoding='utf-8'))


class MainTest(unittest.TestCase):
    def test_main_writes_units_and_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text(SAMPLE_SPEC, encoding='utf-8')
            out = Path(tmp) / 'out'
            code = timerforge.main([str(path), '--out', str(out)])
            self.assertEqual(code, 0)
            self.assertTrue((out / 'log-archive.service').exists())

    def test_main_reports_invalid_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'job.ini'
            path.write_text('[job]\nname = broken\n', encoding='utf-8')
            code = timerforge.main([str(path), '--out', str(Path(tmp) / 'out')])
            self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
